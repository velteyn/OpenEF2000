#!/usr/bin/env python3
"""
le.py -- Linear Executable (LE/LX) archaeology toolkit.

Watcom C/C++ 32-bit programs shipped under a DOS extender come in two
shapes this tool handles:

  * <GAME>/_ef2000.exe   : MZ stub + LE image      (3dfx LE build)
  * <GAME>/EF2000.DAT    : DOS/4GW "bound" image   (DOS build)

Regular LE images can be parsed directly.  DOS/4GW bound images have no LE
header in the file; use `bound-scan` to locate the image layout, or run under
DOSBox/Spice86 and dump memory.

Commands
--------
  info FILE                 human readable LE header/object/page report
  extract FILE --out DIR    write flat relocated image + Intel HEX + ELF32 + map
  dump FILE --out FILE      write raw flattened image only
  hex FILE --out FILE       write Intel HEX of the flattened image
  elf FILE --out FILE       write ELF32 wrapper of the flattened image
  map FILE                  write JSON address map to stdout
  scan FILE                 scan any EXE for MZ/LE/CauseWay/DOS4GW markers
  bound-scan FILE           analyse a DOS/4GW "B23X" bound stub

All addresses are linear addresses in the extender address space.

This program only reads files; it never executes the target.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from dataclasses import dataclass, field, asdict

# ----------------------------------------------------------------------------
# LE constants (see Open Watcom / IBM Linear Executable spec)
# ----------------------------------------------------------------------------

O_READABLE = 1 << 0
O_WRITABLE = 1 << 1
O_EXECUTABLE = 1 << 2
O_RESOURCE = 1 << 3
O_BIG_BIT = 1 << 13
O_CODE = 1 << 14

F_SOURCE_TYPE_MASK = 0x0F
F_SOURCE_ALIAS = 0x10
F_SOURCE_LIST = 0x20

SRC_BYTE = 0
SRC_SELECTOR16 = 2
SRC_POINTER32 = 3
SRC_OFFSET16 = 5
SRC_POINTER48 = 6
SRC_OFFSET32 = 7
SRC_SELFOFFSET32 = 8

F_TARGET_TYPE_MASK = 0x03
F_TARGET_ADDITIVE = 0x04
F_TARGET_CHAIN = 0x08
F_TARGET_OFF32 = 0x10
F_TARGET_ADD32 = 0x20
F_TARGET_ORD16 = 0x40
F_TARGET_ORD8 = 0x80

T_INTERNAL = 0
T_IMPORTORD = 1
T_IMPORTNAME = 2
T_INTERNALENTRY = 3

ENTRY16, CALLGATE, ENTRY32, FORWARDER = 1, 2, 3, 4

OBJ_FLAGS = [
    (O_READABLE, "R"), (O_WRITABLE, "W"), (O_EXECUTABLE, "X"),
    (O_RESOURCE, "resource"), (O_BIG_BIT, "32bit"), (O_CODE, "code"),
]


# ----------------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------------

class LEError(Exception):
    pass


@dataclass
class Object:
    index: int                 # 1-based object number
    virtual_size: int
    base: int
    flags: int
    page_tbl_idx: int          # 1-based first page number
    page_count: int
    reserved: int = 0
    # populated later
    filesz: int = 0

    @property
    def executable(self) -> bool:
        return bool(self.flags & O_EXECUTABLE)

    @property
    def writable(self) -> bool:
        return bool(self.flags & O_WRITABLE)

    @property
    def readable(self) -> bool:
        return bool(self.flags & O_READABLE)

    @property
    def is32(self) -> bool:
        return bool(self.flags & O_BIG_BIT)

    def flag_names(self) -> str:
        return ",".join(n for b, n in OBJ_FLAGS if self.flags & b) or "-"


@dataclass
class Fixup:
    page_index: int            # 0-based page table index
    vaddr: int                 # linear address of patched field
    source_type: int
    target_type: int
    addend: int
    width: int                 # bytes written by this fixup, 0 = unresolved
    applied: bool
    note: str = ""


@dataclass
class LEImage:
    path: str
    header_off: int
    size: bytes = b""
    # header fields
    border: int = 0
    worder: int = 0
    level: int = 0
    cpu: int = 0
    os: int = 0
    ver: int = 0
    mflags: int = 0
    mpages: int = 0
    startobj: int = 0
    eip: int = 0
    stackobj: int = 0
    esp: int = 0
    pagesize: int = 0
    last_page_size: int = 0
    fixupsize: int = 0
    fixupsum: int = 0
    ldrsize: int = 0
    ldrsum: int = 0
    objtab: int = 0
    objcnt: int = 0
    objmap: int = 0
    itermap: int = 0
    rsrctab: int = 0
    rsrccnt: int = 0
    restab: int = 0
    enttab: int = 0
    dirtab: int = 0
    dircnt: int = 0
    fpagetab: int = 0
    frectab: int = 0
    impmod: int = 0
    impmodcnt: int = 0
    impproc: int = 0
    pagesum: int = 0
    datapage: int = 0
    preload: int = 0
    nrestab: int = 0
    cbnrestab: int = 0
    nressum: int = 0
    autodata: int = 0
    debuginfo: int = 0
    debuglen: int = 0
    objects: list[Object] = field(default_factory=list)
    page_to_object: list[int] = field(default_factory=list)  # 0-based page -> 0-based obj
    entries: list[tuple[str, int]] = field(default_factory=list)
    fixups: list[Fixup] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    # -- derived -------------------------------------------------------------
    @property
    def data(self) -> bytes:
        return self.blob

    @property
    def entry(self) -> int:
        if not 1 <= self.startobj <= len(self.objects):
            return 0
        return self.objects[self.startobj - 1].base + self.eip

    @property
    def image_base(self) -> int:
        return min((o.base for o in self.objects if o.virtual_size), default=0)

    @property
    def image_end(self) -> int:
        return max((o.base + o.virtual_size for o in self.objects), default=0)

    @property
    def image_size(self) -> int:
        return self.image_end - self.image_base

    def page_paddr(self, index0: int) -> int | None:
        """File offset of 0-based page table entry, or None for zero-filled."""
        if not 0 <= index0 < self.mpages:
            return None
        x = struct.unpack_from(">I", self.blob, self.header_off + self.objmap + index0 * 4)[0]
        page_no = x >> 8
        flags = x & 0xFF
        if page_no == 0:
            return None
        # datapage is file-relative; remaining pages are stored contiguously
        return self.datapage + (page_no - 1) * self.pagesize

    def page_linear(self, index0: int) -> int:
        obj = self.objects[self.page_to_object[index0]]
        first0 = obj.page_tbl_idx - 1
        return obj.base + (index0 - first0) * self.pagesize

    def page_size_bytes(self, index0: int) -> int:
        if index0 == self.mpages - 1 and self.last_page_size:
            return self.last_page_size
        return self.pagesize


def _u16(b: bytes, o: int, be=False) -> int:
    return struct.unpack_from(">H" if be else "<H", b, o)[0]


def _u32(b: bytes, o: int, be=False) -> int:
    return struct.unpack_from(">I" if be else "<I", b, o)[0]


def _read_cstr(b: bytes, o: int, maxlen=256) -> str:
    e = b.find(b"\0", o, o + maxlen)
    if e < 0:
        e = o + maxlen
    return b[o:e].decode("latin-1", "replace")


def load(path: str) -> LEImage:
    blob = open(path, "rb").read()
    if blob[:2] != b"MZ":
        raise LEError("not an MZ executable")
    lfanew = _u32(blob, 0x3C)
    h = lfanew
    if blob[h:h + 2] not in (b"LE", b"LX"):
        raise LEError(f"no LE/LX header at 0x{h:x} (this may be a bound image; use bound-scan)")
    im = LEImage(path=path, header_off=h)
    im.blob = blob
    im.border = blob[h + 2]
    im.worder = blob[h + 3]
    im.level = _u32(blob, h + 0x04)
    im.cpu = _u16(blob, h + 0x08)
    im.os = _u16(blob, h + 0x0A)
    im.ver = _u32(blob, h + 0x0C)
    im.mflags = _u32(blob, h + 0x10)
    im.mpages = _u32(blob, h + 0x14)
    im.startobj = _u32(blob, h + 0x18)
    im.eip = _u32(blob, h + 0x1C)
    im.stackobj = _u32(blob, h + 0x20)
    im.esp = _u32(blob, h + 0x24)
    im.pagesize = _u32(blob, h + 0x28)
    im.last_page_size = _u32(blob, h + 0x2C)
    im.fixupsize = _u32(blob, h + 0x30)
    im.fixupsum = _u32(blob, h + 0x34)
    im.ldrsize = _u32(blob, h + 0x38)
    im.ldrsum = _u32(blob, h + 0x3C)
    im.objtab = _u32(blob, h + 0x40)
    im.objcnt = _u32(blob, h + 0x44)
    im.objmap = _u32(blob, h + 0x48)
    im.itermap = _u32(blob, h + 0x4C)
    im.rsrctab = _u32(blob, h + 0x50)
    im.rsrccnt = _u32(blob, h + 0x54)
    im.restab = _u32(blob, h + 0x58)
    im.enttab = _u32(blob, h + 0x5C)
    im.dirtab = _u32(blob, h + 0x60)
    im.dircnt = _u32(blob, h + 0x64)
    im.fpagetab = _u32(blob, h + 0x68)
    im.frectab = _u32(blob, h + 0x6C)
    im.impmod = _u32(blob, h + 0x70)
    im.impmodcnt = _u32(blob, h + 0x74)
    im.impproc = _u32(blob, h + 0x78)
    im.pagesum = _u32(blob, h + 0x7C)
    im.datapage = _u32(blob, h + 0x80)
    im.preload = _u32(blob, h + 0x84)
    im.nrestab = _u32(blob, h + 0x88)
    im.cbnrestab = _u32(blob, h + 0x8C)
    im.nressum = _u32(blob, h + 0x90)
    im.autodata = _u32(blob, h + 0x94)
    im.debuginfo = _u32(blob, h + 0x98)
    im.debuglen = _u32(blob, h + 0x9C)

    if not 0 < im.objcnt < 1024:
        raise LEError(f"implausible object count {im.objcnt}")
    if im.pagesize not in (0x1000, 0x2000, 0x4000, 0x8000, 0x10000):
        im.warnings.append(f"unusual page size {im.pagesize:#x}")

    bo = im.worder == 1
    for i in range(im.objcnt):
        o = h + im.objtab + i * 24
        vs, base, flags, ptidx, ptcnt, res = struct.unpack_from("<IIIIII", blob, o)
        im.objects.append(Object(i + 1, vs, base, flags, ptidx, ptcnt, res))

    # page -> object (0-based page index)
    im.page_to_object = [-1] * im.mpages
    for oi, obj in enumerate(im.objects):
        if obj.page_count == 0:
            continue
        first0 = obj.page_tbl_idx - 1
        for j in range(obj.page_count):
            pi = first0 + j
            if 0 <= pi < im.mpages:
                im.page_to_object[pi] = oi
    missing = [i for i, o in enumerate(im.page_to_object) if o < 0]
    if missing:
        im.warnings.append(f"{len(missing)} page(s) not owned by an object")

    im.entries = _parse_entries(im)
    return im


def _parse_entries(im: LEImage) -> list[tuple[str, int]]:
    """Entry table -> list of (name, linear address).  Names are synthetic."""
    out: list[tuple[str, int]] = []
    blob, h = im.blob, im.header_off
    if not im.enttab:
        return out
    base = h + im.enttab
    # The entry table ends where the resident/non-resident name area begins;
    # use fixup/data region as a conservative bound.
    limit = h + (im.nrestab if im.nrestab else im.datapage) if im.datapage else len(blob)
    off = base
    bidx = 0
    while off + 4 <= min(limit, len(blob)):
        count, etype, objnum = struct.unpack_from("<BBH", blob, off)
        off += 4
        if count == 0:
            break
        t = etype & 0x7F
        typeinfo = bool(etype & 0x80)
        for k in range(count):
            bidx += 1
            if t == 0:  # unused
                continue
            if off + 3 > len(blob):
                return out
            if t in (ENTRY16, CALLGATE):
                flags = blob[off]
                eo = _u16(blob, off + 1)
                off += 3 if t == ENTRY16 else 5
                extra = 0
                if typeinfo:
                    extra = (flags & 0xF8) * 2
                off += extra
            elif t == ENTRY32:
                flags = blob[off]
                eo = _u32(blob, off + 1)
                off += 5
                if typeinfo:
                    off += (flags & 0xF8) * 2
            elif t == FORWARDER:
                off += 7
                continue
            else:
                return out
            if 1 <= objnum <= len(im.objects):
                out.append((f"entry_{bidx:03d}", im.objects[objnum - 1].base + eo))
    return out


# ----------------------------------------------------------------------------
# Image construction + fixups
# ----------------------------------------------------------------------------

def build_image(im: LEImage, apply_fixups=True) -> bytearray:
    img = bytearray(im.image_size)
    blob = im.blob
    for oi, obj in enumerate(im.objects):
        dst0 = obj.base - im.image_base
        for j in range(obj.page_count):
            pi = obj.page_tbl_idx - 1 + j
            if pi >= im.mpages:
                break
            pl = im.page_linear(pi)
            n = im.page_size_bytes(pi)
            po = pl - im.image_base
            if po + n > len(img):
                n = len(img) - po
            if n <= 0:
                continue
            src = im.page_paddr(pi)
            if src is None:
                continue  # zero filled page
            chunk = blob[src:src + n]
            img[po:po + len(chunk)] = chunk
        # initialized file bytes (for ELF p_filesz)
        obj.filesz = 0
        for j in range(obj.page_count):
            pi = obj.page_tbl_idx - 1 + j
            if pi < im.mpages and im.page_paddr(pi) is not None:
                obj.filesz = min(obj.virtual_size, (j + 1) * im.pagesize)
    if apply_fixups:
        apply_all_fixups(im, img)
    return img


def _page_linear(im: LEImage, page0: int) -> int:
    return im.page_linear(page0)


def apply_all_fixups(im: LEImage, img: bytearray) -> None:
    """Apply LE internal fixups to the flat image.

    DOS/4GW/Watcom images are statically linked: all fixups are internal
    offsets.  Selector fixups (16-bit protected-mode selectors) cannot be
    resolved for a flat 32-bit model and are recorded as unresolved.
    """
    blob, h = im.blob, im.header_off
    if not (im.fpagetab and im.frectab and im.fixupsize):
        return
    ftab = h + im.fpagetab
    # number of page entries is mpages+1 (last is end-of-record anchor)
    if ftab + (im.mpages + 1) * 4 > len(blob):
        im.warnings.append("fixup page table out of bounds")
        return
    offsets = [_u32(blob, ftab + i * 4, im.worder == 1) for i in range(im.mpages + 1)]
    fbase = h + im.frectab
    entry_by_ord = [va for _, va in im.entries]

    for page0 in range(im.mpages):
        start, end = offsets[page0], offsets[page0 + 1]
        if start in (0, 0xFFFFFFFF) or end in (0, 0xFFFFFFFF) or end <= start:
            continue
        try:
            page_lin = _page_linear(im, page0)
        except Exception:
            continue
        off = fbase + start
        stop = fbase + end
        while off + 2 <= stop:
            src = blob[off]
            tgt = blob[off + 1]
            off += 2
            stype = src & F_SOURCE_TYPE_MASK
            repeat = 0
            src_off = 0
            if src & F_SOURCE_LIST:
                repeat = blob[off]
                off += 1
            else:
                src_off = struct.unpack_from("<h", blob, off)[0]
                off += 2
            # target ordinal / object
            if tgt & F_TARGET_ORD16:
                ordinal = _u16(blob, off, im.worder == 1)
                off += 2
            else:
                ordinal = blob[off]
                off += 1
            addend = 0
            target = tgt & F_TARGET_TYPE_MASK
            if target == T_INTERNAL:
                if 1 <= ordinal <= len(im.objects):
                    addend = im.objects[ordinal - 1].base
                    if stype != SRC_SELECTOR16:
                        if tgt & F_TARGET_OFF32:
                            addend += _u32(blob, off, im.worder == 1)
                            off += 4
                        else:
                            addend += _u16(blob, off, im.worder == 1)
                            off += 2
            elif target == T_INTERNALENTRY:
                if 1 <= ordinal <= len(entry_by_ord):
                    addend = entry_by_ord[ordinal - 1]
            elif target in (T_IMPORTORD, T_IMPORTNAME):
                # no imports in these builds; consume and record
                if tgt & F_TARGET_ORD8:
                    off += 1
                elif tgt & F_TARGET_OFF32:
                    off += 4
                else:
                    off += 2
            if tgt & F_TARGET_ADDITIVE:
                if tgt & F_TARGET_ADD32:
                    addend += _u32(blob, off, im.worder == 1)
                    off += 4
                else:
                    addend += _u16(blob, off, im.worder == 1)
                    off += 2

            width = {
                SRC_BYTE: 1, SRC_SELECTOR16: 2, SRC_POINTER32: 4,
                SRC_OFFSET16: 2, SRC_POINTER48: 6, SRC_OFFSET32: 4,
                SRC_SELFOFFSET32: 4,
            }.get(stype, 0)

            def patch(loc_lin: int, note=""):
                f = Fixup(page0, loc_lin, stype, target, addend, width, False, note)
                if width == 0:
                    f.note = f"unsupported source type {stype}"
                    im.fixups.append(f)
                    return
                if stype in (SRC_SELECTOR16, SRC_POINTER32, SRC_POINTER48):
                    f.note = "selector fixup (not resolvable in flat model)"
                    im.fixups.append(f)
                    return
                pos = loc_lin - im.image_base
                if not (0 <= pos <= len(img) - width):
                    f.note = "location outside image"
                    im.fixups.append(f)
                    return
                fmt = {1: "<B", 2: "<H", 4: "<I"}[width]
                struct.pack_into(fmt, img, pos, addend & ((1 << (width * 8)) - 1))
                f.applied = True
                im.fixups.append(f)

            if repeat:
                locs = []
                for _ in range(repeat):
                    d = _u16(blob, off, im.worder == 1)
                    off += 2
                    locs.append(page_lin + d)
                for loc in locs:
                    patch(loc, "list fixup")
            elif src_off >= 0:
                patch(page_lin + src_off)
            # negative src_off: cross-page fixup handled in previous page
            if tgt & F_TARGET_CHAIN:
                # rare; do not follow chains in this pass
                im.warnings.append(f"unfollowed fixup chain on page {page0}")


# ----------------------------------------------------------------------------
# Output writers
# ----------------------------------------------------------------------------

def write_flat(im: LEImage, img: bytearray, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(img)


def write_hex(im: LEImage, img: bytearray, path: str, width=32) -> None:
    """Intel HEX with extended linear addressing; load address = image_base."""
    lines = []
    addr = im.image_base
    last_upper = -1
    for i in range(0, len(img), width):
        chunk = img[i:i + width]
        a = addr + i
        up = (a >> 16) & 0xFFFF
        if up != last_upper:
            lines.append(_hexrec(0, 4, struct.pack(">H", up)))
            last_upper = up
        lines.append(_hexrec(a & 0xFFFF, 0, chunk))
    lines.append(":00000001FF")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def _hexrec(addr: int, rtype: int, data: bytes) -> str:
    n = len(data)
    body = bytes([n, (addr >> 8) & 0xFF, addr & 0xFF, rtype]) + data
    chk = (-sum(body)) & 0xFF
    return ":" + body.hex().upper() + f"{chk:02X}"


def write_elf(im: LEImage, img: bytearray, path: str) -> None:
    """Minimal ELF32/i386 EXEC with one PT_LOAD per LE object."""
    e_ident = b"\x7fELF" + bytes([1, 1, 1, 0]) + bytes(8)
    ehsize = 52
    phentsize = 32
    shentsize = 40
    nload = len([o for o in im.objects if o.virtual_size])
    # layout: ehdr, phdrs, section data (aligned), shdrs, shstrtab
    phoff = ehsize
    cur = phoff + nload * phentsize
    secs = []
    for oi, obj in enumerate(im.objects):
        if not obj.virtual_size:
            continue
        start = obj.base - im.image_base
        data = bytes(img[start:start + obj.virtual_size])
        # Keep the full object in the file so Ghidra maps BSS/zero-filled tails
        # as an addressable block.  (A SHT_NOBITS section would also work, but
        # Ghidra's ELF loader does not reliably create a block for it.)
        filesz = len(data)
        cur = (cur + 15) & ~15
        secs.append(dict(obj=obj, off=cur, data=data, filesz=filesz))
        cur += filesz
    shstr = b"\0.text\0.data\0.bss\0.shstrtab\0"
    shstr_off = cur
    cur += len(shstr)
    shoff = (cur + 3) & ~3
    cur = shoff + (len(secs) + 2) * shentsize
    e_entry = im.entry

    shdrs = []
    # null section
    shdrs.append(bytes(40))
    name_off = {b".text": 1, b".data": 7, b".bss": 13, b".shstrtab": 18}
    for s in secs:
        obj = s["obj"]
        if obj.executable:
            nm, fl = b".text", 0x6  # ALLOC|EXEC
        elif obj.writable:
            nm, fl = b".data", 0x3
        else:
            nm, fl = b".data", 0x2
        sh = struct.pack("<IIIIIIIIII",
                         name_off[nm], 1, fl, obj.base, s["off"], s["filesz"],
                         0, 0, 4, 0)
        shdrs.append(sh)
    shstr_sh = struct.pack("<IIIIIIIIII",
                           name_off[b".shstrtab"], 3, 0, 0, shstr_off, len(shstr),
                           0, 0, 1, 0)
    shdrs.append(shstr_sh)

    # program headers
    phdrs = b""
    for s in secs:
        obj = s["obj"]
        flags = 4 | (2 if obj.writable else 0) | (1 if obj.executable else 0)
        phdrs += struct.pack("<IIIIIIII",
                             1, s["off"], obj.base, obj.base,
                             s["filesz"], obj.virtual_size, flags, 0x1000)

    ehdr = e_ident + struct.pack("<HHIIIIIHHHHHH",
                                 2, 3, 1, e_entry, phoff, shoff, 0,
                                 ehsize, phentsize, nload, shentsize,
                                 len(shdrs), len(shdrs) - 1)
    # assemble
    out = bytearray(cur)
    out[0:len(ehdr)] = ehdr
    out[phoff:phoff + len(phdrs)] = phdrs
    for s in secs:
        out[s["off"]:s["off"] + s["filesz"]] = s["data"][:s["filesz"]]
    out[shstr_off:shstr_off + len(shstr)] = shstr
    for i, sh in enumerate(shdrs):
        o = shoff + i * shentsize
        out[o:o + 40] = sh
    with open(path, "wb") as f:
        f.write(out)


def map_json(im: LEImage) -> dict:
    return {
        "file": os.path.abspath(im.path),
        "header_offset": im.header_off,
        "arch": "x86",
        "bits": 32 if any(o.is32 for o in im.objects) else 16,
        "cpu": im.cpu,
        "os": im.os,
        "entry": im.entry,
        "stack": (im.objects[im.stackobj - 1].base + im.esp) if 1 <= im.stackobj <= len(im.objects) else 0,
        "page_size": im.pagesize,
        "image_base": im.image_base,
        "image_end": im.image_end,
        "image_size": im.image_size,
        "objects": [dict(index=o.index, base=o.base, size=o.virtual_size,
                         flags=f"{o.flags:#x}", perms=o.flag_names(),
                         first_page=o.page_tbl_idx, pages=o.page_count,
                         filesz=o.filesz) for o in im.objects],
        "entries": [dict(name=n, vaddr=v) for n, v in im.entries],
        "fixups": dict(total=len(im.fixups),
                       applied=sum(1 for f in im.fixups if f.applied),
                       unresolved=sum(1 for f in im.fixups if not f.applied)),
        "warnings": im.warnings,
    }


# ----------------------------------------------------------------------------
# Bound (DOS/4GW "B23X") scanner
# ----------------------------------------------------------------------------

def scan_exe(path: str) -> dict:
    d = open(path, "rb").read()
    r = {"file": os.path.abspath(path), "size": len(d)}
    if d[:2] != b"MZ":
        r["type"] = "not-MZ"
        return r
    (cblp, cp, crlc, cparhdr, minalloc, maxalloc, ss, sp, csum,
     ip, cs, lfarlc, ovno) = struct.unpack_from("<13H", d, 2)
    lfanew = _u32(d, 0x3C)
    r.update(cblp=cblp, cp=cp, cparhdr=cparhdr, ip=ip, cs=cs, ss=ss, sp=sp,
             lfanew=lfanew, entry16=cs * 16 + ip,
             markers=[m.decode() for m in
                      (b"B23X", b"DOS/4GW", b"DOS/4G", b"CauseWay", b"PMODE/W",
                       b"DOS/32A", b"WATCOM") if m in d])
    if 0 < lfanew < len(d) - 4 and d[lfanew:lfanew + 2] in (b"LE", b"LX"):
        r["type"] = "MZ+LE"
        r["le_offset"] = lfanew
    elif b"B23X" in d[:0x40]:
        r["type"] = "DOS/4GW bound (B23X)"
        # Candidate: first 32-bit-looking code / extender strings
        r["dos4g_strings"] = [hex(i) for i in _find_all(d, b"DOS/4G")][:4]
    else:
        r["type"] = "MZ"
    return r


def _find_all(b: bytes, pat: bytes):
    i = 0
    while True:
        i = b.find(pat, i)
        if i < 0:
            return
        yield i
        i += 1


def bound_scan(path: str) -> dict:
    """Report the B23X bound-stub layout and DOS/4GW marker positions.

    A bound DOS/4GW executable has a tiny MZ stub at offset 0 and the game
    image elsewhere in the file.  This command reports the evidence needed to
    reconstruct the load map; it does not guess the segment table.
    """
    d = open(path, "rb").read()
    out = scan_exe(path)
    if out.get("type") != "DOS/4GW bound (B23X)":
        out["hint"] = "not a B23X-bound image"
        return out
    out["extender"] = {
        "copyright_strings": [hex(i) for i in _find_all(d, b"Copyright 1991-1994")
                              ],
        "rational": [hex(i) for i in _find_all(d, b"RATIONAL DOS/4G")],
        "watcom_runtime": [hex(i) for i in _find_all(d, b"WATCOM C/C++32 Run-Time")],
    }
    # The bound stub's MZ header is deliberately minimal; the extender reads
    # the real image from the end of the stub.  Report plausible payload start
    # by locating the Watcom runtime banner and the first dense 32-bit code.
    out["notes"] = [
        "B23X bound images have no LE header; the DOS/4GW loader carries the "
        "segment/page map internally.",
        "Use the original DOS4GW.EXE version shipped with the game, or dump "
        "the loaded image from DOSBox-X/Spice86 memory.",
    ]
    return out


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def fmt_perms(o: Object) -> str:
    return "".join(c if o.flags & b else "-" for b, c in
                   ((O_READABLE, "r"), (O_WRITABLE, "w"), (O_EXECUTABLE, "x")))


def cmd_info(args):
    im = load(args.file)
    print(f"LE image : {im.path}")
    print(f"  header : file 0x{im.header_off:x}  level {im.level}  "
          f"cpu {im.cpu}  os {im.os}  ver {im.ver:#x}  flags {im.mflags:#x}")
    print(f"  pages  : {im.mpages} x {im.pagesize:#x} (last {im.last_page_size:#x})")
    print(f"  entry  : obj {im.startobj} + 0x{im.eip:x} = 0x{im.entry:x}")
    print(f"  stack  : obj {im.stackobj} + 0x{im.esp:x}")
    print(f"  image  : 0x{im.image_base:x}..0x{im.image_end:x} "
          f"({im.image_size} bytes)")
    print(f"  tables : objtab 0x{im.objtab:x} objcnt {im.objcnt} "
          f"objmap 0x{im.objmap:x} datapage 0x{im.datapage:x}")
    print(f"  fixups : size 0x{im.fixupsize:x} fpagetab 0x{im.fpagetab:x} "
          f"frectab 0x{im.frectab:x}")
    print(f"  imports: modules {im.impmodcnt}  procs @0x{im.impproc:x}")
    print("  objects:")
    for o in im.objects:
        print(f"    #{o.index}: base 0x{o.base:08x} size 0x{o.virtual_size:08x} "
              f"perms {fmt_perms(o)} flags {o.flags:#06x} "
              f"[{o.flag_names()}] pages {o.page_tbl_idx}.."
              f"{o.page_tbl_idx + o.page_count - 1}")
    if im.entries:
        print(f"  entry table: {len(im.entries)} exported entries")
        for n, v in im.entries[:20]:
            print(f"    0x{v:08x}  {n}")
        if len(im.entries) > 20:
            print(f"    ... {len(im.entries) - 20} more")
    for w in im.warnings:
        print(f"  warning: {w}")


def cmd_extract(args):
    im = load(args.file)
    img = build_image(im, apply_fixups=not args.no_fixups)
    os.makedirs(args.out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.file))[0]
    flat = os.path.join(args.out, stem + ".flat.bin")
    hexf = os.path.join(args.out, stem + ".hex")
    elff = os.path.join(args.out, stem + ".elf")
    mapf = os.path.join(args.out, stem + ".map.json")
    write_flat(im, img, flat)
    write_hex(im, img, hexf)
    write_elf(im, img, elff)
    m = map_json(im)
    with open(mapf, "w") as f:
        json.dump(m, f, indent=2)
    print(f"flat : {flat}  ({len(img)} bytes, base 0x{im.image_base:x})")
    print(f"hex  : {hexf}")
    print(f"elf  : {elff}  (entry 0x{im.entry:x})")
    print(f"map  : {mapf}")
    print(f"fixups: {m['fixups']['applied']}/{m['fixups']['total']} applied, "
          f"{m['fixups']['unresolved']} unresolved")


def cmd_dump(args):
    im = load(args.file)
    img = build_image(im, apply_fixups=not args.no_fixups)
    write_flat(im, img, args.out)
    print(f"wrote {args.out} ({len(img)} bytes, base 0x{im.image_base:x})")


def cmd_hex(args):
    im = load(args.file)
    img = build_image(im, apply_fixups=not args.no_fixups)
    write_hex(im, img, args.out)
    print(f"wrote {args.out}")


def cmd_elf(args):
    im = load(args.file)
    img = build_image(im, apply_fixups=not args.no_fixups)
    write_elf(im, img, args.out)
    print(f"wrote {args.out} (entry 0x{im.entry:x})")


def cmd_map(args):
    im = load(args.file)
    print(json.dumps(map_json(im), indent=2))


def cmd_scan(args):
    print(json.dumps(scan_exe(args.file), indent=2))


def cmd_bound_scan(args):
    print(json.dumps(bound_scan(args.file), indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info"); p.add_argument("file"); p.set_defaults(fn=cmd_info)
    p = sub.add_parser("extract"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.add_argument("--no-fixups", action="store_true"); p.set_defaults(fn=cmd_extract)
    p = sub.add_parser("dump"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.add_argument("--no-fixups", action="store_true"); p.set_defaults(fn=cmd_dump)
    p = sub.add_parser("hex"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.add_argument("--no-fixups", action="store_true"); p.set_defaults(fn=cmd_hex)
    p = sub.add_parser("elf"); p.add_argument("file"); p.add_argument("--out", required=True)
    p.add_argument("--no-fixups", action="store_true"); p.set_defaults(fn=cmd_elf)
    p = sub.add_parser("map"); p.add_argument("file"); p.set_defaults(fn=cmd_map)
    p = sub.add_parser("scan"); p.add_argument("file"); p.set_defaults(fn=cmd_scan)
    p = sub.add_parser("bound-scan"); p.add_argument("file"); p.set_defaults(fn=cmd_bound_scan)

    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except LEError as e:
        print(f"le.py: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
