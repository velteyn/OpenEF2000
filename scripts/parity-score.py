#!/usr/bin/env python3
"""Score a generated campaign against a captured one, field by field.

Usage: parity-score.py CAPTURE_DIR GENERATED_DIR

Both directories must contain CAMPAIGN.CG and MISSION.CFG. The script prints
one line per metric with MATCH or a count, and exits non-zero when any metric
is not exact. It is deliberately read-only and self-contained so it can be
used as a regression gate alongside the unit tests.
"""
import collections
import os
import re
import sys

AREAS = re.compile(r'SSNAME "([^"]*)"\s+(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)')
MISSION = re.compile(r"^MISSION\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)")
TARGET_AREA = re.compile(r'^TARGET_AREA\s+(\S+)\s+"([^"]*)"')
STRIKE_ROLES = {"AF_KILL", "INTERD", "SEAD"}


def read_lines(path):
    with open(path, encoding="latin-1") as fh:
        return fh.read().splitlines()


def ground(path):
    out = collections.defaultdict(collections.Counter)
    lines = read_lines(path)
    for i, line in enumerate(lines):
        t = line.split()
        if not (t and t[0] == "MOB" and t[1] == "GB"):
            continue
        typ = t[2]
        for j in (i + 1, i + 2, i + 3):
            if j >= len(lines):
                break
            p = lines[j].split()
            if "3DP" in p:
                k = p.index("3DP")
                out[(int(p[k + 1]), int(p[k + 2]))][typ] += 1
                break
    return out


def areas(path):
    out = {}
    for line in read_lines(path):
        m = AREAS.match(line)
        if m:
            out[m.group(1)] = {
                "side": m.group(2),
                "value": int(m.group(3)),
                "n1": int(m.group(4)),
                "n2": int(m.group(5)),
                "tag": m.group(6),
            }
    return out


def missions(path):
    """Return (records, total). A record is a strike package summary."""
    lines = read_lines(path)
    records = []
    total = 0
    cur = None
    for line in lines:
        m = MISSION.match(line)
        if m:
            total += 1
            kind, side, role, status, base, mid, flights = m.groups()
            cur = {
                "kind": kind,
                "side": side,
                "role": role,
                "status": status,
                "base": int(base),
                "id": int(mid),
                "flights": int(flights),
                "target": None,
                "base_xy": None,
            }
            continue
        if cur is None:
            continue
        t = line.split()
        if t and t[0] == "TARGET_AREA":
            mt = TARGET_AREA.match(line)
            if mt:
                cur["target"] = mt.group(2)
                cur["target_class"] = mt.group(1)
        if t and t[0] == "3DP" and cur["base_xy"] is None:
            cur["base_xy"] = (int(t[1]), int(t[2]))
        if line.startswith("ATTACK_PATTERN"):
            records.append(cur)
            cur = None
    return records, total


def timeslots(path):
    total = 0
    cap_takeoff = 0
    for line in read_lines(path):
        t = line.split()
        if not t or t[0] != "TIMESLOT":
            continue
        total += 1
        # TIMESLOT <day> <hour> <minute> <action> <role> ...
        if len(t) >= 6 and t[4] == "TAKE_OFF" and t[5] == "CAP":
            cap_takeoff += 1
    return total, cap_takeoff


def cmp_ground(cap, gen):
    capg, geng = ground(cap), ground(gen)
    diffs = sum(1 for k in set(capg) | set(geng) if capg[k] != geng[k])
    return sum(sum(v.values()) for v in geng.values()), diffs


def cmp_areas(cap, gen):
    a, b = areas(cap), areas(gen)
    common = set(a) & set(b)
    val = sum(1 for k in common if a[k]["value"] == b[k]["value"])
    low = sum(1 for k in common if a[k]["value"] % 1000 == b[k]["value"] % 1000)
    side = sum(1 for k in common if a[k]["side"] == b[k]["side"])
    cnt = sum(1 for k in common if (a[k]["n1"], a[k]["n2"]) == (b[k]["n1"], b[k]["n2"]))
    return len(common), val, low, side, cnt


def cmp_missions(cap, gen):
    ca, _ = missions(cap)
    gb, _ = missions(gen)
    capc = collections.Counter((r["kind"], r["side"], r["role"]) for r in ca)
    genc = collections.Counter((r["kind"], r["side"], r["role"]) for r in gb)
    diffs = [(k, capc.get(k, 0), genc.get(k, 0)) for k in sorted(set(capc) | set(genc))
             if capc.get(k, 0) != genc.get(k, 0)]
    return diffs


def strike_key(rec):
    return (rec["side"], rec["role"], rec["target"])


def cmp_strikes(cap, gen):
    ca = [r for r in missions(cap)[0] if r["role"] in STRIKE_ROLES]
    gb = [r for r in missions(gen)[0] if r["role"] in STRIKE_ROLES]
    capc = collections.Counter(strike_key(r) for r in ca)
    genc = collections.Counter(strike_key(r) for r in gb)
    missing = capc - genc
    extra = genc - capc
    base_ok = 0
    capb = {(r["side"], r["role"], r["target"], r["id"] % 3): r["base_xy"] for r in ca}
    genb = collections.defaultdict(list)
    for r in gb:
        genb[(r["side"], r["role"], r["target"])].append(r["base_xy"])
    for key in set(capc) & set(genc):
        want = [r["base_xy"] for r in ca if strike_key(r) == key]
        got = genb.get(key, [])
        base_ok += sum(1 for w, g in zip(sorted(want, key=str), sorted(got, key=str)) if w == g)
    return (len(ca), len(gb), sum(missing.values()), sum(extra.values()),
            base_ok, dict(missing), dict(extra))


def composition(path):
    """Flight lists of strike packages, keyed by (side, role, target, id)."""
    out = {}
    cur = None
    def flush(rec):
        if rec is None:
            return
        if rec["key"][2] is not None and rec["key"][1] in STRIKE_ROLES:
            out[rec["key"]] = rec["flights"]

    for line in read_lines(path):
        m = MISSION.match(line)
        if m:
            flush(cur)
            cur = {"key": (m.group(2), m.group(3), None, int(m.group(6))),
                   "flights": []}
            continue
        if cur is None:
            continue
        t = line.split()
        if not t:
            continue
        if t[0] == "FLIGHT":
            cur["flights"].append((int(t[1]), t[2], t[3]))
        elif t[0] == "TARGET_AREA":
            mt = TARGET_AREA.match(line)
            name = mt.group(2) if mt else t[-1].strip('"')
            cur["key"] = (cur["key"][0], cur["key"][1], name, cur["key"][3])
    flush(cur)
    return out


def cmp_composition(cap, gen):
    a, b = composition(cap), composition(gen)
    keys = set(a) & set(b)
    ok = sum(1 for k in keys if a[k] == b[k])
    diffs = [(k, a[k], b[k]) for k in sorted(keys) if a[k] != b[k]]
    return ok, len(keys), diffs


SLOT_LABELS = {"LEAD", "TWO", "THREE", "FOUR", "FIVE", "SIX"}


def target_members(path):
    """Strike packages with their flight size and TARGET_AREA member count."""
    out = {}

    def flush(cur):
        if cur and cur["ships"] is not None and cur["key"][2] is not None:
            out[cur["key"]] = (cur["ships"], cur["members"])

    cur = None
    for line in read_lines(path):
        m = MISSION.match(line)
        if m:
            flush(cur)
            cur = {"key": (m.group(2), m.group(3), None, int(m.group(6))),
                   "ships": None, "members": 0}
            continue
        if cur is None:
            continue
        t = line.split()
        if not t:
            continue
        if t[0] == "FLIGHT" and len(t) > 3 and t[3] == "STRIKE":
            if cur["ships"] is None:
                cur["ships"] = int(t[1])
        elif t[0] == "TARGET_AREA":
            mt = TARGET_AREA.match(line)
            name = mt.group(2) if mt else t[-1].strip('"')
            cur["key"] = (cur["key"][0], cur["key"][1], name, cur["key"][3])
        elif t[0] in SLOT_LABELS:
            cur["members"] += 1
        elif t[0] == "ATTACK_PATTERN":
            flush(cur)
            cur = None
    flush(cur)
    return out


def cmp_members(cap, gen):
    a, b = target_members(cap), target_members(gen)
    keys = set(a) & set(b)
    same = sum(1 for k in keys if a[k][1] == b[k][1])
    self_ok = sum(1 for k, v in b.items() if v[0] == v[1])
    diffs = [(k, a[k], b[k]) for k in sorted(keys) if a[k][1] != b[k][1]]
    return same, len(keys), self_ok, len(b), diffs


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if len(args) != 2:
        print(__doc__)
        return 2
    capdir, gendir = args
    capcg = os.path.join(capdir, "CAMPAIGN.CG")
    gencg = os.path.join(gendir, "CAMPAIGN.CG")
    capmf = os.path.join(capdir, "MISSION.CFG")
    genmf = os.path.join(gendir, "MISSION.CFG")
    for p in (capcg, gencg, capmf, genmf):
        if not os.path.exists(p):
            print("missing", p)
            return 2

    ok = True
    print("== campaign")
    units, gdiff = cmp_ground(capcg, gencg)
    print(f"ground units {units}, area mismatches {gdiff}  {'MATCH' if gdiff == 0 else 'DIFF'}")
    ok &= gdiff == 0
    n, val, low, side, cnt = cmp_areas(capcg, gencg)
    print(f"areas {n}: value {val}/{n}, low {low}/{n}, side {side}/{n}, counts {cnt}/{n}"
          f"  {'MATCH' if val == n else 'DIFF'}")
    ok &= val == n

    print("== missions")
    caprec, captotal = missions(capmf)
    genrec, gentotal = missions(genmf)
    print(f"mission total {gentotal} vs {captotal}  {'MATCH' if gentotal == captotal else 'DIFF'}")
    ok &= gentotal == captotal
    diffs = cmp_missions(capmf, genmf)
    if diffs:
        print("role counts DIFF")
        for k, c, g in diffs:
            print(f"  {k}: capture {c} gen {g}")
        ok = False
    else:
        print("role counts MATCH")

    ctot, ccap = timeslots(capmf)
    gtot, gcap = timeslots(genmf)
    print(f"timeslot rows {gtot} vs {ctot}, CAP takeoffs {gcap} vs {ccap}"
          f"  {'MATCH' if (gtot, gcap) == (ctot, ccap) else 'DIFF'}")
    ok &= (gtot, gcap) == (ctot, ccap)

    print("== strikes")
    cn, gn, miss, extra, base_ok, missing, extrak = cmp_strikes(capmf, genmf)
    print(f"strike packages {gn} vs {cn}, missing {miss}, extra {extra}, bases {base_ok}/{cn}"
          f"  {'MATCH' if miss == 0 and extra == 0 and base_ok == cn else 'DIFF'}")
    if missing:
        print("  missing:", sorted(missing.items(), key=lambda kv: str(kv[0])))
    if extrak:
        print("  extra:", sorted(extrak.items()))

    cok, ctot2, cdiffs = cmp_composition(capmf, genmf)
    print(f"strike composition {cok}/{ctot2} packages exact"
          f"  {'MATCH' if cok == ctot2 else 'DIFF'}")
    for key, want, got in cdiffs:
        print(f"  {key[0]} {key[1]} {key[2]} id{key[3]}: capture {want} gen {got}")
    ok &= cok == ctot2

    mok, mtot, selfok, selftot, mdiffs = cmp_members(capmf, genmf)
    print(f"target members {mok}/{mtot} packages match,"
          f" {selfok}/{selftot} carry one per ship"
          f"  {'MATCH' if mok == mtot and selfok == selftot else 'DIFF'}")
    for key, want, got in mdiffs:
        print(f"  {key[0]} {key[1]} {key[2]} id{key[3]}: capture {want} gen {got}")
    ok &= mok == mtot and selfok == selftot

    print("== result:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
