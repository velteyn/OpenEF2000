"""Map every catalogued object to its compiled mesh.

Reads a model-catalog JSON (object name -> archive entry for the ``3\\``
mesh and ``ss\\`` script entries of the shipped archives), then resolves
each basename against those entries.

    python3 map_models.py \
        --archive GAME/DID.DAT \
        --also GAME2/DID.DAT \
        -o mesh-catalog.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from typing import Sequence

import three_d
from tactcom_dir import Archive, decode


def category(source_path: str) -> str:
    """Reduce a development path to a coarse category."""
    m = re.search(r"\\sh\\(.+)$", source_path.lower())
    tail = m.group(1) if m else source_path.lower()
    parts = [p for p in tail.replace("/", "\\").split("\\") if p]
    return "/".join(parts[:-1]) if len(parts) > 1 else ""


def describe(archive: Archive, name: str):
    """Best mesh entry for ``name`` in ``archive``: .3 first, then .ssd."""
    for prefix, extension in (("3\\", ".3"), ("ss\\", ".ssd")):
        entry = archive.resolve(name, prefix, extension)
        if entry is None:
            continue
        try:
            data, storage, _ = decode(archive, entry)
        except Exception:
            continue
        info = {
            "kind": extension.lstrip("."),
            "entry": entry.index,
            "stored": entry.size,
            "bytes": len(data),
            "storage": storage,
        }
        try:
            shape = three_d.Shape.parse(data)
            info["class"] = shape.class_id
            info["lods"] = [
                {
                    "min_distance": lod.minimal_distance,
                    "max_distance": lod.maximal_distance,
                    "xyz_limit": lod.xyz_limit,
                }
                for lod in shape.lods
            ]
            info["texture"] = shape.texture_name
            if extension == ".3":
                mesh = three_d.execute(shape, 0, [0] * 19, 0)
                info["triangles"] = sum(1 for t in mesh.triangles if not t.sprite)
                box = mesh.bounds()
                if box:
                    lo, hi = box
                    info["bounds"] = [[round(v, 1) for v in lo], [round(v, 1) for v in hi]]
        except Exception as exc:  # noqa: BLE001 - report and continue
            info["error"] = str(exc)
        return info
    return None


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="re/data/model-catalog.json")
    parser.add_argument("--archive", required=True, help="primary archive")
    parser.add_argument("--also", action="append", default=[], help="extra archives")
    parser.add_argument("-o", "--output", default="re/data/mesh-catalog.json")
    args = parser.parse_args(argv)

    catalog = json.load(open(args.catalog))
    models = catalog["aircraft_models"]

    archives = [(args.archive, Archive(args.archive))]
    for path in args.also:
        archives.append((path, Archive(path)))

    out = {}
    stats = Counter()
    for name, record in sorted(models.items()):
        stem = record["basename"]
        stem = stem[: -len(".sss")] if stem.lower().endswith(".sss") else stem
        entry = {
            "sss": record["basename"],
            "source_path": record.get("source_path", ""),
            "category": category(record.get("source_path", "")),
            "archives": {},
        }
        for path, archive in archives:
            info = describe(archive, stem)
            if info:
                entry["archives"][path] = info
        primary = entry["archives"].get(args.archive)
        entry["mesh"] = bool(primary)
        stats[primary["kind"] if primary else "missing"] += 1
        if primary:
            stats["triangles"] += primary.get("triangles", 0)
        out[name] = entry

    payload = {
        "primary_archive": args.archive,
        "archives": [p for p, _ in archives],
        "count": len(out),
        "coverage": dict(stats),
        "models": out,
    }
    with open(args.output, "w") as f:
        json.dump(payload, f, indent=1, sort_keys=True)

    print(f"{len(out)} models, coverage {dict(stats)}")
    by_cat = Counter(v["category"] for v in out.values() if v["mesh"])
    for cat, n in by_cat.most_common(12):
        print(f"  {n:4d}  {cat}")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
