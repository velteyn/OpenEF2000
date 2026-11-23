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

Decoded after the first probe (REA, `0xcc6ac`/`0xcc84c`):

- Strike tasking iterates **target areas**, per side, in campaign order.
- For each target: `slot = 0xcc4c0(target class)` and
  `mission = 0x108ef0(target class)`; the target class `'1'` is the only
  AF_KILL producer, ports/chokes/oil/political classes produce INTERD, and
  radar classes produce SEAD.
- The package count is `side->quota[slot]`, a 24-entry int16 table on the
  allegiance record (`+0x18`). The table is **in `CONFLICT.CG`**, in the
  "Allegiance Arrays" rows: `side, 18 matrix values, 24 quotas, 9 shorts,
  3 bytes`. In the shipped scenario NATO and Russian `quota[0] = 3`; every
  other slot and every other side is 1. This alone gives NATO AF_KILL
  3 airfields × 3 = 9 and Russian AF_KILL 2 × 3 = 6 attempts.
- Each attempt creates at most one package; a failed attempt still consumes
  the quota slot, which is why Russian AF_KILL is 5 (6 attempts, one base
  failure).
- The base is a **first-fit scan** of the friendly airfield list: type `'1'`,
  more than four aircraft groups, friendly, not on the target's own
  coordinates, within the Euclidean distance window (west 100/145, east
  120/200, extended when the base hosts a refueller patrol), and with the
  aircraft/time-slot stock to fly the package. Nothing assigns a fixed
  number of packages to a base.

Implementation next: build a `(base, target)` plan per side/role from this
loop, then emit the strike missions from that plan instead of the hardcoded
`kRoles` counts.

Experiment (reverted): emitting strikes from a `(base, target)` plan with the
real quota table but the current 191-reach target lists overproduces badly —
NATO INTERD 14 targets, Russian INTERD 39, NATO AF_KILL 6 at Rygge. The missing
filter is `0xcc688` → `0xca2e0`/`0xcc650`, which decides whether a target still
has worthwhile elements before the quota loop. The next probe is those three
functions; the 191 rule is only a rough stand-in.

Architectural dependency: the base split needs the timetable **before**
tasking. `cb5f0` reserves time-slot rows while it tests a base, so Rygge stops
after five packages and the sixth Orland attempt falls through to Gardemoen.
Our generator currently builds `TIMESLOT` rows after tasking. A1 therefore
also moves the per-base skeleton and reservation helpers ahead of the air
tasking, or exposes an equivalent slot-stock query to the base scan.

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
