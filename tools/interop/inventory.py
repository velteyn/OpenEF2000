#!/usr/bin/env python3
"""Build a reproducible inventory of the EF2000 archive.

Writes inventory.json and inventory.md under the given output directory. It
classifies
executables by container (MZ / LE / DOS4GW bound) and hashes every file
larger than --min-size.  Read-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

MARKERS = [b"B23X", b"DOS/4GW", b"DOS/4G", b"CauseWay", b"PMODE/W",
           b"DOS/32A", b"WATCOM", b"RATIONAL DOS/4G"]


def sha256(path: str, chunk=1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def classify(path: str) -> dict:
    size = os.path.getsize(path)
    d = open(path, "rb").read(0x1000)
    r = {"path": os.path.relpath(path, ROOT), "size": size}
    if d[:2] != b"MZ":
        if path.lower().endswith((".exe", ".dat")):
            r["kind"] = "data/other"
        return r
    (cblp, cp, crlc, cparhdr, *_rest) = struct.unpack_from("<13H", d, 2)
    lfanew = struct.unpack_from("<I", d, 0x3C)[0]
    r.update(cp=cp, cparhdr=cparhdr, lfanew=lfanew)
    if 0 < lfanew < size - 4:
        sig = open(path, "rb").read(lfanew + 4)[lfanew:lfanew + 4]
    else:
        sig = b""
    r["sig"] = sig.decode("latin-1", "replace")
    if sig[:2] in (b"LE", b"LX"):
        r["kind"] = "MZ+LE"
        r["bits"] = 32
    elif b"B23X" in d[:0x40]:
        r["kind"] = "DOS/4GW-bound"
        r["bits"] = 32
    else:
        r["kind"] = "MZ"
        r["bits"] = 16
    r["markers"] = [m.decode() for m in MARKERS if m in d]
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-size", type=int, default=4096)
    ap.add_argument("--out", default=os.path.join(ROOT, "re", "out"))
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)

    rows = []
    for root, dirs, files in os.walk(ROOT):
        # skip generated evidence and tool dirs
        dirs[:] = [d for d in dirs if d not in (".git", "out", "node_modules")]
        for fn in sorted(files):
            p = os.path.join(root, fn)
            if os.path.getsize(p) < args.min_size:
                continue
            if os.path.abspath(p).startswith(args.out):
                continue
            e = classify(p)
            e["sha256"] = sha256(p)
            rows.append(e)

    rows.sort(key=lambda r: (-r["size"], r["path"]))
    payload = {
        "root": ROOT,
        "file_count": len(rows),
        "total_bytes": sum(r["size"] for r in rows),
        "files": rows,
    }
    with open(os.path.join(args.out, "inventory.json"), "w") as f:
        json.dump(payload, f, indent=2)

    # markdown summary focused on executables and large data
    lines = ["# Inventory", "",
             f"Root: `{ROOT}`  ",
             f"Files: {len(rows)}  ",
             f"Total: {payload['total_bytes']/1e6:.1f} MB", "",
             "## Executables and containers", "",
             "| File | Size | Kind | Bits | Entry / LE off | SHA-256 (12) |",
             "|---|---:|---|---:|---|---|"]
    for r in rows:
        if r.get("kind") in ("MZ+LE", "DOS/4GW-bound", "MZ"):
            ent = f"LE @0x{r['lfanew']:x}" if r.get("kind") == "MZ+LE" else ""
            lines.append(
                f"| `{r['path']}` | {r['size']:,} | {r['kind']} | "
                f"{r.get('bits','')} | {ent} | `{r['sha256'][:12]}` |")
    lines += ["", "## Largest data files", "",
              "| File | Size | SHA-256 (12) |", "|---|---:|---|"]
    for r in rows:
        if r.get("kind") not in ("MZ+LE", "DOS/4GW-bound", "MZ"):
            lines.append(f"| `{r['path']}` | {r['size']:,} | `{r['sha256'][:12]}` |")
    with open(os.path.join(args.out, "inventory.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {args.out}/inventory.json and inventory.md ({len(rows)} files)")


if __name__ == "__main__":
    sys.exit(main())
