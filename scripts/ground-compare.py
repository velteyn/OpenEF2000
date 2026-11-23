#!/usr/bin/env python3
"""Compare the ground order of battle in two CAMPAIGN.CG files.

Usage: ground-compare.py CAPTURE GENERATED [-v]
Groups GB mobiles by their 3DP coordinate and compares the per-type counts.
Exit status is 0 when every area matches.
"""
import collections
import sys


def ground(path):
    out = collections.defaultdict(collections.Counter)
    lines = open(path, encoding="latin-1").read().splitlines()
    for i, line in enumerate(lines):
        t = line.split()
        if not (t and t[0] == "MOB" and t[1] == "GB"):
            continue
        typ = t[2]
        x = y = None
        for j in (i + 1, i + 2, i + 3):
            if j >= len(lines):
                break
            p = lines[j].split()
            if "3DP" in p:
                k = p.index("3DP")
                x, y = int(p[k + 1]), int(p[k + 2])
                break
        if x is not None:
            out[(x, y)][typ] += 1
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    verbose = "-v" in sys.argv
    if len(args) != 2:
        print(__doc__)
        return 2
    cap = ground(args[0])
    gen = ground(args[1])
    units = sum(sum(v.values()) for v in gen.values())
    diffs = sorted(k for k in set(cap) | set(gen) if cap[k] != gen[k])
    print("units %d, areas %d, mismatch %d" % (units, len(gen), len(diffs)))
    if verbose:
        for k in diffs:
            print(k, "cap", dict(cap[k]), "gen", dict(gen[k]))
    return 0 if not diffs else 1


if __name__ == "__main__":
    sys.exit(main())
