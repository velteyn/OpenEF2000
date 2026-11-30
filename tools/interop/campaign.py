#!/usr/bin/env python3
"""campaign.py -- reference parser for the EF2000 campaign/mission text layer.

Files:

  CONFLICT.CG   base scenario: target areas, mobiles/pilots, allegiances
  CAMPAIGN.CG   saved campaign: same schema with CV arrays and world state
  MISSION.CFG   urns: missions, groups, routes, targets, flights, bases
  NAVIG.NAV     base navigation: BNA blocks with NCO/NRO/WP routes

The format is a keyword stream with quoted strings.  Numeric continuation
lines follow SSNAME ... CV and NUM_ALLEGIANCES.  This parser preserves the
original token order (plus typed numeric fields) and validates every declared
count it can.

Usage:
  campaign.py analyze FILE
  campaign.py dump    FILE [--out OUT.json]
  campaign.py validate FILE...
"""
from __future__ import annotations

import argparse
import json
import os
import sys


# ---------------------------------------------------------------------------
# lexer
# ---------------------------------------------------------------------------

def tokenize(line: str) -> list[str]:
    out = []
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if c in " \t\r":
            i += 1
            continue
        if c == ";":
            break
        if c == '"':
            j = line.find('"', i + 1)
            if j < 0:
                j = n
            out.append(line[i + 1:j])
            i = j + 1
        else:
            j = i
            while j < n and line[j] not in " \t\r;":
                j += 1
            out.append(line[i:j])
            i = j
    return out


def num(s: str):
    try:
        return int(s, 10)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return s


def nums(tokens: list[str]):
    return [num(t) for t in tokens]


def is_num(s: str) -> bool:
    return isinstance(num(s), (int, float))


# ---------------------------------------------------------------------------
# conflict / campaign
# ---------------------------------------------------------------------------

SIDES = {"NATO", "RUSSIAN", "SWEDISH", "FINNISH", "BALTIC", "US", "UK",
         "NORWEGIAN", "NO_ALLEGIANCE"}

def parse_conflict(path: str) -> dict:
    kind = "campaign" if os.path.basename(path).upper() == "CAMPAIGN.CG" else "conflict"
    doc = {"file": os.path.abspath(path), "kind": kind,
           "header": {}, "target_areas": [], "mobiles": [],
           "pilots": [], "allegiances": [], "allegiance_matrix": [],
           "warnings": []}
    last = None
    mode = None
    for lineno, raw in enumerate(open(path, "rb").read().decode("latin-1").splitlines(), 1):
        toks = tokenize(raw)
        if not toks:
            continue
        kw = toks[0]
        if kw in ("DIFFICULTY", "PERFORMANCE", "WORLD_STATUS"):
            doc["header"][kw] = nums(toks[1:])
        elif kw == "NUM_TARGET_AREAS":
            doc["header"][kw] = int(toks[1])
        elif kw == "SSNAME":
            last = {"line": lineno, "name": toks[1], "side": toks[2],
                    "value": num(toks[3]), "v1": num(toks[4]),
                    "v2": num(toks[5]),
                    "flag": toks[6] if len(toks) > 6 else None, "cv": []}
            doc["target_areas"].append(last)
        elif kw == "NUM_MOBILES":
            doc["header"][kw] = int(toks[1])
        elif kw == "MOB":
            last = {"line": lineno, "kind": toks[1], "aircraft": toks[2],
                    "status": toks[3], "side": toks[4],
                    "name": toks[5], "values": nums(toks[6:]),
                    "pilot": None}
            doc["mobiles"].append(last)
        elif kw == "PIL":
            rec = parse_pil(toks, lineno)
            if last is not None and last.get("pilot") is None and "aircraft" in last:
                last["pilot"] = rec
            else:
                doc["pilots"].append(rec)
        elif kw == "NUM_ALLEGIANCES":
            doc["header"][kw] = int(toks[1])
            mode = "allegiances"
        elif all(is_num(t) for t in toks):
            ints = nums(toks)
            if mode == "allegiances":
                if len(doc["allegiances"]) < doc["header"].get("NUM_ALLEGIANCES", 1 << 30):
                    doc["allegiances"].append({"line": lineno, "values": ints})
                else:
                    doc["allegiance_matrix"].append({"line": lineno, "values": ints})
            elif last is not None and last.get("flag") == "CV" and not last.get("cv"):
                last["cv"] = ints
            elif last is not None:
                last.setdefault("extra", []).append(ints)
            else:
                doc["warnings"].append(f"line {lineno}: stray numeric row")
        else:
            doc["warnings"].append(f"line {lineno}: unknown keyword {kw!r}")
    validate_conflict(doc)
    return doc


def parse_pil(toks: list[str], lineno: int) -> dict:
    rec = {"line": lineno, "name": toks[1] if len(toks) > 1 else ""}
    pos = None
    if "3DP" in toks:
        pos = toks.index("3DP")
        rec["values"] = nums(toks[2:pos])
        rec["position"] = nums(toks[pos + 1:])
    else:
        rec["values"] = nums(toks[2:])
    return rec


def validate_conflict(doc: dict):
    h = doc["header"]
    if "NUM_TARGET_AREAS" in h and h["NUM_TARGET_AREAS"] != len(doc["target_areas"]):
        doc["warnings"].append(
            f"NUM_TARGET_AREAS {h['NUM_TARGET_AREAS']} != {len(doc['target_areas'])}")
    if "NUM_MOBILES" in h and h["NUM_MOBILES"] != len(doc["mobiles"]):
        doc["warnings"].append(
            f"NUM_MOBILES {h['NUM_MOBILES']} != {len(doc['mobiles'])}")
    if "NUM_ALLEGIANCES" in h and h["NUM_ALLEGIANCES"] != len(doc["allegiances"]):
        doc["warnings"].append(
            f"NUM_ALLEGIANCES {h['NUM_ALLEGIANCES']} != {len(doc['allegiances'])}")


# ---------------------------------------------------------------------------
# mission
# ---------------------------------------------------------------------------

def parse_mission(path: str) -> dict:
    doc = {"file": os.path.abspath(path), "kind": "mission",
           "header": {}, "missions": [], "bases": [], "warnings": []}
    mission = None
    group = None
    route = None
    target = None
    area = None
    attack = None
    attack_route = None
    flight = None
    base = None
    last = None

    for lineno, raw in enumerate(open(path, "rb").read().decode("latin-1").splitlines(), 1):
        toks = tokenize(raw)
        if not toks:
            continue
        kw = toks[0]
        if kw in ("3D_POSITION", "POSITION3D"):
            kw = "3DP"
        if kw == "NUM_MISSIONS":
            doc["header"][kw] = int(toks[1])
            doc["header"]["include_pilots"] = "INCLUDE_PILOTS" in toks[2:]
        elif kw == "WORLD_STATUS":
            doc["header"][kw] = nums(toks[1:])
        elif kw == "MISSION":
            if len(toks) >= 4 and toks[1] in SIDES:
                mtype, side, role, status, vals = (
                    "PLANE", toks[1], toks[2], toks[3], toks[4:])
            elif len(toks) >= 5:
                mtype, side, role, status, vals = (
                    toks[1], toks[2], toks[3], toks[4], toks[5:])
            else:
                doc["warnings"].append(f"line {lineno}: short MISSION record")
                continue
            mission = {"line": lineno, "type": mtype, "side": side,
                       "role": role, "status": status,
                       "values": nums(vals), "groups": [], "routes": [],
                       "targets": [], "flights": [], "pilots": [],
                       "other": []}
            doc["missions"].append(mission)
            group = route = target = area = attack = attack_route = flight = base = None
            last = mission
        elif kw == "GROUP":
            group = {"line": lineno, "count": num(toks[1]), "type": toks[2],
                     "role": toks[3], "status": toks[4], "values": nums(toks[5:])}
            mission["groups"].append(group)
            route = target = area = attack = attack_route = flight = None
            last = group
        elif kw == "3DP":
            pos = nums(toks[1:])
            if last is not None:
                last["position"] = pos
        elif kw == "WP_ROUTE":
            route = {"line": lineno, "count": num(toks[1]),
                     "values": nums(toks[2:]), "waypoints": []}
            mission["routes"].append(route)
            last = route
        elif kw == "WAYPOINT":
            if route is None:
                doc["warnings"].append(f"line {lineno}: WAYPOINT without WP_ROUTE")
                continue
            wp = {"line": lineno, "index": num(toks[1]), "x": num(toks[2]),
                  "y": num(toks[3]), "z": num(toks[4]),
                  "a": num(toks[5]), "b": num(toks[6]),
                  "action": toks[7] if len(toks) > 7 else None,
                  "values": nums(toks[8:])}
            route["waypoints"].append(wp)
        elif kw == "TARGET":
            target = {"line": lineno, "mission": num(toks[2]) if len(toks) > 2 else None,
                      "group": num(toks[4]) if len(toks) > 4 else None,
                      "areas": [], "attack_patterns": []}
            mission["targets"].append(target)
            area = attack = attack_route = None
            last = target
        elif kw == "TARGET_AREA":
            if target is None:
                target = {"line": lineno, "mission": None, "group": None, "areas": []}
                mission["targets"].append(target)
            area = {"line": lineno, "type": toks[1], "name": toks[2],
                    "elements": [], "attack_patterns": []}
            target["areas"].append(area)
            attack = attack_route = None
            last = area
        elif kw in ("LEAD", "TWO", "THREE", "FOUR", "FIVE", "SIX"):
            if area is not None:
                area["elements"].append(
                    {"line": lineno, "slot": kw, "kind": toks[1],
                     "type": toks[2], "name": toks[3], "values": nums(toks[4:])})
        elif kw == "ATTACK_PATTERN":
            container = area if area is not None else target
            if container is None:
                doc["warnings"].append(f"line {lineno}: ATTACK_PATTERN without TARGET/TARGET_AREA")
                continue
            attack = {"line": lineno, "type": toks[1], "count": num(toks[2]),
                      "routes": []}
            container.setdefault("attack_patterns", []).append(attack)
            attack_route = None
            last = attack
        elif kw == "ATTACK_ROUTE":
            if attack is None:
                doc["warnings"].append(f"line {lineno}: ATTACK_ROUTE without ATTACK_PATTERN")
                continue
            attack_route = {"line": lineno, "count": num(toks[1]), "nodes": []}
            attack["routes"].append(attack_route)
            last = attack_route
        elif kw == "ATTACK_NODE":
            if attack_route is None:
                doc["warnings"].append(f"line {lineno}: ATTACK_NODE without ATTACK_ROUTE")
                continue
            attack_route["nodes"].append(
                {"line": lineno, "x": num(toks[1]), "y": num(toks[2]),
                 "z": num(toks[3]), "values": nums(toks[4:7]),
                 "action": toks[7] if len(toks) > 7 else None})
        elif kw == "FLIGHT":
            flight = {"line": lineno, "count": num(toks[1]), "aircraft": toks[2],
                      "role": toks[3], "status": toks[4], "values": nums(toks[5:]),
                      "pylons": []}
            mission["flights"].append(flight)
            last = flight
        elif kw == "PYLON":
            if flight is None:
                doc["warnings"].append(f"line {lineno}: PYLON without FLIGHT")
                continue
            flight["pylons"].append({"line": lineno, "index": num(toks[1]),
                                     "weapon": toks[2] if len(toks) > 2 else None})
        elif kw == "PIL":
            rec = parse_pil(toks, lineno)
            mission["pilots"].append(rec)
            last = rec
        elif kw == "BASE":
            base = {"line": lineno, "side": toks[1], "type": toks[2],
                    "name": toks[3], "values": nums(toks[4:]),
                    "timeslots": [], "other": []}
            doc["bases"].append(base)
            flight = None
            last = base
        elif kw == "TIMESLOTS":
            if base is not None:
                base["timeslot_count"] = num(toks[1])
        elif kw == "TIMESLOT":
            rec = {"line": lineno, "values": nums(toks[1:])}
            if base is not None:
                base["timeslots"].append(rec)
            else:
                doc["warnings"].append(f"line {lineno}: TIMESLOT without BASE")
        else:
            if mission is not None:
                rec = {"line": lineno, "keyword": kw, "args": nums(toks[1:])}
                mission["other"].append(rec)
            else:
                doc["warnings"].append(f"line {lineno}: unknown top-level {kw!r}")
    validate_mission(doc)
    return doc


def validate_mission(doc: dict):
    h = doc["header"]
    if "NUM_MISSIONS" in h and h["NUM_MISSIONS"] != len(doc["missions"]):
        doc["warnings"].append(
            f"NUM_MISSIONS {h['NUM_MISSIONS']} != {len(doc['missions'])}")
    for m in doc["missions"]:
        for r in m["routes"]:
            if r["count"] is not None and r["count"] != len(r["waypoints"]):
                doc["warnings"].append(
                    f"mission {m['line']}: WP_ROUTE {r['count']} != {len(r['waypoints'])}")
        for t in m["targets"]:
            for container in [t] + t.get("areas", []):
                for ap in container.get("attack_patterns", []):
                    for ar in ap["routes"]:
                        if ar["count"] is not None and ar["count"] != len(ar["nodes"]):
                            doc["warnings"].append(
                                f"mission {m['line']}: ATTACK_ROUTE {ar['count']} "
                                f"!= {len(ar['nodes'])}")
    for b in doc["bases"]:
        if "timeslot_count" in b and b["timeslot_count"] != len(b["timeslots"]):
            doc["warnings"].append(
                f"base {b['line']}: TIMESLOTS {b['timeslot_count']} "
                f"!= {len(b['timeslots'])}")


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------

def parse_navig(path: str) -> dict:
    doc = {"file": os.path.abspath(path), "kind": "navigation",
           "header": {}, "base_navigations": [], "warnings": []}
    bna = None
    course = None
    # TACTCOM uses long keywords; v1/v2 use the short forms.
    alias = {"BASE_NAVIGATION": "BNA", "3D_POSITION": "3DP",
             "NAVIG_CORRIDOR": "NCO", "NAVIG_ROUTE": "NRO",
             "WAYPOINT": "WP"}
    for lineno, raw in enumerate(open(path, "rb").read().decode("latin-1").splitlines(), 1):
        toks = tokenize(raw)
        if not toks:
            continue
        kw = alias.get(toks[0], toks[0])
        if kw == "NUM_BASE_NAVIGATIONS":
            doc["header"][kw] = int(toks[1])
        elif kw == "BNA":
            bna = {"line": lineno, "type": toks[1], "base": num(toks[2]),
                   "values": nums(toks[3:]), "courses": []}
            doc["base_navigations"].append(bna)
            course = None
        elif kw == "3DP":
            if bna is not None:
                bna["position"] = nums(toks[1:])
        elif kw == "NCO":
            if bna is None:
                doc["warnings"].append(f"line {lineno}: NCO without BNA")
                continue
            course = {"line": lineno, "nco": nums(toks[1:]), "nro": None,
                      "waypoints": []}
            bna["courses"].append(course)
        elif kw == "NRO":
            if course is None:
                doc["warnings"].append(f"line {lineno}: NRO without NCO")
                continue
            course["nro"] = num(toks[1])
        elif kw == "WP":
            if course is None:
                doc["warnings"].append(f"line {lineno}: WP without NCO")
                continue
            course["waypoints"].append(
                {"line": lineno, "index": num(toks[1]), "x": num(toks[2]),
                 "y": num(toks[3]), "z": num(toks[4]),
                 "values": nums(toks[5:7]),
                 "action": toks[7] if len(toks) > 7 else None,
                 "rest": nums(toks[8:])})
        else:
            doc["warnings"].append(f"line {lineno}: unknown keyword {kw!r}")
    h = doc["header"]
    if "NUM_BASE_NAVIGATIONS" in h and h["NUM_BASE_NAVIGATIONS"] != len(doc["base_navigations"]):
        doc["warnings"].append(
            f"NUM_BASE_NAVIGATIONS {h['NUM_BASE_NAVIGATIONS']} "
            f"!= {len(doc['base_navigations'])}")
    for b in doc["base_navigations"]:
        for c in b["courses"]:
            if c["nro"] is not None and c["nro"] != len(c["waypoints"]):
                doc["warnings"].append(
                    f"BNA {b['line']}: NRO {c['nro']} != {len(c['waypoints'])}")
    return doc


# ---------------------------------------------------------------------------
# dispatch + CLI
# ---------------------------------------------------------------------------

def parse(path: str) -> dict:
    name = os.path.basename(path).upper()
    if name in ("CONFLICT.CG", "CAMPAIGN.CG"):
        return parse_conflict(path)
    if name == "MISSION.CFG":
        return parse_mission(path)
    if name == "NAVIG.NAV":
        return parse_navig(path)
    raise SystemExit(f"unknown campaign file {path}")


def summarize(doc: dict):
    print(f"{doc['kind']:10} {doc['file']}")
    print(f"  header: {doc['header']}")
    if doc["kind"] in ("conflict", "campaign"):
        print(f"  target areas: {len(doc['target_areas'])}")
        print(f"  mobiles:      {len(doc['mobiles'])}")
        print(f"  pilots:       {len(doc['pilots'])}")
        print(f"  allegiances:  {len(doc['allegiances'])}  "
              f"matrix rows: {len(doc['allegiance_matrix'])}")
        if doc["target_areas"]:
            a = doc["target_areas"][0]
            print(f"  first area:   {a['name']!r} {a['side']} value={a['value']} "
                  f"flag={a['flag']} cv={len(a['cv'])}")
        if doc["mobiles"]:
            m = doc["mobiles"][0]
            print(f"  first mobile: {m['kind']} {m['aircraft']} {m['side']} "
                  f"{m['name']!r} pilot={m['pilot']['name'] if m.get('pilot') else None}")
    elif doc["kind"] == "mission":
        print(f"  missions: {len(doc['missions'])}")
        total_wp = sum(len(r["waypoints"]) for m in doc["missions"] for r in m["routes"])
        total_pyl = sum(len(f["pylons"]) for m in doc["missions"] for f in m["flights"])
        total_an = 0
        for m in doc["missions"]:
            for t in m["targets"]:
                for container in [t] + t.get("areas", []):
                    for ap in container.get("attack_patterns", []):
                        for ar in ap["routes"]:
                            total_an += len(ar["nodes"])
        print(f"  waypoints: {total_wp}  pylons: {total_pyl}  attack nodes: {total_an}")
        print(f"  bases: {len(doc['bases'])}")
        if doc["missions"]:
            m = doc["missions"][0]
            print(f"  first mission: line {m['line']} {m['type']} {m['side']} "
                  f"{m['role']} groups={len(m['groups'])} routes={len(m['routes'])} "
                  f"targets={len(m['targets'])} flights={len(m['flights'])}")
    elif doc["kind"] == "navigation":
        print(f"  base navigations: {len(doc['base_navigations'])}")
        if doc["base_navigations"]:
            b = doc["base_navigations"][0]
            print(f"  first BNA: line {b['line']} {b['type']} base={b['base']} "
                  f"courses={len(b['courses'])}")
    for w in doc["warnings"][:20]:
        print(f"  warning: {w}")
    if len(doc["warnings"]) > 20:
        print(f"  ... {len(doc['warnings']) - 20} more warnings")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("analyze"); p.add_argument("file"); p.set_defaults(fn=cmd_analyze)
    p = sub.add_parser("dump"); p.add_argument("file"); p.add_argument("--out")
    p.set_defaults(fn=cmd_dump)
    p = sub.add_parser("validate"); p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_validate)
    args = ap.parse_args(argv)
    args.fn(args)
    return 0


def cmd_analyze(args):
    summarize(parse(args.file))


def cmd_dump(args):
    doc = parse(args.file)
    out = args.out or (os.path.splitext(args.file)[0] + ".json")
    with open(out, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"wrote {out}")


def cmd_validate(args):
    for p in args.files:
        doc = parse(p)
        print(f"{p}: {len(doc['warnings'])} warnings")
        for w in doc["warnings"][:10]:
            print(f"  {w}")


if __name__ == "__main__":
    sys.exit(main())
