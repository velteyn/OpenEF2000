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

Corrected filter chain (REA follow-up):

- `0xcc688` is `(ca2e0 == 0) && (cc650 != 0)` — `ca2e0` is a **veto**, not an
  accept. `cc650` counts live elements with
  `e[0x14] < 4 && e[5] > 50 && e[6] != 0` and a non-0xFF/0xFE type.
- `ca2e0` is per site class. Generic classes (`0x00,0x05,0x0b,0x13,0x1d,
  0x26,0x2b,0x39,'O','V'`) are vetoed when there are no live elements or more
  than 40% of live elements are low (value < 26); `'1'` is vetoed when it has
  no live `'7'/'5'` element and at least 65% low; `'I'` is vetoed when it has
  no live `'K'/'M'` and at least 50% low. Healthy generic targets therefore
  pass; the reduction comes from element **strength**, not from the class.
- The tasking list is the **global site list**, sorted by the 24-class priority
  array at `0x1907ee` (`'1','9','I','V',0x26,...`), not filtered by side.
  Enemy ownership is the 40x40 zone-allegiance map at `0x18db8a`, written over
  the config allegiance by `0xd88b4`.
- Base stock is per aircraft type: `base+0x33[type]` capacity minus
  `base+0x37[type]` committed, incremented by `cb32c` on success. The slot
  test is static (`base+0x48 > 2 * #types`); slots are never marked busy. So
  Rygge stops when a required type's stock is exhausted, not because of the
  timetable.

Element liveness (`0xcc624`) is `e[5] > 50 && e[6] != 0 && e[0x14] < 4` and a
non-0xFF/0xFE type. `e[6]` is the per-type strength from `0xd9bd0`; many
element classes (all the `'1'`/`'I'`/`'V'` container types and most town
pieces) have strength 0 and are therefore never live. That is what collapses
the target list.

Consequence: exact target filtering depends on the per-element **value**
(`e[5]`, the low target-value/damage component), the per-type strength and the
zone map. B3 therefore moves ahead of A1. The quota table and the base stock
bookkeeping can be implemented now; the target veto needs the element model.

### Testbench

`re/tools/emu_testbench.py` (Unicorn + pyelftools, `EF2000_ELF=...`) maps the
reconstructed image and calls original functions with crafted records. It has
already confirmed the `0xd9bd0` strength table, `0xcc624`/`0xcc650` liveness
and the three `0xca2e0` veto branches. The next use is to call the site/template
builders (`0x4b970`, `0xf8340`, `0xaf9d0`) for each installation model, then
run `ca2e0`/`cc650` over the real 543 areas to obtain the exact target set.

Architectural dependency: the base split needs the timetable **before**
tasking. `cb5f0` reserves time-slot rows while it tests a base, so Rygge stops
after five packages and the sixth Orland attempt falls through to Gardemoen.
Our generator currently builds `TIMESLOT` rows after tasking. A1 therefore
also moves the per-base skeleton and reservation helpers ahead of the air
tasking, or exposes an equivalent slot-stock query to the base scan.

**`.ssd` label table is decoded; the template is not raw file data.** The
label table starts with a `31 00 <count:word>` marker and then `<count>`
20-byte records (`name[8], pad2, kind:word, x:int32, y:int16, z:int16`).
`airfld_1`/`trond`/`ryggeq`/`orland` carry 30/31/32/32 records. The element
template that `0x4b970` consumes is a **runtime 21-byte array** built by the
shape loader (`0xf8118`/`0xf81c4`), not a table stored in the `.ssd`; the file
bytes before the label table are shape geometry/bytecode. So the type chars and
`shape->[2]` must come from the loader, either emulated or dumped from guest
memory, not parsed directly.

**Route 1 (label kind as element type) fails.** Applying `0xd9bd0` to the
`.ssd` label kind drops the captured `Rokland`/`Trofors Tn` bridges while
keeping a dozen non-captured rigs and bridges; the label kind is the element
*name index*, not the shape template's type char. The target filter therefore
needs the template records (`0xf8340`/`0xaf9d0`), not the label table. This is
the same `.ssd` decode as `shape->[2]`.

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

### B3. Element values and the low component

Testbench-confirmed so far:

- `0xd8ac0` repairs damaged elements: for every element with value < 100,
  add `rng % 10` (or `rng % 35` for element types `0x35` and `0x37`), then cap
  at 100. The `%5` branch in the decompile did not trigger for the container,
  building or C2 element types tested.
- `0xd9bd0` is the per-type strength table; many container/town classes are 0,
  so they are never live.
- `0xcc624` liveness is `value > 50 && strength != 0 && counter < 4` and a
  non-0xFF/0xFE type.
- `0xd88b4` writes the thousands word (`+0x32 = (rand%5+1)*1000`) and
  `+0x34 = (site+0x30 >> 16) / 2`; the SSNAME writer emits only `+0x32`.
- The captured low digits are not a function of the value draw or the total
  label count: airfields with the same 30 labels span damage 7..18, and the
  same draw state gives different low digits.

**Phase order and the stream shift.** `0xbec20` runs, in order:
`0xd8710` (zone allegiance) → `0xd88b4` (values/strengths) → `0xbe9c4`
(shuffle the 24-class priority array) → `0xf8388` (sort the site list by it) →
`0xd8ac0` (repair) → `0xd94ac` (clear destroyed elements). Under the testbench,
`0xd8ac0` consumes **exactly one RNG draw per damaged element** (1/2/3/4
elements → 1/2/3/4 draws), which is the global low-digit shift the `ab-*`
series shows. The low component itself is not written in this block, so it is
either carried from the input or assigned by a later pass.

**Static conclusion.** Every store to `site+0x32` is either the
`campstat.cg` loader (`0x1fa86`) or `0xd88b4` (fresh thousands); the site sort
only swaps the field. The generator therefore **carries** the low component
and never computes it. The `ab-*` relation and global shifts are properties of
the input state each run loaded, not of the value pass. Exact replay of a
particular capture needs its `campstat.cg`; without it, a fresh round
`CONFLICT.CG` can only produce round values.

**A/B captures expose the relation.** All the `ab-*` runs share the
fixed-clock seed and differ only in Vaernes's element/label count:

| run | Vaernes trailing count | value | damage |
|---|---:|---:|---:|
| `ab-vaernes-elem1` | 1 | 3000 | 0 |
| `ab-vaernes-elem15` | 15 | 3000 | 0 |
| `ab-vaernes-elem23` | 23 | 2995 | 5 |
| `ab-vaernes-elem31` | 31 | 2987 | 13 |

That is `damage = max(0, count - 18)` for this installation. The fixed-clock
Vaernes (31 labels) matches at 13. Other airfields have different effective
element counts — Vaxjo's damage 18 implies 36 — so the next step is to read
the shape's element count (`shape->[2]`, `site+0x2a`) from the `.ssd`
template rather than the label-table count, then apply the relation and the
RNG coupling the A/B series also shows in neighbouring areas.

**Where the count lives.** The effective count is the shape's element count
(`site+0x2a = shape->[2]`), not the label-table count: `airfld_1` has 30
labels but Vaxjo's damage 18 implies 36 elements, while `trond` has 31 labels
and Vaernes's damage 13 implies 31. The `.ssd` header starts
`3a1f/3a21/3a22/361d e803 ca03 ffff 04xx ...` for
`airfld_1/ryggeq/trond/orland`; those first words are offsets/sizes, not the
count. Next: decode the template records or call the shape loader
(`0xf8340`/`0xaf9d0`) with a prepared shape and read `[2]`.

**Implemented carry rule.** `campstat.cg` supplies the low component, so the
generator now carries the input area value instead of inventing one:
a nonzero input low part survives the thousands draw, unvalued areas with no
input damage stay at 1000, and the class heuristic is only a stand-in when the
input is round (the shipped `CONFLICT.CG` seed). Replaying the capture as the
input carries **496/543** low components. The fresh seed's round values are
why its lows cannot match the capture without the packed `campstat.cg`.

Next probe: the source of `site+0x30` before `0xd88b4`. The config loader
`0x1f83c` reads the per-site element count and values from the campstat
config; that is the likely origin of the low component. Use the testbench to
call `0xd88b4` with a crafted `+0x30` and confirm the transformation, then
locate the loader input.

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
