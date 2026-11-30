#!/usr/bin/env python3
"""Drive the DOSBox-X curses debugger through a pty.

Why a pty and not synthetic keys: DOSBox-X's debugger reads with ncurses
`getch()` (see `getch()` in `src/debug/debug.cpp`), i.e. from the terminal.
DOSBox 0.74's debugger instead consumed SDL key events, which is why `xdotool
key F5` never resumed it. Here the commands are simply typed into the pty and
`RUN` is a real parser command (`debug.cpp:2908`).

Requires a build with `C_DEBUG` (see README-debugger.md). A release build
rejects `-debug` and starts the game normally.

Usage:
    dbgsession.py --conf /tmp/opencode/ef2000cap.conf \
        --wait 14 \
        --send 'BP 002B:000BFE64' --send 'RUN' \
        --game-keys 'c' --game-keys 'Return' \
        --sleep 30 \
        --send 'CPU' --send 'MEMDUMP 0033:00000000 30'

Options are applied in the order they appear on the command line, so a session
is a small script:

    --wait N        sleep N seconds
    --send CMD      type CMD + Return into the debugger console
    --game-keys K   xdotool key K (goes to the SDL window, i.e. the game)
    --sleep N       sleep N seconds
    --expect REGEX  block until REGEX appears in the debugger output
    --screen        render the final 160x60 screen with pyte
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

import pexpect

DEFAULT_BIN = "/tmp/opencode/dosbox-x-dbg"
DEFAULT_LOG = "/tmp/opencode/dbgsession.log"


def env() -> dict[str, str]:
    result = dict(os.environ)
    result.setdefault("TERM", "xterm")
    result.setdefault("DISPLAY", ":100")
    result.setdefault("SDL_AUDIODRIVER", "dummy")
    return result


def xdotool_key(name: str, delay: float) -> None:
    subprocess.run(["xdotool", "key", "--clearmodifiers", name],
                   env=env(), check=False)
    time.sleep(delay)


def render(log_path: str) -> None:
    try:
        import pyte
    except ImportError:
        print("pyte not installed; skipping screen render", file=sys.stderr)
        return
    data = open(log_path, "rb").read().decode("latin-1")
    screen = pyte.Screen(160, 60)
    pyte.Stream(screen).feed(data)
    for index, row in enumerate(screen.display):
        text = row.rstrip()
        if text:
            print(f"{index:02d}| {text}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default=DEFAULT_BIN)
    ap.add_argument("--conf", default="/tmp/opencode/ef2000cap.conf")
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--boot", type=float, default=14.0,
                    help="seconds to wait for DOSBox-X to start")
    ap.add_argument("--screen", action="store_true")
    # ordered script
    ap.add_argument("--wait", type=float, action="append", default=[],
                    help="sleep N seconds (ignored placeholder for clarity)")
    ap.add_argument("--send", action="append", default=[], metavar="CMD")
    ap.add_argument("--game-keys", action="append", default=[], metavar="KEY")
    ap.add_argument("--sleep", type=float, action="append", default=[])
    ap.add_argument("--expect", action="append", default=[], metavar="REGEX")
    args, unknown = ap.parse_known_args(argv[1:])

    if not os.path.exists(args.bin):
        print(f"missing debug build: {args.bin}\n"
              f"see {os.path.dirname(__file__)}/README-debugger.md", file=sys.stderr)
        return 2

    for stale in (args.log, "/tmp/opencode/MEMDUMP.TXT"):
        if os.path.exists(stale):
            os.remove(stale)

    child = pexpect.spawn(args.bin, ["-conf", args.conf, "-debug"],
                          env=env(), encoding="latin-1", timeout=1,
                          dimensions=(60, 160))
    log = open(args.log, "w", encoding="latin-1")
    child.logfile_read = log

    def pump(seconds: float) -> None:
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                child.expect(r".+", timeout=0.2)
            except pexpect.TIMEOUT:
                pass
            except pexpect.EOF:
                return
        log.flush()

    pump(args.boot)
    print(f"booted ({args.boot:.0f}s)", file=sys.stderr)

    # Replay the script in argv order so the caller controls sequencing.
    tokens = []
    i = 1
    while i < len(argv):
        arg = argv[i]
        value = argv[i + 1] if i + 1 < len(argv) else None
        if arg in ("--wait", "--sleep"):
            tokens.append(("sleep", float(value)))
            i += 2
        elif arg == "--send":
            tokens.append(("send", value))
            i += 2
        elif arg == "--game-keys":
            tokens.append(("key", value))
            i += 2
        elif arg == "--expect":
            tokens.append(("expect", value))
            i += 2
        elif arg.startswith("--") and arg not in ("--screen",):
            i += 2
        else:
            i += 1

    for kind, value in tokens:
        if kind == "sleep":
            pump(value)
            print(f"  sleep {value}s", file=sys.stderr)
        elif kind == "send":
            child.sendline(value)
            pump(1.0)
            log.flush()
            print(f"  debugger: {value}", file=sys.stderr)
        elif kind == "key":
            xdotool_key(value, 0.5)
            pump(0.5)
            print(f"  game key: {value}", file=sys.stderr)
        elif kind == "expect":
            try:
                child.expect(value.encode(), timeout=60)
                print(f"  matched /{value}/", file=sys.stderr)
            except pexpect.TIMEOUT:
                print(f"  TIMEOUT waiting for /{value}/", file=sys.stderr)

    pump(0.5)
    log.flush()
    child.close(force=True)
    log.close()

    if args.screen:
        render(args.log)
    if os.path.exists("/tmp/opencode/MEMDUMP.TXT"):
        print("\n=== MEMDUMP.TXT ===")
        print(open("/tmp/opencode/MEMDUMP.TXT", encoding="latin-1").read())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
