#!/usr/bin/env python3
"""Find the live campaign area list inside a DOSBox-X save state.

The game keeps its areas in a singly linked list.  Each node (per the code at
`0x1f7d4` / `0xd8ac0`) looks like:

    +0x04  dword  next node (linear)
    +0x09  byte   owner side
    +0x0c  dword  name string (linear)
    +0x2a  word   element count
    +0x2c  dword  element array (linear, stride 0x15)
    +0x32  word   value

Nodes hold *linear* addresses, so the physical dump has to be translated
through the guest page tables first.  `cr3` is read out of the `CPU` member
and the page directory lives in the dumped RAM.
"""

from __future__ import annotations

import struct
import sys
import zlib


def members(data):
    off = 0
    while True:
        i = data.find(b"PK\x03\x04", off)
        if i < 0:
            return
        (_v, _f, method, _mt, _md, _crc, csize, _us, nlen,
         elen) = struct.unpack_from("<HHHHHIIIHH", data, i + 4)
        name = data[i + 30:i + 30 + nlen].decode("latin-1", "replace")
        start = i + 30 + nlen + elen
        raw = data[start:start + csize]
        try:
            yield name, (zlib.decompress(raw, -15) if method == 8 else raw)
        except zlib.error:
            yield name, None
        off = start + csize


def load(path):
    cpu = ram = None
    for name, payload in members(open(path, "rb").read()):
        if payload is None:
            continue
        if name == "CPU":
            cpu = payload
        elif name == "Memory":
            pages = struct.unpack_from("<Q", payload, 0)[0]
            ram = payload[136:136 + pages * 4096]
    return cpu, ram


class Map:
    def __init__(self, ram, cr3):
        self.ram = ram
        self.n = len(ram)
        self.cr3 = cr3
        self.pdes = [struct.unpack_from("<I", ram, cr3 + k * 4)[0]
                     for k in range(1024)]
        self.fwd = {}
        for pdi, pde in enumerate(self.pdes):
            if not (pde & 1):
                continue
            pt = pde & 0xFFFFF000
            if pt + 0x1000 > self.n:
                continue
            for pti in range(1024):
                pte = struct.unpack_from("<I", ram, pt + pti * 4)[0]
                if pte & 1:
                    self.fwd[(pdi << 22) | (pti << 12)] = pte & 0xFFFFF000

    def phys(self, lin):
        pg = self.fwd.get(lin & 0xFFFFF000)
        return None if pg is None else pg | (lin & 0xFFF)

    def mapped(self, lin):
        return (lin & 0xFFFFF000) in self.fwd

    def cstr(self, lin, maxlen=40):
        p = self.phys(lin)
        if p is None:
            return None
        e = self.ram.find(b"\0", p, p + maxlen)
        if e < 0:
            return None
        return self.ram[p:e]


def find_cr3(cpu, ram):
    """Pick the page directory whose translations produce the most strings."""
    n = len(ram)
    best = None
    seen = set()
    for i in range(0, len(cpu) - 4):
        v = struct.unpack_from("<I", cpu, i)[0]
        if v == 0 or v % 0x1000 or v >= n or v in seen:
            continue
        seen.add(v)
        present = sum(1 for k in range(1024)
                      if struct.unpack_from("<I", ram, v + k * 4)[0] & 1)
        if not (1 <= present <= 64):
            continue
        m = Map(ram, v)
        score = 0
        for pg in list(m.fwd.values())[:64]:
            if ram[pg:pg + 4].isalpha():
                score += 1
        if best is None or score > best[0]:
            best = (score, v)
    return None if best is None else best[1]


def areas(path):
    cpu, ram = load(path)
    if ram is None:
        return None
    cr3 = find_cr3(cpu, ram)
    if cr3 is None:
        return None
    m = Map(ram, cr3)
    out = []
    for i in range(0, len(ram) - 0x40, 4):
        cnt = struct.unpack_from("<H", ram, i + 0x2A)[0]
        if not (1 <= cnt <= 40):
            continue
        elems = struct.unpack_from("<I", ram, i + 0x2C)[0]
        if not m.mapped(elems):
            continue
        name = m.cstr(struct.unpack_from("<I", ram, i + 0x0C)[0])
        if not name or not name[:1].isalpha():
            continue
        out.append((i, name, cnt,
                    struct.unpack_from("<H", ram, i + 0x32)[0],
                    struct.unpack_from("<I", ram, i + 0x04)[0], elems))
    return cr3, out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        r = areas(p)
        if r is None:
            print(f"{p}: no usable state")
            continue
        cr3, out = r
        print(f"{p}: cr3={cr3:#x} area candidates={len(out)}")
        for a in out[:6]:
            print("   ", hex(a[0]), a[1].decode("latin-1"), "count", a[2],
                  "value", a[3], "next", hex(a[4]), "elem", hex(a[5]))
