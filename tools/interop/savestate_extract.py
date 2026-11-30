#!/usr/bin/env python3
"""Extract the guest RAM out of a DOSBox-X save state (`.sav`).

A DOSBox-X save state is a ZIP archive whose members are raw deflate streams
(no central directory is written while the state is being produced, so
`unzip` refuses it).  We walk the local file headers instead.

The `Memory` member is the serialisation of `SerializeMemory` in
`src/hardware/memory.cpp`:

    struct MemoryBlock   (sizeof, x86-64: 136 bytes, starts with `pages`)
    MemBase              (pages * 4096 bytes)          <-- the guest RAM
    memory.mhandles      (4 bytes * pages)
    pagehandler_idx      (0x40000 bytes)

so the guest RAM is `Memory[136 : 136 + pages*4096]`.

The `CPU` member holds `cpu_regs`, `cr3` and friends; `--cpu` writes it out
for the page-table work.

Usage:
    savestate_extract.py SAVE.sav OUTDIR
"""

from __future__ import annotations

import os
import struct
import sys
import zlib

# sizeof(struct MemoryBlock) as compiled for x86-64: four Bitu (32 bytes),
# two pointers (16), two 32-byte lfb structs, the a20 struct (2), and four
# 32-bit fields = 136.
MEMORY_BLOCK_SIZE = 136


def zip_members(data: bytes):
    """Yield (name, decompressed_bytes) for each local file header."""
    off = 0
    while True:
        i = data.find(b"PK\x03\x04", off)
        if i < 0:
            return
        (ver, flags, method, mtime, mdate, crc, csize, usize, nlen,
         elen) = struct.unpack_from("<HHHHHIIIHH", data, i + 4)
        name = data[i + 30:i + 30 + nlen].decode("latin-1", "replace")
        start = i + 30 + nlen + elen
        raw = data[start:start + csize]
        if method == 8:
            try:
                payload = zlib.decompress(raw, -15)
            except zlib.error:
                payload = None
        elif method == 0:
            payload = raw
        else:
            payload = None
        yield name, payload
        off = start + csize


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    sav, outdir = argv[1], argv[2]
    data = open(sav, "rb").read()
    os.makedirs(outdir, exist_ok=True)
    wanted = {"Memory": "memory.bin", "CPU": "cpu.bin"}
    got = {}
    for name, payload in zip_members(data):
        target = wanted.get(name)
        if target is None:
            continue
        if payload is None:
            print(f"{name}: truncated (state still being written?)")
            continue
        open(os.path.join(outdir, target), "wb").write(payload)
        got[name] = len(payload)
    if "Memory" not in got:
        print("no usable Memory member")
        return 1
    mem = open(os.path.join(outdir, "memory.bin"), "rb").read()
    pages = struct.unpack_from("<Q", mem, 0)[0]
    ram = mem[MEMORY_BLOCK_SIZE:MEMORY_BLOCK_SIZE + pages * 4096]
    open(os.path.join(outdir, "membase.bin"), "wb").write(ram)
    print(f"pages={pages} membase={len(ram)} "
          f"({pages * 4096 / 1024 / 1024:.0f} MB)")
    for k, v in got.items():
        print(f"  {k}: {v} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
