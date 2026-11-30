#!/usr/bin/env python3
"""ilbm.py -- IFF/ILBM decoder and contact-sheet builder for EF2000 assets.

The extracted DID.DAT resources are standard ILBM: BMHD + CMAP + BODY,
8 planes, ByteRun1 (compression=1).  This tool decodes them without external
image libraries (PIL is used only to write PNGs / compose the sheet).

Usage:
  ilbm.py info FILE
  ilbm.py convert FILE --out OUT.png
  ilbm.py sheet DIR --out OUT.png [--cols 10] [--thumb 96x60] [--limit N]
"""
from __future__ import annotations

import argparse
import glob
import os
import struct
import sys

from PIL import Image, ImageDraw


class ILBMError(Exception):
    pass


def chunks(data: bytes):
    if data[:4] != b"FORM":
        raise ILBMError("not an IFF FORM")
    form_size = struct.unpack_from(">I", data, 4)[0]
    form_type = data[8:12]
    if form_type not in (b"ILBM", b"PBM "):
        raise ILBMError(f"unsupported IFF type {form_type!r}")
    pos = 12
    end = min(len(data), 8 + form_size)
    while pos + 8 <= end:
        cid = data[pos:pos + 4]
        size = struct.unpack_from(">I", data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + size]
        yield cid, body
        pos += 8 + size + (size & 1)


def decode_ilbm(path: str) -> Image.Image:
    data = open(path, "rb").read()
    bmhd = cmap = body = None
    for cid, chunk in chunks(data):
        if cid == b"BMHD":
            bmhd = chunk
        elif cid == b"CMAP":
            cmap = chunk
        elif cid == b"BODY":
            body = chunk
            break
    if bmhd is None or body is None:
        raise ILBMError("missing BMHD or BODY")
    (w, h, x, y, nplanes, masking, compression, pad,
     transparent, xa, ya, pw, ph) = struct.unpack(">HHhhBBBBHBBHH", bmhd)
    if nplanes not in (1, 2, 3, 4, 5, 6, 7, 8):
        raise ILBMError(f"{nplanes} planes unsupported")
    mask_planes = 1 if masking == 1 else 0
    plane_row = ((w + 15) // 16) * 2
    raw_size = plane_row * (nplanes + mask_planes) * h

    if compression == 0:
        raw = body[:raw_size]
    elif compression == 1:
        raw = bytearray()
        i = 0
        while i < len(body) and len(raw) < raw_size:
            n = body[i]
            i += 1
            if n < 128:
                raw += body[i:i + n + 1]
                i += n + 1
            elif n > 128:
                raw += bytes([body[i]]) * (257 - n)
                i += 1
            # n == 128: no-op
        if len(raw) < raw_size:
            raise ILBMError(f"short BODY: {len(raw)} < {raw_size}")
    else:
        raise ILBMError(f"compression {compression} unsupported")

    idx = bytearray(w * h)
    for row in range(h):
        row_off = row * plane_row * (nplanes + mask_planes)
        for p in range(nplanes):
            plane = raw[row_off + p * plane_row:row_off + (p + 1) * plane_row]
            for col in range(w):
                bit = (plane[col >> 3] >> (7 - (col & 7))) & 1
                if bit:
                    idx[row * w + col] |= (1 << p)

    im = Image.frombytes("P", (w, h), bytes(idx))
    pal = [0] * 768
    if cmap:
        pal[:min(len(cmap), 768)] = list(cmap[:768])
    im.putpalette(pal)
    return im


def cmd_info(args):
    im = decode_ilbm(args.file)
    print(f"{args.file}: {im.size[0]}x{im.size[1]} mode={im.mode}")


def cmd_convert(args):
    im = decode_ilbm(args.file).convert("RGB")
    im.save(args.out)
    print(f"wrote {args.out} ({im.size[0]}x{im.size[1]})")


def is_ilbm_file(path: str) -> bool:
    try:
        head = open(path, "rb").read(12)
    except OSError:
        return False
    return head[:4] == b"FORM" and head[8:12] in (b"ILBM", b"PBM ")


def cmd_sheet(args):
    paths = sorted(glob.glob(os.path.join(args.dir, "*.iff")))
    paths += sorted(glob.glob(os.path.join(args.dir, "*.lbm")))
    paths = [p for p in paths if is_ilbm_file(p)]
    if args.offset:
        paths = paths[args.offset:]
    if args.limit:
        paths = paths[:args.limit]
    if not paths:
        raise SystemExit("no .iff/.lbm files found")
    tw, th = args.thumb
    cols = args.cols
    label_h = 12
    rows = (len(paths) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + label_h)), (12, 16, 24))
    draw = ImageDraw.Draw(sheet)
    ok = 0
    errors = []
    for i, p in enumerate(paths):
        try:
            im = decode_ilbm(p).convert("RGB")
            im.thumbnail((tw, th))
            x = (i % cols) * tw
            y = (i // cols) * (th + label_h)
            sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
            name = os.path.basename(p).replace(".iff", "").replace(".lbm", "")
            draw.text((x + 2, y + th), name[:18], fill=(200, 210, 225))
            ok += 1
        except Exception as e:
            errors.append((p, str(e)))
            x = (i % cols) * tw
            y = (i // cols) * (th + label_h)
            draw.text((x + 2, y + 4), "ERR", fill=(255, 80, 80))
    sheet.save(args.out)
    print(f"wrote {args.out}: {ok}/{len(paths)} images, {cols}x{rows} grid")
    for p, e in errors:
        print(f"  error {os.path.basename(p)}: {e}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info"); p.add_argument("file"); p.set_defaults(fn=cmd_info)
    p = sub.add_parser("convert"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_convert)
    p = sub.add_parser("sheet"); p.add_argument("dir"); p.add_argument("--out", required=True)
    p.add_argument("--cols", type=int, default=10)
    p.add_argument("--thumb", default="96x60")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--offset", type=int, default=0)
    p.set_defaults(fn=cmd_sheet)
    args = ap.parse_args(argv)
    if args.cmd == "sheet":
        args.thumb = tuple(int(x) for x in args.thumb.lower().split("x"))
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
