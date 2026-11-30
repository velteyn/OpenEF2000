"""Export EF2000 `.tm` textures to PNG.

Textures live at `tm\\<NAME>.tm` inside the DID archives: 256 x 192, 8-bit
indexed, exactly 49,152 bytes. They are coloured with a 768-byte 6-bit VGA
palette. The 3D view uses `colours\\2000.col`, whose indices 176..223 are a
clean grey ramp; `day.col` is the menu palette and turns that ramp brown.
`3\\init3d.txt` lists the global texture slots referenced by `.3` bytecode
(`0x47 <slot>`, where the slot index is 0-based).

    python3 texture.py GAME/DID.DAT --slots
    python3 texture.py GAME/DID.DAT -x tm_efa2 -o out.png
    python3 texture.py GAME/DID.DAT --palette palette.txt
    python3 texture.py GAME/DID.DAT --sheet out.png
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from PIL import Image

from tactcom_dir import Archive, decode

TEXTURE_SIZE = (256, 192)


def load_palette(archive: Archive, name: str = "2000") -> bytes:
    entry = archive.resolve(name, "colours\\", ".col")
    if entry is None:
        raise SystemExit(f"palette colours\\{name}.col not found")
    data, _storage, _note = decode(archive, entry)
    if len(data) != 768:
        raise SystemExit(f"palette has {len(data)} bytes, expected 768")
    return bytes(v * 255 // 63 for v in data)


def load_texture(archive: Archive, name: str):
    entry = archive.resolve(name, "tm\\", ".tm")
    if entry is None:
        return None
    data, _storage, _note = decode(archive, entry)
    if len(data) != TEXTURE_SIZE[0] * TEXTURE_SIZE[1]:
        return None
    return data


def to_image(texels: bytes, palette: bytes) -> Image.Image:
    image = Image.frombytes("P", TEXTURE_SIZE, texels)
    image.putpalette(palette)
    return image.convert("RGB")


def read_slots(archive: Archive) -> dict[int, str]:
    entry = archive.resolve("init3d", "3\\", ".txt")
    if entry is None:
        return {}
    data, _storage, _note = decode(archive, entry)
    slots: dict[int, str] = {}
    section = ""
    for line in data.decode("latin-1").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[]").lower()
            continue
        if section != "globaltextures" or "=" not in line:
            continue
        key, value = line.split("=", 1)
        try:
            slots[int(key)] = value.strip()
        except ValueError:
            continue
    return slots


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("-x", "--export", help="texture name, e.g. tm_efa3")
    parser.add_argument("-o", "--output", help="output PNG path")
    parser.add_argument("--palette", metavar="FILE",
                        help="write the palette as text to FILE")
    parser.add_argument("--slots", action="store_true", help="list global texture slots")
    parser.add_argument("--sheet", help="write one PNG with every global slot")
    parser.add_argument("--coltab", action="store_true",
                        help="show how lev\\coltab.dat rotates a few indices")
    parser.add_argument("--pal", default="2000",
                        help="palette name in colours\\<NAME>.col (default: 2000)")
    args = parser.parse_args(argv)

    archive = Archive(args.archive)
    palette = load_palette(archive, args.pal)
    print(f"palette colours\\{args.pal}.col (6-bit VGA)")

    if args.palette:
        with open(args.palette, "w") as out:
            for i in range(256):
                r, g, b = palette[i * 3 : i * 3 + 3]
                out.write(f"{i:3d} #{r:02x}{g:02x}{b:02x}\n")
        print(f"wrote {args.palette}")

    slots = read_slots(archive)
    if args.slots:
        for index, name in sorted(slots.items()):
            present = archive.resolve(name, "tm\\", ".tm") is not None
            print(f"  {index:2d}  {name:10} {'ok' if present else 'missing'}")

    if args.coltab:
        entry = archive.resolve("coltab", "lev\\", ".dat")
        if entry is None:
            print("lev\\coltab.dat: not found", file=sys.stderr)
        else:
            data, _storage, _note = decode(archive, entry)
            if len(data) < 16 * 256:
                print(f"coltab is {len(data)} bytes", file=sys.stderr)
            else:
                print("coltab.dat: 16 shade tables")
                for index in (176, 200, 223):
                    row = [data[level * 256 + index] for level in range(16)]
                    print(f"  index {index:3d}: " + " ".join(f"{v:3d}" for v in row))

    if args.export:
        texels = load_texture(archive, args.export)
        if texels is None:
            print(f"{args.export}: not found", file=sys.stderr)
            return 1
        out = args.output or f"{args.export}.png"
        to_image(texels, palette).save(out)
        print(f"wrote {out}")

    if args.sheet:
        names = [f"tm_mfd1"] + [slots[k] for k in sorted(slots)]
        tiles = []
        for name in names:
            texels = load_texture(archive, name)
            if texels is not None:
                tiles.append(to_image(texels, palette))
        if not tiles:
            print("no textures", file=sys.stderr)
            return 1
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        w, h = TEXTURE_SIZE
        sheet = Image.new("RGB", (w * cols, h * rows), (0, 0, 0))
        for i, tile in enumerate(tiles):
            sheet.paste(tile, ((i % cols) * w, (i // cols) * h))
        sheet.save(args.sheet)
        print(f"wrote {args.sheet} ({len(tiles)} textures)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
