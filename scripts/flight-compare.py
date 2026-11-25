#!/usr/bin/env python3
"""Compare the flight composition of strike packages, package by package.

Usage: flight-compare.py CAPTURE_DIR GENERATED_DIR [-v]

`parity-score.py` compares targets and counts; this script compares the exact
flight list of each strike package (same mission side/role and target), which
is what catches a package that hits the right target with the wrong number of
ships. A package matches only when every flight agrees on ships, type and
flight role, in order.

Read-only, and self-contained like the other parity scripts.
"""
import os
import re
import sys
from collections import Counter, defaultdict

TARGET = re.compile(r'TARGET_AREA\s+\S+\s+"([^"]*)"')
STRIKE_ROLES = {"AF_KILL", "INTERD", "SEAD"}


def packages(path):
    """Map (side, role, target) -> list of packages, each a list of flights."""
    out = defaultdict(list)
    side = role = None
    target = None
    flights = []

    def flush():
        if side and target is not None and flights:
            out[(side, role, target)].append(list(flights))

    with open(path, encoding="latin-1") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if line.startswith("MISSION ") and not line.startswith("MISSION GBASED"):
                flush()
                fields = line.split()
                side = fields[2] if len(fields) > 2 else None
                role = fields[3] if len(fields) > 3 else None
                if role not in STRIKE_ROLES:
                    side = role = None
                target = None
                flights = []
            elif side is not None:
                match = TARGET.search(line)
                if match:
                    target = match.group(1)
                elif line.startswith("FLIGHT "):
                    parts = line.split()
                    if len(parts) >= 4:
                        flights.append((int(parts[1]), parts[2], parts[3]))
    flush()
    return out


def main(argv):
    verbose = "-v" in argv
    args = [a for a in argv[1:] if not a.startswith("-")]
    if len(args) != 2:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    capture = packages(os.path.join(args[0], "MISSION.CFG"))
    gen = packages(os.path.join(args[1], "MISSION.CFG"))

    total = matched = 0
    missing_targets = 0
    worst = []
    for key in sorted(set(capture) | set(gen)):
        want = capture.get(key, [])
        have = gen.get(key, [])
        for i, pkg in enumerate(want):
            total += 1
            if i < len(have) and have[i] == pkg:
                matched += 1
            elif verbose:
                other = have[i] if i < len(have) else None
                worst.append((key, pkg, other))
        if key not in capture:
            continue
        if key not in gen:
            missing_targets += len(want)

    print("strike packages %d matched %d  (%.1f%%)" %
          (matched, total, 100.0 * matched / total if total else 0.0))
    if missing_targets:
        print("captured targets never generated: %d" % missing_targets)
    if verbose:
        for (side, role, target), pkg, other in worst[:20]:
            print("  %-8s %-7s %-16s capture %s" % (side, role, target, pkg))
            print("  %-8s %-7s %-16s ours    %s" % ("", "", "", other))
    return 0 if matched == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
