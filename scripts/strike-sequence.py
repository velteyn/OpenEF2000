#!/usr/bin/env python3
"""Compare the strike target sequences of two `MISSION.CFG` files.

The order in which strike packages are assigned to targets is a strong
signature of the tasking rules: it is independent of the RNG for the roles
that walk a fixed list, so it can be checked without a full field-by-field
score. Prints one line per (side, role) with MATCH or the two sequences.

Usage:
    strike-sequence.py CAPTURE_DIR GENERATED_DIR
"""

from __future__ import annotations

import os
import sys

ROLES = ("AF_KILL", "SEAD", "INTERD")


def sequences(path: str):
    """Return {(side, role): [target name, ...]} for one mission file."""
    out: dict[tuple[str, str], list[str]] = {}
    current = None
    with open(path, "r", encoding="latin-1") as handle:
        for line in handle:
            if line.startswith("MISSION PLANE "):
                parts = line.split()
                current = (parts[2], parts[3])
            elif line.startswith("TARGET_AREA ") and current is not None:
                if current[1] in ROLES:
                    out.setdefault(current, []).append(
                        line.split()[2].strip('"'))
                current = None
    return out


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    capture_dir, generated_dir = argv[1], argv[2]
    left = sequences(os.path.join(capture_dir, "MISSION.CFG"))
    right = sequences(os.path.join(generated_dir, "MISSION.CFG"))
    keys = sorted(set(left) | set(right))
    failures = 0
    for key in keys:
        if key[1] not in ROLES:
            continue
        a = left.get(key, [])
        b = right.get(key, [])
        if not a and not b:
            continue
        ok = a == b
        failures += 0 if ok else 1
        print(f"{key[0]:<8} {key[1]:<8} {'MATCH' if ok else 'DIFF'}")
        if not ok:
            print(f"   capture   {a}")
            print(f"   generated {b}")
    print(f"strike sequences: {'PASS' if failures == 0 else 'FAIL'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
