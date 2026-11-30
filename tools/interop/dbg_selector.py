#!/usr/bin/env python3
"""Log the reference element-count routine's live arguments.

`0xbcb70` counts an area's live elements. Every ship-count selector calls it
with the area in EAX/ECX, the variant/divisor flag in BX and the mission class
in DL, and the return address on the stack says which call site it came from:

    EAX/ECX  area record (linear)
    EBX      variant/divisor flag `f`
    EDX      mission class
    [esp]    return address -> which selector variant

For each hit the area record, its name and its element array are dumped, so `V`
can be recomputed here with the reference predicate.

Two channels are needed because the debugger splits its attention: commands
(BP, MEMDUMP, RUN) go over the `mcp_server` control channel, registers only
reach the curses screen (rendered here with pyte from the pty), and the guest
keyboard/mouse come from the JSON-RPC `-mcp` server.

Usage:
    dbg_selector.py --hits 80

The campaign is started through the menu (`c`, `n`, accept) and the driver
retries that sequence until the game writes its summary file, because the boot
splash swallows early keys.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import threading
import time

import pexpect

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp import accept_once  # noqa: E402
from dosbox_mcp_jsonrpc import McpClient  # noqa: E402
from dbg_hit import Screen, memdump_bytes  # noqa: E402

DEFAULT_BIN = os.environ.get("DOSBOX_X_BIN", "")
SUMMARY = os.environ.get("EF2000_SUMMARY_BRF", "")


def valid(blob: bytes) -> bool:
    # Predicate 0xbcb44 reads four unsigned bytes: +0x14 < 4, +5 > 0x32,
    # +6 > 0 and the type not 0xff/0xfe (verified by emu_sizing_probe.py).
    if len(blob) < 0x15:
        return False
    return (blob[0] not in (0xFF, 0xFE) and blob[5] > 0x32 and blob[6] != 0
            and blob[0x14] < 4)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default=DEFAULT_BIN)
    ap.add_argument("--conf", default="/tmp/opencode/ref-live.conf")
    ap.add_argument("--port", type=int, default=5599)
    ap.add_argument("--mcp-port", type=int, default=5600)
    ap.add_argument("--bp", default="0xBCB70")
    ap.add_argument("--seg", default="002B")
    ap.add_argument("--hits", type=int, default=80)
    ap.add_argument("--settle", type=float, default=90.0,
                    help="seconds before the first menu sequence")
    ap.add_argument("--hit-timeout", type=float, default=240.0)
    ap.add_argument("--out", default="/tmp/opencode/selector-hits.json")
    args = ap.parse_args(argv[1:])

    offset = int(args.bp, 0)
    log_path = "/tmp/opencode/dbg-selector.log"
    memdump = "/tmp/opencode/MEMDUMP.TXT"
    for path in (log_path, memdump):
        if os.path.exists(path):
            os.remove(path)

    box: dict = {}
    ready = threading.Event()

    def listen() -> None:
        ready.set()
        try:
            box["ch"] = accept_once("127.0.0.1", args.port, timeout=300)
        except Exception as exc:  # noqa: BLE001
            print("listener:", exc, file=sys.stderr)

    threading.Thread(target=listen, daemon=True).start()
    ready.wait(5)

    env = dict(os.environ)
    env.setdefault("DISPLAY", ":100")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    env["TERM"] = "xterm"
    child = pexpect.spawn(args.bin,
                          ["-conf", args.conf, "-nolog",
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
    for _ in range(900):
        ch = box.get("ch")
        if ch is not None:
            break
        time.sleep(0.2)
    if ch is None:
        print("no control channel", file=sys.stderr)
        stop.set()
        child.close(force=True)
        return 1

    mcp: McpClient | None = None
    deadline = time.time() + 180
    while time.time() < deadline and mcp is None:
        try:
            mcp = McpClient("127.0.0.1", args.mcp_port, timeout=10)
            mcp.initialize()
        except OSError:
            mcp = None
            time.sleep(1.0)
    print("mcp", "ready" if mcp else "unavailable", file=sys.stderr)

    hits: list[dict] = []

    def ex(command: str, timeout: float = 10.0) -> tuple[bool, list[str]]:
        for attempt in range(4):
            try:
                return ch.exec(command, timeout=timeout)
            except (TimeoutError, OSError) as exc:
                print(f"exec retry {attempt} for {command!r}: {exc}",
                      file=sys.stderr)
                time.sleep(1.0)
        return False, []

    def dump(address: int, length: int) -> bytes:
        if os.path.exists(memdump):
            os.remove(memdump)
        ex(f"MEMDUMP 0033:{address:08X} {length:X}", timeout=10)
        deadline = time.time() + 10
        while time.time() < deadline:
            if os.path.exists(memdump):
                blob = memdump_bytes(open(memdump, encoding="latin-1").read())
                if len(blob) >= length:
                    return blob
            time.sleep(0.05)
        return b""

    def started() -> bool:
        try:
            return os.path.getmtime(SUMMARY) > start_stamp
        except OSError:
            return False

    start_stamp = time.time()

    try:
        for attempt in range(10):
            try:
                print("ping", ch.ping(timeout=10), file=sys.stderr)
                break
            except (TimeoutError, OSError) as exc:
                print(f"ping retry {attempt}: {exc}", file=sys.stderr)
                time.sleep(2.0)
        cs = int(args.seg, 16)
        print("bp counter", ex(f"BP {cs:04X}:{offset:08X}"), file=sys.stderr)
        ex("RUN", timeout=1)

        def drive() -> None:
            time.sleep(args.settle)
            for attempt in range(8):
                if started() or hits:
                    print("  campaign generation started", file=sys.stderr)
                    return
                print(f"  menu sequence {attempt + 1}: c n click-difficulty Return",
                      file=sys.stderr)
                if mcp is not None:
                    try:
                        mcp.key("c")
                        time.sleep(3.0)
                        mcp.key("n")
                        time.sleep(4.0)
                        mcp.call("mouse_move", {"x": 320, "y": 165, "steps": 4})
                        time.sleep(0.4)
                        mcp.call("mouse_click", {"x": 320, "y": 165,
                                                 "button": 1})
                        time.sleep(1.5)
                        mcp.key("Return")
                    except Exception as exc:  # noqa: BLE001
                        print("  drive error:", exc, file=sys.stderr)
                for _ in range(25):
                    time.sleep(1.0)
                    if started() or hits:
                        print("  campaign generation started", file=sys.stderr)
                        return

        threading.Thread(target=drive, daemon=True).start()

        misses = 0
        while len(hits) < args.hits and misses < 6:
            ex("RUN", timeout=1)
            deadline = time.time() + args.hit_timeout
            regs: dict = {}
            while time.time() < deadline:
                regs = screen.registers()
                if regs.get("EIP") == offset:
                    break
                time.sleep(0.15)
            if regs.get("EIP") != offset:
                misses += 1
                print(f"no hit ({misses}/6); screen tail:", file=sys.stderr)
                for row in screen.rows()[-6:]:
                    if row.strip():
                        print("   " + row, file=sys.stderr)
                continue
            misses = 0
            area = regs.get("EAX", 0) or regs.get("ECX", 0)
            rec: dict = {
                "hit": len(hits),
                "eax": regs.get("EAX", 0),
                "ebx": regs.get("EBX", 0),
                "ecx": regs.get("ECX", 0),
                "edx": regs.get("EDX", 0),
                "esp": regs.get("ESP", 0),
                "area": area,
                "f": regs.get("EBX", 0) & 0xFFFF,
                "class": regs.get("EDX", 0) & 0xFF,
            }
            stack = dump(regs.get("ESP", 0), 0x10)
            if len(stack) >= 4:
                rec["caller"] = struct.unpack_from("<I", stack, 0)[0]
            head = dump(area, 0x34) if area else b""
            if len(head) >= 0x34:
                count = struct.unpack_from("<h", head, 0x2A)[0]
                array = struct.unpack_from("<I", head, 0x2C)[0]
                nameptr = struct.unpack_from("<I", head, 0x0C)[0]
                rec.update({"side": head[0x09], "count": count,
                            "array": array,
                            "value": struct.unpack_from("<h", head, 0x32)[0]})
                raw_name = dump(nameptr, 24) if nameptr else b""
                rec["name"] = raw_name.split(b"\0", 1)[0].decode("latin-1", "replace")
                if 0 < count <= 48 and array:
                    raw = dump(array, count * 0x15)
                    elems = []
                    for k in range(min(count, len(raw) // 0x15)):
                        blob = raw[k * 0x15:(k + 1) * 0x15]
                        elems.append({"kind": blob[0],
                                      "p5": struct.unpack_from("<h", blob, 5)[0],
                                      "p6": struct.unpack_from("<h", blob, 6)[0],
                                      "p14": struct.unpack_from("<h", blob, 0x14)[0],
                                      "valid": valid(blob)})
                    rec["elements"] = elems
                    rec["V"] = sum(1 for e in elems if e["valid"])
            hits.append(rec)
            print(json.dumps({k: rec[k] for k in
                              ("hit", "caller", "name", "f", "class", "count",
                               "V", "value", "side") if k in rec}),
                  file=sys.stderr)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(hits, fh, indent=1)
    finally:
        print(f"captured {len(hits)} hits -> {args.out}", file=sys.stderr)
        try:
            ch.close()
        except OSError:
            pass
        if mcp is not None:
            try:
                mcp.close()
            except OSError:
                pass
        stop.set()
        child.close(force=True)
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
