#!/usr/bin/env python3
"""tactcom_dir.py -- parse DID.DAT / DID1ST.DAT archives used by EF2000.

Two related directory formats are handled:

``plain8`` (EF2000/TACTCOM installs; DID.DAT 53 MB, DID1ST.DAT 14 MB)
    The file begins with ``u32 directory_offset`` (plain, no XOR).
    At that offset::

        u16 entry_count
        u16 prefix_count
        u16 extension_count
        u16 string_space
        prefix strings          (length-prefixed, plain)
        extension strings       (length-prefixed, plain)
        entry_count * 12 bytes: u32 name_hash, u32 offset, u32 size

    The entry table ends exactly at EOF.  Entries are sorted by *signed*
    hash, i.e. hashes >= 0x80000000 sort before hashes < 0x80000000.

``xorv2`` (EF2000 v2.0 / GFX+; DID.DAT 40 MB)
    12-byte header, per-u32 XOR 0x35812b85; directory counts per-u16 XOR
    0x2b85 and strings per-byte XOR 0x85.  See ``did_dir.py``.

Name hashes
    ``plain8`` archives use the "alternate" hash whose machine code is at
    file offset 0xf1471 of the TACTCOM ``_EF2000.EXE`` (the v2 alternate at
    0xfdd10 is byte-identical).  ``name_hash_alt`` below is the same
    algorithm.  ``xorv2`` uses ``did_dir.name_hash`` (hash version 1).

Usage:
  tactcom_dir.py info    EF2000/DID.DAT
  tactcom_dir.py list    EF2000/DID.DAT --limit 40
  tactcom_dir.py extract EF2000/DID.DAT --out out/did --write
  tactcom_dir.py name    EF2000/DID.DAT 'efa.ssd'
  tactcom_dir.py hash    'ssinfo.fn'
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ra  # noqa: E402


# --------------------------------------------------------------------------
# hashes
# --------------------------------------------------------------------------

def name_hash_alt(name: str) -> int:
    """Alternate EF2000 name hash (machine code: _EF2000.EXE 0xf1471).

    Top nibble = min(strlen(name), 15).  Remaining bytes are a rolling
    sum/xor/order signature.  '_' is special and does not update the sum.
    """
    b = name.encode("latin-1")[:15]
    n = len(b)
    order = 0
    acc = 0
    hi = 0
    lo = 0
    for i, c in enumerate(b):
        if i and c != 0x5F:
            order = ((order << 1) & 0xFF) | (1 if c > b[i - 1] else 0)
        if c == 0x5F:
            lo = (lo - i) & 0xFF
        else:
            acc = (acc + c) & 0xFF
            hi = (hi + acc) & 0xFF
            lo = ((lo << 1) ^ c) & 0xFF
    return ((n & 0xF) << 28 | (acc & 0xF) << 24 |
            (hi & 0xFF) << 16 | (lo & 0xFF) << 8 | (order & 0xFF))


def name_hash_v2(name: str) -> int:
    from did_dir import name_hash
    return name_hash(name)


# --------------------------------------------------------------------------
# archives
# --------------------------------------------------------------------------

class Entry:
    __slots__ = ("index", "hash", "offset", "size")

    def __init__(self, index, h, off, size):
        self.index, self.hash, self.offset, self.size = index, h, off, size


class Archive:
    def __init__(self, path: str, variant: str = "auto", offset: int = 0):
        self.path = path
        self.data = open(path, "rb").read()
        self.variant = variant if variant != "auto" else self.detect()
        self.entries: list[Entry] = []
        self.prefixes: list[str] = []
        self.extensions: list[str] = []
        self.dir_offset = 0
        self.string_space = 0
        if self.variant == "plain8":
            self._parse_plain8(offset)
        elif self.variant == "xorv2":
            self._parse_xorv2()
        else:
            raise ValueError(f"unknown archive variant {self.variant!r}")

    # -- detection ---------------------------------------------------------
    def detect(self) -> str:
        d = self.data
        if len(d) >= 12:
            key = 0x35812B85
            off = struct.unpack_from("<I", d, 0)[0] ^ key
            if 0 < off < len(d) - 16:
                ec, pc, xc, ss = (x ^ 0x2B85 for x in struct.unpack_from("<4H", d, off))
                if 1 <= pc <= 256 and 1 <= xc <= 256 and 0 < ec < 100000 and ss < 65536:
                    if off + 8 + ss + ec * 12 <= len(d):
                        return "xorv2"
        if len(d) >= 16:
            off = struct.unpack_from("<I", d, 0)[0]
            if 0 < off < len(d) - 8:
                ec, pc, xc, ss = struct.unpack_from("<4H", d, off)
                if (1 <= pc <= 256 and 1 <= xc <= 256 and 0 < ec < 100000
                        and 8 + ss + ec * 12 == len(d) - off):
                    return "plain8"
        # fall back to a scan for the plain header
        for p in range(8, len(d) - 8):
            ec, pc, xc, ss = struct.unpack_from("<4H", d, p)
            if (1 <= pc <= 256 and 1 <= xc <= 256 and 0 < ec < 100000
                    and 8 + ss + ec * 12 == len(d) - p
                    and d[p + 8] and 32 <= d[p + 8] < 127):
                return "plain8"
        raise ValueError("no known DID directory found")

    # -- parsers -----------------------------------------------------------
    def _read_strings(self, p, count, xor=0):
        out = []
        for _ in range(count):
            # The length prefix itself is never XORed (see did_dir.py).
            ln = self.data[p]
            p += 1
            raw = self.data[p:p + ln]
            if xor:
                raw = bytes(b ^ xor for b in raw)
            out.append(raw.decode("latin-1"))
            p += ln
        return out, p

    def _parse_plain8(self, offset=0):
        d = self.data
        off = offset or struct.unpack_from("<I", d, 0)[0]
        ec, pc, xc, ss = struct.unpack_from("<4H", d, off)
        self.dir_offset = off
        self.string_space = ss
        p = off + 8
        self.prefixes, p = self._read_strings(p, pc)
        self.extensions, p = self._read_strings(p, xc)
        start = off + 8 + ss
        self.entries = [Entry(i, *struct.unpack_from("<III", d, start + i * 12))
                        for i in range(ec)]

    def _parse_xorv2(self):
        d = self.data
        off = struct.unpack_from("<I", d, 0)[0] ^ 0x35812B85
        ec, pc, xc, ss = (x ^ 0x2B85 for x in struct.unpack_from("<4H", d, off))
        self.dir_offset = off
        self.string_space = ss
        p = off + 8
        self.prefixes, p = self._read_strings(p, pc, 0x85)
        self.extensions, p = self._read_strings(p, xc, 0x85)
        start = off + 8 + ss
        self.entries = [Entry(i, *struct.unpack_from("<III", d, start + i * 12))
                        for i in range(ec)]

    # -- helpers -----------------------------------------------------------
    def hash_name(self, name: str) -> int:
        return name_hash_v2(name) if self.variant == "xorv2" else name_hash_alt(name)

    def canonical(self, name: str) -> str:
        """Canonical 8-byte key the DID manager hashes.

        Lowercase, normalise separators, then replace the directory prefix and
        the extension with their *indices* in this archive's own tables:
        ``chr('0' + prefix_index) + rest + chr('A' + extension_index)``.
        """
        s = name.lower().replace("/", "\\").lstrip("\\")
        prefix_index = None
        for i, p in enumerate(self.prefixes):
            if s.startswith(p.lower()):
                prefix_index = i
                s = s[len(p):]
                break
        dot = s.rfind(".")
        if dot >= 0:
            ext = s[dot:]
            for i, e in enumerate(self.extensions):
                if ext == e:
                    s = s[:dot] + chr(ord("A") + i)
                    break
        if prefix_index is not None:
            s = chr(ord("0") + prefix_index) + s
        return s

    def resolve(self, stem: str, prefix: str = "3\\", extension: str = ".3"):
        """Look up ``<prefix><stem><extension>`` (exact case-insensitive)."""
        return self.lookup("\\" + prefix + stem + extension)

    def lookup(self, name: str):
        key = self.hash_name(self.canonical(name))
        skey = key - (1 << 32) if key & 0x80000000 else key
        lo, hi = 0, len(self.entries) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            h = self.entries[mid].hash
            sh = h - (1 << 32) if h & 0x80000000 else h
            if sh == skey:
                return self.entries[mid]
            if sh < skey:
                lo = mid + 1
            else:
                hi = mid - 1
        return None


def classify(data: bytes) -> str:
    if not data:
        return "empty"
    if data[:2] == b"MZ":
        return "dos-exe"
    if data[:4] == b"FORM" and len(data) >= 12:
        return "iff-" + data[8:12].decode("latin-1", "replace")
    if data[:4] == b"RIFF":
        return "riff"
    if data[:2] == b"BM":
        return "bmp"
    if data[:4] == b"PK\x03\x04":
        return "zip"
    if data[:2] == b"RA" or data[:2] == b"JR":
        return "compressed"
    printable = sum(1 for b in data[:256] if 32 <= b < 127 or b in (9, 10, 13))
    if printable >= 0.85 * min(len(data), 256):
        return "text"
    return "binary"


def decode(archive: Archive, e: Entry) -> tuple[bytes, str, str]:
    raw = archive.data[e.offset:e.offset + e.size]
    storage = "raw"
    note = ""
    data = raw
    if raw[:2] == b"RA":
        try:
            r = ra.decode_ra(archive.data, e.offset)
            data = r["output"]
            storage = "ra"
            if not r["ok"]:
                note = "checksum mismatch"
        except Exception as exc:  # noqa: BLE001
            storage = "ra-error"
            note = str(exc)
    elif raw[:2] == b"JR":
        storage = "jr"
        note = "JR codec not implemented"
    return data, storage, note


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_info(args):
    a = Archive(args.file, args.variant)
    print(f"file        {a.path}  ({len(a.data):,} bytes)")
    print(f"variant     {a.variant}")
    print(f"directory   0x{a.dir_offset:x} entries={len(a.entries)} "
          f"prefixes={len(a.prefixes)} extensions={len(a.extensions)} "
          f"string_space={a.string_space}")
    print("prefixes:   " + " ".join(repr(x) for x in a.prefixes))
    print("extensions: " + " ".join(a.extensions))


def cmd_list(args):
    a = Archive(args.file, args.variant)
    for e in a.entries[:args.limit]:
        raw = a.data[e.offset:e.offset + min(e.size, 24)]
        print(f"{e.index:5d} hash={e.hash:08x} off={e.offset:08x} size={e.size:9d} "
              f"{classify(raw):10} {raw[:8].hex()}")
    print(f"... {len(a.entries)} entries")


def cmd_extract(args):
    a = Archive(args.file, args.variant)
    os.makedirs(args.out, exist_ok=True)
    manifest, counts = [], {}
    for e in a.entries:
        data, storage, note = decode(a, e)
        kind = classify(data)
        counts[f"{storage}/{kind}"] = counts.get(f"{storage}/{kind}", 0) + 1
        ext = {"text": "txt", "binary": "bin", "empty": "bin"}.get(kind)
        if ext is None:
            ext = "iff" if kind.startswith("iff") else kind.replace("/", "_")
        fn = f"{e.index:05d}_{e.hash:08x}.{ext}"
        if args.write:
            with open(os.path.join(args.out, fn), "wb") as fh:
                fh.write(data)
        manifest.append(dict(index=e.index, hash=f"{e.hash:08x}", offset=e.offset,
                             compressed_size=e.size, uncompressed_size=len(data),
                             storage=storage, type=kind, file=fn, note=note))
    with open(os.path.join(args.out, "manifest.json"), "w") as fh:
        json.dump({"source": os.path.abspath(args.file),
                   "variant": a.variant,
                   "directory_offset": a.dir_offset,
                   "prefixes": a.prefixes,
                   "extensions": a.extensions,
                   "entries": manifest,
                   "counts": counts}, fh, indent=2)
    print(f"wrote {len(manifest)} entries to {args.out}")
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {v:5d}  {k}")


def cmd_name(args):
    a = Archive(args.file, args.variant)
    c = a.canonical(args.name)
    h = a.hash_name(c)
    e = a.lookup(args.name)
    print(f"{args.name!r} -> canonical={c!r} hash={h:08x}")
    print("  not found" if e is None else
          f"  entry {e.index} off=0x{e.offset:x} size={e.size}")


def cmd_hash(args):
    for name in args.names:
        print(f"{name!r} v2={name_hash_v2(name):08x} alt={name_hash_alt(name):08x}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info")
    p.add_argument("file")
    p.add_argument("--variant", default="auto", choices=["auto", "plain8", "xorv2"])
    p.set_defaults(fn=cmd_info)

    p = sub.add_parser("list")
    p.add_argument("file")
    p.add_argument("--variant", default="auto", choices=["auto", "plain8", "xorv2"])
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("extract")
    p.add_argument("file")
    p.add_argument("--out", required=True)
    p.add_argument("--variant", default="auto", choices=["auto", "plain8", "xorv2"])
    p.add_argument("--write", action="store_true")
    p.set_defaults(fn=cmd_extract)

    p = sub.add_parser("name")
    p.add_argument("file")
    p.add_argument("name")
    p.add_argument("--variant", default="auto", choices=["auto", "plain8", "xorv2"])
    p.set_defaults(fn=cmd_name)

    p = sub.add_parser("hash")
    p.add_argument("names", nargs="+")
    p.set_defaults(fn=cmd_hash)

    args = ap.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
