# Todo

Remaining work, ordered by what unlocks the most. Items are removed as they
land; anything blocked is marked.

## 1. Supershape label table (`.ssd`)

The first `TARGPOS` run is preceded by a 4-byte **target-area header**:

```
uint8  class;      // tasking class: 0x31 '1' airfield, 0x49 'I' port,
                   // 0x00 early warning (mission code 7), 0x26 rig/POL,
                   // 0x13 bridge/tunnel, 0x1d town
uint8  pad;
uint16 count;      // element count written into the area record
```

Verified on `trond.ssd` (`31 00 1f 00`, 31 elements), `armydok.ssd`
(`49 00 15 00`), `early1.ssd` (`00 00 0d 00`), `rig_1.ssd` (`26 00 01 00`),
`bridge1.ssd` (`13 00 06 00`) and `v_suptwn.ssd` (`1d 00 12 00`). The class
selects the mission code through the same table the tasking uses (airfield ->
airfield denial, early warning -> SEAD, the rest -> interdiction); the `.trg`
number only selects the model. **The generator reads this header now.**

The installation models carry a 20-byte label table after their bytecode:

```
char name[8];      // "TARGPOS"
uint16 pad;
uint16 kind;       // 51 = target element, 0xFFFF = defence point
int32  x;
int16  y;
int16  z;
```

Verified against `trond.ssd`: entries 15–18 are exactly the four Vaernes
target elements from the capture, and entries 23–29 are the defence-ring
offsets that were previously unexplained (`190 682`, `233 -734`, …). This one
table unlocks:

- [x] **Defence-ring offsets** — the `0xFFFF` entries in order per slot, rotated
      by the area heading. Verified against the captured rings (`trond.ssd`,
      `airfld_1.ssd`); `--ssd-labels NAME` prints a model's table.
- [x] **`TARGET_AREA` sub-elements** — model entries with a valid element kind
      (DISPERSED excluded), rotated by the area heading, two to six per mission.
      The element *subset* is now chosen deterministically (name/coordinate
      based) so the shared RNG stream is not perturbed; the exact subset rule
      is still open.
- [x] **Strike flight size** — the strike flight is sized by the number of
      elements the target area exposes (2–6), as in the capture.
- [ ] **Low target-value component (982–1000)** — it is `1000 - damage`, and
      the damage is not drawn in the value loop. A fresh first-campaign
      capture shows class-dependent ranges: airfields 9–18, bridges 0–5,
      towns 0–4, early-warning 0–2, rigs/ports/dams/tunnels 0. REA mapped the
      chain: `0xd88b4` sets the round thousands, `0xca990` copies
      `area+0x32` into `base+0x23`, and `0xd8a64` copies it back. The fixed-
      clock A/B shows the low component comes from a later RNG pass: changing
      an area's element count changes its own and its neighbours' low digits
      while all thousands stay, and changing its input value changes nothing.
      Measured count dependence for Vaernes: 15 labels -> damage 0, 23 -> 5,
      31 -> 13, with the thousands digit fixed at 3 throughout. Damage grows
      with the trailing labels only, so it behaves like a count of damaged
      labels rather than a formula over the value. Next: trace
      `area+0x32`/`base+0x23` between `0xcad30` and `0xd8a64`, and compare the
      parser's label order with `--ssd-labels`.

## 1b. Ground order of battle

- [x] **Ground roster is regenerated, not carried.** A fresh campaign discards
      `CONFLICT.CG`'s ground mobiles and `0xbd96c` creates one group per
      defence site. Later turns carry the previous roster. With generated
      units the total is 2519, exactly the capture, and the type mix is 50%
      trucks with 50/30/20 SAM weights on each side.
- [x] **Group and unit counts.** `0xda678` counts the `0xFF`/`0xFE` site
      records; `0xda6c0` returns the class's units per group (3 for `1`, `2`,
      `H`, `I`; 2 for `V`, `0x0b`; otherwise `rng % 2 + 1`). Airfields
      therefore hold 8 × 3 = 24 units, towns 3 × 1..2 = 3/6, bridges
      4 × 1..2 = 4/8, tunnels and EWR sites 1 × 1..2.
- [x] **Type selection.** Per group one draw selects the type by `AX % 10`
      (west: Patriot <5, Rapier 5..7, Vulcan 8..9; east: SA-11, SA-6, ZSU);
      per unit one draw chooses SAM or `BEDFORD_1`.
- [x] **Zero-site classes.** 79, 159 and 207 have no defence sites and no
      ground force.
- [x] **Clock draws.** The first three draws set `WORLD_STATUS[3..5]`
      (`d1 % 3`, `d3 % 46`, `d2 % 360`); the fixed-clock capture's
      `0 0 0 2 16 336` is reproduced exactly.
- [x] **Missing supershapes.** The static town/tunnel models are not in either
      archive. A measured per-class offset table reproduces the captured town
      and bridge rings, rotated by heading.
- [x] **Ground RNG alignment (pre-ground draw phase).** `0xbd96c` is called
      twice (`0xbee2f`, `0xbf1e8`). The first roster is discarded; between the
      calls the side/victory evaluation consumes one draw per side (nine in
      the shipped campaign); the second roster is written. With the first pass
      in the stream the second pass starts at draw 4458 of the fixed-clock
      capture and reproduces **2519/2519 units** and **543/543 area
      compositions**. Set `OPENEF2000_DUMP_GROUND=1` to print the three RNG
      states.
- [x] **Ground edge cases.** Station 192 has two groups; stations 192, 193 and
      195 *draw* their units per group instead of fixing them at two. The
      discarded first pass keeps the older fixed-two shape so the measured
      second-pass start state stays at draw 4458; the authoritative second
      pass draws. Result: 2519/2519 units, 543/543 compositions, 476/476
      air-defence missions, and all seven unit totals exact.

## 2. Strike routes

- [x] **Corridor length and shape** — 0–10 intermediate fixes per leg, shared
      by every flight in a package, entry/egress corridors, per-package
      altitude 10/120, ingress at 5. Measured mean 13.10 against the capture's
      13.31 over 29 packages.
- [x] **Conditional refuelling** — only packages based where a tanker patrol
      flies and with a target beyond ~100 map units.
- [x] **Corridor source** — the captured intermediate fixes are exact
      `NAVIG.NAV` corridor routes: 571/598 (95.5%) match a navigation waypoint,
      with the outbound route's last point used as `INGRESS` and the egress
      route reversed. Format and examples are in `FILE_FORMATS.md` §F9 and
      `CAMPAIGN-GENERATOR.md` §5.3b.
- [x] **Corridor entry** — the navigation entry is the target's map cell:
      `(x/40) + 10*(9 - (y-1)/40)`. All 19 distinct captured pairs match.
- [x] **Corridor mechanism** — the outbound and egress routes are two uniform
      draws from that entry's route list, matching the capture's non-nearest,
      non-shortest choices.
- [ ] **Exact corridor parity** — the two draws fall at a different point in
      our RNG stream, so the chosen corridor matches only by chance (5/15
      outbound, 1/15 egress). Candidate set and geometry are exact. The
      selection rule itself is decoded: one draw indexes the route record's
      entry list (modulo the entry count), then one draw picks a point inside
      that entry (modulo its point count), once per chosen entry. The gap is
      the stream position, not the choice.

## 3. Package composition

- [ ] **Eligible area set for tasking** — the tasking driver is implemented
      literally (`V1_DISPATCH`: area walk, per-area quota, class from the model
      `.ssd` header, base reach/claim, active-slot gate, decoded request slot
      assembly and wreck test) but it still offers every enemy area, so the
      totals over-select on the later states (22/20/25/25 against the captures'
      28/16/15/17). The missing input is the list and order the phase layer
      hands to the driver. `target_count_near` / `special_target_count` are
      **not** the gate; they only decide how many middle slots the request
      carries. The claim chain is now decoded (capacity, free timetable rows,
      `claim_instances_ok` over actual ready mobiles, then step/drop); the
      port still lacks the ready-mobile and row checks, which is where the
      over-selection concentrates. Next: port `claim_instances_ok` and the
      per-base timetable rows into the dispatch walk, then compare the
      surviving area set.
- [x] **Strike request shape** — one strike slot per request, sized by
      `ship_selector_dispatch` (`clamp(live elements,2,4)` west, cap 6 east);
      the middle and escort slots reserve airframes at the claim but every
      captured strike mission flies exactly one FLIGHT.

- [x] **CAP per-airfield allocation** — quota from the highest airfield down,
      eight while four remain for each lower airfield. Exact on all four sides.
- [x] **Support basing** — tankers/AWACS/JSTARS launch from the airfields that
      hold those airframe types. All eight support bases match.
- [x] **Target lists** — per side, campaign order, correct target classes and a
      191-step reach limit. Airfield denial uses the first three enemy
      airfields; interdiction and SEAD use their own classes.
- [x] **Role-aware aircraft types** — interceptors, escorts and strike flights
      draw the appropriate type instead of the side's default fighter.
- [x] **Availability-based extra flights** — wild-weasel/escort/SEAD elements
      are only added when the airfield still holds the aircraft.
- [x] **Target-to-airfield pairing** — airfield denial uses the first three
      enemy airfields in campaign order, one per block of three packages, with
      a previous-target fallback when the block target is beyond 150 units
      (Chebyshev). The captured NATO block (Rygge 3 Vaernes, Rygge 2 +
      Gardemoen 1 Orland, Molde 3 Bodo) now matches exactly. The Russian side
      emits one extra Kristiansand package because its package count differs.
- [x] **Initial front** — a fresh campaign flips exactly 35 NATO areas to
      Russian: the NATO areas within a 120-unit Chebyshev square of Russian
      territory, evaluated against the original sides. The set is 35/35 on
      both fixed-clock captures.
- [ ] **Packages per base** — with the front and target blocks in place, the
      total flight count matches the capture exactly (263/263), but packages
      are grouped differently. Russian AF_KILL is 2 packages at Orland plus 3
      at Vaernes in the capture, versus 6 at Orland here; NATO AF_KILL is 5 +
      1 versus 6 + 0; AIR_DEFENSE counts are NATO 64/73 and Russian 174/156.
      The capture flies all five Russian AF_KILL packages on SU35 and leaves
      Orland's SU25s untouched, while ours falls through to SU25 after a few
      packages. REA decoded the quota chain:
      * `0xccdcc` computes the package count as `available / divisor`, where
        the divisor is 2, 1, 4 or 6 selected by `base+0x4e`; the result is
        divided again by 8 or 4 and clamped to 0..4 (or 0..8), with a special
        case forcing 2 packages when the class byte is zero and the count
        exceeds 3;
      * `0xcc8bc` defines `available` as the sum over up to eight type slots
        of `[base+0x33][type] - [base+0x37][type]` (capacity minus already
        used), with the type list from `0x109d44` terminated by `'%'` — not
        the base's total airframes;
      * `0xbe280` sets `base+0x4e` from the site class byte (`site+0x2e`),
        with a special '1' case that becomes 2 when another matching area
        exists and 1 otherwise; `0xca990` initialises it to 2.
      `0x109d44` builds the eligible-type list for the role: a switch on the
      base class returns up to eight aircraft type ids terminated by `'%'`
      (0x25), e.g. `6,3,%...` for one role and `0x0d,0x0c,%...` for another.
      Measurement (`OPENEF2000_DUMP_QUOTA=1`) at strike-planning time: both
      Orland and Vaernes have 38 unused eligible airframes after CAP, so the
      formula gives 2/2, while the capture needs 2/3. Orland matches exactly;
      Vaernes needs either 48+ available with the /16 mode or ~72 with the /24
      mode. The serialized roster is not the explanation: at both bases the
      capture and our output agree exactly on every OK/RESERVED aircraft
      (Vaernes 36 SU35 + 12 SU34 + TU16/IL78M OK, the rest reserved; Orland
      36 SU35 + 12 SU25 OK). So the difference is in the two internal
      capacity arrays (`base+0x33`/`+0x37`), not in which aircraft are based.
      The site class byte `+0x2e` is parsed from the binary target block, not
      `CONFLICT.CG` text, so it still needs a format reader. Every airfield
      holds exactly 49 OK aircraft, so *total* capacity cannot explain the
      package counts (Rygge 5, Gardemoen 1, Molde 3, Vaernes 3, Orland 2).
      The quota must sum a per-base subset of types; the Russian /16 fit
      (48 -> 3, 36 -> 2) is only valid once that subset is known. The decisive
      input is the eligibility list. The type ids are now mapped (see
      FILE_FORMATS §F11: 0 EFA, 3 F16, 6 JAS39, 11 SU35, 13 MIG27, 17 F111R,
      18 TORNADO, 21 SU34, 23 SU25, ...). `0x109d44` selects the list from two
      bytes (a class 0..5 and a mission code), e.g. `{6,3}`, `{13,12}`,
      `{3,5,9,17}`, `{0,1,17,17}`, `{12,11,17,17}`. The selector bytes are now
      identified: `0xcc8bc` is called with mission code `DL=3` and side byte
      `base+0xb`. The Russian list for that code is SU35, SU33, SU27, TU26,
      SU34, MIG27, MIG29, MIG21 — SU25 is absent, so Orland's SU25s do not
      count and 36 -> 2 while Vaernes 48 -> 3 under /16, exactly the capture.
      The NATO list is F14, F22, F18, SEA_HARRIER, F15, F16, F18, EFA; Rygge
      still needs five packages from 49 aircraft, so its divisor differs from
      /16. The mode is not in the target table: `--did-write 57` shows the
      binary SSNAME block is plain tab-separated text with no extra fields, so
      `+0x2e`/`+0x4e` do not come from SSNAME. The parser region around
      `0x1fc90` belongs to `NUM_ALLEGIANCES`: it reads nine shorts into
      `+0x1c..+0x2c` and three bytes into `+0x2e..+0x30` per allegiance row,
      then fills 100-byte side tables. `0xbe280` looks a record up by its side
      byte with `0xda0ec` and takes `+0x2e` from it. The six rows all carry 2
      in their last three values, so the allegiance mode is 2 (divide by 4,
      then by 4 again) — the /16 fit above. The special case applies when the
      record's `+0x2e` is 2 **and** the site class byte `base+0xc` is `'1'`:
      then the code searches for another matching area and installs 1 (none
      found) or 2. Since airfields and ports carry class `'1'`, their mode is
      the special 1/2 rather than the plain allegiance 2. The remaining NATO
      gap is therefore not a different allegiance row; it is this special
      case plus the exact availability sum. Next: instrument `available` for
      Rygge/Gardemoen with the special mode 1 (= `/4`) and check whether the
      49-airframe cap (`base+0x32 < 0x31`) leaves enough unused EFA to reach
      5.

## 4. GUI

- [x] **Campaign mission list** — flying missions of the selected side, in file
      order, labelled role + target; scrolls to and highlights the selection.
- [x] **Mission overview** — location, target element, weapon, base, diversion,
      role and flight counts filled from the selected sortie.
- [x] **Debrief window** — target damage from the live campaign state, status,
      aircraft type and the selected pilot row. Enemy kills, additional targets
      and the overall rating stay zero until the flight simulation exists.
- [x] **Briefing time** — taken from the sortie's earliest `TAKE_OFF`
      `TIMESLOT`, with the campaign clock as the fallback for on-demand
      intercepts.
- [x] **Quick Combat Summary** — the level table (`cfg\arcroo/arcpro/arctop.txt`)
      names a `.brf` briefing per level; the panel now shows it, wraps it, and
      follows both the level and the difficulty selection. Pro and level 01
      open selected, as shipped.
- [x] **Difficulty and mission selection** — icon templates now inherit the
      bevel, `esg` group and verbs from the previous icon, so Rookie/Pro/Topgun
      and levels 02..12 are drawn and clickable like 01.
- [x] **Hi-score panel** — raised by the arcade startup routine (now run on
      every screen entry) and read from `HISCORES.DAT`.
- [x] **Simulator mission list** — `simul` fills its twenty template rows
      from the type table (`cfg\free.txt`, `basic.txt`, `weapon.txt`,
      `air2air.txt`, `air2grnd.txt`, `advanced.txt`), hides unused rows, and
      shows the selected mission's `.brf` briefing in Mission Details through
      `onopenCurrentMission`.
- [ ] **Simulator launch** — Parameters Accept records `mission_accepted` and
      the choices, but no flight is started. Needs a mission loader for the
      selected `.cfg` and the chosen time/weather/difficulty.
- [ ] **List scrollbar** — the overflow scroll works with the wheel but the
      list has no visible thumb, because the `.gui` file does not declare
      `yscroll`. Confirm from a runtime capture whether the original draws
      one.

### Reproducible capture harness

- [x] **Fixed clock** — `tools/fixedclock` pins DOS `INT 21h` date/time, so
      two original-generator runs with the same input are byte-identical and
      an A/B change produces only the diff it should. Replay of the fixed-seed
      capture now consumes the three clock draws itself, so the value pass
      matches at offset 0.
- [ ] **A/B matrix** — use the harness for the value damage, target-to-
      airfield pairing, element shuffle and strike wave times; each needs one
      input change and one capture.

## 5. Campaign manager

- [x] **Sortie recovery condition** — the Strategy Guide states that landing
      on an allied base and coming to a complete stop with wheel brakes on and
      engines off rearms and refuels the aircraft, so the sortie does not end
      there; shutting down at an enemy base ends the mission automatically.
      Ending without landing costs 10 % score, ejecting 10 %, killed 20 %.
      Quick Combat ends on its mission clock or end-of-mission menu. This
      explains the observed "landed but the mission did not finish" case.
- [ ] **Campaign debrief trigger** — confirm from a runtime capture whether the
      debrief opens on shutdown at the home base only or at any allied base.
      The flight loop must then model "recovered at home", "rearmed at an
      allied base", "diverted" and "lost" separately.

- [ ] Victory/defeat target-count branch (the class sets are not decoded yet).
- [ ] Attrition and production between turns. **Blocked on an oracle**: the
      original author describes a heuristic, state-driven system; our captures
      show ~1.5 % of units changing side/type per turn. Needs a fixed-seed
      runtime trace before it can be reproduced rather than guessed.

## 6. Cosmetic / smaller

- [ ] **Widget shading and font** — the original fills panels with a dithered
      grey gradient and draws text with its own bitmap font; the reconstruction
      uses flat `gui.col` fills and a host TTF. Compared side by side with a
      DOSBox-X capture via `scripts/gui-compare.sh`; see the deviation table in
      `docs/ENGINE-NOTES.md`. Reproducing it needs the original drawing rules
      or the shade/fade table, not a different palette.
- [x] **Timetable structure** — one row per flight inside the eight-hour turn,
      flight index in the final field, support/kill packages at the top, CAP
      waves ~252 minutes apart, convoys on a 45-minute cadence, chronological
      per base. Measured 455 rows against the capture's 453.
- [ ] **Exact strike wave times** — the original launches strike packages from
      about 02:04 while CAP is still airborne; the queue-based planner starts
      them at 04:16. The wave planner rules are not decoded yet.
- [x] **Escort flight sizes** — escorts take the remaining airframes at their
      airfield, 1–4 ships; support escorts stay at four. The captured 18×4,
      2×2, 2×1, 1×3 mix is now representable. Which packages receive an escort
      is still approximate.
- [x] **Refuel fix** — the strike `REFUEL` waypoint follows the tanker orbit's
      far station, recorded per airfield when the tanker patrol is emitted and
      patched into the strike route afterwards. Refuelling is now limited to
      the six tanker airfields; offsets are within ~8 cells of the capture.
      The exact tanker orbit geometry is still approximate.
