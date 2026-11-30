#!/usr/bin/env python3
"""Lazy stdio MCP server for DOSBox-X.

opencode (or any stdio MCP client) launches this. Nothing happens until the
first MCP request: at that point it starts DOSBox-X with `-mcp <port>` if the
port is closed, and then forwards JSON-RPC lines to the emulator's in-process
MCP server. That keeps a stray emulator window from appearing every time the
editor opens, and still gives the client DOSBox-X's tools natively:

    status, screenshot, key, type, mouse_*, wait_stable,
    mem_read, mem_write, trace_start, trace_on_poll, trace_read

Breakpoints are not part of MCP; those come from the debugger control channel
(`[dosbox] mcp_server`, see README-debugger.md).

Usage:
    dosbox_mcp_serve.py                     # stdio bridge (for MCP clients)
    dosbox_mcp_serve.py --probe             # start emulator and print tools
    dosbox_mcp_serve.py --no-launch         # never start the emulator
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time

# All machine-specific paths resolve from the environment so no local paths
# are baked in. DOSBOX_X_BIN: emulator binary. DOSBOX_CONF: dosbox config
# whose C: drive holds the game install under test.
DEFAULT_BIN = os.environ.get("DOSBOX_X_BIN", "")
DEFAULT_CONF = os.environ.get("DOSBOX_CONF", "")


def port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class Bridge:
    def __init__(self, host: str, port: int, binary: str, conf: str,
                 launch: bool, launch_timeout: float):
        self.host = host
        self.port = port
        self.binary = binary
        self.conf = conf
        self.launch = launch
        self.launch_timeout = launch_timeout
        self.sock: socket.socket | None = None
        self.buffer = b""

    def _connect(self) -> None:
        if self.sock is not None:
            return
        if not port_open(self.host, self.port):
            if not self.launch:
                raise RuntimeError(f"nothing listening on {self.host}:{self.port}")
            if not os.path.exists(self.binary):
                raise RuntimeError(f"no emulator at {self.binary}")
            env = dict(os.environ)
            env.setdefault("DISPLAY", ":100")
            env.setdefault("SDL_AUDIODRIVER", "dummy")
            log = open("/tmp/opencode/mcp-emulator.log", "wb")
            subprocess.Popen(
                [self.binary, "-conf", self.conf, "-mcp",
                 f"{self.host}:{self.port}", "-nolog"],
                cwd="/tmp/opencode", env=env, stdout=log, stderr=log,
                start_new_session=True)
            deadline = time.time() + self.launch_timeout
            while time.time() < deadline and not port_open(self.host, self.port):
                time.sleep(0.5)
            if not port_open(self.host, self.port):
                raise RuntimeError(
                    f"emulator did not open {self.host}:{self.port}")
        self.sock = socket.create_connection((self.host, self.port), timeout=30)
        self.sock.settimeout(30)
        # DOSBox-X serves one MCP client at a time (its accept loop calls
        # ServeClient serially), so a second client connects at the TCP level
        # and then never gets an answer. Probe with initialize; if the instance
        # is wedged, replace it, otherwise every later call times out.
        if not self._alive():
            self._drop()
            self._kill_emulator()
            self._launch()
            self.sock = socket.create_connection((self.host, self.port), timeout=30)
            self.sock.settimeout(30)

    def _launch(self) -> None:
        if not self.launch:
            raise RuntimeError(f"nothing listening on {self.host}:{self.port}")
        if not os.path.exists(self.binary):
            raise RuntimeError(f"no emulator at {self.binary}")
        env = dict(os.environ)
        env.setdefault("DISPLAY", ":100")
        env.setdefault("SDL_AUDIODRIVER", "dummy")
        log = open("/tmp/opencode/mcp-emulator.log", "wb")
        subprocess.Popen(
            [self.binary, "-conf", self.conf, "-mcp",
             f"{self.host}:{self.port}", "-nolog"],
            cwd="/tmp/opencode", env=env, stdout=log, stderr=log,
            start_new_session=True)
        deadline = time.time() + self.launch_timeout
        while time.time() < deadline and not port_open(self.host, self.port):
            time.sleep(0.5)
        if not port_open(self.host, self.port):
            raise RuntimeError(f"emulator did not open {self.host}:{self.port}")

    def _kill_emulator(self) -> None:
        """Replace an instance that cannot answer us (another client holds it)."""
        try:
            subprocess.run(["pkill", "-9", "-x", "dosbox-x"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return
        deadline = time.time() + 10
        while time.time() < deadline and port_open(self.host, self.port):
            time.sleep(0.2)

    def _alive(self, timeout: float = 6.0) -> bool:
        assert self.sock is not None
        request = ('{"jsonrpc":"2.0","id":"probe","method":"initialize",'
                   '"params":{"protocolVersion":"2025-03-26","capabilities":{},'
                   '"clientInfo":{"name":"probe","version":"1"}}}')
        try:
            self.sock.sendall((request + "\n").encode())
            old = self.sock.gettimeout()
            self.sock.settimeout(timeout)
            try:
                while True:
                    line = self._readline()
                    try:
                        message = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if message.get("id") == "probe":
                        return True
            finally:
                self.sock.settimeout(old)
        except (OSError, RuntimeError):
            return False

    def _readline(self) -> str:
        assert self.sock is not None
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("MCP server closed the connection")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def _drop(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.buffer = b""

    def forward(self, line: str) -> list[str]:
        """Send one client line, return the response lines to hand back.

        The emulator may have exited between calls (it does after a campaign
        finishes), so a dead socket is dropped and the request is retried once
        against a freshly launched instance.
        """
        last: Exception | None = None
        for attempt in range(3):
            try:
                return self._forward_once(line)
            except (ConnectionError, OSError) as exc:
                last = exc
                self._drop()
                # The emulator exits when a campaign finishes, so allow a
                # moment for a relaunch before the next attempt.
                time.sleep(0.5 * (attempt + 1))
        raise last if last else ConnectionError("control channel failed")

    def _forward_once(self, line: str) -> list[str]:
        self._connect()
        assert self.sock is not None
        self.sock.sendall((line.rstrip("\n") + "\n").encode())
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            return []
        if "id" not in message:
            return []          # notification: no response expected
        want = message["id"]
        out: list[str] = []
        while True:
            reply = self._readline().strip()
            if not reply:
                continue
            parsed = json.loads(reply)
            if parsed.get("id") != want:
                # server-initiated notification: pass it through
                out.append(reply)
                continue
            out.append(reply)
            return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8386)
    ap.add_argument("--bin", default=DEFAULT_BIN)
    ap.add_argument("--conf", default=DEFAULT_CONF)
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--launch-timeout", type=float, default=45.0)
    ap.add_argument("--probe", action="store_true",
                    help="start the emulator, list tools, exit")
    args = ap.parse_args(argv[1:])

    bridge = Bridge(args.host, args.port, args.bin, args.conf,
                    not args.no_launch, args.launch_timeout)

    if args.probe:
        try:
            bridge._connect()
        except Exception as exc:                       # noqa: BLE001
            sys.stderr.write(f"probe failed: {exc}\n")
            return 1
        for request in ('{"jsonrpc":"2.0","id":1,"method":"initialize",'
                        '"params":{"protocolVersion":"2025-03-26",'
                        '"capabilities":{},"clientInfo":{"name":"probe",'
                        '"version":"1"}}}',
                        '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'):
            for line in bridge.forward(request):
                print(line)
        return 0

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            responses = bridge.forward(line)
        except Exception as exc:                       # noqa: BLE001
            try:
                message = json.loads(line)
                request_id = message.get("id")
            except json.JSONDecodeError:
                request_id = None
            if request_id is not None:
                sys.stdout.write(json.dumps(
                    {"jsonrpc": "2.0", "id": request_id,
                     "error": {"code": -32000, "message": str(exc)}}) + "\n")
                sys.stdout.flush()
            continue
        for reply in responses:
            sys.stdout.write(reply + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
