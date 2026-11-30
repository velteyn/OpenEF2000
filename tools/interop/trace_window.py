#!/usr/bin/env python3
"""Filtered instruction windows: only the slice of the run we care about.

A raw trace of a 486 game is mostly DOS, BIOS and library code, and a 50 MB dump
is no easier to read than the decompiler output. This tool keeps only what is
relevant:

  * **code selector** — the game's protected-mode code runs with CS=0x2B, so
    every DOS/BIOS/real-mode instruction is dropped by construction;
  * **address window** — an optional EIP range, e.g. the campaign generator;
  * **opcode pattern** — e.g. "a byte store of 1 to [reg+2]", which is the shape
    of a role-byte write. Everything else is discarded;
  * **armed window** — the trace is only captured once a condition holds
    (a mission counter, or a code breakpoint from the debug channel), never for
    the whole run.

The MCP trace buffer is bounded (32768 instructions), so the cost is coverage,
not size; arming it at the right moment is what makes coverage useful.

Usage:
    trace_window.py --port 5600 --pattern store1 --cs 2B
    trace_window.py --port 5600 --eip-lo 0xAF000 --eip-hi 0xC0000 --arms 20
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dosbox_mcp_jsonrpc import McpClient  # noqa: E402


def matches_store(blob: bytes, offset: int, value: int | None) -> bool:
    """True when `blob` is `mov byte ptr [reg+offset], value` (disp8 or disp32)."""
    if len(blob) < 4 or blob[0] != 0xC6:
        return False
    modrm = blob[1]
    if 0x40 <= modrm <= 0x47:            # mod=01, reg=000 (mov r/m8, imm8), disp8
        disp = blob[2]
        imm = blob[3]
    elif 0x80 <= modrm <= 0x87:          # mod=10, disp32
        if len(blob) < 7:
            return False
        disp = int.from_bytes(blob[2:6], "little")
        imm = blob[6]
    else:
        return False
    if disp != offset:
        return False
    return value is None or imm == value


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=5600)
    ap.add_argument("--cs", type=lambda s: int(s, 16), default=0x2B,
                    help="code selector to keep (hex, default 2B)")
    ap.add_argument("--eip-lo", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--eip-hi", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--pattern", choices=("store1", "store-any", "none"),
                    default="store1", help="opcode filter on the +2 store")
    ap.add_argument("--offset", type=lambda s: int(s, 0), default=2)
    ap.add_argument("--arms", type=int, default=10)
    ap.add_argument("--instructions", type=int, default=32768)
    ap.add_argument("--gap-ms", type=int, default=20)
    args = ap.parse_args(argv[1:])

    client = McpClient("127.0.0.1", args.port, timeout=30)
    client.initialize()

    total = kept = hits = 0
    seen: set[tuple[int, int]] = set()
    try:
        for arm in range(args.arms):
            client.call("trace_start", {"instructions": args.instructions})
            time.sleep(args.gap_ms / 1000.0)
            payload = client.call("trace_read", {"count": args.instructions})
            entries = payload.get("entries", [])
            total += len(entries)
            for e in entries:
                if e.get("cs") != args.cs:
                    continue
                eip = e.get("eip", 0)
                if args.eip_lo or args.eip_hi:
                    if not (args.eip_lo <= eip <= (args.eip_hi or args.eip_lo)):
                        continue
                kept += 1
                if args.pattern == "none":
                    continue
                op = e.get("op", "")
                if len(op) < 8:
                    continue
                blob = bytes.fromhex(op)
                if not matches_store(blob, args.offset,
                                     1 if args.pattern == "store1" else None):
                    continue
                key = (e["cs"], eip)
                if key in seen:
                    continue
                seen.add(key)
                hits += 1
                print("hit cs=%04x eip=%08x eax=%08x ebx=%08x ecx=%08x edx=%08x "
                      "esi=%08x edi=%08x ebp=%08x esp=%08x op=%s" % (
                          e["cs"], eip, e["eax"], e["ebx"], e["ecx"], e["edx"],
                          e["esi"], e["edi"], e["ebp"], e["esp"], op))
        print(f"arms {args.arms}: {total} instructions captured, {kept} in "
              f"CS={args.cs:#x}"
              + (f" and the EIP window" if (args.eip_lo or args.eip_hi) else "")
              + f", {hits} distinct hits")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
