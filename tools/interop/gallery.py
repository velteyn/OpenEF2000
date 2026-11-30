#!/usr/bin/env python3
"""gallery.py -- extract curated EF2000 assets from the DID resource dump.

Reads data/asset-gallery.json, matches each entry by filename prefix, decodes
the ILBM, and writes PNGs grouped by category.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ilbm  # noqa: E402


def safe(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s).strip("_")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="did-resources directory")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    manifest = json.load(open(args.manifest))
    os.makedirs(args.out, exist_ok=True)
    index = {}
    ok = bad = 0
    for category, entries in manifest.items():
        cat_dir = os.path.join(args.out, category)
        os.makedirs(cat_dir, exist_ok=True)
        index[category] = []
        for prefix, desc in entries.items():
            files = sorted(glob.glob(os.path.join(args.data, f"{prefix}_*.iff")))
            files += sorted(glob.glob(os.path.join(args.data, f"{prefix}_*.lbm")))
            if not files:
                print(f"  missing {category}/{prefix} ({desc})")
                bad += 1
                continue
            src = files[0]
            try:
                im = ilbm.decode_ilbm(src).convert("RGB")
            except Exception as e:
                print(f"  error {os.path.basename(src)}: {e}")
                bad += 1
                continue
            name = f"{os.path.basename(src).split('.')[0]}_{safe(desc)}.png"
            dst = os.path.join(cat_dir, name)
            im.save(dst)
            index[category].append({"source": os.path.basename(src),
                                    "description": desc, "png": name,
                                    "size": list(im.size)})
            ok += 1
    with open(os.path.join(args.out, "index.json"), "w") as f:
        json.dump(index, f, indent=2)
    print(f"wrote {ok} images, {bad} problems -> {args.out}")
    for cat, items in index.items():
        print(f"  {cat}: {len(items)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
