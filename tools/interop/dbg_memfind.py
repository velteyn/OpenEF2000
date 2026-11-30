#!/usr/bin/env python3
"""Find a byte pattern in the live guest and report its linear address.

Why: the reconstructed image's addresses (`0xbfe64` for the `MOB GB` writer)
are not the addresses the shipped `_EF2000.EXE` runs at — the DOS extender
loads it somewhere else, and a breakpoint set with the reconstructed offset
simply never fires. Dumping memory and locating the string gives the real
coordinate, which is then converted to `selector:offset` for `BP`.

The guest is paused through the debugger control channel, and memory is dumped
with `MEMDUMPBIN` through a flat selector (0033).

Usage:
    dbg_memfind.py --needle "MOB GB" --start 0x0 --end 0x2000000
    dbg_memfind.py --needle "SSNAME" --start 0x600000 --end 0x800000
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time

import pexpect

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402

BIN = "/tmp/opencode/dosbox-x-dbg"
CONF = "/tmp/opencode/ef2000cap-dbg.conf"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--needle", required=True)
    ap.add_argument("--start", default="0x0")
    ap.add_argument("--end", default="0x2000000")
    ap.add_argument("--chunk", default="0x400000")
    ap.add_argument("--boot-wait", type=float, default=24.0)
    ap.add_argument("--boot", action="store_true",
                    help="pause immediately (do not wait for the game menu)")
    ap.add_argument("--port", type=int, default=5599)
    args = ap.parse_args(argv[1:])

    needle = args.needle.encode()
    start = int(args.start, 0)
    end = int(args.end, 0)
    chunk = int(args.chunk, 0)
    outfile = "/tmp/opencode/MEMPAT.BIN"
    if os.path.exists(outfile):
        os.remove(outfile)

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
    child = pexpect.spawn(BIN, ["-conf", CONF, "-nolog"], env=env,
                          encoding="latin-1", timeout=0.5,
                          dimensions=(60, 160), cwd="/tmp/opencode")
    log = open("/tmp/opencode/memfind.log", "w", encoding="latin-1")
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
    for _ in range(200):
        ch = box.get("ch")
        if ch is not None:
            break
        time.sleep(0.1)
    if ch is None:
        print("no control channel", file=sys.stderr)
        child.close(force=True)
        return 1

    try:
        print("ping :", ch.ping(), file=sys.stderr)
        if not args.boot:
            print(f"waiting {args.boot_wait:.0f}s for the game", file=sys.stderr)
            time.sleep(args.boot_wait)
        print("break:", ch.break_in(), file=sys.stderr)
        time.sleep(1.0)

        found_any = False
        addr = start
        while addr < end:
            length = min(chunk, end - addr)
            if os.path.exists(outfile):
                os.remove(outfile)
            ok, _ = ch.exec(f"MEMDUMPBIN 0033:{addr:08X} {length:X} {os.path.basename(outfile)}",
                            timeout=60)
            blob = b""
            deadline = time.time() + 20
            while time.time() < deadline:
                if os.path.exists(outfile):
                    blob = open(outfile, "rb").read()
                    if len(blob) >= min(length, 0x1000):
                        break
                time.sleep(0.1)
            if not blob:
                print(f"  {addr:#010x}: dump failed ok={ok}", file=sys.stderr)
                addr += length
                continue
            pos = blob.find(needle)
            if pos >= 0:
                found_any = True
                # context around the hit
                lo = max(0, pos - 16)
                ctx = blob[lo:pos + len(needle) + 24]
                print(f"HIT linear=0x{addr + pos:08X} "
                      f"(chunk 0x{addr:08X}+0x{pos:X}) "
                      f"ctx={ctx!r}")
                while True:
                    pos = blob.find(needle, pos + 1)
                    if pos < 0:
                        break
                    print(f"HIT linear=0x{addr + pos:08X} (again)")
            else:
                print(f"  {addr:#010x}: {len(blob)} bytes, no match",
                      file=sys.stderr)
            addr += length
        if not found_any:
            print("not found in range", file=sys.stderr)
            return 2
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
