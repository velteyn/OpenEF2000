"""Extract EF2000 ``.3`` meshes out of a DID archive by shape name.

    python3 re/tools/ef2000_models.py EF2000/DID.DAT --list
    python3 re/tools/ef2000_models.py EF2000/DID.DAT efa -o efa.obj

Uses the canonicalization in ``tactcom_dir.py`` and the interpreter in
``three_d.py``.
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

import three_d
from tactcom_dir import Archive, decode


def open_archive(path: str) -> Archive:
    return Archive(path)


def load_shape(archive: Archive, name: str):
    entry = archive.resolve(name, "3\\", ".3")
    if entry is None:
        entry = archive.resolve(name, "ss\\", ".ssd")
        if entry is None:
            return None, None
    data, storage, _note = decode(archive, entry)
    return entry, data


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("names", nargs="*", help="shape names, e.g. efa f22 a10")
    parser.add_argument("-o", "--output", help="write OBJ here (single name only)")
    parser.add_argument("-l", "--lod", type=int, default=0)
    parser.add_argument("-d", "--distance", type=int, default=0)
    parser.add_argument("--list", action="store_true", help="list every 3\\ entry")
    parser.add_argument("--out-dir", help="write one OBJ per name into this directory")
    args = parser.parse_args(argv)

    archive = open_archive(args.archive)

    if args.list:
        ext = archive.extensions.index(".3")
        marker = chr(ord("A") + ext)
        count = 0
        for e in archive.entries:
            if chr(e.hash >> 24 & 0xFF) == marker or True:
                count += 1
        print(f"{len(archive.entries)} entries, {len(archive.prefixes)} prefixes, "
              f"{len(archive.extensions)} extensions")
        print("prefixes:", archive.prefixes)
        print("extensions:", archive.extensions)
        return 0

    if not args.names:
        parser.error("give at least one shape name, or --list")

    if args.output and len(args.names) > 1:
        parser.error("-o only works with a single name; use --out-dir")

    for name in args.names:
        entry, data = load_shape(archive, name)
        if entry is None:
            print(f"{name}: not found", file=sys.stderr)
            continue
        try:
            shape = three_d.Shape.parse(data)
        except three_d.ShapeError as exc:
            print(f"{name}: parse failed: {exc}", file=sys.stderr)
            continue
        mesh = three_d.execute(shape, args.lod, [0] * 19, args.distance)
        tris = sum(1 for t in mesh.triangles if not t.sprite)
        print(f"{name}: entry {entry.index} {len(data)}B class 0x{shape.class_id:04X} "
              f"lods={len(shape.lods)} triangles={tris}")

        target = args.output
        if args.out_dir:
            import os
            os.makedirs(args.out_dir, exist_ok=True)
            target = os.path.join(args.out_dir, f"{name}.obj")
        if target:
            with open(target, "w") as f:
                f.write(three_d.to_obj(mesh, name))
            print(f"  wrote {target}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
