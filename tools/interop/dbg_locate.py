#!/usr/bin/env python3
"""Boot the game, pause *inside it*, dump low memory, and search patterns.

Two traps this handles explicitly:

* the debugger must be paused in **protected mode** (`CS=002B`), not in the
  BIOS (`CS=F000`) — a `BREAK` 20 s after launch often lands in the BIOS, and
  every search then looks at pre-boot memory and finds nothing;
* `MEMDUMPBIN` walks **physical** memory, which is what low memory needs, but
  it only accepts a plain relative filename.

The dump is then searched for the given byte patterns (hex), so a caller can
look for instruction encodings as well as strings.

Usage:
    dbg_locate.py --dump 0x200000
    dbg_locate.py --dump 0x200000 --pat 6824d61800 --pat 68d4ed1600
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time

import pexpect
import pyte

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402

BIN = "/tmp/opencode/dosbox-x-dbg"
CONF = "/tmp/opencode/ef2000cap-dbg.conf"
LOG = "/tmp/opencode/locate.log"
DUMP_NAME = "LOCATE.BIN"


class Screen:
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

    def text(self) -> str:
        self.refresh()
        return "\n".join(row.rstrip() for row in self.screen.display)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dump", default="0x200000", help="bytes from 0 to dump")
    ap.add_argument("--pat", action="append", default=[],
                    help="hex byte pattern to search for (repeatable)")
    ap.add_argument("--boot-wait", type=float, default=15.0)
    ap.add_argument("--port", type=int, default=5599)
    args = ap.parse_args(argv[1:])

    dump_len = int(args.dump, 0)
    patterns = [(p, bytes.fromhex(p.replace(" ", ""))) for p in args.pat]
    dump_path = os.path.join("/tmp/opencode", DUMP_NAME)
    if os.path.exists(dump_path):
        os.remove(dump_path)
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
    child = pexpect.spawn(BIN, ["-conf", CONF, "-nolog"], env=env,
                          encoding="latin-1", timeout=0.5,
                          dimensions=(60, 160), cwd="/tmp/opencode")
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
    screen = Screen(LOG)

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
        paused_in_game = False
        for attempt in range(12):
            ch.break_in()
            time.sleep(0.8)
            text = screen.text()
            # CS=002B (or 0033) means the extender is up; CS=F000 is BIOS.
            if "CS=002B" in text or "CS=0033" in text:
                paused_in_game = True
                print(f"paused in game after {attempt + 1} attempt(s)",
                      file=sys.stderr)
                break
            print(f"  still in BIOS (attempt {attempt + 1}), resuming",
                  file=sys.stderr)
            ch.exec("RUN", timeout=1)
            time.sleep(4.0)
        if not paused_in_game:
            print("never reached the game", file=sys.stderr)
            for row in screen.text().splitlines()[:6]:
                if row.strip():
                    print("   " + row, file=sys.stderr)
            return 1

        print("dump:", ch.exec(f"MEMDUMPBIN 0033:0 {dump_len:X} {DUMP_NAME}"),
              file=sys.stderr)
        deadline = time.time() + 120
        while time.time() < deadline:
            if (os.path.exists(dump_path)
                    and os.path.getsize(dump_path) >= dump_len):
                break
            time.sleep(0.25)
        if not os.path.exists(dump_path):
            print("dump produced no file", file=sys.stderr)
            return 1
        blob = open(dump_path, "rb").read()
        print(f"dumped {len(blob)} bytes", file=sys.stderr)

        if not patterns:
            return 0
        for label, needle in patterns:
            hits = []
            pos = blob.find(needle)
            while pos >= 0:
                hits.append(pos)
                pos = blob.find(needle, pos + 1)
                if len(hits) > 16:
                    break
            print(f"{label}: {len(hits)} hit(s)")
            for at in hits[:8]:
                lo = max(0, at - 12)
                print(f"   0x{at:08X}  ctx={blob[lo:at + len(needle) + 24]!r}")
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
