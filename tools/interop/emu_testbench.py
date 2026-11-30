#!/usr/bin/env python3
"""Run single functions from a reconstructed DOS image under Unicorn.

Usage: EF2000_ELF=/path/to/reconstructed-image.elf python3 emu_testbench.py
Requires: pip install unicorn pyelftools

Calls the original 0xd9bd0 (element strength), 0xcc624/0xcc650 (element
liveness) and 0xca2e0 (target veto) with crafted records and prints their
outputs. The ELF segments are mapped at their link addresses; stack, scratch
and a sentinel return address live above the image.
"""
import os
import struct
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
    UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP, UC_X86_REG_EBP,
    UC_X86_REG_EIP,
)

ELF = os.environ.get("EF2000_ELF", "")
if not ELF:
    raise SystemExit("set EF2000_ELF to the reconstructed image to test")
STACK = 0x08000000
STACK_SIZE = 0x00100000
SCRATCH = 0x09000000
SCRATCH_SIZE = 0x00100000
SENTINEL = 0x0A000000


class Emu:
    def __init__(self):
        self.uc = Uc(UC_ARCH_X86, UC_MODE_32)
        self._map_elf()
        self.uc.mem_map(STACK, STACK_SIZE)
        self.uc.mem_map(SCRATCH, SCRATCH_SIZE)
        self.uc.mem_map(SENTINEL & ~0xFFF, 0x1000)
        self.uc.mem_write(SENTINEL, b"\xf4")  # hlt
        self.next_scratch = SCRATCH + 0x1000
        self._stop = False
        self.uc.hook_add(UC_HOOK_CODE, self._hook)

    def _map_elf(self):
        with open(ELF, "rb") as f:
            elf = ELFFile(f)
            for seg in elf.iter_segments():
                if seg["p_type"] != "PT_LOAD":
                    continue
                vaddr = seg["p_vaddr"]
                memsz = seg["p_memsz"]
                data = seg.data()
                base = vaddr & ~0xFFF
                size = (vaddr + memsz + 0xFFF) & ~0xFFF
                self.uc.mem_map(base, size - base)
                self.uc.mem_write(vaddr, data)

    def _hook(self, uc, address, size, user):
        if address == SENTINEL:
            self._stop = True
            uc.emu_stop()

    def alloc(self, size):
        addr = self.next_scratch
        self.next_scratch = (addr + size + 0xF) & ~0xF
        return addr

    def call(self, func, eax=0, edx=0, ebx=0, ecx=0, esi=0, edi=0,
             extra_stack=(), limit=2_000_000):
        uc = self.uc
        sp = STACK + STACK_SIZE - 0x1000
        # push extra stack args (right-to-left) then the sentinel
        for value in reversed(extra_stack):
            sp -= 4
            uc.mem_write(sp, struct.pack("<I", value & 0xFFFFFFFF))
        sp -= 4
        uc.mem_write(sp, struct.pack("<I", SENTINEL))
        for reg, val in ((UC_X86_REG_ESP, sp), (UC_X86_REG_EBP, sp),
                         (UC_X86_REG_EAX, eax), (UC_X86_REG_EDX, edx),
                         (UC_X86_REG_EBX, ebx), (UC_X86_REG_ECX, ecx),
                         (UC_X86_REG_ESI, esi), (UC_X86_REG_EDI, edi)):
            uc.reg_write(reg, val)
        self._stop = False
        try:
            uc.emu_start(func, SENTINEL, count=limit)
        except Exception as exc:  # noqa: BLE001
            return None, str(exc)
        if uc.reg_read(UC_X86_REG_EIP) != SENTINEL:
            return None, "did not reach sentinel (eip=%08x)" % uc.reg_read(UC_X86_REG_EIP)
        return uc.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF, None


def write_element(emu, addr, etype, value=100, strength=100, counter=0):
    buf = bytearray(0x15)
    buf[0] = etype & 0xFF
    buf[5] = value & 0xFF
    buf[6] = strength & 0xFF
    buf[0x14] = counter & 0xFF
    emu.uc.mem_write(addr, bytes(buf))


def write_site(emu, site, stype, elems):
    emu.uc.mem_write(site, bytes(0x38))
    emu.uc.mem_write(site + 0x0B, bytes([stype & 0xFF]))
    emu.uc.mem_write(site + 0x2A, struct.pack("<h", len(elems)))
    if elems:
        elem_addr = emu.alloc(0x15 * len(elems))
        emu.uc.mem_write(site + 0x2C, struct.pack("<I", elem_addr))
        for i, (et, val, st, ctr) in enumerate(elems):
            write_element(emu, elem_addr + i * 0x15, et, val, st, ctr)
    else:
        emu.uc.mem_write(site + 0x2C, struct.pack("<I", 0))


def main():
    emu = Emu()
    print("ELF mapped")

    # 1. Per-type element strength table: 0xd9bd0(type char)
    print("\n0xd9bd0 strength by element type char:")
    row = []
    for t in range(256):
        val, err = emu.call(0xD9BD0, eax=t)
        if err:
            print("  type %02x error %s" % (t, err))
            break
        if t % 16 == 0:
            row = []
        row.append("%02x:%d" % (t, val & 0xFF))
        if t % 16 == 15:
            print("  " + " ".join(row))

    # 2. cc624 liveness on a single element
    print("\n0xcc624 liveness:")
    for desc, args in [
        ("type6 val100 str100 ctr0", (0x36, 100, 100, 0)),
        ("type6 val100 str0 ctr0", (0x36, 100, 0, 0)),
        ("type6 val50 str100 ctr0", (0x36, 50, 100, 0)),
        ("type6 val100 str100 ctr4", (0x36, 100, 100, 4)),
        ("typeFF val100 str100 ctr0", (0xFF, 100, 100, 0)),
    ]:
        addr = emu.alloc(0x15)
        write_element(emu, addr, *args)
        val, err = emu.call(0xCC624, eax=addr)
        print("  %-28s -> %s%s" % (desc, val, " " + err if err else ""))

    # 3. cc650 live-element count on a site
    print("\n0xcc650 live count:")
    site = emu.alloc(0x38)
    write_site(emu, site, 0x49, [(0x4B, 100, 100, 0), (0x36, 100, 0, 0),
                                 (0x36, 100, 100, 0)])
    val, err = emu.call(0xCC650, eax=site)
    print("  3 elements, one dead -> %s%s" % (val, " " + err if err else ""))

    # 4. ca2e0 veto on representative sites
    print("\n0xca2e0 veto:")
    cases = [
        ("'I' K live", 0x49, [(0x4B, 100, 100, 0)]),
        ("'I' K dead", 0x49, [(0x4B, 100, 0, 0)]),
        ("'I' no K, one low of two", 0x49,
         [(0x36, 20, 100, 0), (0x36, 100, 100, 0)]),
        ("'1' with 7 live", 0x31, [(0x37, 100, 100, 0), (0x36, 100, 100, 0)]),
        ("'1' no 7, all low", 0x31, [(0x36, 20, 100, 0), (0x32, 20, 100, 0)]),
        ("generic healthy", 0x05, [(0x36, 100, 100, 0)]),
        ("generic mostly low", 0x05,
         [(0x36, 20, 100, 0), (0x36, 20, 100, 0), (0x36, 100, 100, 0)]),
        ("generic no live", 0x05, [(0x36, 100, 0, 0)]),
    ]
    for desc, stype, elems in cases:
        site = emu.alloc(0x38)
        write_site(emu, site, stype, elems)
        val, err = emu.call(0xCA2E0, eax=site)
        print("  %-30s -> %s%s" % (desc, val, " " + err if err else ""))
    # 5. d8ac0 repair: add rng%10 (or %35 for types 0x35/0x37) to a damaged value
    print("\n0xd8ac0 repair:")
    for etype in (0x36, 0x35, 0x37, 0x49, 0x56, 0x31, 0x00, 0x05, 0x0b, 0x4B):
        for seed in (0x31415926, 0x12345678):
            emu.uc.mem_write(0xB2458, struct.pack("<I", seed))
            site = emu.alloc(0x38)
            elem = emu.alloc(0x15)
            write_element(emu, elem, etype, 50, 100, 0)
            emu.uc.mem_write(site, bytes(0x38))
            emu.uc.mem_write(site + 0x0B, bytes([0x31]))
            emu.uc.mem_write(site + 0x2A, struct.pack("<h", 1))
            emu.uc.mem_write(site + 0x2C, struct.pack("<I", elem))
            head = emu.alloc(4)
            emu.uc.mem_write(head, struct.pack("<I", site))
            val, err = emu.call(0xD8AC0, eax=head)
            after = emu.uc.mem_read(elem + 5, 1)[0]
            print("  type%02x seed%08x -> value %d%s" %
                  (etype, seed, after, " " + err if err else ""))
    # 6. d8ac0 RNG consumption vs number of damaged elements
    print("\n0xd8ac0 draw count:")
    def rng_next(hi, lo):
        a = hi + lo
        nh = a & 0xffff
        nl = (lo + nh + (a >> 16)) & 0xffff
        if nh == 0 and nl == 0:
            nh, nl = 0x3141, 0x5926
        return nh, nl
    for n in range(1, 5):
        seed = 0x31415926
        emu.uc.mem_write(0xB2458, struct.pack("<I", seed))
        site = emu.alloc(0x38)
        elems = emu.alloc(0x15 * n)
        emu.uc.mem_write(site, bytes(0x38))
        emu.uc.mem_write(site + 0x0B, bytes([0x31]))
        emu.uc.mem_write(site + 0x2A, struct.pack("<h", n))
        emu.uc.mem_write(site + 0x2C, struct.pack("<I", elems))
        for i in range(n):
            write_element(emu, elems + i * 0x15, 0x36, 50, 100, 0)
        head = emu.alloc(4)
        emu.uc.mem_write(head, struct.pack("<I", site))
        val, err = emu.call(0xD8AC0, eax=head)
        after = struct.unpack("<I", emu.uc.mem_read(0xB2458, 4))[0]
        hi, lo = (seed >> 16) & 0xffff, seed & 0xffff
        draws = None
        for k in range(0, 40):
            if ((hi << 16) | lo) == after:
                draws = k
                break
            hi, lo = rng_next(hi, lo)
        print("  elements %d -> draws %s (state %08x)%s" %
              (n, draws, after, " " + err if err else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
