# Roadmap

Ordered work for the faithful EF2000 engine. Each item has an acceptance
criterion measured against the fixed-clock capture
(`re/out/evidence/campaign-captures/fixedclock-1`) or a second captured run.
Items are executed in order; anything blocked records the blocking evidence.

## Phase A — Tasking parity

Goal: the generated `MISSION.CFG` tasking set matches the capture mission for
mission: ids, bases, targets, package counts, flights, corridors and times.

### A1. Packages per base (quota chain)

Replace the hardcoded strike role counts with the original rule:
`0xcc8bc` eligible-airframe sum, `0xccdcc` divisor from `base+0x4e`,
`0x109d44` role/side type list, and the clamp/branch rules.

- Acceptance: NATO `AF_KILL` 9 (Rygge 5, Gardemoen 1, Molde 3), NATO
  `INTERD` 9, Russian `AF_KILL` 5, Russian `INTERD` 1, `SEAD` 2; ids
  689–714 exact; 263 flights.
- Blockers to resolve: the per-base eligible subset for NATO and the
  allegiance mode byte `+0x2e`.

### A2. Corridor draw order

With A1 exact, locate the first strike corridor draw and align the number of
preceding tasking draws (CAP boxes, support patrols, package setup). Check the
custom-RNG half (`AX`) and modulus base used by the corridor pick.

- Acceptance: outbound and egress corridor identity at or near 100% for the
  captured packages (currently 2/26 outbound, 0/26 egress).

### A3. Patrol and CAP box geometry

Match `0xc6c50`/`0xc45cc`: orbit centre, `%30+20` offsets, loop point and the
per-waypoint fields.

- Acceptance: captured CAP and support waypoint sequences reproduced.

### A4. Timetable residual

After A1–A3, re-measure `TIMESLOT` rows (currently 455 vs 450) and the two
CAP landings that depend on basing.

- Acceptance: 450 rows; all CAP takeoffs and landings exact.

## Phase B — Turn machinery

### B1. Attrition and production between turns

Needs a runtime oracle (two consecutive captured turns) to separate the
damage/repair passes from the tasking stream.

### B2. Victory/defeat target-class sets

Decode which target classes count toward each victory condition.

### B3. Low target-value damage component (982–1000)

Trace `area+0x32`/`base+0x23` through the label pass; the damage grows with
the trailing label count.

## Phase C — Engine

### C1. Flight simulation

Aircraft, weapons, sensors, AI and the mission runtime against the captured
mission files.

### C2. GUI fidelity

Remaining shading, bitmap-font and animation approximations, compared against
DOSBox-X captures.

## Rules

- Faithful engine first; the fictional game reuses the mechanics afterwards.
- Every parity claim is measured against a capture.
- No original assets and no decompiled code in the repository.
- Update `WORKPLAN.md` as items land; keep this roadmap for the long arc.
