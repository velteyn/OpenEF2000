#!/usr/bin/env python3
"""Server side of DOSBox-X's `mcp_server` debugger control channel.

DOSBox-X is a TCP *client*: with `[dosbox] mcp_server = <port>` it connects to
127.0.0.1:<port> and then answers newline-delimited requests:

    REQ <id> PING
    REQ <id> BREAK
    REQ <id> EXEC <debugger command>

with

    BEGIN <id> OK|ERR
    <sanitised output line>
    END <id>

`EXEC` runs the payload through the debugger's own ParseCommand and captures
`DEBUG_ShowMsg`, so `CPU`, `MEMDUMP`, `BP`, `BPLIST` and friends all work.
`RUN`, `RUNWATCH` and `VRT` are acknowledged before executing because they
block until the next breakpoint.

Build requirement: `C_DEBUG` and `C_SDL_NET`/`C_SDL2_NET` must be compiled in
(see README-debugger.md); a release build answers nothing because the whole
channel compiles to stubs.

Usage:
    dosbox_mcp.py --port 5599
    dosbox_mcp.py --port 5599 --exec 'BP 002B:000BFE64' --exec 'RUN'
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading


class ControlChannel:
    """One DOSBox-X connection; requests are serialised by a lock."""

    def __init__(self, conn: socket.socket):
        self.conn = conn
        self.lock = threading.Lock()
        self.counter = 0
        self.buffer = b""

    def _readline(self) -> str:
        """Return one complete line, buffering any partial/follow-on bytes.

        Frames arrive in arbitrary TCP chunks, so every byte that is not
        consumed by the current request must be kept for the next one.
        """
        while b"\n" not in self.buffer:
            chunk = self.conn.recv(65536)
            if not chunk:
                raise ConnectionError("DOSBox-X closed the control channel")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode("latin-1").rstrip("\r")

    def _next_id(self) -> str:
        self.counter += 1
        return str(self.counter)

    def request(self, command: str, timeout: float = 30.0) -> tuple[bool, list[str]]:
        """Send one request and collect its frame. Returns (ok, lines)."""
        with self.lock:
            req_id = self._next_id()
            self.conn.settimeout(timeout)
            self.conn.sendall(f"REQ {req_id} {command}\n".encode())
            ok = False
            lines: list[str] = []
            started = False
            while True:
                text = self._readline()
                if text.startswith("BEGIN "):
                    parts = text.split()
                    # "BEGIN <id> OK" — ignore async "BEGIN event ..." frames.
                    if len(parts) >= 3 and parts[1] == req_id:
                        started = True
                        ok = parts[2] == "OK"
                    continue
                if text.startswith("END "):
                    parts = text.split()
                    if started and len(parts) >= 2 and parts[1] == req_id:
                        return ok, lines
                    continue
                if started:
                    lines.append(text)

    def exec(self, command: str, timeout: float = 30.0) -> tuple[bool, list[str]]:
        return self.request(f"EXEC {command}", timeout)

    def run(self, timeout: float = 300.0) -> tuple[bool, list[str]]:
        """Resume; returns after the next breakpoint (or timeout)."""
        return self.request("EXEC RUN", timeout)

    def break_in(self, timeout: float = 30.0) -> tuple[bool, list[str]]:
        return self.request("BREAK", timeout)

    def ping(self, timeout: float = 5.0) -> tuple[bool, list[str]]:
        return self.request("PING", timeout)

    def close(self) -> None:
        self.conn.close()


def accept_once(host: str, port: int, timeout: float = 60.0) -> ControlChannel:
    """Wait for DOSBox-X to connect and return the channel."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(1)
    server.settimeout(timeout)
    print(f"waiting for DOSBox-X on {host}:{port} ...", file=sys.stderr)
    conn, peer = server.accept()
    server.close()
    print(f"connected from {peer[0]}:{peer[1]}", file=sys.stderr)
    return ControlChannel(conn)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=5599)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--accept-timeout", type=float, default=120.0)
    ap.add_argument("--exec", action="append", default=[],
                    metavar="CMD", help="debugger command to run, in order")
    ap.add_argument("--interactive", action="store_true",
                    help="read debugger commands from stdin after --exec")
    args = ap.parse_args(argv[1:])

    channel = accept_once(args.host, args.port, args.accept_timeout)
    try:
        ok, lines = channel.ping()
        print(f"PING ok={ok} {lines}", file=sys.stderr)
        for command in args.exec:
            print(f"> {command}", file=sys.stderr)
            ok, lines = channel.exec(command)
            print(f"  ok={ok}", file=sys.stderr)
            for line in lines:
                print(f"  | {line}")
        if args.interactive:
            for line in sys.stdin:
                command = line.strip()
                if not command:
                    continue
                ok, out = channel.exec(command)
                print(f"> {command}  ok={ok}")
                for item in out:
                    print(f"  | {item}")
    finally:
        channel.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
