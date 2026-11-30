#!/usr/bin/env python3
"""ra.py -- reference decoder for DiD "RA" blocks.

Reverse-engineered from EF2000 v2.0 `_ef2000.exe`:

  ra_decompress  0x108494   main block decoder
  bit reader     0x108783 / 0x10879a / 0x108736
  tree builder   0x1086b9
  literal tree   0x10863c
  match tree     0x1085d6
  distance tree  0x108668
  checksum       0x10874c

Header (12 bytes, little-endian):

  0x00  "RA"
  0x02  u16 version (2)
  0x04  u32 uncompressed size
  0x08  u16 flags (observed 0x7d00)
  0x0a  u16 checksum
  0x0c  compressed stream

Stream: repeated blocks.  Each block starts with a raw u16 pair count, then
three serialized binary Huffman trees, then that many (literal-run, match)
pairs.  A final bit says whether another block follows.  Literal bytes and a
few header values are read as raw bytes from the byte cursor, while Huffman
codes come from a separate MSB-first bit buffer; the two cursors intentionally
diverge.

This is a read-only research tool; it does not execute the target.
"""
from __future__ import annotations

import argparse
import struct
import sys


class BitReader:
    """MSB-first bit buffer plus an independent raw-byte cursor.

    This models the original `al` bit buffer and `esi` byte cursor exactly:
    raw reads take the byte *after* the currently buffered byte, even when the
    buffer still contains unread bits.
    """

    def __init__(self, data: bytes, pos: int = 0):
        self.data = data
        self.pos = pos
        self.cur = 0
        self.nbits = 0

    def get_bit(self) -> int:
        if self.nbits == 0:
            self.cur = self.data[self.pos]
            self.pos += 1
            self.nbits = 8
        b = (self.cur >> 7) & 1
        self.cur = (self.cur << 1) & 0xFF
        self.nbits -= 1
        return b

    def get_bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.get_bit()
        return v

    def raw_byte(self) -> int:
        b = self.data[self.pos]
        self.pos += 1
        return b

    def raw_word(self) -> int:
        lo = self.raw_byte()
        hi = self.raw_byte()
        return lo | (hi << 8)

    def raw_copy(self, n: int) -> bytes:
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b


class Tree:
    """Serialized binary trie: tree1[entry] is a child index or 0 (leaf);
    tree2[entry] is the leaf symbol.  Entry = node*2 + bit."""

    __slots__ = ("t1", "t2", "size")

    def __init__(self, t1: list[int], t2: list[int], size: int):
        self.t1 = t1
        self.t2 = t2
        self.size = size

    def decode(self, br: BitReader):
        """Return (leaf symbol, final node index).

        The node index matters for the distance tree: when the decoded symbol
        is < 2, the original uses `~node` as the distance instead of reading
        extra bits.
        """
        node = 0
        while True:
            entry = node * 2 + br.get_bit()
            if entry >= len(self.t1):
                # The original arrays are 512-byte globals; out-of-range is 0.
                return 0, node
            child = self.t1[entry]
            if child:
                node = child
            else:
                return self.t2[entry], node


def build_tree(br: BitReader) -> Tree:
    count = br.raw_byte()
    entries = count * 2
    min_len = br.get_bits(3) + 1
    max_len = br.get_bits(3) + 1
    t1 = [0] * max(entries, 512)
    t2 = [0] * max(entries, 512)
    for i in range(entries):
        if br.get_bit():
            t2[i] = br.get_bits(max_len)
        else:
            t1[i] = br.get_bits(min_len)
    return Tree(t1, t2, entries)


def checksum(buf: bytes) -> int:
    bl = bh = 0
    i = 0
    n = len(buf)
    while i + 4 <= n:
        v = struct.unpack_from("<I", buf, i)[0]
        for b in v.to_bytes(4, "little"):
            bl = (bl + b) & 0xFF
            bh = (bh + bl) & 0xFF
        i += 4
    while i < n:
        bl = (bl + buf[i]) & 0xFF
        bh = (bh + bl) & 0xFF
        i += 1
    return (bh << 8) | bl


def decode_ra(data: bytes, offset: int, verbose=False):
    if data[offset:offset + 2] != b"RA":
        raise ValueError("not an RA block")
    fmt_level = data[offset + 2]
    version = data[offset + 3]
    size, flags, want_sum = struct.unpack_from("<IHH", data, offset + 4)
    br = BitReader(data, offset + 12)
    out = bytearray()
    block_idx = 0

    first = br.get_bit()
    if first != 1:
        raise ValueError("RA stream does not start with the expected 1 bit")

    while True:
        block_idx += 1
        pair_count = br.raw_word()
        # Stream order is match, literal, distance (0x1086b9 calls at
        # 0x10853f, 0x108550, 0x108561 respectively).
        match_tree = build_tree(br)
        lit_tree = build_tree(br)
        dist_tree = build_tree(br)
        for _ in range(pair_count):
            # literal run
            L, _ = lit_tree.decode(br)
            if L:
                out += br.raw_copy(L)
            # match
            M, _ = match_tree.decode(br)
            if M == 0xFF:
                hi = br.get_bits(2)
                lo = br.raw_byte()
                M = 0xFF + ((hi << 8) | lo)
            if M:
                D, _ = dist_tree.decode(br)
                if D < 2:
                    # At the leaf `ebx` holds the leaf value (0 or 1);
                    # `not ebx` then means distance D+1.
                    dist = D + 1
                else:
                    ebx = 1
                    for _ in range(D - 1):
                        ebx = (ebx << 1) | br.get_bit()
                    dist = ebx + 1
                if dist > len(out):
                    raise ValueError(f"distance {dist} exceeds output {len(out)}")
                for _ in range(M):
                    out.append(out[-dist])
            if len(out) > size:
                raise ValueError(f"output overflow: {len(out)} > {size}")
        cont = br.get_bit()
        if verbose:
            print(f"  block {block_idx}: pairs={pair_count} out={len(out)} cont={cont}")
        if cont == 0:
            break

    got_sum = checksum(out[:size])
    return {
        "format_level": fmt_level,
        "version": version,
        "size": size,
        "flags": flags,
        "checksum_expected": want_sum,
        "checksum_actual": got_sum,
        "ok": (len(out) == size and got_sum == want_sum),
        "output": bytes(out[:size]),
        "produced": len(out),
        "stream_end": br.pos,
    }


def find_blocks(data: bytes, limit=None):
    """Yield offsets of plausible RA blocks (RA\\x00\\x02)."""
    end = min(len(data), limit) if limit else len(data)
    i = 0
    while True:
        i = data.find(b"RA\x00\x02", i)
        if i < 0 or i >= end:
            return
        yield i
        i += 4


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("block")
    p.add_argument("file")
    p.add_argument("offset", type=lambda s: int(s, 0))
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(fn=cmd_block)
    p = sub.add_parser("scan")
    p.add_argument("file")
    p.add_argument("--limit", type=lambda s: int(s, 0), default=0x40000)
    p.add_argument("--max", type=int, default=20)
    p.set_defaults(fn=cmd_scan)
    p = sub.add_parser("extract")
    p.add_argument("file")
    p.add_argument("--out", required=True, help="directory for the manifest and blocks")
    p.add_argument("--concat", help="concatenated output path")
    p.add_argument("--per-block", action="store_true")
    p.add_argument("--limit", type=lambda s: int(s, 0), default=0)
    p.set_defaults(fn=cmd_extract)
    args = ap.parse_args(argv)
    args.fn(args)
    return 0


def cmd_block(args):
    data = open(args.file, "rb").read()
    r = decode_ra(data, args.offset, args.verbose)
    print(f"format={r['format_level']} version={r['version']} "
          f"size={r['size']} flags=0x{r['flags']:04x}")
    print(f"checksum expected=0x{r['checksum_expected']:04x} "
          f"actual=0x{r['checksum_actual']:04x} ok={r['ok']}")
    print(f"produced={r['produced']} stream_end=0x{r['stream_end']:x}")
    out = r["output"]
    printable = "".join(chr(b) if 32 <= b < 127 else "." for b in out[:200])
    print("first bytes:", out[:32].hex())
    print("ascii:", printable)


def cmd_scan(args):
    data = open(args.file, "rb").read()
    n = ok = 0
    for off in find_blocks(data, args.limit):
        if n >= args.max:
            break
        n += 1
        try:
            r = decode_ra(data, off)
            ok += r["ok"]
            print(f"{off:#08x}: size={r['size']:5} sum=0x{r['checksum_actual']:04x} "
                  f"ok={r['ok']} produced={r['produced']}")
        except Exception as e:
            print(f"{off:#08x}: FAIL {e}")
    print(f"{ok}/{n} blocks validated")


def cmd_extract(args):
    import hashlib
    import json
    import os

    data = open(args.file, "rb").read()
    os.makedirs(args.out, exist_ok=True)
    manifest = []
    total = 0
    bad = 0
    nested = 0
    last_end = 0
    concat_path = args.concat or os.path.join(args.out, "did.unpacked.bin")
    with open(concat_path, "wb") as cf:
        for off in find_blocks(data, args.limit):
            if off < last_end:
                nested += 1
                continue
            try:
                r = decode_ra(data, off)
            except Exception as e:
                bad += 1
                manifest.append({"offset": off, "error": str(e)})
                continue
            rec = {
                "offset": off,
                "size": r["size"],
                "checksum": r["checksum_actual"],
                "checksum_ok": r["ok"],
                "stream_end": r["stream_end"],
                "compressed_len": r["stream_end"] - (off + 12),
            }
            manifest.append(rec)
            if not r["ok"]:
                bad += 1
                continue
            last_end = max(last_end, r["stream_end"])
            cf.write(r["output"])
            total += len(r["output"])
            if args.per_block:
                name = f"block_{len(manifest)-1:05d}_{off:08x}.bin"
                with open(os.path.join(args.out, name), "wb") as bf:
                    bf.write(r["output"])
    with open(os.path.join(args.out, "manifest.json"), "w") as f:
        json.dump({"source": os.path.abspath(args.file),
                   "blocks": manifest,
                   "total_unpacked": total,
                   "bad": bad,
                   "nested_skipped": nested}, f, indent=2)
    print(f"blocks: {len(manifest)}  ok: {len(manifest)-bad}  bad: {bad}  "
          f"nested skipped: {nested}")
    print(f"unpacked: {total} bytes -> {concat_path}")
    print(f"sha256: {hashlib.sha256(open(concat_path,'rb').read()).hexdigest()}")


if __name__ == "__main__":
    sys.exit(main())
