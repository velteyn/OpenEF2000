#!/usr/bin/env python3
"""Run the original campaign generator under a debug build and capture records.

Goal: read what the generator *actually* writes, instead of inferring it.

The breakpoint `002B:000BFE64` is the `MOB GB` writer. At that address `EBX`
holds the record being emitted, so:

    [ebx+0x0c]  ground type index (0..26, table 0x18c244, already verified)
    [ebx+0x0d]  status
    [ebx+0x0e]  side
    [ebx+0x11]  x   (word)
    [ebx+0x15]  y   (word)

Usage:
    dbg_campaign.py --port 5599 --seed-keys 20
    dbg_campaign.py --port 5599 --bp 0xcb750 --hits 3 --len 0x40

Requires a debug build with `mcp_server` (see README-debugger.md) and
`[dosbox] mcp_server = <port>` in the conf.
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys
import threading
import time

import pexpect

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import ControlChannel, accept_once  # noqa: E402

REG_RE = re.compile(r"\b(E[A-Z]{2})=([0-9A-Fa-f]{1,8})")


def parse_registers(lines: list[str]) -> dict[str, int]:
    regs: dict[str, int] = {}
    for line in lines:
        for name, value in REG_RE.findall(line):
            regs[name.upper()] = int(value, 16)
    return regs


def play_keys(keys: list[str], delay: float) -> None:
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":100")
    for key in keys:
        subprocess.run(["xdotool", "key", "--clearmodifiers", key],
                       env=env, check=False)
        time.sleep(delay)


def decode_record(blob: bytes) -> str:
    if len(blob) < 0x17:
        return f"<short dump {len(blob)} bytes>"
    type_index = blob[0x0C]
    status = blob[0x0D]
    side = blob[0x0E]
    x = struct.unpack_from("<H", blob, 0x11)[0]
    y = struct.unpack_from("<H", blob, 0x15)[0]
    return (f"type={type_index:2d} status={status} side={side} "
            f"pos=({x},{y})")


def wait_for_memdump(path: str, timeout: float = 10.0) -> bytes | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(path):
            data = open(path, "rb").read()
            # MEMDUMP.TXT is hex text; wait until it looks complete.
            if data:
                return data
        time.sleep(0.2)
    return None


def parse_memdump_hex(text: bytes) -> bytes:
    """MEMDUMP.TXT is 'SEG:OFF  xx xx ...  ascii' per line."""
    out = bytearray()
    for line in text.decode("latin-1").splitlines():
        body = line.strip()
        if not body:
            continue
        if re.match(r"^[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4}", body):
            body = body.split(":", 1)[1][4:]
        ascii_at = body.find("  ")
        if ascii_at >= 0:
            body = body[:ascii_at]
        for token in body.split():
            if re.fullmatch(r"[0-9A-Fa-f]{2}", token):
                out.append(int(token, 16))
    return bytes(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default="/tmp/opencode/dosbox-x-dbg")
    ap.add_argument("--conf", default="/tmp/opencode/ef2000cap-dbg.conf")
    ap.add_argument("--port", type=int, default=5599)
    ap.add_argument("--bp", default="0xbfe64", help="breakpoint offset in CS 002B")
    ap.add_argument("--hits", type=int, default=1, help="how many hits to capture")
    ap.add_argument("--len", default="0x30", help="MEMDUMP length")
    ap.add_argument("--keys-delay", type=float, default=20.0,
                    help="seconds after RUN before the game is driven")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--no-debug", action="store_true",
                    help="do not pass -debug (debugger never starts)")
    ap.add_argument("--dry", action="store_true",
                    help="only pause and print registers, do not run")
    ap.add_argument("--rng-addr", default="0xB2458",
                    help="reconstructed address of the RNG state (0 = skip)")
    ap.add_argument("--want-pos", default="",
                    help="x,y - keep running until a hit is at this position")
    ap.add_argument("--max-runs", type=int, default=4000,
                    help="safety cap on breakpoint hits")
    args = ap.parse_args(argv[1:])

    offset = int(args.bp, 0)
    length = int(args.len, 0)
    memdump = "/tmp/opencode/MEMDUMP.TXT"
    if os.path.exists(memdump):
        os.remove(memdump)

    # Listener first: DOSBox-X connects as a client and retries every second.
    server_ready = threading.Event()
    channel_box: dict[str, ControlChannel] = {}

    def listen() -> None:
        server_ready.set()
        channel_box["ch"] = accept_once("127.0.0.1", args.port, timeout=120)

    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    server_ready.wait(5)

    env = dict(os.environ)
    env.setdefault("DISPLAY", ":100")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    env.setdefault("TERM", "xterm")
    # The debugger's UI is ncurses, so it needs a terminal even though every
    # command arrives over the control channel. A pty provides one.
    log = open("/tmp/opencode/dbg-run.log", "w", encoding="latin-1")
    child = pexpect.spawn(args.bin,
                          ["-conf", args.conf, "-nolog"] +
                          ([] if args.no_debug else ["-debug"]),
                          env=env, encoding="latin-1", timeout=0.5,
                          dimensions=(60, 160), cwd="/tmp/opencode")
    child.logfile_read = log
    stop_pump = threading.Event()

    def pump() -> None:
        while not stop_pump.is_set():
            try:
                child.expect(r".+", timeout=0.3)
            except pexpect.TIMEOUT:
                pass
            except pexpect.EOF:
                return
            except OSError:
                return

    threading.Thread(target=pump, daemon=True).start()
    print(f"launched {args.bin} pid={child.pid} (pty)", file=sys.stderr)

    thread.join(150)
    channel = channel_box.get("ch")
    if channel is None:
        print("DOSBox-X never connected to the control channel", file=sys.stderr)
        stop_pump.set()
        child.close(force=True)
        return 1

    try:
        ok, lines = channel.ping()
        print(f"PING ok={ok} {lines}", file=sys.stderr)

        ok, lines = channel.exec("BREAK")
        print(f"BREAK ok={ok}", file=sys.stderr)
        ok, lines = channel.exec(f"BP 002B:{offset:08X}")
        print(f"BP 002B:{offset:08X} ok={ok} {lines}", file=sys.stderr)

        if args.dry:
            ok, lines = channel.exec("CPU")
            print("\n".join(lines))
            return 0

        def drive() -> None:
            time.sleep(args.keys_delay)
            print("  sending game keys: c, Return", file=sys.stderr)
            play_keys(["c", "Return"], 3.0)

        drv = threading.Thread(target=drive, daemon=True)
        drv.start()

        captured = 0
        attempt = 0
        while captured < args.hits and attempt < args.max_runs:
            attempt += 1
            ok, lines = channel.run(timeout=args.timeout)
            print(f"\n=== run returned ok={ok}", file=sys.stderr)
            ok, cpulines = channel.exec("CPU")
            regs = parse_registers(cpulines)
            print(f"EIP={regs.get('EIP', 0):08X} EBX={regs.get('EBX', 0):08X} "
                  f"EAX={regs.get('EAX', 0):08X} EDX={regs.get('EDX', 0):08X}")
            ebx = regs.get("EBX", 0)
            if os.path.exists(memdump):
                os.remove(memdump)
            ok, _ = channel.exec(f"MEMDUMP 0033:{ebx:08X} {length:X}")
            text = wait_for_memdump(memdump)
            if text is None:
                print("  (no MEMDUMP.TXT produced; check the debugger command)")
                continue
            blob = parse_memdump_hex(text)
            line = decode_record(blob)
            rng = int(args.rng_addr, 0)
            if rng:
                os.path.exists(memdump) and os.remove(memdump)
                ok, _ = channel.exec(f"MEMDUMP 0033:{rng:08X} 8")
                rtext = wait_for_memdump(memdump)
                if rtext is not None:
                    raw = parse_memdump_hex(rtext)
                    if len(raw) >= 4:
                        line += f" rng=0x{int.from_bytes(raw[:4], 'little'):08X}"
            print(f"  record: {line}")
            print(f"  raw   : {blob[:0x20].hex()}")
            if args.want_pos:
                wx, wy = (int(v) for v in args.want_pos.split(","))
                if len(blob) >= 0x17:
                    px = struct.unpack_from("<H", blob, 0x11)[0]
                    py = struct.unpack_from("<H", blob, 0x15)[0]
                    if (px, py) != (wx, wy):
                        print(f"  (position {px},{py}, continuing)")
                        continue
            captured += 1
    finally:
        channel.close()
        stop_pump.set()
        child.close(force=True)
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
