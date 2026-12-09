# Work plan

Working checklist for the current campaign-generator push. `TODO.md` tracks
long-term gaps; this file is updated as each step lands, in the spirit of the
`todowrite` task list that OpenCode v2 removed.

## Current focus — tasking driver port

- [x] Port `dispatch_target_tasking` literally behind `V1_DISPATCH`: area walk
      in state order, hostile-owner test (strictly negative allegiance),
      accept gate, per-area quota (3 airfields / 1 other), mission code from
      the class, base scan with reach/tanker band and the claim.
- [x] Read the tasking class from the model `.ssd` target-area header (the
      four bytes before `TARGPOS`) instead of approximating it by type; this
      also fixed neutrals being treated as hostile.
- [x] Apply the active-base gate (`base+0x50`, live slot elements).
- [x] Fix the wreck test (`target_wrecked`, `0xba800`): the `'I'` branch
      divides by the whole element list, every element needs a nonzero
      strength, and only the listed classes are judged. The port had been
      marking every dock wrecked, which silently removed all NATO port
      targets.
- [x] Decode the request slot assembly and the runtime difficulty byte; the
      strike size is `clamp(live,2,4)` west / cap 6 east, and every captured
      strike mission flies one FLIGHT.
- [x] Decode the strike type patterns statically (`0xf9494`/`0xf9148`) and
      port the role-2 tables per mission code; the capture's EFA -> F117A
      (interdiction) and EFA -> TORNADO / HARRIER_GR6 (airfield) progression
      follows them exactly.
- [ ] Identify the **eligible area set** the phases pass to the driver. The
      driver still walks every enemy area and over-selects; `target_count_near`
      / `special_target_count` only size the middle slot, so the next target is
      the phase layer (`campaign_tasking_phases` -> `task_phase_1/2/19`,
      `task_origins_per_side`, `strike_tasking`).
- [ ] Delete the fitted role table once the driver reproduces the reference
      from real inputs.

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
      capture **exactly** through the support blocks (489–688) and the first
      airfield-denial block.
- [x] Fix the air-defence surplus (479 vs 476). Stations 192/193/195 draw
      their unit count and station 192 has two groups; the second roster now
      gives 2519/2519 units and 543/543 compositions.
- [ ] Align the per-mission RNG draws (CAP boxes, corridors, route jitter) so
      the corridor choice, not just the mission order, matches. Some captured
      corridors now match exactly (e.g. package 693's outbound leg), but the
      draw position still slips within the strike blocks.

## Parked

- [ ] Ground edge cases: class 63 (EWR, 29/31), stations 192/194/195 and one
      class-101 town.
- [ ] Plane mission counts: `AF_KILL`/`INTERD` 229 vs 226.
- [ ] Exact corridor identity (RNG stream position).
- [ ] Low target-value component (982–1000).
- [ ] Victory/defeat target-class sets.
- [ ] Attrition/production between turns.
