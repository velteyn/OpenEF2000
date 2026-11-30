#!/usr/bin/env python3
"""Wrap a raw x86 memory dump as a one-segment ELF32 for the testbench.

    python3 rawelf.py ref-high.bin 0x0 ref-raw.elf

The shipped `_ef2000-ref.elf` does not carry the same bytes as the dumped
image (at 0x100f9c70 it holds 89443a04... instead of the image's 3c0f7216...),
so a bench run against it executes the wrong code.

**Load address must be 0.** The reference code uses image-relative absolute
addresses (`mov 0x123be6,%al`, `push $0x18d094`), so it only works when the dump
is mapped at 0; mapping it at 0x10000000 (the address the disassemblers display)
makes every global access fault.
"""
import struct
import sys


def build(raw_path, base, out_path):
    raw = open(raw_path, "rb").read()
    data_off = 0x1000
    ident = b"\x7fELF" + bytes([1, 1, 1, 0]) + bytes(8)  # 32-bit, LSB, v1
    ehdr = ident + struct.pack(
        "<HHIIIIIHHHHHH",
        2, 3, 1,            # ET_EXEC, EM_386, version
        base, 52, 0, 0,     # entry, phoff, shoff, flags
        52, 32, 1,          # ehsize, phentsize, phnum
        0, 0, 0,
    )
    phdr = struct.pack(
        "<IIIIIIII",
        1, data_off, base, base, len(raw), len(raw), 7, 0x1000,
    )
    out = bytearray(data_off)
    out[0:52] = ehdr
    out[52:84] = phdr
    out.extend(raw)
    with open(out_path, "wb") as f:
        f.write(bytes(out))
    print("wrote %s (%d bytes, PT_LOAD at 0x%08x)" % (out_path, len(out), base))


if __name__ == "__main__":
    build(sys.argv[1], int(sys.argv[2], 0), sys.argv[3])
