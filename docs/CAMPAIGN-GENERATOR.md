# EF2000 campaign generator — reverse-engineered specification

This document describes how the shipped EF2000 v2.0 executable turns the
static scenario (`CONFLICT.CG`) and a saved campaign (`CAMPAIGN.CG`) into a
new campaign: the regenerated `CAMPAIGN.CG` and the mission set
`MISSION.CFG`. It is a factual specification derived from two evidence
sources:

* **Runtime capture.** The original game was run under DOSBox-X with the
  in-process control server; a new campaign was started from the Campaign
  Level dialog and the generated files were captured. Four generations were
  compared.
* **Static analysis.** The shipped executable was reconstructed and analysed
  with Ghidra. Function addresses below refer to that reconstructed image
  (image base `0x10000`). The code is not reproduced here; only the observed
  structure and rules are recorded.

  **Address caveat.** The numbers were taken from the v2.0 build. The capture
  and the current work use the older DOS build, whose addresses differ
  throughout; the *rules* are shared and are the specification, the numeric
  addresses are not portable between builds. Where a rule was re-verified on
  the DOS build, the text says so.

No claim in this document is based on a filename or a string alone. Items
marked *inferred* still need a second evidence source.

## 1. Files

| File | Role in generation |
|---|---|
| `CONFLICT.CG` | Static scenario: target areas, mobiles, pilots, allegiances. **Never modified.** |
| `CAMPAIGN.CG` | Live campaign state. **Rewritten** by the generator. Also the source of the previous state. |
| `MISSION.CFG` | Generated mission/tasking set. **Rewritten.** |
| `NAVIG.NAV` | Base navigation. **Not modified** by generation. |

Observed: after generation, `CONFLICT.CG` and `NAVIG.NAV` are byte-identical
to their pre-run copies; only `CAMPAIGN.CG` and `MISSION.CFG` change.

## 2. Entry point and top-level flow

The generator is built into the game executable and runs synchronously after
**Accept** on the Campaign Level dialog. The UI shows a small
`Generating Campaign...` panel until the files are written.

Reference functions (v2 image):

| Address | Role |
|---|---|
| `0x1b2a8` | Campaign-level Accept path; calls the generator |
| `0xbec20` | Campaign generation orchestrator |
| `0xbe0e0` | Advance campaign clock by 8 hours |
| `0xca100` | Mission-package size policy |
| `0x10756c` | Add virtual bases/ports from the embedded base table |
| `0xca990` | Add a virtual port from a mobile/target record |
| `0xda738` | Air-defence (SAM/AAA/EWR) mission loop |
| `0xdabd0` | Build one air-defence mission |
| `0xcad30` | Mobile/tasking list setup |
| `0xcbf44` | Pilot assignment |
| `0xd8a64` | Link sites/mobiles to target areas and set target values |
| `0xd88b4` | Randomise target values and map-cell indices |
| `0xc0d28` | Write `CAMPAIGN.CG` |
| `0xc0e0c` | Write `MISSION.CFG` |
| `0xb2467` | Custom random-number generator |
| `0xb2498` | Seed the custom RNG |

Generation follows these phases:

1. **Reset / load.** Clear the live campaign state, load the scenario and the
   previous campaign, and initialise the world clock.
2. **Side and theatre setup.** Choose the active sides and the theatre state;
   the campaign clock (day, 8-hour slot, minute) is part of the state.
3. **Base and port construction.** Create the fixed set of airfields and ports,
   count the mobiles assigned to each, and build their 24-hour timeslot
   schedules.
4. **Ground order of battle.** On a fresh campaign, replace the scenario's
   ground units with one group per defence site, drawing each unit's type from
   the side's anti-air mix (section 8.3a).
5. **Air-defence tasking.** For each target area with an air-defence site
   list, allocate sites and build `GBASED` / `AIR_DEFENSE` missions.
6. **Strike, patrol and ship tasking.** Build `PLANE` and `SHIP` missions and
   their `FLIGHT`/`PYLON`/route records.
7. **Pilot assignment.** Attach pilots to flights.
8. **Linking and validation.** Match sites to target areas, set target
   values, drop invalid or unassigned records, and enforce the victory/defeat
   checks.
9. **Write.** Rewrite `CAMPAIGN.CG` and `MISSION.CFG`.

The UI wrapper (`0x1b2a8`) also performs the post-generation screen setup, so
a failed generation leaves the campaign screen open rather than launching a
mission.

## 3. Inputs and parameters

### 3.1 Campaign Level dialog

The dialog has ten difficulty rows (0 = Rookie … 6 = Pro … 9 = TopGun), an
**Influence Campaign?** Yes/No pair, and **Accept**. The dialog's values are
kept in runtime globals and are written to the campaign file:

* `DIFFICULTY` — one byte, 0..9, read from the difficulty global.
* `PERFORMANCE` — two values: an influence/performance flag and a rating
  (observed `1 50`).

Observed: editing `DIFFICULTY` in `CAMPAIGN.CG` alone does **not** change the
generated difficulty; the dialog's runtime value wins and is written back
(e.g. an input file set to 0 regenerated as 6). The save file is an output of
the setting, not its source.

The tasking code does not read the file's `DIFFICULTY` line. It compares a
**runtime difficulty global**. Below 5 the western side draws a coin for the
escort group; above 4 the claim refuses to step down a western strike or
escort slot. The global's image initialiser is 2, and a settings-apply routine
can copy it from the scenario-settings record (byte +2 of the packed value); a
live run read 2 at every claim call while the save said 6. The file value is
the dialog's saved setting, not the tasking input.

*Inferred:* the difficulty also scales mission-package sizes; the exact
mapping from the 0..9 dialog value to the tasking thresholds is not pinned
down. The phase-selection branch is **not** a day parity: it compares the
tasking phase counter (CAP when its high word is under four or even, ferry
otherwise).

### 3.2 World clock

`WORLD_STATUS` is a packed campaign clock. In file order:

* `day` (starts at 0, displayed as day + 1),
* `hour` — the 8-hour slot, 0 / 8 / 16,
* `minute`,
* three trailing words (the last two carry the generator's RNG state).

The advance routine (`0xbe0e0`) adds 8 to the hour; past 16 it wraps to 0 and
increments the day, and the minute is cleared. Implemented as
`advance_campaign_clock` and exposed as `--campaign-advance N`; the clock is
carried forward from the previous campaign rather than reset. The clock feeds:

* the time-slot schedules of every base,
* the mission-package policy,
* the `WORLD_STATUS` header in both output files.

### 3.3 Randomness

The generator uses a **custom 32-bit additive generator**, not the C library
`rand()`:

* state lives at `0xb2458` (two 16-bit halves), default `0x31415926`;
* each draw computes `high' = high + low`, then
  `low' = low + high'` with carry; a zero state is reset to `0x31415926`;
* the returned value is the new 32-bit state;
* the seeding routine (`0xb2498`) writes a 32-bit seed; the startup path
  reads the **DOS date/time** via `INT 21h` and seeds with it
  (`0x13aa0` → `0xb2428` → `0xffe6d`/`0xfff30`).

Consequences, confirmed by the runtime runs:

* each **game launch** has a different sequence, so two generations from the
  same files produce different mission counts and target values;
* within one launch the generator is deterministic: the same state and the
  same input files reproduce the same output;
* a reset path in the GUI/engine sets the state back to `0x31415926`, but the
  generation path does not reseed.

The random generator is used for target values, site placement and the
air-defence tasking. It does not change the fixed base table or the total
aircraft pool.

## 4. Deterministic backbone

Across all captured runs these are identical (or fixed up to the value field):

| Item | Value |
|---|---|
| Bases | **77**, fixed names, sides and types |
| Base mix | NATO 5 airfields + 10 ports; Russian 15 + 21; Finnish 3 + 8; Swedish 4 + 4; Baltic 1 + 6 |
| Aircraft total | **611** airframes |
| Aircraft mix | Su-35 291, EFA 106, JAS-39 54, F/A-18 54, Su-27 18, Su-33 14, F-22 12, Harrier 12, plus smaller types |
| Fixed roles | CAP 162, INTC 26, SEA_SUPPLY 13, REFUELLER_PATROL 6, AWACS_PATROL 2 |
| Target areas in `CAMPAIGN.CG` | **543**, same names and order every run |
| Scenario mobiles | **6458**: 3566 air (`PL`, 42 side/position groups), 2502 ground (`GB`, 500 groups of 24), 390 naval (`SH`, 6 groups) |
| Pilots | **6458**, one per mobile, carrying the mobile's `3DP` position |
| `CONFLICT.CG` / `NAVIG.NAV` | byte-identical after generation |

The 68 named bases take their **positions from the mobile pilots' `3DP`**
records; the names and order come from the `SSNAME` list. A second, embedded
table supplies the nine **virtual ports** (Gdansk, Sassnitz, Karlshamn,
Helsingor, Muros, Inverness, Baltiysk, nayyanmar, Archangelsk). Each base also
gets:

* per-class mobile counts (air, ground, ship),
* a 9-byte timeslot array,
* timeslots spaced `480 / count` minutes apart and wrapped over 24 hours.

The aircraft pool and its role totals are fixed; the generator distributes
that pool over flights and bases, so individual `FLIGHT` records and roles
vary while the totals do not.

## 5. Randomised layer

### 5.1 Target values

The value draw is **exactly recoverable**. The generator seeds its custom RNG
with the Unix timestamp of the DOS clock (`0xb2428` converts the `INT 21h`
date/time through `mktime`), and it writes that same value into the file
header. Feeding a captured file's timestamp back as the seed therefore
reproduces its draw sequence.

Rules:

* Only **airfields and ports** are valued. Every other installation consumes
  no random number.
* One draw per valued area, in output order.
* The **upper half** of the state selects the thousands digit:
  `thousands = ((state >> 16) % 5) * 1000`.
* The value is `thousands + site`, where `site` is the installation's worth,
  1000 when intact. A damaged installation rolls the value back into the
  previous thousand (982 gives 4982, not 5982).
* Rigs (type 79) and supply towns (159) are never valued; they stay at 1000.

Before the value pass a fresh campaign consumes **three clock draws**
(`0xbe068`): `WORLD_STATUS[3] = d1 % 3`, `[4] = d3 % 46`, `[5] = d2 % 360`
with `d = AX >> 1`. The fixed-clock capture's `0 0 0 2 16 336` is reproduced
exactly, so this is a generator phase, not a shell offset. `--campaign-offset`
remains as a diagnostic skip only; a replay uses `0`.

Verification: replaying a captured run's timestamp as the seed reproduces the
draw of **all 72 valued areas**: each capture value lies in the drawn thousand
or the previous one (`capture // 1000` equals `d` or `d - 1`), the difference
being the site damage. The area order is identical. An independent first
campaign capture (TACTCOM, header `1795287949`) follows the same rule.

**The damage is health-derived, not count-derived.** Damage applies to every
installation, not only the valued ones: the captures hold 295 areas below
1000. `damage = 1000 - value % 1000` does **not** equal `n1 - 18` (the
trailing element count minus 18): the residual varies by class and area
(class 40 -4..+2, class 101 -4..0, class 127 +13..+18). The damage histogram
`{0:210, 1:107, 2:104, 3:53, 4:28, 5:6, ... 18:1}` is a health distribution,
not a uniform draw. So the per-area damage is the per-element health built by
`0x4b970` into `element+5`, which is the runtime template, not the static
count. The generator currently uses a modal figure per class
(`damage_for`), which reproduces the thousands distribution shape but not the
per-area value.

The remaining difference is the low `site` component. It is `1000 - damage`,
and the damage is not drawn in the value loop. In the fresh capture it depends
on the installation class: airfields 9..18, bridges 0..5, supply/oil/power/
political towns 0..4, early-warning sites 0..2, rigs, ports, docks, dams and
tunnels 0.

Three routines bracket the value chain:

* `0xd88b4` is the value-randomisation pass. For records whose class byte is
  `'1'`, `'I'`, `0x0b` or `'V'` it draws once, takes the remainder modulo 5,
  adds one and multiplies by 1000, storing the result in the area record;
  everything else gets 1000. The same routine derives the map-cell index and
  then walks the area's element array, calling `0xd9bd0` per element type.
* `0xd8ac0` is the element-health pass. Each element carries a health byte at
  `+0x5`; when it is below 100 the routine adds a random amount: modulo 35 for
  element kinds 53–55 (control tower, apron, runway), modulo 10 when the
  `0xca5cc` predicate holds, otherwise modulo 5. The result is capped at 100.
* `0xd8a64` copies values from a matching *site* record into the target area
  when their positions agree: the area value becomes `site+0x23`, plus 1000
  when that is below 1000, and the area's companion word becomes `site+0x25`.
  `0xca990` builds such site records from a mobile/target record, copying its
  value at `+0x32` and setting `+0x25` to half the thousands digit.

So the low digits are already present in the site/mobile value when the area
copies it; they are not recomputed by the value loop. Empirical check:
the damage does not correlate with any bit or modulus of the value draw over
the 72 valued areas of the fresh capture, which rules out a second use of the
same random number. Set `OPENEF2000_DUMP_DRAWS=1` to print the value-pass RNG
state per valued area for that kind of comparison.

#### The two trailing SSNAME numbers are one element count

Decompiling the SSNAME parser (`0x1f83c`) shows the record layout is not
`value, airfield1, airfield2`:

1. name, side;
2. value into `area+0x32`;
3. a short **read and discarded** (it is the count used for the element bytes
   that may follow, and for the `ALL` branch that fills health 100);
4. a short stored at `area+0x2a`, which is the element count used by the
   value, element and writer passes.

The writer prints `area+0x2a` twice, which is why captured lines always have
equal trailing numbers (`31 31`, `32 32`). The two input numbers are not
independent fields; our `ScenarioArea::airfield1/airfield2` names are a
misnomer for what is really one element count.

#### Element health: `ALL` versus `CV`

The game reads the same schema from `campstat.cg` when it regenerates a
campaign (`0x1f83c`). The only extra syntax is the health block after an
`SSNAME` line:

```
SSNAME "Vaernes" RUSSIAN 4970 31 31 CV
 10 100 10 100 11 100 ...          ; exactly 31 values, one per element
SSNAME "Rygge" NATO 4963 32 32 ALL ; every element value is 100
```

`ALL` fills each element value with 100. `CV` supplies one value per element,
in label-table order; the count is the element count (the first trailing
number), not a fixed 30. A round `CONFLICT.CG` is entirely `ALL`, so a fresh
campaign has no damaged elements. `0xd88b4` only resets values to 100 when
`DAT_001907b2 != 0`; the generation branch clears it, so values are carried
from `campstat.cg`. This is the input the `0xca2e0` veto reads.

#### A/B evidence: the low component is a later, element-dependent pass

The fixed-clock harness allows one-input experiments. Changing Vaernes' input
value (`2000` to `4000`) produced a **zero diff**, so the input value is
ignored. Changing its element count (`31 31` to `15 15`, or `1 1`) instead:

* kept every area's *thousands* digit unchanged;
* set Vaernes' low component to `000` (value `3000`, round);
* shifted the low components of neighbouring areas by a few units.

That means the low component is produced in a **later RNG-driven pass whose
draw count depends on the element count**, after the thousands pass has
finished (which is why the thousands digits remain aligned).

A second sweep pins the dependence down:

| Vaernes element count | Thousands | Low component | Damage |
|---:|---:|---:|---:|
| 1 | 3 | 000 | 0 |
| 15 | 3 | 000 | 0 |
| 23 | 3 | 995 | 5 |
| 31 | 3 | 987 | 13 |

The thousands digit never moves. Damage grows with the **trailing** labels of
the model: the first fifteen contribute nothing, 16..23 contribute five,
24..31 contribute eight. That is what a count of individually damaged labels
looks like, not a formula over the area's value. The exact health roll and
which label kinds can be damaged are the remaining question; the next REA
step is to trace the value at `area+0x32`/`base+0x23` through the passes
between `0xcad30` and `0xd8a64`, and to compare the label order the parser
stores with the `.ssd` table (`--ssd-labels`).

The same value feeds the corresponding `BASE` record, so the base and its
target area stay in sync.

### 5.1a Campaign update passes (before tasking)

Before missions are built, the generator updates the previous campaign state:

* **Link pass** (`0xd8d28`): each mobile/site record (27-byte stride) is matched
  to a target by its coordinates and side, and the target's site block is
  copied in.
* **Attrition pass** (`0xd8e50`): matching sites lose health; a site whose
  health falls below 75 (and is not already in a special state) is marked
  damaged, and a destroyed state propagates to its target. The pass only runs
  on sites that are not already resolved.
* **Repair pass** (`0xd8ac0`): a site below full health gains a small random
  amount (`RNG % 10`, or `RNG % 35` for some classes), capped at 100.

The 21-byte site record carries a health byte at offset 5 (0..100) and the
site's coordinates at +7/+9/+11. The mission count at an airfield reflects the
available sites after these passes; for example Vaxjo's 9 Patriot and 6 Rapier
mobiles become 7 and 4 missions in the sampled run.

The exact damage/availability formula and the site-to-target ownership rules
are the main remaining open item for byte-exact reproduction.

### 5.2 Air-defence tasking

`GBASED` / `AIR_DEFENSE` missions are generated from each target area's site
list. The loop is `0xda738`:

* each site record is 21 bytes; the list length is carried by the target
  area record (`+0x2a`). Sites are copied in list order, so list index *s* is
  slot *s*;
* the slot counter increments before use and wraps at four: west
  `Vulcan, Roland, Patriot, Rapier`; east `SA-6, SA-11, SA-11, ZSU-23-4`;
* the available count is the number of unused ground mobiles of the slot's
  type at the area's exact coordinate and side;
* if 9 or more remain, the mission carries eight and the next slot continues;
  if 1..8 remain, the mission carries the remainder; at zero the slot is
  skipped;
* each consumed mobile is marked tasked, so later slots of the same type find
  none and are skipped.

The mission count is therefore a function of the site list and the generated
ground roster, not a fixed per-site count. A captured run has **476**
air-defence missions; the current generator produces 494 with almost the same
unit totals (987 vs 990 SAM units). The remaining spread is the RNG stream
position (below).

### 5.3 Strike targets and packages

`PLANE`/`SHIP` missions carry the strike, CAP, interception, SEAD and support
tasking. The air-defence/strike package policy uses the campaign day:

* days 0..3 → a small package (2),
* later days → a large package (25),
* day parity selects an additional branch,
* the influence flag alters the branch taken.

The target areas attached to strike missions are a subset of the 543 campaign
areas; observed **28–33** per generated mission set, with the same type mix
(AIRFIELD, PORT, EWR, CHOKE_POINT, POLITICAL_INDUSTRIAL, POL_TYPE).

### 5.3a Package basing and composition

Package basing is driven by the stored order of battle, not by a cursor over
all airfields:

* **Targets** are the other side's installations, kept in campaign (area)
  order. Airfield denial uses the first three enemy airfields; interdiction
  uses ports, oil rigs, bridges, tunnels and supply towns (types 79, 91, 95,
  96, 127, 142, 143, 204); SEAD uses early-warning sites (type 63).
  Interdiction and SEAD targets must lie within 191 grid steps (Manhattan) of
  the attacking airfield.
* **Airfield denial assignment** is a block schedule, not a per-base cycle.
  Each side takes the first three enemy airfields in campaign order; one
  airfield serves a block of **three packages**, then the next. A block target
  farther than 150 units (Chebyshev) from the package's base is replaced by
  the previous target in the list (or the nearest one). This reproduces the
  captured NATO sequence exactly: Rygge 3 × Vaernes, then 2 × Orland continued
  by Gardemoen 1 × Orland, then Molde 3 × Bodo. The captured Russian sequence
  is the same shape (2 × Kristiansand, 3 × Rygge); our package count is one
  higher there, so it emits three Kristiansand packages.
* **Strike airfields** form role-specific blocks. Airfields are ranked by the
  suitability of their aircraft type — `TORNADO` then `HARRIER_GR6` for
  airfield denial, `F117A` then `F111R` for interdiction, `SU25` then `SU34`
  then `MIG27` for the Russian equivalents, and multi-role fighters for SEAD.
  Each airfield is filled before the next is used, which reproduces the
  captured blocks (`Rygge` 6, `Molde` 3; `Gardemoen` 10, `Molde` 1;
  `Orland` 2, `Vaernes` 4; `Narvic` 1; `Bodo` 2).
* **CAP** is not spread evenly. Each side's CAP quota is allocated from the
  highest-numbered airfield down: an airfield receives eight sorties while
  four remain for every lower airfield, and the remainder goes to the lowest.
  This reproduces the captured per-airfield counts exactly for all four sides
  (Russian 6..13 → 4, 14..26 → 8; NATO 1..4 → 4, 5 → 2; Swedish and Finnish
  8 each).
* **Support** flights use the airframe type, not the side's default fighter.
  Tankers take the first airfields holding `R767`/`IL78M` (NATO 2, 3, 5;
  Russian 8, 12, 13), AWACS the base holding `E767`/`A50`, JSTARS the base
  holding `J767`, and the anti-tanker/anti-AWACS flights launch from the first
  tanker base. Captured bases match exactly.
* **Combat types** follow the role: interceptors prefer the dedicated
  interceptor (`F15`, `SU35`), escorts the multi-role fighter (`EFA`, `F22`,
  `SU35`), and strike flights the first suitable airframe in the stored order
  at their airfield. Wild-weasel and escort flights are only added when the
  airfield still holds the aircraft for them, which is why some captured
  packages are a single strike flight.

Measured against the capture: all 26 CAP airfields and all 8 support bases
match; the flyable airframe types used are 638 against 612, and the per-type
flight counts agree within a few sorties (`SU35` 119/119, `JAS39` 27/27,
`F18` 27/27, `SU27` 9/9, `SU33` 6/6, `TORNADO` 4/4). The airfield-denial
target sequence now matches the captured NATO block exactly (3-3-3 across
Vaernes, Orland, Bodo); the remaining difference is the number of packages
each base contributes, not which target a package receives.

### 5.3a-1 Tasking creation order

Mission ids are assigned in creation order, and the capture exposes that order
exactly. It is **not** role-major across sides:

| Block | Ranges | Shape |
|---|---|---|
| INTC | 489–514 | one per airfield, base index order |
| AWACS_PATROL | 515–516 | NATO, then Russian |
| CAP | 517–678 | one block per airfield, base index order |
| REFUELLER_PATROL | 679–684 | NATO bases, then Russian |
| JSTARS_PATROL | 685 | NATO |
| REFUELLER_KILL / AWACS_KILL | 686–688 | NATO refueller, Russian AWACS, Russian refueller |
| AF_KILL / INTERD | 689–712 | side-major: NATO AF_KILL, NATO INTERD, Russian AF_KILL, Russian INTERD |
| SEAD | 713–714 | Russian |

CAP and INTC are consumed in **base index order**, so the sides interleave
(base 0 Swedish, 1–5 NATO, 6 Russian, 7 Swedish, …); a per-side loop cannot
reproduce the ids. The generator now creates INTC and CAP from a merged,
index-sorted plan and runs the remaining roles in the block order above.
With the ground/air-defence correction the ids now match the capture
**exactly through every support block** (INTC 489–514, AWACS 515–516, CAP
517–678, support 679–688) and through the first airfield-denial block. Strike
blocks still diverge where the package counts differ (`AF_KILL`/`INTERD`
29 vs 26).

### 5.3b Corridor source: `NAVIG.NAV`

Strike corridors are not invented geometry. Every intermediate fix in the
captured strike routes is a waypoint of the base-navigation file: **571 of 598**
captured strike fixes (95.5%) match a `NAVIG.NAV` waypoint exactly, and the
routes are complete corridor routes from that file.

The captured package selects one route for the outbound leg and one for the
egress leg:

* the outbound route is taken forward; its final point is written as the
  `INGRESS` fix (altitude 5), followed by the target;
* the egress route is taken reversed, so it starts near the target and ends
  near the base.

Examples on the reference base (Rygge, 118/42):

| Package | Target | Outbound | Egress |
|---|---|---|---|
| 694 | Vaernes | entry 63, corridor 4, route 7 `(92,71)…(120,133)` | entry 63, corridor 5, route 6 reversed `(135,159)…(83,81)` |
| 695 | Vaernes | entry 63, corridor 5, route 6 | the same route reversed |
| 697 | Orland | entry 62, corridor 0, route 3 | entry 62, corridor 3, route 5 reversed |
| 712 | Steinkjer Tn | entry 63, corridor 5, route 9 | entry 63, corridor 3, route 6 reversed |

The **entry selection is now decoded**: the entry id is the target's map cell,
`id = (x / 40) + 10 * (9 - (y - 1) / 40)`. All 19 distinct captured
(base, target) pairs land on the captured entry under this formula.

Within that entry the package takes two **uniform random draws** from the
entry's route list: one for the outbound corridor and one for the egress
corridor. The capture's corridor choice is consistent with uniform draws (the
chosen route is not the nearest, shortest or longest; over 28 packages the
identity of the outbound corridor is effectively chance-level when the random
stream differs). The generator uses the same two-draw mechanism.

Measured over the generated strike flights: **400 of 400 intermediate fixes
(100%) are exact navigation waypoints**, against 99.4% in the capture, and the
mean route length is **13.22** against 13.36. Exact corridor identity still
matches only the chance level (5/15 outbound, 1/15 egress) because the two
draws sit at a different point in our RNG stream; the candidate set is now
exact.

### 5.3b Route geometry

Mission routes are not random walks. The captured files show three shapes:

* **Fighters** (CAP, INTC) fly a compact patrol box about **five map units
  across**, offset from the base by up to eighteen units, with the loop point
  on the first patrol fix. Altitude 90.
* **AWACS and JSTARS** orbit a station about **forty units** from the base on a
  wide loop (span ~34). Altitude 250.
* **Tankers** fly a wide racetrack (span ~39) centred on their base.
* **Strike packages** take off, optionally **refuel** at a tanker track behind
  the base, fly a meandering corridor to the target, strike and recover along
  a second corridor. Every flight in a package flies the *same* geometry; the
  strike flight alone labels the ingress and target fixes, while the escort and
  wild-weasel flights show them as plain `NO_ACTION` fixes.

`REFUEL` is present when the package's base hosts a `REFUELLER_PATROL` tanker
and the target is more than about **100 map units** away. The refuel fix is the
tanker orbit's far station — roughly fourteen cells behind the orbit centre,
which itself sits about twelve cells behind the base. The generator records
that station per airfield when it emits the tanker patrol and patches the
strike `REFUEL` waypoints from it afterwards, so the fix follows the same
tanker the package would meet. The measured offsets are within about eight
cells of the capture's `(-26,-1)`, `(-19,-10)`, `(-30,-6)`, `(-27,-4)` and
`(-14,-7)`. CAP and INTC never refuel. The tanker bases are taken from the
airfields that actually hold `R767`/`IL78M`, not from a cursor over the base
list, so a package at a non-tanker airfield cannot receive a `REFUEL` fix.

Each corridor is a chain of random fixes along the base–target line with
lateral jitter; the number of fixes is drawn, not derived from range. The
captured packages carry **0–10 intermediate fixes per leg** (route lengths
5–21). Altitude is a per-package choice of **10 or 120**, with the ingress fix
at 5.

Measured over the 29 captured strike/SEAD packages: mean route length **13.31**
(capture) against **13.10** (generator), full range 5–21 against 7–22, altitude
120/10 split 17/11 against 19/10. The two wild-weasel/escort flights of seven
multi-flight packages are exact copies of their strike route in both files.
The refuel share is 19/29 in the capture but lower in the generator because
package-to-base assignment is still approximate (see Package composition).

The generator reproduces the fighter box and the support orbits; measured
against the capture the fighter patrol span is 5.3 units against 5.0.

### 5.3c Attack patterns

The attack geometry is **constant**, not generated: every captured
`LAYDOWN_ATTACK` block is byte-identical to every other, and so are the
`MOBILE_ATTACK` and `STAND_OFF_ATTACK` blocks. Each pattern carries six routes:

| Pattern | Routes | Nodes | Used by |
|---|---:|---:|---|
| `LAYDOWN_ATTACK` | 6 | 4 | strike against an airfield |
| `STAND_OFF_ATTACK` | 6 | 5 | strike against anything else, and SEAD |
| `MOBILE_ATTACK` | 6 | 2 | wild-weasel flights |

Each strike flight's `TARGET_AREA` lists the installation's own sub-elements:
the `.ssd` label entries (excluding the defence ring and the dispersal parking
spots), rotated by the area heading, with the kind naming the element
(`HANGAR8`, `CONTROL_TOWER`, `RUNWAY`, …). A mission carries two, four or six
of them, and the strike flight's size follows that count.

The three templates are reproduced exactly. Which pattern appears depends on
the flight role and the target class: airfield-denial packages strike airfields
(laydown), interdiction and SEAD go after the ports and other installations
(stand-off), and wild-weasel elements always use the mobile pattern.

Airfield-denial packages carry either a wild-weasel element or an escort, and
some add an escort on top of the weasels. Measured against the capture the
pattern counts are now 15 / 9 / 23 against 13 / 9 / 20; the remaining spread is
the package policy, which the original also varies from turn to turn.

### 5.3d Strike package construction: template, pool ledger, variant ladder (draft)

*Status: draft, partly superseded by §5.3e.* Mechanism decoded from six
live generations with breakpoint traces joined to per-mission register,
pool-table and request-block dumps (all single-fetch early packages;
multi-fetch scans observed late only). Counts below are exact where
stated; decision gates marked **open** still need a targeted run.
Where this section and §5.3e disagree, **§5.3e wins**: it is the version
that reproduces the reference capture exactly. In particular the
"per-type pool inits" and "variant ladder" paragraphs here were fitted
before the per-base roster arrays and the claim state chain were
measured.

The strike loop builds one package per iteration in this order: fetch a
mission template, run two validators (both pass in every sample),
claim airframes from the base pool, draw the package draw, call the
flight builder, then call the ship selector. The template fetch, the
claim loop and the ship selector each draw from the same additive
stream documented in §3.3; the per-package budget below was verified
by chaining consecutive observed RNG states (`next`-step counts).

*Draw budgets per plane mission (measured, 228 missions, nx-verified,
no exceptions except one 141-draw gap above the 100-step chaining cap,
confirmed via the anchored gaps):* INTC 0 draws (26 missions); CAP 4
draws (162 missions); support 2 draws (3 missions), 3 draws (6 missions),
5 draws (2 missions) across AWACS/REFUELLER/JSTARS/KILLs (12 missions,
11 internal gaps); strikes 7 or 8 draws for 20 single-fetch packages
plus 45, 16, 12, 10, 20, 141, 70, 38 for 8 multi-fetch packages (28
strikes total; gaps match the anchored 27-gap table). Per single-fetch
strike package the 7/8 are: one conditional claim coin (see below),
a fixed block of five draws inside the builder's sub-routines, one
template coin flip, and one package draw. The two validators, the claim
loop, the flight builder proper and the ship selector draw nothing on
the pass path (each verified zero by state-chaining across its entry
and exit). Failed template searches (each extra fetch) add exactly one
draw: the fetch's coin flip.

*Emission draw sites (decoded 2026-12-10):* the builder is two exclusive
arms. With no route record it takes one mission draw (for a parameter that is
10 or 120) plus, per flight, two target-point jitter draws and one profile
draw when the group's role is strike/WW/SEAD/anti-ship **and** its first
target element class is 2. With a route record it takes the mission draw, four
draws that choose two route entries and one point inside each entry, and the
same profile draw per qualifying flight; the entry and point helpers each draw
once and reduce modulo the entry or point count. For the captured
single-flight strikes the record is present and the profile draw is absent, so
the builder block is exactly the measured five; the remaining 7/8 are the
claim coin (0/1), the template flip and the package draw, which sit outside
this builder.

*RNG seeding (refines §3.3):* the seed is written once at generation
start from the DOS clock; two instrumented runs captured the write
directly (first generation breakpoint after difficulty select). No
re-seeding was observed during generation. A free-running guest clock
drifts from wall time under unlimited cycles, so the seed is the guest
clock reading, not host time; pinning the guest date/time pins the
seed to the second (alignment gate).

*Pool ledger (measured):* each strike base owns a heap context table.
Word `+0x23` is the total remaining airframes and decrements by
exactly the package's ship count. Six per-type used-counters were
isolated by consumption-matching (signed-delta correlation err 0 over
28 same-table consecutive pairs): `+0x88` EFA, `+0x8D` F22, `+0x8F`
HARRIER, `+0x93` SU35, `+0x9A` TORNADO, `+0x9D` SU34. The counters are
claim-inclusive at package entry (the claim phase runs before the
builder call), so remaining type stock = init − (counter − this
package's claim).

*Per-type pool inits (fitted, medium confidence):* Vaernes EFA 38
(counter saturates at 38 across three runs, fallbacks follow),
Bodo EFA 12, TORNADO 10 (saturates; wild-weasel dropped exactly when
remaining < 4), Kristiansand SU35 36 (saturates; min-variant at
remaining 4). Open: Orland EFA (≥24 observed, never saturated),
F22/HARRIER/SU34 inits (never saturated in samples), all Rygge pools.

*Claim timing (measured for NATO types; open for Soviet escort):*
strike, wild-weasel and escort consumption of EFA/TORNADO/HARRIER/F22/
SU35 is visible in the counters at package entry (pre-build
deduction). One systematic exception: a SU34 escort does not appear
in the mission base's counter at entry (observed twice, Rygge);
whether it deducts post-build or from another base's pool is open.

*Template selection (decoded, gate details open):* each fetch computes
a flight count `Y = 1 + base_term + flip`, where the flip is one RNG
draw modulo 2 and `base_term` is 1 for NATO/bases 2,3,5,6 and 0 for
base 8 (measured constant per base in all accepted templates). The
ship cap `X` is the per-side maximum for that Y (NATO Y2→6, Y3→10;
Soviet Y2→10, Y3→14); Y=1 templates were fetched but never accepted.
The flip is gated on a nonzero template-class byte (always zero in
single-fetch samples) and a global run-condition (assumed open;
observed Y variation requires it). The full-template scan retries on
claim failure (up to 138 fetches observed late-campaign); early
packages accept the first fetch.

*Variant ladder (fitted from ~40 samples, medium confidence):* within
a fetched template the built variant is pool-gated on remaining
primary-type stock. Measured rungs: full variant when remaining ≥
cost (e.g. cost 10 for a 4+2+4 EFA package); an exact-fit reduced
variant when remaining covers exactly the reduced cost (observed
3+2+1 for remaining 6); type fallback when remaining < strike need
(TORNADO for EFA bases, HARRIER for Bodo, SU34/SU35 interplay at
Rygge); wild-weasel kept iff at least 2 of its type remain, else the
package flies strike-only. Escort presence is emergent (an escort
flight is built iff its claimed stock exists), not a separate dice
roll — the escort draw is computed and passed to the builder but the
builder never reads it (verified by argument-slot audit).

*Open questions (need targeted runs, not fitting):*
the claim-coin gate (a character-class gate on an unidentified kind
byte; Soviet packages never draw it, NATO sometimes); the exact
`[0x18]`/candidate/global-gate inputs per fetch; Bodo/Rygge pool
inits; the SU34-escort deduction site; whether the reduced rung
exists for Soviet templates (only full and min observed).

### 5.3e Claim and package sizing: verified rule

*Status: verified on the reference capture. With this rule the generated
missions match the reference capture completely: 28 of 28 strike packages
composition-exact and 28 of 28 carrying the same ships. Everything in this
subsection was read out of the original's own claim routine and then
replayed against 2 122 recorded claim attempts, of which 2 121 agree (the
single disagreement is a capture truncated by the recorder, not a rule
failure).*

**The base roster.** A base holds two byte arrays indexed by aircraft type
code: a capacity array and a committed array. Both are sized from the high
word of one dword count field. The entry type index is the same byte that
the template patterns use, so `0x0b` is the Su-35 slot and `0x15` the Su-34
slot. The capacity array is filled when the base record is built, by walking
the unit list and counting entries that pass the position test (a unit
belongs to a base only when their map positions are equal), a class filter,
an active flag and a force-table test. The committed array starts at zero
and grows as packages are claimed.

**The claim.** A package template carries a slot count and a table of
10-byte slot entries: a flag word, a required-ship byte, a pointer to an
8-byte type pattern and a chosen-type byte. For every flagged slot the
routine scans the pattern from the first byte:

* pattern byte `0x25` ends the scan for that slot;
* a slot is accepted when `required <= capacity[type] - committed[type]`
  **and** an instance check passes (the base must physically hold at least
  `required` still-unassigned airframes of that type at that position);
* on acceptance the chosen type is stored and `committed[type] += required`;
* if no pattern byte fits, the whole claim fails, every reservation made by
  that attempt is rolled back, and the caller steps the required values down
  and retries.

The measured step order is: last slot down to one, then the middle slot down
to two, then the strike slot down to two, then trailing slots are dropped.
For an eastern strike package that is
`6,4,4 -> 6,4,3 -> ... -> 6,4,1 -> 6,3,1 -> 6,2,1 -> 5,2,1 -> ... -> 2,2,1 -> 2,2`.
The starting value is the ship selector's cap for the side (six for an
eastern strike), **not** the package size the generator had already clamped
to the pool; starting from the clamped size is what made earlier attempts
miss the two-ship and one-ship tails.

**Slots to flights.** Each accepted slot becomes one flight of exactly its
accepted `required` size and its chosen type. One role-specific exception,
measured across all four captures: CAP packages fly half the slot size
(a four-ship slot flies two), and that is the only shape difference between
the accepted slots and the emitted flights.

**How many packages.** A package is offered to candidate bases in ascending
base index order and the claim runs on the first base that can satisfy it.
Reach is Euclidean: an eastern strike accepts a base between 100 and 150
map units of the target, a western strike between 100 and 150 as well, and
one class uses 120 to 200 or 200 to 500. A base cannot attack its own map
position. At most **three** packages are generated per base-and-target pair,
and the third is the last: the distribution over the reference capture is
14 pairs with one package, 1 with two and 4 with three.

**Verified consequence.** The three formerly missing Russian strike packages
now come out right for the right reasons: the second Kristiansand package
flies two plus two because only four Su-35s remain on a base whose committed
count is 32 of 36; the third Rygge package's third slot falls through from
Su-35 to a four-ship Su-34 because two Su-35s remain; and the last Rygge
package opens on six Su-34s because only two Su-35s are left, then spends
them on the two-ship slot and closes with a single Su-34. No special case
exists for any of them.

**Open in this area (not yet verified, do not treat as rules):**

* which areas are tasked for which mission kind. The selector compares a
  per-area kind byte with the kind being tasked and applies two per-side
  permission tests plus doctrine toggles; the predicated shape is decoded but
  the per-side permission tables are runtime data whose format is not yet
  established, and the model does not carry the area kind/class bytes yet.
  What has been measured: the area record points at a target structure and
  the selector reads the target x and y from it, which resolves exactly onto
  our own area table (verified against eight named areas: Vaxjo, Kristiansand,
  Rygge, Gardemoen, Bergen, Molde, Vaernes, Myland), so positions are
  reliable. Two properties of the record then differ, and the difference
  matters:

  * the class byte is **constant per position** - every record at one
    coordinate carries the same class (for example Vaxjo always 2,
    Kristiansand and Rygge 0, Vaernes 1) - so a class can be attached to our
    own areas by position;
  * the kind byte is **constant per record**, not per position, and an area
    has several records: 339 distinct positions carried 706 records, mostly
    one to three per position but up to thirteen, with kinds such as
    `{1x1, 2x8, 20x3}` at Vaxjo. Tracking individual records across the whole
    run shows no record ever changing its kind (706 of 706 constant), so the
    earlier "the pass rewrites the byte" reading was wrong: what looked like
    cycling at a position was the pass walking different records there.

  Those records are **target groups**, not areas: each one is allocated by a
  builder that stores the mission kind at `+0x0a`, the class at `+0x0b`, a
  group count at `+0x12` and a pointer at `+0x13` to a 0x7c-byte group block
  (allocated as "hd_groups"), whose own header and fields the selector then
  reads. Several groups therefore share one position, one per kind, which is
  why the same place appears several times with different kinds. For the strike
  kind the group construction is decoded: one builder walks the sub-target
  list, takes entries matching the area's class, side and position that pass
  two further tests, marks each taken entry, decrements the area's counter and
  builds one group whose block carries the area position plus an array of the
  collected entries. How many entries a group takes is decoded: the caller
  counts, per kind, the matching sub-targets at the area's position and
  subtracts the number already tasked; a positive difference is built as that
  many entries and a difference of nine or more as a flat eight, after which
  the tasked counter grows by the amount built. So the number of groups per
  area and kind is `min(unused sub-targets, 8)` - deterministic and
  state-derived, not a constant. Two further details are measured: the number
  of group-building rounds for an area equals the number of placeholder
  elements its installation model carries (kind `0xFF`, or `0xFE` when the area
  class is not `I`/`O`), and the "already tasked" counters are per-call locals
  zeroed at the start of each area, so they do not carry across areas or turns.
  The kind rotation is complete: area classes 0/2/5 rotate the mission kinds
  0x11, 0x08, 0x13, 0x0e and classes 1/3/4 rotate 0x1a, 0x16, 0x17, 0x17.

  The sub-target list those groups are built from is **generated**, not loaded
  from the campaign files: a construction pass runs before tasking, walks the
  areas, and for every placeholder slot allocates sub-target records whose
  positions are scattered by random draws; a slot receives two records for
  classes 0x0b and 0x56, three for 0x31 and 0x49, and a random one or two
  otherwise. The target supply - and therefore the number of packages per turn
  - is thus a function of placeholder slots, class constants and those draws,
  which is why the per-capture totals move. One input is not yet faithful: the
  number of defence slots an installation carries, and it comes from the
  installation model: the shipped models carry eight defence labels per
  airfield and the generator reproduces that, so the round count needs no fix.
  The per-area record totals of twelve, ten and nine observe count the groups
  of *all* builders, not the rounds. The
  site set can also come from those labels (behind a flag), which leaves the
  parity gate and the ground roster unchanged. The
  entries the selector walks and the groups the construction builds are the
  same list: the strike builder gives its record a fixed kind (0x14) and uses
  the rotation value only to filter which sub-targets it takes, so the
  kind-20 records are strike groups (one per rotation round that found
  matches) while other kinds come from builders serving other classes.

  Those records are **missions**, and the selector at this stage walks the
  mission list rather than the target list: for two of the kinds every record's
  `+0x10` word is a mission id of the run and the number of distinct values
  matches the role counts exactly (26 distinct for one kind, 162 for another,
  against 26 intercept and 162 combat-air-patrol missions). This stage is
  therefore the mission-list consumer, not target selection. The target side is
  a separate pass: the strike tasking routine runs six times per generation and
  each call walks records whose kinds (one, two, three, four and six, dominated
  by six) and fields differ from the mission list's, with a fixed class of 49
  and a word at `+0x10` that is not a mission id. The records themselves are
  **area-and-kind** entries, which is why the same place appears several
  times with different kinds. The list walked at `0xbcbcc` is a different
  one: a disassembly of that routine shows it reads only `+0x09` (the area's
  side, passed to the per-side permission test), `+0x0b` (the class, `0x31`,
  passed to the quota lookup), the position at `+0x16`/`+0x1a` (passed to
  base selection) and a per-record counter at `+0x30`. It never reads
  `+0x0a`. The `+0x0a` byte still correlates with the map region (the
  measured values 1, 2, 3, 4 and 6 occupy distinct areas of the map), but it
  is informational for tasking, not an input: the nation does not have to be
  known to reproduce the package set. The earlier lead that a compressed
  archive member held the nation map is therefore closed as unnecessary; that
  member (index 3635) decodes to a mission template, not to an area table.
  The count therefore comes from offering each eligible target its quota of
  attempts (three for an airfield, one for the other classes) and emitting
  only the attempts for which a base can be found and can supply the package.
  A first implementation of that shape (`OPENEF2000_V1_PLAN`, measured
  2026-12-06) reproduces the reference NATO airfield-denial total (9) and the
  SEAD total (2), but over-emits interdiction (14 against 11) and Russian
  airfield denial (9 against 5): the eligible-target list is still our full
  class list rather than the original's gated list, and a claim that cannot
  complete on any base is not yet treated as a failed attempt. Both gaps are
  open and the flag stays off.
  The group and quota analysis above belongs to that target side. The strike
  tasking itself remains separately verified. The rule that turns groups into tasked packages is still open;
* therefore the package *totals* per capture. The new-turn strike totals are
  28, 31, 14 and 19 (the earlier 17 and 27 counted previous-turn missions in
  the cumulative mission files). The reference is reproduced exactly under the
  chain gate; the later turns differ in the eligible area set and the base
  ledger, see 5.3f.

### 5.3f Strike tasking walk

The walk that produces the strike packages is:

* NATO and RUSSIAN only; **every enemy-held area** in campaign order;
* three attempts for an airfield, one for every other class. The attempt
  quota is the 24-value block of the `NUM_ALLEGIANCES` row (3 at kind 0, 1
  elsewhere, both sides), i.e. static scenario data, not a per-area guess;
* each attempt builds **one request**, before the base scan, then tries the
  bases in index order (eastern sides descending) against that same request;
  a failed candidate's step-down and drop carry to the next candidate. A
  package is emitted only when a base is within reach and completes the
  claim; a failed attempt is spent. The request is built even for a class
  whose strike pattern is empty, so the escort coin below is still drawn;
* at a runtime difficulty below 5 the western side draws a coin for the
  escort group; a successful base selection then consumes one draw before the
  package is emitted, and the package builder's own draws follow;
* reach bands: 100..150 cells for the western sides, 120..200 for the
  eastern ones (200..500 when the request's mission code is `0x19`). Beyond
  the near band (100 west, 120 east) the base needs a live
  `REFUELLER_PATROL` (mission kind `0x10`) of its own;
* the claim reduces the request before it can fail: total-ship capacity,
  two free timetable rows per surviving slot, then the per-slot type scan.
  Each failed check steps the last slot down (floor 2 for the strike, WW and
  SEAD roles) and then **drops** the unclaimable support slots. That is why
  a strike mission can start as strike+WW+escort and still fly one `FLIGHT`:
  the dropped slots are never committed;
* the walk is **phase 6**, so the earlier CAP and support phases have already
  committed their airframes. A probe that runs the walk first sees deeper
  pools and picks different bases (the reference state keeps 16 EFA at Rygge
  until CAP uses four, after which the capture bases the first interdiction
  at Gardemoen). That ordering, not the claim, is the current measurement
  gap;
* an area's installation class is the **first byte of the model `.ssd`
  target-area header** - the four bytes immediately before the `TARGPOS` run
  - with the element count in the following word. The numeric class in the
  `.trg` row only selects the model; it is not the tasking class.

With the development gate `V1_LADDER`+`V1_STREAM`+`V1_CHAIN` this reproduces
the reference capture exactly: **28/28 strike packages, 28/28 bases, 28/28
target members and 28/28 exact composition**. The older `V1_WALK` experiment
over-emits (29 packages) and is not the reference configuration.

The request itself is now decoded down to the strike type order. A strike
request carries **one strike slot** sized by the ship selector
(`clamp(live elements, 2, 4)` west, cap 6 east); the middle and escort slots
reserve airframes at the claim, while every captured strike mission flies
exactly one `FLIGHT` of 2, 4 or 6 ships. The slot's type pattern is static
(an eight-byte array, `0x25` terminates). For NATO the strike patterns by
mission code are:

| code | role | type order |
|---:|---|---|
| 6 airfield | AF_KILL | EFA, TORNADO, F15, F18, HARRIER_GR6, F117A, F16, F14 |
| 7 | SEAD | EFA, F15, TORNADO, F18, F22, F16, HARRIER_GR6, F14 |
| 10 interdiction | INTERD | EFA, TORNADO, F117A, F15, F16, HARRIER_GR6, F18 |
| 0, 3, 4, 8 | - | empty (not taskable on the strike role) |

The capture follows that order exactly: NATO interdiction flies EFA first
and then F117A once the EFA pool falls below the requested size, and
airfield denial flies EFA then TORNADO (Rygge) or HARRIER_GR6 (Molde).

Later turns still differ: the walk offers every enemy area while the
original's eligible set is narrower. The claim chain itself is decoded
(capacity, free timetable rows, per-slot pattern scan, step-down and slot
drop), so what remains open is **which base the original picks per target**
and the order of the lists the phases hand to the walk. New-turn strike
totals in the four captures are **28, 17, 16 and 15** (reference, turn 0,
dropped, dropped 2); reproducing them is the open item. `V1_DISPATCH` is a
literal implementation of the tasking driver and is the vehicle for closing
it.

### 5.3g Tasking flow (decoded map)

Solid parts are decoded and verified against the captures; the `open` note is
the remaining unknown. Addresses are the reference-build ones used throughout
this document.

#### Panoramic

The whole path in one view: the scenario and the previous state feed the
build stage, the phase layer fills the mission set, and the writer emits
the two campaign files. The strike walk is the last phase and is expanded
below.

```text
+------------------+     +---------------------+     +-------------------------+     +-----------------------+
| INPUT            |     | GENERATE            |     | TASK                    |     | WRITE                 |
|                  |     |                     |     |                         |     |                       |
| CONFLICT.CG      |     | target groups       |     | campaign_tasking_phases |     | CAMPAIGN.CG           |
|  areas, mobiles, |     | base records        |     |  1 phase_1              |     |  area values, owner,  |
|  allegiances     |     | task_target_groups  |     |  2 support patrols      |     |  mobiles, allegiances |
|                  | --> |  pick/restock fields| --> |  3 phase_2/19 quota     | --> |                       |
| previous         |     | subtargets          |     |  4 kinds_per_side       |     | MISSION.CFG           |
| CAMPAIGN.CG      |     +---------------------+     |  5 origins_per_side     |     |  MISSION/GROUP/FLIGHT |
|  (state)         |                                 |  6 task_each_side       |     |  WAYPOINT/TIMESLOT    |
+------------------+                                 +-------------------------+     |  TARGET_AREA          |
                                                                                     +-----------------------+

                                                                  |
                                                                  v
                                                                  +---------------------------+
                                                                  | STRIKE WALK               |
                                                                  |                           |
                                                                  | detail below: hostile     |
                                                                  | area + quota -> request   |
                                                                  | slots -> base_select      |
                                                                  | -> claim -> emit          |
                                                                  +---------------------------+
```

#### Generation phases

```text
CONFLICT.CG + previous CAMPAIGN.CG
             |
             v
+-------------------------------------------+
| target groups + base records              |
| task_target_groups: pick/restock fields   |
+-------------------------------------------+
             |
             v
+-------------------------------------------+
| campaign_tasking_phases (0xba620)         |
|   1 task_phase_1            per-airfield  |
|   2 task_support_patrols    0x0f/0x10/0x11|
|   3 task_phase_2 / 19       per-base quota|
|   4 task_kinds_per_side     CAP/patrol    |
|   5 task_origins_per_side   0x0e/0x16     |
|   6 task_each_side -------> strike walk   |
+-------------------------------------------+
             |
             v
CAMPAIGN.CG + MISSION.CFG

open: the exact list order and target subset the walk receives.
```

The phases use the same request/claim chain as the strike walk, and each one
commits its airframes through `claim_package` before the next phase runs:

* `task_phase_1` - one 2-ship role-3 flight per active airfield base.
* `task_support_patrols` (`0x0f` / `0x10` / `0x11`) - a support slot (one
  ship, role 7 / 6 / 8) plus a 4-ship role-0 slot, on bases that still hold
  the tanker / AWACS / JSTARS type; tankers also need `base+0x4e == 2`.
* `task_phase_2` - per-base CAP quota: the remaining role-3 pattern capacity
  (`pattern_surplus_for_base`) divided by `base+0x4e` (2, 1, 4 or 6),
  clamped to 0..4 (0..8 under one flag), emitted as two flights of 2 (or 4)
  ships per package.
* `task_phase_19` - 3-slot packages at hostile airfields.
* `task_kinds_per_side` - codes `5` / `0x13` / `0x12` for mission kinds
  `0x0f` / `0x10` / `0x11`.
* `task_origins_per_side` - codes `9` / `0x17` for kinds `0x0e` / `0x16`,
  records whose position lies in 15..384 on both axes.

So the strike walk is the last consumer, not the first: it starts from the
pools these phases have already reduced.

#### One attempt of the strike walk

```text
for each attacking side
  for each area in the walk list
    |
    +-- owner_is_hostile(side, area.side)? -------- no --> next area
    |
    +-- target_accept_gate (not wrecked, live>0)? -- no --> next area
    |
    +-- attempts = force+0x18[attempt_quota_kind(class)]
    |              3 for an airfield, 1 otherwise
    |
    +-- for each attempt:
          build_request(area, side, group-list, 0, code=0)
            mission code = mission_code_for_class(class)
            slots = STRIKE + MIDDLE? + ESCORT?
            type order = type_pattern_side0/1(code, role, side)
                  |
                  v
          base_select: first base in list order that passes
            airfield, roster>4, allegiance, active slot,
            in range, position != target
                  |
                  yes
                  v
          base_type_available
            capacity_check ------ fail --+
            free timetable rows - fail --+ step down the last slot,
            claim_package ------- fail --+ then drop a support slot
                  |
                  pass
                  v
          emit_package: one FLIGHT per surviving slot; mission id++
```

```text
in range : 100..150 west / 120..200 east
           beyond the near band (100 west, 120 east) the base
           needs a live REFUELLER_PATROL (mission kind 0x10)

claim    : per slot, first type with
           need <= capacity - committed AND enough ready mobiles
           step floors: roles 1/2/10 -> 2, role 3 never,
           other -> 1, role 0xc -> 3
           protected roles (not droppable while another protected
           slot remains): 2, 3, 4, 0xc, 6, 7, 8, 9
```

#### Request shape

```text
                strike request (one area attempt)
+-------------+---------------------+--------------+
| STRIKE      | MIDDLE (optional)   | ESCORT       |
| role 2      | role 1 / 10         | role 0       |
| 4 west      | 2 west              | 4            |
| 6 east      | 4 east              |              |
| floor 2     | floor 2             | floor 2      |
+-------------+---------------------+--------------+
      type order by mission code
                    |
                    v
claim: step down the last slot, then drop unclaimable support slots
                    |
                    v
emit: one FLIGHT per surviving slot (capture: exactly one)
```

The middle slot appears only when `target_count_near / 3` (air-defence
groups at the target) or a live SEAD element asks for it. The escort slot is
requested once (the western side may draw it at low difficulty); the claim
drops it again when it cannot be filled. The strike type order comes from
the mission code (see the table above).

#### Certain and open

| Certain | Open |
|---|---|
| per-area attempt quota (3 airfield / 1 other) | the exact list order and target subset the phases hand the walk |
| class -> mission code, strike type patterns | why the capture bases most interdiction at Gardemoen while index order would try Rygge and Molde first |
| ship counts: 4 west / 6 east, floor 2 | whether the base list is index order or reordered per target |
| reach bands and the refueller gate | `target_count_near`'s source list (only sizes the middle slot) |
| wreck test, ownership test, claim step/drop | corridor/waypoint RNG alignment |

### 5.4 Victory and defeat

The generator evaluates the war state before tasking and stops if the campaign
is over. The loss branch is clear from the binary: the fraction of a side's
mobiles marked dead or crippled is compared against **0.75** (collapse) and
**0.95** (destruction). A second branch counts held strategic targets and is
gated on a zero or greater-than-eleven count; the exact target-class sets it
uses are still open. `--campaign-status` prints the ratios and thresholds.

## 6. Output invariants

`CAMPAIGN.CG`:

* `DIFFICULTY` and `PERFORMANCE` from the runtime globals;
* `WORLD_STATUS` from the campaign clock;
* `NUM_TARGET_AREAS` 543, same names/order, values recomputed;
* `NUM_MOBILES`, `MOB`/`PIL` blocks and `NUM_ALLEGIANCES` rewritten from the
  current state.

`MISSION.CFG`:

* `NUM_MISSIONS` and `INCLUDE_PILOTS`;
* each `MISSION` line is `MISSION <kind> <side> <role> <status> <base> <id>
  <groups>`, where `<base>` is the flying base index (`-1` for a ground
  battery) and `<groups>` is the number of flights or groups in the package;
* `WORLD_STATUS`;
* `MISSION`, `GROUP`, `3DP`, `WP_ROUTE`, `WAYPOINT`, `TARGET`,
  `TARGET_AREA`, `ATTACK_PATTERN`, `ATTACK_ROUTE`, `ATTACK_NODE`,
  `FLIGHT`, `PYLON`, `PIL`, `BASE`, `TIMESLOTS`/`TIMESLOT` in the order the
  writers emit them.

Observed generated sets:

| Run | Missions | GBASED | PLANE | SHIP | Flights | Bases | Strike areas |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline | 723 | 481 | 229 | 13 | 612 | 77 | 33 |
| Pro A | 733 | 495 | 225 | 13 | 611 | 77 | 28 |
| Pro B | 729 | 487 | 229 | 13 | 611 | 77 | 33 |
| Pro C | 741 | 502 | 226 | 13 | 611 | 77 | 30 |

The variation is concentrated in `GBASED` air-defence tasking, flight
tasking roles, target values and timeslots; the base table, aircraft totals
and fixed roles do not vary.

## 7. Evidence and open questions

**Observed:** the phase order, the fixed base table and aircraft pool, the
custom RNG and its date/time seed, the target-value formula's thousands digit,
the 77-base timeslot structure, the 481–502 air-defence range, the 543
target-area order, and the fact that only `CAMPAIGN.CG` and `MISSION.CFG` are
rewritten.

**Inferred / still open:**

* the exact mapping from the 0..9 difficulty byte and the influence flag to
  the package-size thresholds;
* the low `site` component of a target value (982..1000): it varies per turn
  and is not drawn in the value loop, so it comes from the installation's
  sub-target list or the site-health pass;
* the `MOB` and `PIL` numeric tail semantics;
* the attack-pattern/node generation rules (routes, actions, counts);
* whether the RNG is advanced by other game systems between launch and
  generation (the seed is at startup; the number of draws before generation
  depends on startup work).

## 8. The fixed target/base table

The generator does not take its area list from `CONFLICT.CG`. It walks a
**543-entry table stored as a plain-text block inside `DID1ST.DAT`**:

```
x  y  altitude  model.sss  "Name"  ;type
164  14  0  airfld_1.sss  "Vaxjo"  ;40
```

`type` is the installation class:

| Type | Meaning | Count |
|---|---|---:|
| 40..47 | airfield | 28 |
| 90..95 | port (supply, oil, power, political, army) | 31 |
| 204..207 | naval station / dock | 13 |
| 63 | reserve airfield (`early1.sss`) | 31 |
| 79 | oil rig | 18 |
| 96..143, 159 | towns, industry, EWR, bridges, chokepoints | 422 |

The scenario's 542 `SSNAME` records are matched to the table **by name**. The
one table entry missing from `CONFLICT.CG` (`Visby`) is added after its nearest
preceding table neighbour, landing between Shimsk and Vardo. The written
`CAMPAIGN.CG` therefore has **543** areas.

**The output order comes from the scenario file, not the table.** `CONFLICT.CG`
already lists the areas in the generator's order (the rigs, for example, start
at Sleipner rather than at the table's Albuskjell). Every captured run keeps
that order unchanged, so it is carried forward with the ownership.

### 8.1 The live order of battle is carried forward

Mobiles come from the **previous `CAMPAIGN.CG`**, not from `CONFLICT.CG`;
`CONFLICT.CG` only seeds the first campaign. Between turns the mix changes by
offsetting conversions and losses, e.g. one captured step moved a side from
269 to 255 SA-11 while its ZSU count rose from 92 to 126, and dropped 30
Swedish BEDFORDs. The totals drift by a few dozen units per turn.

An airframe belongs to the base at its position and side, and a base carries at
most **49** airframes; the surplus stays in reserve. That reproduces the
captured split exactly: 1,235 `OK` (based) and 2,331 `RESERVED`. The flights
then draw from the based airframes, preferring the role's type.

Combat results live in those same fields, not in a separate debrief file: a
played campaign carries `DEAD` mobiles (170 in the later 3DFX state) and
reduced strengths (156, 82, 76). The generator skips `DEAD` and `CRIPPLED`
units when it tasks, and never revives them. The debrief screen reads the same
state to display the outcome.

### 8.2 Ownership is inherited, not recomputed

The previous `CAMPAIGN.CG` is the ownership source. In the shipped state 35
NATO areas are already Russian (`Vaernes`, `Bodo`, `Trondheim`, the
Steinkjer/Ballangen/Trofors corridor, ...). Those sides survive generation
unchanged, and the `BASE` blocks take the side of their area. Editing
`CONFLICT.CG` alone therefore does not reset the front.

The two 1997-era campaign files shipped in `Campaign_SourceData` (all
difficulties) carry exactly the same 35 flips. A **fresh** campaign generated
from `CONFLICT.CG` alone reproduces them as well: both fixed-clock captures
flip exactly 35 NATO areas, and the set is the NATO areas within a
**120-unit Chebyshev square** of the original Russian territory (all flipped
areas are at distance ≤115, all kept areas ≥124). The generator now applies
that advance once, against the original sides, before basing and tasking.
Whether the shipped game computes this front or loads an authored mask is not
settled; the measured rule matches both fresh captures exactly (35/35).

### 8.3 Defence slots and the mobile link

Every area carries a defence-slot list. Its positions come from the
installation supershape (`ss_loadtarg`, `0x4b910`): the label list is preceded
by a class byte and a 16-bit count (`0x4b948`), and every label whose kind is
`0xFFFF` is one defence point. The 20-byte `.ssd` records carry the same ring
for some models; for airfields they match the captured offsets exactly
(`trond.ssd`: `-200 -864`, `-703 669`, `190 682`, `233 -734`, …).

The slot count follows the target class:

| Class | Slots |
|---|---:|
| airfields 40..47 | 8 |
| 63 (EWR) | 1 |
| 91 (supply dock) | 2 |
| 90, 92..95, 205, 206 (ports) | 1 |
| 96..111 (towns) | 3 |
| 127 (bridges) | 4 |
| 142/143 (tunnels) | 1 |
| 192 | 1 |
| 193 | 3 |
| 194 | 1 |
| 195 | 4 |
| 204 | 5 |
| 79, 159, 207 | 0 (no defence sites) |

The slot loop picks a weapon class by counter, not by side alone:

* **Western** (side classes 0 and 2): `Vulcan, Roland, Patriot, Rapier`
* **Eastern** (side classes 1, 3, 4): `SA-6, SA-11, SA-11, ZSU-23-4`

Slot 0 asks for a Vulcan (west) or SA-6 (east), slot 1 for Roland or SA-11, and
so on. Roland never appears in the shipped order of battle, so that slot is
always empty. An eastern airfield therefore produces at most three missions
(SA-6, SA-11, ZSU) unless the SA-11 pool survives to slot 2.

A ground mobile becomes available to an area when it sits at the **area's exact
coordinate and on the area's side** — the link pass is a coordinate
comparison, and every generated ground unit is placed on its area.

### 8.3a Ground order of battle

A fresh campaign **regenerates the whole ground roster** from the target areas
(`0xbd96c`); `CONFLICT.CG` ground mobiles are discarded. Later turns carry the
previous roster in `CAMPAIGN.CG`. The routine is called **twice**
(`0xbee2f` and `0xbf1e8`): the first roster is built and discarded, the
side/victory evaluation consumes one draw per side (nine in the shipped
campaign), and the second roster is the one written. The first pass therefore
belongs to the shared RNG stream and cannot be skipped. The generator
allocates one group per defence site:

1. `groups` = sites whose kind byte is `0xFF`, plus `0xFE` entries when the
   area class is not `'I'`/`'O'` (`0xda678`).
2. `units` per group (`0xda6c0`) is fixed by the class byte: `1`, `2`, `H` or
   `I` gives 3; `V` and `0x0b` give 2; every other class draws `rng % 2 + 1`.
3. For each group, one draw selects the type (`d = AX % 10`, where `AX` is the
   low word of the custom RNG's 32-bit result).
4. For each unit, one draw decides: odd → a SAM of the group's type, even → a
   `BEDFORD_1` truck.
5. The SAM type weights are 5/3/2:
   * west `d < 5` **Patriot**, `5..7` **Rapier**, `8..9` **Vulcan**
   * east `d < 5` **SA-11**, `5..7` **SA-6**, `8..9` **ZSU-23-4**
   * side classes 5..8 (Danish/Norwegian/US/UK) never get a SAM.

This yields the captured totals: ~50% trucks, 50/30/20 type weights by side,
24 units at an airfield (8 groups × 3), 3 or 6 at a town (3 groups × 1..2),
4 or 8 at a bridge (4 groups × 1..2), 1 or 2 at a tunnel or EWR site. The
double pass reproduces **2519 ground units exactly** and the **composition of
all 543 areas**. Set `OPENEF2000_DUMP_GROUND=1` to print the RNG state before,
between and after the two passes.

Three classes do **not** fix their units at two. Station 192
(`stpete_s.sss`) has two groups and draws one or two units per group;
stations 193 (`s_stock.sss`) and 195 (`s_helsin.sss`) also draw the unit
count, so the draw is consumed even when the result is two. The first
(the discarded) pass keeps the older fixed-two shape: with it the measured
second-pass start state lands exactly on draw 4458, and the authoritative
second pass then uses the drawing rules. That correction fixes the remaining
EWR and station compositions and removes the three surplus air-defence
missions (476 vs 476).

The supershapes of the static town models (`v_*`, `f_*`, `ctydoc_i`,
`tun_*`, `s_*`) are not shipped in either archive. The generator falls back to
per-class measured offset tables for those; the order is slot order, normalised
to heading zero and rotated per area. With them the captured town rings are
reproduced exactly, e.g. `v_amytwn`: slot 0 `38 489`, slot 1 `130 870`, slot 2
`-19 881`; `bridge1`: `145 -305`, `-502 -231`, `448 211`, `-609 214`.

### 8.3b Clock, values and the shared RNG stream

The generator's custom RNG is shared by every phase, so the draw order is part
of the format:

1. **Clock (3 draws, `0xbe068`).** `WORLD_STATUS[3] = d1 % 3`,
   `[4] = d3 % 46`, `[5] = d2 % 360` when `d = AX >> 1`. For the fixed-clock
   capture this is `0 0 0 2 16 336`, matched byte for byte.
2. **Target values (one draw per valued area).** Valued classes are the
   airfields, the ports and class 204: `value = (d % 5 + 1) * 1000 - damage`.
   All 72 valued areas in the capture match this draw; towns, bridges,
   tunnels, EWR sites and the political targets consume no draw and stay at
   `1000 - damage`.
3. **Difficulty marker (`0xbeabc`).** Draws `AX >> 1` until
   `DIFFICULTY + d % 3 - 1` is outside `{3, 5, 6}`. The rejected draws still
   advance the stream.
4. **First ground roster (`0xbd96c`).** One unit-size draw per area (for
   random classes), then one type draw and one per-unit draw per group. Its
   output is discarded but its draws advance the stream. Turn 0 rebuilds
   both rosters even when a previous state is loaded for replay (measured:
   identical 28 CALL states and 28/28 strike missions with install vs
   capture previous, same seed); later turns carry the previous roster.
5. **Side/victory evaluation (`0xbe900`/`0xbe968`/`0xbe7c4`).** One draw per
   side — nine in the shipped campaign.
6. **Second ground roster (`0xbd96c`).** The same sequence again; this is the
   roster that is written.
7. **Tasking and routes.** The remaining draws build CAP boxes, corridors and
   flight details.

The clock, value and ground phases are now exact. With the seed
`829929601` the first pass starts after 76 draws, ends at 4449, the nine
inter-pass draws land on 4458, and the second pass starts there. Its unit
types now match the capture in all 543 areas.

### 8.3c Air-defence measurements

| | Captured | Generated |
|---|---:|---:|
| Air-defence missions | 476 | **476** |
| Vulcan units | 73 | **73** |
| Patriot units | 193 | **193** |
| Rapier units | 59 | **59** |
| SA-6 units | 236 | **236** |
| SA-11 units | 337 | **337** |
| ZSU-23-4 units | 89 | **89** |
| Ground units, all types | 2519 | **2519** |
| Ground compositions exact | — | **543 / 543 areas** |

### 8.3d Timetable rows and takeoff slots

`MISSION.CFG` carries a timetable per base. Each row is 9 bytes:

```
+0 day   +1 hour   +2 minute   +3 action   +4 role
+5 mission id (word)           +7 wave/flight (word)
```

`0xc0b44` writes a base block: `NUM_TIMESLOTS` counts rows whose action byte
is non-zero, then each row is written with
`TIMESLOT %hd %hd %hd %s %s %hd %hd`. Free rows (action 0) are omitted from
the file.

The skeleton is built when the base is created (`0xca990`):

* slot count `base+0x46` comes from `0xca80c` (capped at two for class `'1'`),
* row count `base+0x48 = (60 / (0xca8f8(class) / (base+0x44 >> 16))) << 3`,
* rows are spaced `480 / rows` minutes from the base hour, wrapping at 60
  minutes and 24 hours,
* action, role, id and wave start at zero.

The row grid starts at the **campaign clock hour and minute**
(`DAT_001907c0`/`c2`) and covers `480` minutes (eight hours). On wrap the hour
returns to zero but the day byte is not advanced, so a window that crosses
midnight keeps the current campaign day. All captured runs start at 0:00, so
the capture comparison exercises the zero offset; `--campaign-advance N`
moves the whole grid, e.g. one step starts the rows at 8:00.

In the fixed-clock capture the row count varies by base: ports use 32
fifteen-minute berths, ordinary airfields 240 two-minute rows, and the two
large airfield classes (Andoya, class 43; Vaernes, class 44) 480 one-minute
rows. CAP wave 1 occupies the first slots from 0:00 and wave 2 starts at 252
minutes. Support flights take the next free rows; strike and interdiction
takeoffs come later and are **target-arrival driven**, not simply the next
free row (Rygge AF_KILL: 1:24, 3:00, 3:52, 4:58, 6:18). Each flight reserves
a takeoff row and a landing row at `takeoff + duration`.

`0xc2a80` returns the first free row, `0xc2aac` fills one row (action, role,
id, wave), and `0xc34f0`/`0xc34c8` find a free row near a preferred index.
`0xc34c8` scans forward from the preferred row and accepts the first free row
that leaves enough free rows in the following window; when the preferred row
is past the end, or no row qualifies, it returns the last row of the base.
`0xc30b4` converts the row count to the slot spacing: `480 / rows` minutes.

The timetable is a fixed array of rows, and filling a row replaces whatever
was written there before. A landing that overflows the turn is therefore
written on the last row, where a later mission overwrites it. That is why the
capture holds only one 7:58/7:59 landing per base even though several wave-two
sorties overflow: every overflow lands on the same final row and only the last
writer survives.

In `0xc3bd4` (CAP) the sortie time is a constant 252 minutes. The apparent
252/254/256/258 progression in the capture is not a longer sortie: it is the
landing row being pushed past the wave-two takeoffs and the earlier landings.
The base start is a type/side constant (30, 270, 315, 350 or 320 minutes) plus
`wave * 90` (plus 45 minutes for waves 4..7), then a campaign-RNG jitter of
`% 5 + 10` minutes and a `% 360` phase. `0xc45cc` covers the AWACS, refueller
and JSTARS patrol roles (0xf/0x10/0x11) and applies a `% 10` jitter; strike,
interdiction and SEAD packages go through `0xc6044` instead. Exact strike
takeoff parity therefore also depends on reproducing the full tasking RNG
order, not just the formula.

The CAP pair scheduler is `0xccdcc`. `0xca100` dispatches the tasking mode,
`0xccdcc` creates each CAP mission twice with a pair counter of 0 and 1, and
the counter becomes the preferred row `counter * round(252 / spacing)` on its
way through `0xcbf44` and `0xc2474` into `0xc3260` — the two 252-minute CAP
waves. The absolute start of each pair comes from the campaign-level tasking
buffers at `0x190778`/`0x190784`/`0x1907a0`, which the earlier tasking draws
fill. The strike roles use separate schedulers (`0xcc6ac`, `0xce930`, …);
their package counts come from the target blocks, not from this CAP quota.

The generator now builds this timetable: per-base rows (fifteen, two or one
minute), a fixed row array with takeoff and landing reservations, CAP sorties
alternating between the two 252-minute waves, and landings that overflow onto
the last row where later missions overwrite them. It writes 461 rows against
the capture's 450; the residual gap is the known tasking difference (our run
makes 28 AF_KILL and 22 INTERD packages against the capture's 32 and 16). All
162 CAP takeoffs are at the exact captured minute, and the 103 captured CAP
landing minutes are reproduced apart from two bases whose CAP basing still
differs. Strike and interdiction preferred times remain approximate: they use
our wave offset instead of the decoded target-arrival formula.

### 8.4 Tasking totals

The air tasking totals are invariant. One captured run:

| Role | NATO | Russian | Swedish | Finnish | Total |
|---|---:|---:|---:|---:|---:|
| CAP | 18 | 96 | 24 | 24 | 162 |
| INTC | 5 | 15 | 3 | 3 | 26 |
| AF_KILL | 9 | 6 |  |  | 15 |
| INTERD | 11 | 1 |  |  | 12 |
| REFUELLER_PATROL | 3 | 3 |  |  | 6 |
| SEAD |  | 2 |  |  | 2 |
| AWACS_KILL |  | 1 |  |  | 1 |
| REFUELLER_KILL | 1 | 1 |  |  | 2 |
| AWACS_PATROL | 1 | 1 |  |  | 2 |
| JSTARS_PATROL | 1 |  |  |  | 1 |

Sea supply: 13 convoys, scaled from the six ship groups (one per 30 hulls).
The file order is always all `GBASED`, then all `SHIP`, then all `PLANE`, then
the `BASE` blocks and the `FLAK` box list.

Flight composition per mission:

| Role | Flights | Notes |
|---|---:|---|
| CAP, INTC | 1 | 2-ship intercept |
| AWACS / JSTARS / REFUELLER patrol | 2 | platform plus a 4-ship escort |
| AF_KILL | 2–3 | 4-ship strike, 2-ship wild weasel, optional 4-ship escort |
| INTERD | 1–2 | 4-ship strike, optional escort |
| SEAD | 3 | 6-ship strike, 4-ship SEAD, 4-ship escort |
| AWACS/REFUELLER kill | 1 | 2-ship intercept |

That yields 264–266 `FLIGHT` records for the 226–229 air missions, matching
the captured range. Escorts take whatever the airfield still holds after the
strike and wild-weasel flights, so their size is 1–4 ships rather than always
four; support-package escorts stay at four. The captured mix is 18 four-ship
escorts, two 2-ship, two 1-ship and one 3-ship. The remaining difference is
*which* packages receive an escort: the capture assigns them through its own
package plan, which is not decoded yet.

### 8.5 Timetable

The captured `TIMESLOT` rows describe one **eight-hour campaign turn** (0:00 to
7:59); anything that would land later is not written. The rules are:

* one `TAKE_OFF` and, when it falls inside the turn, one `LANDING` per flight —
  not per mission. The final field is the flight's index inside the package
  (0, 1, 2);
* support and anti-tanker/anti-AWACS packages launch at the top of the turn,
  two minutes apart per flight;
* CAP flights launch in waves about 252 minutes apart; strikes queue behind the
  CAP waves;
* convoys launch in groups of three, fifteen minutes apart, with the next
  convoy on the same base 45 minutes later;
* the timetable is sorted chronologically per base and mixes take-offs and
  landings. `SEA_SUPPLY` take-offs are written as `LAUNCH`.

The generator now follows this structure. Measured row counts on the reference
capture: **453 rows against 455**, with `CAP` 162 take-offs and 102 landings
against 162/103, all 18 support take-offs and landings exact, `SEAD` 6/6,
`SEA_SUPPLY` 39 launches and 6 landings, and the three kill packages at the top
of the turn. The remaining row difference is the strike flight mix (`AF_KILL`
28 against 33, `INTERD` 19 against 17), which follows package composition;
exact strike launch minutes still differ because the original's wave planner is
not decoded.

## 9. Implementation status

The clean-room generator is in the engine:

* `src/mission.h/.cpp` — lossless `MISSION.CFG` reader/writer. **Byte-exact
  round trip** on a full 16,971-line generated file, including the LF-only
  first line and the numeric `FLAK` rows.
* `src/conflict.h/.cpp` — full `CONFLICT.CG`/`CAMPAIGN.CG` parser and writer.
* `src/campaigngen.h/.cpp` — target-table loader, area/base construction,
  defence rings, mobile linking, air-defence tasking, sea and air tasking,
  timeslot schedule, and both writers.
* `src/campaign.h/.cpp` — the exact custom 32-bit additive RNG.
* CLI: `--mission-roundtrip FILE [--mission-write OUT]`, `--conflict FILE
  [--conflict-roundtrip OUT]`, `--campaign-selftest`, `--campaign-generate
  FILE --campaign-state FILE --campaign-out DIR`, `--campaign-seed N`,
  `--campaign-difficulty N`, and `--campaign-accept-dir DIR` which drives the
  GUI Accept path in isolation.
* **GUI wiring.** The Campaign Level dialog's Accept now runs the generator
  from `gpwGenerateCampaign`: it rebuilds both files in the data directory,
  asks the driver to reload the mission data, closes the "Generating
  Campaign..." panel and opens the campaign screen -- the original sequence.

Verified against captured runs. Two comparisons:

| Check | From `CONFLICT.CG` | From a captured previous state |
|---|---|---|
| Bases (side, type, name, position) | 77/77 | 77/77 |
| Areas | 543, identical order | 543, identical order |
| Target values (thousands digit) | **72/72 valued draws** | carried forward |
| Replay parameter | `--campaign-seed <header>` `--campaign-offset 0` | same |
| World status | **0 0 0 2 16 336 exact** | carried forward |
| Ground units | **2519 vs 2519** | carried forward |
| Ground compositions | **543 / 543 areas** | carried forward |
| Air-defence missions | **476 vs 476** | 476 vs 476 |
| Air missions | 229 vs 226 | 229 vs 226 |
| Sea supply | 13 vs 13 | 13 vs 13 |
| Flights | 265 vs 263 | 265 vs 263 |
| FLAK boxes | 99 vs 83 | 99 vs 83 |

Ground group totals now match exactly (Vulcan 73/73, Rapier 59/59, SA-6
236/236, Patriot 193/193, SA-11 337/337, ZSU 89/89). The second column uses a
state whose units had already been converted, so its larger spread is the
missing attrition pass, not the tasking.

Not yet byte-exact: the per-flight tasking draw order after the support
blocks (strike corridors and patrol geometry), the mobile-to-area link table,
the turn-to-turn production/attrition mix, and the exact area tail order.

## 10. Reconstruction plan

1. **Model and loader.** Parse `CONFLICT.CG`, `CAMPAIGN.CG`, `MISSION.CFG`
   with the existing campaign parser; represent target areas, mobiles,
   pilots, bases, timeslots.
2. **Deterministic backbone.** Emit the 77 bases from the embedded table and
   the fixed aircraft pool; reproduce the timeslot schedule exactly.
3. **RNG.** Implement the 32-bit additive generator and the date/time seed;
   expose a fixed-seed mode for tests.
4. **Randomised layer.** Implement target-value assignment, the
   air-defence site loop and the package policy; compare against captures.
5. **Writers.** Emit `CAMPAIGN.CG` and `MISSION.CFG` in the observed order,
   then byte-compare a fixed-seed run against a captured run.
6. **UI.** Done: Accept raises the `Generating Campaign...` panel, its
   `onopen` hook runs the generator, and the campaign screen follows.

Acceptance: a fixed seed and the shipped scenario reproduce a captured
mission set exactly (modulo the timestamp comment), and the deterministic
counts match the table in §6.
