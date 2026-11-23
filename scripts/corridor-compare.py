#!/usr/bin/env python3
"""Compare strike corridor identity between two MISSION.CFG files.

Usage: corridor_compare.py CAPTURE GENERATED [--data DIR]
Prints per-package outbound/egress route indices and a summary.
"""
import collections
import re
import sys

DATA = "./game-data"


def nav_cell(x, y):
    return (x // 40, 9 - (y - 1) // 40)


def load_nav(path):
    routes = collections.defaultdict(lambda: collections.defaultdict(list))
    base = (-1, -1)
    cell = -1
    in_route = False
    route = []

    def flush():
        nonlocal route, in_route
        if in_route and route and base[0] >= 0 and cell >= 0:
            routes[base][cell].append(list(route))
        route = []
        in_route = False

    for line in open(path, encoding="latin-1"):
        if line.startswith("BASE_NAVIGATION"):
            flush()
            p = line.split()
            if len(p) >= 3:
                try:
                    cell = int(p[2])
                except ValueError:
                    cell = -1
            base = (-1, -1)
        elif line.startswith("3D_POSITION"):
            flush()
            p = line.split()
            if len(p) >= 4:
                base = (int(p[1]), int(p[2]))
        elif line.startswith("NAVIG_ROUTE"):
            flush()
            in_route = True
        elif line.startswith("WAYPOINT") and in_route:
            p = line.split()
            if len(p) >= 5:
                route.append((int(p[2]), int(p[3])))
    flush()
    return routes


def load_mission(path):
    bases = {}
    missions = {}
    cur_base = None
    cur = None
    for line in open(path, encoding="latin-1"):
        p = line.split()
        if not p:
            continue
        if p[0] == "BASE":
            try:
                cur_base = int(p[-4])
            except ValueError:
                cur_base = None
        elif p[0] == "3DP" and cur_base is not None and cur_base not in bases:
            bases[cur_base] = (int(p[1]), int(p[2]))
        elif p[0] == "MISSION" and len(p) > 7 and p[1] == "PLANE":
            cur = int(p[6])
            missions[cur] = {
                "role": p[3],
                "base": int(p[5]),
                "wps": [],
            }
        elif p[0] == "WAYPOINT" and cur is not None:
            missions[cur]["wps"].append(
                (int(p[2]), int(p[3]), p[7] if len(p) > 7 else "")
            )
    return bases, missions


def corridor_indices(nav, base, target, wps):
    node = nav_cell(*target)
    cell = node[0] + node[1] * 10
    cands = nav.get(base, {}).get(cell, [])
    if not cands:
        return None, None
    seq = wps
    tgt = next((i for i, (x, y, a) in enumerate(seq) if a == "STRIKE_TARGET"), None)
    if tgt is None:
        return None, None
    out = [(x, y) for x, y, a in seq[:tgt] if a in ("NO_ACTION", "INGRESS")]
    end = next(
        (i for i in range(tgt + 1, len(seq)) if seq[i][2] == "LANDING"), len(seq)
    )
    eg = [(x, y) for x, y, a in seq[tgt + 1 : end] if a == "NO_ACTION"]
    out_idx = None
    for i, r in enumerate(cands):
        if out and (r[: len(out)] == out or r[-len(out) :] == out):
            out_idx = i
            break
    eg_idx = None
    for i, r in enumerate(cands):
        rev = list(reversed(r))
        if eg and (rev[: len(eg)] == eg or rev[-len(eg) :] == eg):
            eg_idx = i
            break
    return out_idx, eg_idx


def main():
    global DATA
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        return 1
    if "--data" in args:
        k = args.index("--data")
        DATA = args[k + 1]
        del args[k : k + 2]
    cap_path, gen_path = args[0], args[1]
    nav = load_nav(DATA + "/NAVIG.NAV")
    cb, cm = load_mission(cap_path)
    gb, gm = load_mission(gen_path)
    strike = ("AF_KILL", "INTERD", "SEAD")
    ids = sorted(i for i in set(cm) & set(gm) if cm[i]["role"] in strike)
    n = out_ok = eg_ok = 0
    rows = []
    for i in ids:
        c = cm[i]
        g = gm[i]
        if c["role"] != g["role"]:
            continue
        n += 1
        # The corridor entry is keyed by the STRIKE_TARGET coordinate.
        ctgt = next(((x, y) for x, y, a in c["wps"] if a == "STRIKE_TARGET"), None)
        gtgt = next(((x, y) for x, y, a in g["wps"] if a == "STRIKE_TARGET"), None)
        if ctgt is None or gtgt is None:
            continue
        co, ce = corridor_indices(nav, cb.get(c["base"]), ctgt, c["wps"])
        go, ge = corridor_indices(nav, gb.get(g["base"]), gtgt, g["wps"])
        out_ok += co is not None and co == go
        eg_ok += ce is not None and ce == ge
        rows.append((i, c["role"], c["base"], g["base"], co, go, ce, ge))
    for r in rows:
        print(
            "id%-3d %-7s base %2d/%2d out %s/%s egress %s/%s"
            % (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7])
        )
    print("packages %d, outbound exact %d, egress exact %d" % (n, out_ok, eg_ok))
    return 0


if __name__ == "__main__":
    sys.exit(main())
