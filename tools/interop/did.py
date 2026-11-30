#!/usr/bin/env python3
"""did.py -- exploratory parser for DiD data files (DID.DAT / DID1ST.DAT).

Currently implements the pilot/campaign table seen at the start of the
TACTCOM DID.DAT and a byte-pattern scanner for the JR/RA block magics the
engine tests in _ef2000.exe.

This is deliberately conservative: it reports what the bytes say and marks
unknown bytes as hex instead of guessing.
"""
from __future__ import annotations

import argparse
import struct
import sys

PILOT_FIELDS = [
    "pilotname", "firstname", "callsign", "theatre", "country", "rank",
    "score", "a2akills", "a2gkills", "status", "num_miss", "num_hours",
    "mission", "weather", "miss_val", "sqd_val", "soap_val", "load_lev",
    "outcome", "redo", "safe", "arcade", "fmobile_down", "ejtbust", "lives",
    "promote", "training", "simulator", "unc",
]


def pilot_table(path: str) -> None:
    d = open(path, "rb").read(0x400)
    magic, count, unk6, data_base = struct.unpack_from("<IHHI", d, 0)
    print(f"{path}")
    print(f"  magic     0x{magic:08x}")
    print(f"  count     {count}")
    print(f"  unknown6  0x{unk6:04x}")
    print(f"  data base 0x{data_base:x}")
    if magic != 0x03290CDF or count > 64:
        print("  note: this is not the plain 29-field pilot layout; the file")
        print("        appears to start with packed RA/JR data (see `scan`).")
        return
    print("  records (stride 0x1e):")
    for i in range(min(count, len(PILOT_FIELDS))):
        o = 0x0F + i * 0x1E
        if o + 0x1E > len(d):
            break
        rec = d[o:o + 0x1E]
        name = rec.split(b"\0")[0].decode("latin-1", "replace")
        tail = rec[len(name) + 1:]
        if len(tail) < 9:
            print(f"    {i:02d} @{o:#06x} {name:14} (short tail)")
            continue
        a, b, c, e, f = struct.unpack_from("<HHHHB", tail, len(tail) - 9)
        print(f"    {i:02d} @{o:#06x} {name:14} a={a} off1=0x{b:04x} "
              f"c={c} off2=0x{e:04x} flag={f}")
        if name not in PILOT_FIELDS:
            print(f"        note: expected {PILOT_FIELDS[i]!r}; bytes may be packed")


def scan_blocks(path: str, limit: int = 4 << 20) -> None:
    d = open(path, "rb").read(limit)
    print(f"{path} (scanning first {len(d):,} bytes)")
    n = 0
    for i in range(len(d) - 12):
        tag = d[i:i + 2]
        if tag == b"RA" and d[i + 2:i + 4] == b"\x00\x02":
            n += 1
            size, = struct.unpack_from("<I", d, i + 4)
            if n <= 25:
                print(f"  {i:#08x}  RA\\x00\\x02  size=0x{size:x} ({size})  "
                      f"{d[i:i+8].hex()}")
        elif tag == b"JR":
            n += 1
            if n <= 25:
                print(f"  {i:#08x}  JR        {d[i:i+16].hex()}")
    print(f"  candidate blocks: {n}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pilot"); p.add_argument("file"); p.set_defaults(fn=lambda a: pilot_table(a.file))
    p = sub.add_parser("scan"); p.add_argument("file"); p.add_argument("--limit", type=lambda s: int(s, 0), default=4 << 20)
    p.set_defaults(fn=lambda a: scan_blocks(a.file, a.limit))
    args = ap.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
