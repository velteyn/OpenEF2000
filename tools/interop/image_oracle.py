#!/usr/bin/env python3
"""Call original routines from the dumped image under Unicorn.

Two layouts, because the image is used both ways:

* "linear": image at 0x10000000, as loaded. Pointers passed in are linear.
  Works for routines that only touch pointers (the publication helper).
* "zero": image copied to 0 and a large flat scratch above it. Data references
  written as DS-relative absolutes (e.g. `[eax*4+0x130d84]`) resolve inside
  the copy, which is how they behave with DS based at 0x10000000.

Usage: image_oracle.py ROLE      role-name formatting from a crafted record
       image_oracle.py PUBLISH   the publication helper
"""
import struct
import sys

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
    UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP,
)

IMAGE = "/tmp/opencode/snapshot/code.bin"
LINEAR_BASE = 0x10000000
ZERO_IMAGE = 0x00000000
ZERO_SIZE = 0x04000000          # 64 MB flat: image, scratch, stack
SCRATCH = 0x02000000
STACK = 0x03000000
SENTINEL = 0x03FFFFF0
ROLE_TABLE = 0x130D84

REG = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
       "edx": UC_X86_REG_EDX, "ebp": UC_X86_REG_EBP}


def build(base):
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    image = open(IMAGE, "rb").read()
    if base == LINEAR_BASE:
        uc.mem_map(base, 0x400000)
        uc.mem_write(base, image)
        uc.mem_map(SCRATCH, 0x100000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL & ~0xFFF, 0x1000)
    else:
        uc.mem_map(ZERO_IMAGE, ZERO_SIZE)
        uc.mem_write(ZERO_IMAGE, image)
    return uc


def call(uc, base, offset, regs, until=None, count=2000):
    esp = STACK + 0xF000
    uc.mem_write(esp - 4, struct.pack("<I", SENTINEL))
    uc.reg_write(UC_X86_REG_ESP, esp - 4)
    for name, value in regs.items():
        uc.reg_write(REG[name], value)
    stop = until if until is not None else SENTINEL
    uc.emu_start(base + offset, stop, count=count)
    return uc.reg_read(UC_X86_REG_EIP)


def dword(uc, address, base):
    return struct.unpack("<I", uc.mem_read(base + address, 4))[0]


def string_at(uc, base, offset):
    raw = uc.mem_read(base + offset, 40)
    return raw.split(b"\x00")[0].decode("latin-1", "replace")


def role_test():
    """Put each role value at +2 of a crafted record and read the name chosen."""
    uc = build(ZERO_IMAGE)
    record = SCRATCH + 0x100
    for role in range(0, 8):
        uc.mem_write(record, bytes(0x80))
        uc.mem_write(record + 2, bytes([role]))
        # ebx = 0, so the reference is [record + 0 + 2]
        call(uc, ZERO_IMAGE, 0x34E06,
             {"edx": record, "ebx": 0, "ebp": 0},
             until=ZERO_IMAGE + 0x34E17)
        name_ptr = uc.reg_read(UC_X86_REG_EDX)
        print(f"  role {role:2d} -> table entry 0x{name_ptr:06x}  "
              f"{string_at(uc, 0, name_ptr)!r}")
    return 0


def publish_test():
    uc = build(LINEAR_BASE)
    uc.mem_write(SCRATCH + 0x200, struct.pack("<I", 0))
    uc.mem_write(SCRATCH + 0x204, b"\xff\xff\xff\xff")
    call(uc, LINEAR_BASE, 0xBA580,
         {"eax": SCRATCH + 0x100, "ebx": SCRATCH + 0x200,
          "edx": SCRATCH + 0x204, "ecx": 0})
    print("empty list: ptr1 =", hex(dword(uc, SCRATCH + 0x200, LINEAR_BASE)),
          "ptr2 =", hex(dword(uc, SCRATCH + 0x204, LINEAR_BASE)),
          "obj =", hex(dword(uc, SCRATCH + 0x100, LINEAR_BASE)),
          hex(dword(uc, SCRATCH + 0x104, LINEAR_BASE)))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "ROLE"
    if mode == "ROLE":
        sys.exit(role_test())
    if mode == "PUBLISH":
        sys.exit(publish_test())
    print(__doc__)
    sys.exit(2)
