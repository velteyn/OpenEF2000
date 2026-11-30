#!/usr/bin/env python3
"""Breakpoint capture for the original generator, driving DOSBox-X both ways.

Two channels are needed because the debugger splits its attention:

* commands (`BP`, `MEMDUMP`, `RUN`) go over the `mcp_server` TCP control
  channel, which acknowledges them but does not return the debugger's screen
  output;
* registers (`EAX`, `EBX`, ... `EIP`) only appear on the curses screen, so the
  pty is rendered with `pyte` and parsed.

Usage:
    dbg_hit.py --hits 24 --want-pos 121,154 --timeout 40

Workflow: set the breakpoint on the `MOB GB` writer, `RUN`, start the campaign
through the guest keyboard (MCP `key` tool or xdotool), then poll the screen
until `EIP` equals the breakpoint, dump the record with `MEMDUMP`, and `RUN`
again.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

import pexpect
import pyte

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402
from dosbox_mcp_jsonrpc import McpClient  # noqa: E402

# The register pane repeats labels back to back ("CS=F000CS="), so a greedy
# {1,8} run swallows the first letter of the next label ("F000C"). Segment
# selectors are 16-bit; the general registers and EIP can be 32-bit.
REG_RE = re.compile(r"\b(EAX|EBX|ECX|EDX|ESI|EDI|EBP|ESP|EIP)=([0-9A-Fa-f]{1,8})"
                    r"|\b(CS|DS|SS|ES|FS|GS)=([0-9A-Fa-f]{1,4})")


class Screen:
    """Incremental pyte renderer fed from the debugger's pty log."""

    def __init__(self, path: str):
        self.path = path
        self.offset = 0
        self.screen = pyte.Screen(160, 60)
        self.stream = pyte.Stream(self.screen)

    def refresh(self) -> None:
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
        except FileNotFoundError:
            return
        if chunk:
            self.offset += len(chunk)
            self.stream.feed(chunk.decode("latin-1", "replace"))

    def rows(self) -> list[str]:
        self.refresh()
        return [row.rstrip() for row in self.screen.display]

    def registers(self) -> dict[str, int]:
        regs: dict[str, int] = {}
        for row in self.rows()[:8]:
            for g_name, g_val, s_name, s_val in REG_RE.findall(row):
                if g_name:
                    regs[g_name] = int(g_val, 16)
                elif s_name:
                    regs[s_name] = int(s_val, 16)
        return regs

    def text(self) -> str:
        return "\n".join(self.rows())


def memdump_bytes(text: str) -> bytes:
    out = bytearray()
    for line in text.splitlines():
        body = line.strip()
        if not body or ":" not in body:
            continue
        body = body.split(":", 1)[1].strip()
        for token in body.split():
            if re.fullmatch(r"[0-9A-Fa-f]{2}", token):
                out.append(int(token, 16))
    return bytes(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default="/tmp/opencode/dosbox-x-dbg")
    ap.add_argument("--conf", default="/tmp/opencode/ef2000cap-dbg.conf")
    ap.add_argument("--port", type=int, default=5599)
    ap.add_argument("--bp", default="")
    ap.add_argument("--bp-linear", default="",
                    help="linear address; converted with --code-base")
    ap.add_argument("--seg-list", default="",
                    help="comma-separated selectors; sets one BP each")
    ap.add_argument("--seg", default="002B",
                    help="code selector for the breakpoint (verified by MEMDUMP)")
    ap.add_argument("--code-base", default="0x10000000",
                    help="CS base reported by MCP status")
    ap.add_argument("--hits", type=int, default=1)
    ap.add_argument("--len", default="0x30")
    ap.add_argument("--want-pos", default="")
    ap.add_argument("--keys-delay", type=float, default=20.0)
    ap.add_argument("--mcp-port", type=int, default=8386)
    ap.add_argument("--hit-timeout", type=float, default=60.0)
    ap.add_argument("--max-runs", type=int, default=3000)
    args = ap.parse_args(argv[1:])

    if args.bp_linear:
        linear = int(args.bp_linear, 0)
        offset = linear - int(args.code_base, 0)
        print(f"linear 0x{linear:08X} -> offset 0x{offset:08X}", file=sys.stderr)
    else:
        offset = int(args.bp or "0xbfe64", 0)
    length = int(args.len, 0)
    log_path = "/tmp/opencode/dbg-run.log"
    memdump = "/tmp/opencode/MEMDUMP.TXT"
    for path in (log_path, memdump):
        if os.path.exists(path):
            os.remove(path)

    channel_box: dict = {}
    import threading
    ready = threading.Event()

    def listen() -> None:
        ready.set()
        channel_box["ch"] = accept_once("127.0.0.1", args.port, timeout=120)

    threading.Thread(target=listen, daemon=True).start()
    ready.wait(5)

    env = dict(os.environ)
    env.setdefault("DISPLAY", ":100")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    env["TERM"] = "xterm"
    child = pexpect.spawn(args.bin, ["-conf", args.conf, "-nolog",
                                     "-mcp", f"127.0.0.1:{args.mcp_port}"],
                          env=env, encoding="latin-1", timeout=0.5,
                          dimensions=(60, 160), cwd="/tmp/opencode")
    log = open(log_path, "w", encoding="latin-1")
    child.logfile_read = log

    stop = threading.Event()

    def pump() -> None:
        while not stop.is_set():
            try:
                child.expect(r".+", timeout=0.3)
            except pexpect.TIMEOUT:
                pass
            except (pexpect.EOF, OSError):
                return

    threading.Thread(target=pump, daemon=True).start()
    screen = Screen(log_path)

    ch = None
    for _ in range(150):
        ch = channel_box.get("ch")
        if ch is not None:
            break
        time.sleep(0.2)
    if ch is None:
        print("no control channel", file=sys.stderr)
        child.close(force=True)
        return 1

    try:
        print("ping :", ch.ping())
        # Set the breakpoint only once the game is running in protected mode.
        # A BP installed while the machine is still in the BIOS is keyed on a
        # selector that never executes this code.
        # Use the selector given on the command line. Reading it off the
        # register pane is unreliable: the pane can still show a stale
        # real-mode value from before the game started, which silently puts
        # the breakpoint on a segment this code never executes with.
        cs = int(args.seg, 16)
        print(f"selector {cs:04X} (verify with: MEMDUMP {cs:04X}:{offset:08X})")
        if args.seg_list:
            for text in args.seg_list.split(","):
                text = text.strip()
                if not text:
                    continue
                value = int(text, 16)
                print(f"bp {value:04X} :",
                      ch.exec(f"BP {value:04X}:{offset:08X}"))
        else:
            print("bp   :", ch.exec(f"BP {cs:04X}:{offset:08X}"))
        ch.exec("RUN", timeout=1)

        def key(name: str) -> None:
            # Click into the DOSBox window first: under Xvfb there is no window
            # manager, so keys only reach the window that holds the pointer
            # focus (this is what the capture script does).
            # Click the window's own centre: a fixed screen point misses when
            # DOSBox positions its window elsewhere, and under Xvfb a click is
            # what gives the window keyboard focus.
            try:
                wids = subprocess.check_output(
                    ["xdotool", "search", "--name", "DOSBox"], env=env
                ).decode().split()
                wid = wids[-1]
                geo = subprocess.check_output(
                    ["xdotool", "getwindowgeometry", "--shell", wid], env=env
                ).decode()
                values = dict(
                    line.split("=", 1) for line in geo.splitlines() if "=" in line
                )
                cx = int(values["X"]) + int(values["WIDTH"]) // 2
                cy = int(values["Y"]) + int(values["HEIGHT"]) // 2
                subprocess.run(["xdotool", "mousemove", str(cx), str(cy),
                                "click", "1"], env=env, check=False)
                subprocess.run(["xdotool", "windowfocus", "--sync", wid],
                               env=env, check=False)
            except Exception:
                subprocess.run(["xdotool", "mousemove", "420", "300",
                                "click", "1"], env=env, check=False)
            time.sleep(0.4)
            subprocess.run(["xdotool", "key", "--clearmodifiers", name],
                           env=env, check=False)
            time.sleep(0.6)

        def drive() -> None:
            time.sleep(args.keys_delay)
            # The menu may not be up yet and an early pair is simply lost, so
            # send it twice with a gap; a second Return only re-confirms the
            # dialog, which is harmless.
            for attempt in range(2):
                print(f"  driving campaign (attempt {attempt + 1}): c, Return",
                      file=sys.stderr)
                key("c")
                time.sleep(2.5)
                key("Return")
                time.sleep(6.0)

        threading.Thread(target=drive, daemon=True).start()

        want = None
        if args.want_pos:
            wx, wy = (int(v) for v in args.want_pos.split(","))
            want = (wx, wy)

        captured = 0
        runs = 0
        while captured < args.hits and runs < args.max_runs:
            runs += 1
            # RUN blocks until the next breakpoint, so fire and poll the screen.
            ch.exec("RUN", timeout=1)
            deadline = time.time() + args.hit_timeout
            eip = None
            while time.time() < deadline:
                regs = screen.registers()
                if regs.get("EIP") == offset:
                    eip = offset
                    break
                time.sleep(0.2)
            if eip is None:
                print("no hit; screen tail:", file=sys.stderr)
                for row in screen.rows()[-12:]:
                    if row.strip():
                        print("   " + row, file=sys.stderr)
                break

            regs = screen.registers()
            ebx = regs.get("EBX", 0)
            if os.path.exists(memdump):
                os.remove(memdump)
            ch.exec(f"MEMDUMP 0033:{ebx:08X} {length:X}", timeout=10)
            deadline = time.time() + 10
            blob = b""
            while time.time() < deadline:
                if os.path.exists(memdump):
                    blob = memdump_bytes(open(memdump, encoding="latin-1").read())
                    if len(blob) >= 0x17:
                        break
                time.sleep(0.1)
            if len(blob) < 0x17:
                print(f"  short dump at EBX={ebx:08X}", file=sys.stderr)
                continue

            import struct
            t = blob[0x0C]
            status = blob[0x0D]
            side = blob[0x0E]
            x = struct.unpack_from("<H", blob, 0x11)[0]
            y = struct.unpack_from("<H", blob, 0x15)[0]
            if want is not None and (x, y) != want:
                continue
            captured += 1
            print(f"[{captured:2d}] type={t:2d} status={status} side={side} "
                  f"pos=({x},{y}) ebx=0x{ebx:08X} eax=0x{regs.get('EAX',0):08X} "
                  f"edx=0x{regs.get('EDX',0):08X}")
    finally:
        try:
            ch.close()
        except OSError:
            pass
        stop.set()
        child.close(force=True)
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
