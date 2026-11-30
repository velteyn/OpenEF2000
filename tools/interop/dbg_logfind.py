#!/usr/bin/env python3
"""Execution log with registers, then grep it — the read-breakpoint we lack.

DOSBox-X can write `LOGCPU.TXT` with one line per executed instruction
(`cs:eip`, disassembly, and EAX/EBX/ECX/EDX/... values). That is the only way
to answer "which instruction touches this address?" when the address is never
used as an immediate anywhere in memory — the log shows both the instruction
and the register holding the value.

Requires a build with **`C_HEAVY_DEBUG`** (`--enable-debug=heavy`); a plain
debug build accepts `LOG` but never hooks the instruction loop.

`LOG <n>` logs type 1 (cs:eip + disassembly) plus registers; `LOGL` adds the
instruction bytes.

Usage:
    dbg_logfind.py --needle 0018D624 --count 4000000
    dbg_logfind.py --needle "MOB GB" --start-before-keys 2 --count 2000000

Workflow: boot to the menu, issue `LOG`, start a campaign through the guest
keyboard, wait for generation, then grep the log.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import time

import pexpect
import pyte

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402

BIN = "/tmp/opencode/dosbox-x-dbg"
CONF = "/tmp/opencode/ef2000cap-dbg.conf"
WORK = "/tmp/opencode"
LOGCPU = os.path.join(WORK, "LOGCPU.TXT")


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
    ap.add_argument("--needle", required=True,
                    help="substring or regex to find in the log")
    ap.add_argument("--count", type=int, default=4_000_000,
                    help="instructions to log")
    ap.add_argument("--boot-wait", type=float, default=18.0)
    ap.add_argument("--keys-delay", type=float, default=2.0,
                    help="seconds between LOG and the campaign keys")
    ap.add_argument("--gen-wait", type=float, default=90.0,
                    help="seconds to let generation run")
    ap.add_argument("--max-hits", type=int, default=20)
    ap.add_argument("--context", type=int, default=3)
    ap.add_argument("--port", type=int, default=5599)
    args = ap.parse_args(argv[1:])

    for path in (LOGCPU, os.path.join(WORK, "logfind.log")):
        if os.path.exists(path):
            os.remove(path)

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
                          dimensions=(60, 160), cwd=WORK)
    log = open(os.path.join(WORK, "logfind.log"), "w", encoding="latin-1")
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
    screen = Screen(os.path.join(WORK, "logfind.log"))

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
        print("log :", ch.exec(f"LOG {args.count}"), file=sys.stderr)
        time.sleep(args.keys_delay)
        for key in ("c", "Return"):
            import subprocess
            subprocess.run(["xdotool", "key", "--clearmodifiers", key],
                           env=env, check=False)
            time.sleep(3.0)
        print(f"generating for {args.gen_wait:.0f}s ...", file=sys.stderr)
        time.sleep(args.gen_wait)
    finally:
        try:
            ch.close()
        except OSError:
            pass
        stop.set()
        child.close(force=True)
        log.close()

    if not os.path.exists(LOGCPU):
        print("LOGCPU.TXT was not produced (heavy debug off? no instructions?)",
              file=sys.stderr)
        return 1

    size = os.path.getsize(LOGCPU)
    print(f"LOGCPU.TXT {size} bytes", file=sys.stderr)
    try:
        pattern = re.compile(args.needle)
    except re.error:
        pattern = re.compile(re.escape(args.needle))

    hits = 0
    with open(LOGCPU, "r", encoding="latin-1", errors="replace") as handle:
        lines = handle.readlines()
    print(f"{len(lines)} lines", file=sys.stderr)
    for index, line in enumerate(lines):
        if pattern.search(line):
            hits += 1
            lo = max(0, index - args.context)
            hi = min(len(lines), index + args.context + 1)
            print(f"--- hit {hits} at line {index + 1}")
            for row in lines[lo:hi]:
                print("   " + row.rstrip()[:150])
            if hits >= args.max_hits:
                print("(hit limit reached)")
                break
    print(f"{hits} hit(s) for /{args.needle}/", file=sys.stderr)
    return 0 if hits else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
