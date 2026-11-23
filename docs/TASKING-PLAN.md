# Tasking parity plan

Execution checklist for the campaign-generator endgame. `ROADMAP.md` covers
the product arc; this file covers the generator work, in order, with
capture-measured acceptance criteria.

Reference capture: `re/out/evidence/campaign-captures/fixedclock-1`
(seed `829929601`, difficulty 6, header `0 0 0 2 16 336`).

## A. Tasking parity

### A1. Packages per base (quota chain) — active

Replace the hardcoded strike role counts with the original rule:

- `0xcc8bc` — eligible-airframe sum over the role/side type list;
- `0x109d44` — type list selected by mission code `DL=3` and side byte;
- `0xccdcc` — package count `available / divisor`, divisor from
  `base+0x4e` (2, 1, 4 or 6), then the /8 or /4 clamp and branch rules;
- `0xbe280` — sets `base+0x4e` from the allegiance/site class byte `+0x2e`.

Acceptance: NATO `AF_KILL` 9 (Rygge 5, Gardemoen 1, Molde 3), NATO
`INTERD` 9, Russian `AF_KILL` 5, Russian `INTERD` 1, `SEAD` 2; ids 689–714
exact; 263 flights.

Known blockers: the per-base eligible subset for NATO and the allegiance mode
byte `+0x2e`.

Evidence gathered (fixed-clock capture):

| NATO base | OK airframes | Captured `AF_KILL` packages |
|---|---|---|
| Rygge (118,42) | EFA 38, TORNADO 10 | 5 |
| Gardemoen (118,67) | EFA 38, F117A 10 | 1 |
| Molde (66,134) | EFA 12, F22 12, HARRIER 12, F111R 12 | 3 |

The targets form three-package blocks (Vaernes 3, Orland 3, Bodo 3); Rygge
takes Vaernes 3 + Orland 2, Gardemoen takes Orland 1, Molde takes Bodo 3. So
the base quotas are 5 / 1 / 3, not a flat `/16` of the eligible sum: Rygge and
Gardemoen both hold 38 EFA, so a type-sum rule cannot separate them. The next
probe is the other strike scheduler `0xcc6ac`/`0xcc4c0`; `0x109d44` with class
0 and mission code 3 returns the eight-type list `{1,5,4,8,2,3,4,0}` (the
documented F14/F22/F18/SEA_HARRIER/F15/F16/F18/EFA list), which is the right
eligible set but not the whole quota story.

### A2. Corridor draw order

With A1 exact, locate the first strike corridor draw and align the number of
preceding tasking draws (CAP boxes, support patrols, package setup). Check
whether the pick uses the custom RNG's `AX` word and which modulus base.

Measure with `scripts/corridor-compare.py CAPTURE GENERATED --data DIR`, which
maps each package's outbound and egress fixes back to a NAVIG.NAV route index.
Current: **5/21 outbound, 6/21 egress** exact.

Acceptance: outbound and egress corridor identity at or near 100% for the
captured packages.

### A3. Patrol and CAP box geometry

Match `0xc6c50`/`0xc45cc`: orbit centre, `%30+20` offsets, loop point and the
per-waypoint fields.

Acceptance: captured CAP and support waypoint sequences reproduced.

### A4. Timetable residual

After A1–A3, re-measure `TIMESLOT` rows (currently 455 vs 450) and the two
CAP landings that depend on basing.

Acceptance: 450 rows; all CAP takeoffs and landings exact.

## B. Turn machinery

- B1. Attrition and production between turns (needs a two-turn runtime
  oracle).
- B2. Victory/defeat target-class sets.
- B3. Low target-value damage component (982–1000); trace `area+0x32` /
  `base+0x23`.

## C. Engine

- C1. Flight simulation: aircraft, weapons, sensors, AI, mission runtime.
- C2. GUI fidelity against DOSBox-X captures.

## Rules

- Faithful engine first; the fictional game follows.
- Every claim is measured against a capture.
- No original assets or decompiled code in the repository.
- Update `WORKPLAN.md` as items land.
