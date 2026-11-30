#!/usr/bin/env python3
"""did_dir.py -- parse and extract the EF2000 v2 DID.DAT resource directory.

Format (reverse-engineered from `did_open_datafile` at 0xfd3ec):

  File header (12 bytes, XORed with 0x35812b85 per u32):
    +0 u32 directory_offset
    +4 u32 version (1 for this build)
    +8 u32 format word

  Directory at directory_offset:
    +0 u16 entry_count        ^ 0x2b85
    +2 u16 prefix_count       ^ 0x2b85
    +4 u16 extension_count    ^ 0x2b85
    +6 u16 string_space_bytes ^ 0x2b85
    +8 prefix strings         (length-prefixed, bytes XOR 0x85)
    ... extension strings     (length-prefixed, bytes XOR 0x85)
    ... entry_count * 12-byte entries:
          u32 name_hash
          u32 file_offset
          u32 compressed_size
        Entries are sorted by name_hash and cover the file contiguously.

Name lookup canonicalizes the requested name: lowercase, strip a known path
prefix, replace the extension with 'A'+extension_index, then hash it with the
custom 15-character polynomial at 0xfddc0.

Usage:
  did_dir.py list    GAME/DID.DAT
  did_dir.py extract GAME/DID.DAT --out out/did-resources
  did_dir.py name    GAME/DID.DAT "views\\views.dat"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ra  # noqa: E402

HEADER_KEY = 0x35812B85
DIR_KEY = 0x2B85
STR_XOR = 0x85


def name_hash(name: str) -> int:
    """Custom hash at 0xfddc0 (version 1)."""
    b = name.encode("latin-1")
    n = min(len(b), 15)
    h = 0
    order = 0
    prev = 0
    for i in range(n):
        c = b[i]
        if c == 0x5F:  # '_'
            h = (h - i) & 0xFFFFFFFF
        else:
            if i != 0:
                order = ((order << 1) | (1 if prev < c else 0)) & 0xFF
            h = ((c + h * 0x24) & 0xFFFFFFFF) % 0xFFFFB
        prev = c
    return (order ^ ((h << 8) & 0xFFFFFFFF) ^ ((n << 28) & 0xFFFFFFFF)) & 0xFFFFFFFF


class Directory:
    def __init__(self, path: str):
        self.path = path
        self.data = open(path, "rb").read()
        self.header = [x ^ HEADER_KEY for x in struct.unpack_from("<III", self.data, 0)]
        self.dir_offset = self.header[0]
        self.format = self.header[1]
        self.version = self.header[2]
        p = self.dir_offset
        counts = [x ^ DIR_KEY for x in struct.unpack_from("<4H", self.data, p)]
        self.entry_count, self.prefix_count, self.ext_count, self.string_space = counts
        p += 8
        self.prefixes, p = self._strings(p, self.prefix_count)
        self.extensions, p = self._strings(p, self.ext_count)
        self.entries_offset = self.dir_offset + 8 + self.string_space
        self.entries = []
        for i in range(self.entry_count):
            h, off, size = struct.unpack_from("<III", self.data, self.entries_offset + i * 12)
            self.entries.append(dict(index=i, hash=h, offset=off, size=size))

    def _strings(self, p: int, count: int):
        out = []
        for _ in range(count):
            ln = self.data[p]
            p += 1
            raw = self.data[p:p + ln]
            p += ln
            out.append(bytes(b ^ STR_XOR for b in raw).decode("latin-1"))
        return out, p

    def canonical(self, name: str) -> str:
        s = name.lower().replace("/", "\\")
        for p in self.prefixes:
            pl = p.lower()
            if s.startswith(pl):
                s = s[len(pl):]
                break
        dot = s.rfind(".")
        if dot >= 0:
            ext = s[dot:]
            for i, e in enumerate(self.extensions):
                if ext == e:
                    s = s[:dot] + chr(ord("A") + i)
                    break
        return s

    def lookup(self, name: str):
        key = name_hash(self.canonical(name))
        lo, hi = 0, self.entry_count - 1
        skey = key - (1 << 32) if key & 0x80000000 else key
        while lo <= hi:
            mid = (lo + hi) // 2
            h = self.entries[mid]["hash"]
            sh = h - (1 << 32) if h & 0x80000000 else h
            if sh == skey:
                return self.entries[mid]
            if sh < skey:
                lo = mid + 1
            else:
                hi = mid - 1
        return None


def classify(data: bytes) -> tuple[str, str]:
    """Return (kind, extension) from the *decompressed* bytes."""
    if not data:
        return "empty", "bin"
    if data[:2] == b"MZ":
        return "dos-exe", "exe"
    if data[:4] == b"FORM" and len(data) >= 12:
        sub = data[8:12].decode("latin-1", "replace")
        return f"iff-{sub}", "iff"
    if data[:4] == b"RIFF":
        return "riff", "wav"
    if data[:2] == b"BM":
        return "bmp", "bmp"
    if data[:4] == b"PK\x03\x04":
        return "zip", "zip"
    if data[:4] == b"\x00\x00\x01\x00":
        return "icon", "ico"
    printable = sum(1 for b in data[:256] if 32 <= b < 127 or b in (9, 10, 13))
    if printable >= 0.85 * min(len(data), 256):
        return "text", "txt"
    if data[:2] == b"\x80\x80":
        return "palette?", "bin"
    return "binary", "bin"


def cmd_list(args):
    d = Directory(args.file)
    print(f"file       {d.path}")
    print(f"header     dir=0x{d.dir_offset:x} format=0x{d.header[1]:x} "
          f"hash_version={d.header[2]}")
    print(f"directory  entries={d.entry_count} prefixes={d.prefix_count} "
          f"extensions={d.ext_count} string_space={d.string_space}")
    print("prefixes:  " + " ".join(repr(x) for x in d.prefixes))
    print("extensions:" + " ".join(d.extensions))
    total = 0
    for e in d.entries[:args.limit]:
        total += e["size"]
        print(f"  {e['index']:5d} hash={e['hash']:08x} off={e['offset']:08x} "
              f"size={e['size']:6d}")
    print(f"first {min(args.limit, d.entry_count)} entries: {total} bytes")


def cmd_name(args):
    d = Directory(args.file)
    e = d.lookup(args.name)
    print(f"{args.name!r} -> canonical={d.canonical(args.name)!r} "
          f"hash={name_hash(d.canonical(args.name)):08x}")
    if e:
        print(f"  entry {e['index']} off={e['offset']:#x} size={e['size']}")
    else:
        print("  not found")


def cmd_extract(args):
    d = Directory(args.file)
    names = {}
    if args.names:
        with open(args.names) as f:
            names = json.load(f)
    os.makedirs(args.out, exist_ok=True)
    manifest = []
    ok = bad = 0
    for e in d.entries:
        off, size, h = e["offset"], e["size"], e["hash"]
        raw = d.data[off:off + size]
        kind = "raw"
        udata = raw
        note = ""
        if raw[:2] == b"RA":
            try:
                r = ra.decode_ra(d.data, off)
                udata = r["output"]
                kind = "ra"
                if not r["ok"]:
                    note = "checksum mismatch"
                    bad += 1
                elif r["stream_end"] != off + size:
                    note = f"size mismatch stream_end={r['stream_end']:#x}"
                else:
                    ok += 1
            except Exception as ex:
                kind = "ra-error"
                note = str(ex)
                bad += 1
        elif raw[:2] == b"JR":
            kind = "jr"
            note = "JR not implemented"
            bad += 1
        elif len(raw) != size:
            note = "truncated"
            bad += 1
        k, ext = classify(udata)
        hname = names.get(f"{h:08x}")
        if hname:
            safe = hname.replace("\\", "_").replace("/", "_").strip("._ ")
        else:
            safe = ""
        base = f"{e['index']:05d}_{h:08x}" + (f"_{safe}" if safe else "")
        fn = f"{base}.{ext}"
        if args.write:
            with open(os.path.join(args.out, fn), "wb") as f:
                f.write(udata)
        manifest.append(dict(index=e["index"], hash=f"{h:08x}", name=hname,
                             offset=off,
                             compressed_size=size, uncompressed_size=len(udata),
                             storage=kind, type=k, extension=ext, file=fn,
                             note=note))
    with open(os.path.join(args.out, "manifest.json"), "w") as f:
        json.dump({"source": os.path.abspath(args.file),
                   "version": d.version,
                   "entries": manifest,
                   "ra_ok": ok, "bad": bad}, f, indent=2)
    if args.write:
        print(f"wrote {len(manifest)} resources to {args.out}")
    print(f"RA validated: {ok}  problems: {bad}")
    kinds = {}
    for m in manifest:
        kinds[m["storage"] + "/" + m["type"]] = kinds.get(m["storage"] + "/" + m["type"], 0) + 1
    for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:20]:
        print(f"  {v:5d}  {k}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("file")
    p.add_argument("--limit", type=int, default=40); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("name"); p.add_argument("file"); p.add_argument("name")
    p.set_defaults(fn=cmd_name)
    p = sub.add_parser("extract"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.add_argument("--write", action="store_true", help="write resource files")
    p.add_argument("--names", help="JSON mapping of hash hex -> name")
    p.set_defaults(fn=cmd_extract)
    args = ap.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
