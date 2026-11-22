# Work plan

Working checklist for the current campaign-generator push. `TODO.md` tracks
long-term gaps; this file is updated as each step lands, in the spirit of the
`todowrite` task list that OpenCode v2 removed.

## Current focus — `TIMESLOT` / `TAKE_OFF` schedule

- [x] Measure the gap: the capture uses a real `day hour minute` schedule
      (CAP 252 min, strike 108–126 min, sorties 2 min apart); the generator
      currently writes `hour = mission index` and caps everything at 8 hours.
- [x] Parse all 450 captured `TIMESLOT` rows by mission, base and role
      (the 527 line count includes 77 `NUM_TIMESLOTS` headers).
- [x] Decode the per-base 9-byte row format and the timetable skeleton
      (`0xca990`), the writer (`0xc0b44`) and the reservation helpers
      (`0xc2a80`, `0xc2aac`, `0xc34f0`).
- [x] Derive the reservation order per role and base: sea convoys, INTC,
      AWACS, CAP, then the remaining support and strike packages (the global
      mission creation order).
- [x] Confirm the per-base slot spacing (15-minute port berths, 2-minute
      rows on ordinary airfields, 1-minute rows at Andoya and Vaernes) and the
      takeoff/landing pairing.
- [x] Decode the slot search (`0xc34c8`) and the CAP preferred-time
      constants and RNG jitter (`0xc3bd4`); `0xc45cc` is the patrol-role
      helper, not the strike formula.
- [x] Implement the per-base timetable and reservation: fixed row arrays, the
      8-hour window, CAP alternating waves, takeoff/landing rows reserved and
      overflowing landings overwriting the last row.
- [x] CAP parity: **162/162 takeoffs at the exact captured minute**, 103/103
      captured landing minutes reproduced (two bases swap a landing because
      CAP basing still differs), 461 rows against 450.
- [ ] Decode the strike target-arrival preferred time (strike preferred times
      still use a wrapped wave offset).
- [x] Determine the timetable window: it is always eight hours, starting at
      the campaign clock hour/minute and wrapping the hour at 24 without
      advancing the day byte.
- [x] Implement the scheduler in `src/campaigngen.cpp`.

## Tasking order and the RNG stream

- [x] Decode the captured mission creation order: INTC (base order), AWACS,
      CAP (base order), refueller patrol, JSTARS, the kill packages, then
      side-major AF_KILL/INTERD and SEAD.
- [x] Create INTC and CAP from merged, base-index-sorted plans; run the
      remaining roles in the captured block order. Mission ids now match the
      capture up to a constant `+3` (the air-defence surplus) through the
      support blocks.
- [ ] Fix the last three air-defence missions (479 vs 476). They trace to the
      ground type draws at class 63 (EWR), stations 192/194/195 and one
      class-101 town, which still differ while unit totals match. This is the
      remaining key to id alignment.
- [ ] Align the per-mission RNG draws (CAP boxes, corridors, route jitter) so
      the corridor choice, not just the mission order, matches. The capture's
      corridor choice is a uniform draw pair; ours sits at a different stream
      position because these formulas still differ.

## Parked

- [ ] Ground edge cases: class 63 (EWR, 29/31), stations 192/194/195 and one
      class-101 town.
- [ ] Plane mission counts: `AF_KILL`/`INTERD` 229 vs 226.
- [ ] Exact corridor identity (RNG stream position).
- [ ] Low target-value component (982–1000).
- [ ] Victory/defeat target-class sets.
- [ ] Attrition/production between turns.
