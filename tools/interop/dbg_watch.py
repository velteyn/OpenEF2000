#!/usr/bin/env python3
"""Report the first instruction at each CS:EIP where a register holds a value.

This is the "who materialises this address?" probe. A full instruction log is
useless here: it reaches only seconds of guest time before the counter expires,
and the interesting code runs much later. Instead the debug build watches the
general registers and prints one line per distinct EIP whose EAX..EBP falls in
a range.

Requires the patched `DEBUG_HeavyIsBreakpoint` in `src/debug/debug.cpp` (env
vars `DOSBOX_WATCHLO`/`DOSBOX_WATCHHI`, see README-debugger.md §3c) and a
`C_HEAVY_DEBUG` build.

Usage:
    dbg_watch.py --lo 0x18D600 --hi 0x18D700
    dbg_watch.py --lo 0x1018D600 --hi 0x1018D700 --gen-wait 90
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import threading
import time

import pexpect
import pyte

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402
from dosbox_mcp_jsonrpc import McpClient  # noqa: E402

BIN = "/tmp/opencode/dosbox-x-watch"
CONF = "/tmp/opencode/ef2000cap-dbg.conf"
WORK = "/tmp/opencode"
LOG = os.path.join(WORK, "watch.log")


class Screen:
    def __init__(self, path: str):
        self.path = path
        self.offset = 0
        self.screen = pyte.Screen(160, 60)
        self.stream = pyte.Stream(self.screen)

    def text(self) -> str:
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
        except FileNotFoundError:
            return ""
        if chunk:
            self.offset += len(chunk)
            self.stream.feed(chunk.decode("latin-1", "replace"))
        return "\n".join(row.rstrip() for row in self.screen.display)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lo", required=True)
    ap.add_argument("--hi", default="")
    ap.add_argument("--boot-wait", type=float, default=18.0)
    ap.add_argument("--keys-delay", type=float, default=3.0)
    ap.add_argument("--gen-wait", type=float, default=90.0)
    ap.add_argument("--port", type=int, default=5599,
                    help="debugger control channel")
    ap.add_argument("--mcp-port", type=int, default=8386,
                    help="in-process MCP port used to inject keys")
    args = ap.parse_args(argv[1:])

    lo = int(args.lo, 0)
    hi = int(args.hi, 0) if args.hi else lo
    if os.path.exists(LOG):
        os.remove(LOG)

    box: dict = {}
    ready = threading.Event()

    def listen() -> None:
        ready.set()
        box["ch"] = accept_once("127.0.0.1", args.port, timeout=90)

    threading.Thread(target=listen, daemon=True).start()
    ready.wait(5)

    env = dict(os.environ)
    env.setdefault("DISPLAY", ":100")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    env["TERM"] = "xterm"
    env["DOSBOX_WATCHLO"] = hex(lo)
    env["DOSBOX_WATCHHI"] = hex(hi)

    child = pexpect.spawn(BIN, ["-conf", CONF, "-nolog",
                               "-mcp", f"127.0.0.1:{args.mcp_port}"], env=env,
                          encoding="latin-1", timeout=0.5,
                          dimensions=(60, 160), cwd=WORK)
    log = open(LOG, "w", encoding="latin-1")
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

    ch = None
    for _ in range(300):
        ch = box.get("ch")
        if ch is not None:
            break
        time.sleep(0.1)
    if ch is None:
        print("no control channel", file=sys.stderr)
        child.close(force=True)
        return 1

    try:
        time.sleep(args.boot_wait)
        # xdotool needs window focus, which a bare Xvfb has none of; MCP keys
        # are injected through the mapper and always reach the guest.
        mcp = None
        deadline = time.time() + 30
        while time.time() < deadline and mcp is None:
            try:
                mcp = McpClient("127.0.0.1", args.mcp_port, timeout=60.0)
            except OSError:
                time.sleep(0.5)
        if mcp is None:
            print("MCP not reachable; keys not sent", file=sys.stderr)
        else:
            print("keys via MCP: c, Return", file=sys.stderr)
            def safe(fn, *a, **kw):
                for _ in range(4):
                    try:
                        return fn(*a, **kw)
                    except Exception:
                        time.sleep(1.5)
                return None

            safe(mcp.call, "wait_stable", {"timeout_ms": 15000})
            safe(mcp.key, "c")
            time.sleep(3.0)
            safe(mcp.call, "wait_stable", {"timeout_ms": 15000})
            safe(mcp.key, "Return")
            mcp.close()
        # The generator writes CAMPAIGN.CG at the very end, so the file is the
        # readiness signal; a fixed sleep both overshoots and undershoots.
        campaign = os.environ.get("EF2000_CAMPAIGN_CG", "")
        print(f"waiting up to {args.gen_wait:.0f}s for CAMPAIGN.CG ...",
              file=sys.stderr)
        deadline = time.time() + args.gen_wait
        while time.time() < deadline:
            if os.path.exists(campaign):
                print("campaign written", file=sys.stderr)
                break
            time.sleep(2.0)
    finally:
        try:
            ch.close()
        except OSError:
            pass
        stop.set()
        child.close(force=True)
        log.close()

    text = open(LOG, encoding="latin-1", errors="replace").read()
    hits = re.findall(r"WATCH cs=([0-9A-F]{4}) eip=([0-9A-F]{8}) reg=(\d) val=([0-9A-F]{8})", text)
    print(f"{len(hits)} distinct watch hit(s) in [{lo:#x},{hi:#x}]")
    for cs, eip, reg, val in hits[:80]:
        print(f"  cs={cs} eip={eip} reg={reg} val={val}")
    return 0 if hits else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
