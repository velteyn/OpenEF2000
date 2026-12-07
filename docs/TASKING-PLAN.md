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
- For each target: `slot = 0xcc4c0(target class)`, a pure area-class-to-quota-
  slot switch (exact table below). The mission type is **not** taken from the
  area class: `0x108ef0` maps the chosen **element type** to the flight/mission
  code (5/6/7/9/10/11/18/19), which is why one airfield can mix `AF_KILL`
  elements with other roles. The area class only selects the quota slot.

Exact `0xcc4c0` slot table (classes not listed map to 0):

| slot | classes |
|---:|---|
| 0 | 1–4, 6–10, 12–18, 20–28, 30–37, 39–42, 44–56, 58–67, 72, 74–78, 80–85, 90–100, 106+ |
| 1 | 57 |
| 2 | 73 |
| 3 | 86 |
| 4 | 38 |
| 5 | 11 |
| 6 | 19 |
| 7 | 5 |
| 8 | 43 |
| 9 | 68 |
| 10 | 69 |
| 11 | 70 |
| 12 | 71 |
| 13 | 79 |
| 14 | 29 |
| 15 | 0 |
| 16 | 87 |
| 17 | 88 |
| 18 | 89 |
| 19 | 101 |
| 20 | 102 |
| 21 | 103 |
| 22 | 104 |
| 23 | 105 |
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
  coordinates, within the Euclidean distance window, and with the
  aircraft/time-slot stock to fly the package. Nothing assigns a fixed
  number of packages to a base.
- `0xcadd4` is the window. By the base's alliance byte `+0xb`: groups
  `{0,2,5}` use `[100,145]`, groups `{1,3,4}` use `[120,200]`; a mission of
  type `0x19` uses `[200,500]`. The **lower bound only sets a flag** (`+4`);
  the call still returns 1 when the distance is below it. Only `d > hi` is
  rejected, so the effective acceptance is `d <= hi`.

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

### Base record: allocation and the four stock arrays

`0xca990` builds a base record from a site record. It allocates 0x53 bytes and
copies:

| new | from site | meaning |
|---|---|---|
| `+0x0b` | `+0x09` | owner side |
| `+0x0c` | `+0x0b` | installation class byte (`'1'`=0x31 airfield, `'I'`=0x49 port, 0x0b/0x56) |
| `+0x0d` | `+0x0c` | name pointer |
| `+0x11..+0x22` | `+0x16..+0x27` | 18 bytes of position/orientation |
| `+0x23` | `+0x32` | value |
| `+0x25` | `+0x30` | `(word >> 1)`, the value in half-thousands |
| `+0x2f` | `+0x31` | secondary class |
| `+0x30` | — | `f(class)` weapon-slot class: 39 for 0x31, 18 for 0x49, 27 for 0x0b/0x56, else 0 |
| `+0x3b` | — | second class code from `0xda70c` |
| `+0x32` | — | 0 (plan state, filled later) |
| `+0x4e` | — | word 2 |
| `+0x50` | `+0x36` | word |

Four byte arrays are then allocated and cleared. Their lengths come from the
*high half* of the dwords at `+0x2e` and `+0x39`, which is how the compiler
reads the adjacent words at `+0x30` and `+0x3b`:

- `+0x33` **mob list**, `+0x37` **onm list** — both `+0x30` bytes long
  (39 airfield / 18 port / 27 other)
- `+0x3e` **gbb list**, `+0x42` **gbused list** — both `+0x3b` bytes long
  (2 airfield / 60 port / 12 other)

`cb32c` indexes the mob/onm pair with the mission's slot byte (`mission+0x03`)
and compares `mob[slot] - onm[slot]` against the mission's aircraft count, so
the two arrays are the per-slot stock table. Its length — 39 for an airfield,
18 for a port, 27 for the 0x0b/0x56 classes — is therefore the number of stock
slots, not a fixed 30. The gbb/gbused pair is the parallel table for the second
class code (2 / 60 / 12).

`0xca7e4` and `0xca8f8` are the two class-to-code maps used above: element
class 0x31 gives 39 / 2, 0x49 gives 18 / 60, 0x0b and 0x56 give 27 / 12, and
anything else gives 0.


### A8. Base selection as the original performs it

`0xcb750` is the base chooser. It dispatches on a kind byte at `(%eax)` and,
for the airfield cases, walks a base list from the head and follows the `next`
link (`base+0x4` in one layout, `base+0x0` in the other). For each base it
tests, in order:

- class `base+0x0c == 0x31` (airfield)
- `base+0x32 > 4`
- `base+0x50 == 1` (a word, copied from `site+0x36` by `0xca990`)
- `0xda0b0(kind, base+0x0b)` — a side/role compatibility predicate
- `0xcadd4(...)` — the reach test
- `base+0x11 != ebp || base+0x15 != ecx` — skip the base at the excluded
  position
- `0xcb5f0(...)` — the capacity check, which increments `onm` on success

The first base that passes all of them is returned. **There is no cursor**:
every package re-scans from the head, and a base stops being chosen because
`0xcb5f0` fails once its stock is committed or because one of the predicates
rejects it. The "advance" is a consequence of the state, not of an index.

`OPENEF2000_BASE_SCAN=campaign` switches our tasking to a plain campaign-order
scan of the side's bases, the closest literal reading of that walk. Measured,
it is much worse than the type-ranked order:

| order | fixed | fresh | tactcom | live |
|---|---|---|---|---|
| type-ranked (current) | 1/3, bases 22/26 | 1/1, 24/28 | 2/2, 23/28 | 1/4, 21/25 |
| campaign order | 4/6, bases 12/26 | 4/4, 15/28 | 5/5, 14/28 | 4/7, 11/25 |

So the ranking stands in for the `0xda0b0` side/role predicate, which the
campaign order does not reproduce. The remaining difference must be inside
`0xda0b0` or `0xcadd4`, the two predicates we approximate.

### A9. The two base predicates

**`0xda0b0(al = side, dl = kind, ebx = &list)` — side capability.** It walks the
list at `*ebx` (next at `+0x4`) to the entry whose byte `+0x0b` equals `al`,
then:

- kind `0x09` or `0x0a` always returns 0;
- otherwise it returns `1` when the signed byte at `entry->0x0c[kind]` is
  positive.

So it is a table indexed by **kind** whose entry carries a per-side byte array
at `+0x0c`; the test is `entry->0x0c[base_side] > 0`. It is not a per-base
test.

**Corrected by running it.** The two comparisons at `0xda0be`/`0xda0c3` are on
`dl`, which is the *side*, not the kind: sides **9 (DISPUTED)** and
**10 (NO_ALLEGIANCE)** are rejected outright, whatever the table says. The
probe `re/tools/probe_da0b0.py` builds a synthetic table and calls the original
under Unicorn:

```
  kind | s0 s1 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11
     0 |  1  1  1  1  1  1  1  1  1  0   0   1
   ... |  (identical for every kind)
```

and with only side 2 positive every kind answers 1 for side 2 and 0 elsewhere,
so the array really is indexed by side. Sides 0–8 and 11 pass when the byte is
positive; 9 and 10 never do. Our generator only ever creates bases for sides
0–4, so this predicate cannot change the scoreboard — it is now *known* rather
than guessed, which is all it was blocking.

The table is not a static global: it is a parameter threaded through the
tasking functions. `0xcb750` passes its own third argument straight to
`0xda0b0`, and in the mission builder at `0xcd6bc` that argument is the
incoming `ebx` (`mov %ebx,0x44(%esp)` at entry, reloaded as `0x58(%esp)` after
five pushes at `0xcdadf`). The base list head, by contrast, is
`mission_record+0x1a` (`0xcdad4`). Following the argument one more level up is
what would locate the table.

An attempt to recover it directly from the saved mid-generation dump
(`ss2/membase.bin`) did not find it: scanning physical RAM for nodes with
`+0x0b` = side, `+0x0c` = a mapped byte-array pointer and `+0x04` = a mapped
next pointer yields only a handful of candidates under the best page directory
(`cr3=0x18ae000`, 3822 mapped pages) and no chains, so the table is either
outside the 64 MB of dumped RAM or not laid out that way.

**`0xcadd4(eax = target, edx = base, ecx/ebx = a reference point)` — reach.**
It computes `d = 0x106880(base+0x11, base+0x15, ref_x, ref_y)`, a plain
Euclidean distance, then picks a `(lo, hi)` band from a jump table at
`0xcadbc`:

| condition | lo | hi |
|---|---|---|
| base side 0/2/5 (NATO, SWEDISH) | 100.0 | 155.0 |
| base side 1/3/4 (RUSSIAN, FINNISH, BALTIC) | 115.0 | 233.0 |
| target byte `+0x01 == 0x19` | 233.0 | 509.0 |

The branch direction matters and is easy to get backwards: the unbanded path at
`0xcae9c` returns **0** when `d > lo`, so the band is a *maximum* range, and
`hi` only sets the `target+0x4` "long range" flag. Implementing the band as
`max_range = 155` (western) / `233` (eastern) measured the same as the current
`145/200` on fixed and live but worse on fresh (1/1 → 2/2) and tactcom (2/2 →
3/3), so the current approximation stays until the reference point and the
`0xcad80` gate are known. Implementing it as a *minimum* range (the reversed
branch) is much worse — fixed went from 1/3 to 8/10 — which confirms the
maximum reading.

The ledger is implemented: `GenBase::stock_capacity` / `stock_committed` are
allocated at the class length and filled from the roster, `unused_at` is
`capacity - committed`, and taking airframes increments `committed` exactly
where `0xcb32c` increments `onm`. `--campaign-selftest` checks the length per
class, that nothing over-commits, and that capacity equals the eligible
airframe count. `OPENEF2000_DUMP_STOCK=1` prints the table per base.

**The stock table is not the limiter for the residual strike counts.** Raising
the "can this base still supply" threshold from 2 to 3, 4 and 6 ships leaves
the NATO `INTERD` count at 11 in every case, and the dump still reports four
or more free airframes at the eleventh package. So the two extra `INTERD`
packages and the two extra `TIMESLOT` rows are a target-list effect, not a
stock effect.

### A5. Airfield-denial target split — fixed

Extracting each package's launch base from its `WAYPOINT 0 … TAKE_OFF` line
gives the exact base sequence in the captures. All four agree:

| side | launch bases | targets |
|---|---|---|
| NATO | (118,42) ×5–6, then (66,134) ×3 (fixed and live also insert one (118,67)) | 3 Vaernes + 3 Orland + 3 Bodo |
| RUSSIAN | (103,159) ×2, then (121,154) ×3 | 2 Kristiansand + 3 Rygge |

Our base sequence already matched both sides, so only the target cursor was
wrong. The rule that reproduces both splits is: airfield denial spreads over
at most **three** enemy airfields and each carries at least **two** packages,
so

    targets    = min(airfields, min(3, max(1, packages / 2)))
    block_size = max(1, packages / targets)
    block      = min(package / block_size, targets - 1)

Nine NATO packages give 3+3+3; the Russian five give 2+3. This is
`ef::airfield_block`, used by the tasking and covered by a selftest. All four
captures now match the capture's NATO and Russian `AF_KILL` target sequence
exactly.

### A6. SEAD and interdiction target order

`SEAD` works outwards from the attacker's own bases: the captured Russian
packages hit the two NATO early-warning sites nearest the Russian airfields,
Blaho (95,137) then Salekinna (126,120), not the first two in campaign order.
Distance is measured to the **nearest attacker base**, not to a centroid: a
centroid is pulled east by the Russian rear bases and puts Salekinna first.
Both sides now match on all four captures.

`INTERD` is **not** distance-sorted: the captured NATO sequence is campaign
order (ports, then POL, then choke points) and sorting by distance breaks it
badly.

The one remaining deterministic strike difference is the single Russian
`INTERD` package, and the dump now explains it. The captured package flies from
Narvic (214,301) and hits Oppdal (109,137). Measured from that base, **none**
of the 37 NATO interdiction areas ahead of Oppdal in campaign order is within
200 units — the nearest is 265 — and Oppdal at 195 is the first one inside the
reach. So the target is *the first area in campaign order the flying base can
reach*, which is the rule we already implement; the difference is the **flying
base**.

The captured bases for the three Russian strike roles are

| role | base | stock of the chosen type there |
|---|---|---|
| `AF_KILL` | Orland (103,159) ×2, then Vaernes (121,154) ×3 | 36, 36 |
| `SEAD` | Bodo (158,234) | 37 (the largest `SU35` count) |
| `INTERD` | Narvic (214,301) | 24 |

so the base is not the first ranked entry, not the nearest to the target and
not the one with the most stock.

Two restructurings were implemented and measured, both worse:

- choose the base first and then the first reachable area: fixed went from
  1 missing / 3 extra to 3 / 5, because our cursor still starts at the first
  ranked base;
- take the base from the shared per-side cursor instead of the reachable
  base: the base stays Vaernes (121,154) and the base match drops to 20/26.

So the base assignment is not the per-area reach search and not the per-side
round-robin. It is the timetable/slot mechanism of A1 — each role's packages
are placed into free base slots — and that has to be built before the last
`INTERD` pair can close.

Residual after this session, per capture (missing / extra strike packages):
fixed 1/3, fresh 1/1, tactcom 2/2, live 1/4. The Russian `INTERD` pair is
common to all four; the rest of the NATO `INTERD` tail varies per run and is
the element-veto problem of B3.

`OPENEF2000_DUMP_INTERD=1` prints the `ILIST` rows (side, name, type, x, y) in
campaign order, which is how the 42-entry NATO interdiction list above was
checked. `OPENEF2000_DUMP_QUOTA=1` also prints the `RBO` rows — the ranked base
order for each strike role.

### A7. Base cursor — what the timeslot grid shows

Each base owns a fixed row grid of `480 / slot_minutes` rows covering the
eight-hour turn (240 rows of two minutes on an ordinary airfield, 480 of one
minute on the two large classes, 32 of fifteen minutes in a port). A package
reserves one row for its take-off and one for its landing, and a row that
overflows the window clamps to the last row.

Rygge in the fixed capture flies five airfield-denial packages with take-offs
at 1:24, 3:00, 3:52, 4:58 and 6:18 and landings up to 7:58 — the sixth would
have to land after the window, which is why the next package goes to
Gardemoen. So the cursor advances on a **time-window** conflict, not on stock
and not on row exhaustion: Rygge uses 35 of its 240 rows.

The ranked base orders our generator produces are

```
NATO    AF_KILL  118,42  66,134  118,67
NATO    INTERD  118,67  66,134  118,42
RUSSIAN AF_KILL  103,159 121,154 214,301 ...
RUSSIAN INTERD  121,154 214,301 ...
RUSSIAN SEAD    121,154 103,159 158,234 201,298 214,301 ...
```

The Russian `AF_KILL` order matches the capture (Orland then Vaernes, advancing
when Orland's window fills).

**A serial take-off window was implemented and falsified.** The model gave each
base a grid of `480 / slot_minutes` rows and serialised packages
(`next_row = landing + 1`, duration `clamp(a*route + b, 60, 300)`), which caps
a two-minute base at five packages. Measured:

| variant | fixed | fresh | tactcom | live |
|---|---|---|---|---|
| window on `AF_KILL` only | 1/1, bases 22/26 | 1/1, 24/28 | 2/2, 23/28 | 1/4, 21/25 |
| window on all strike roles, per (base, role) | 2/1, 19/26 | 4/1, 19/28 | 4/2, 19/28 | 2/2, 18/25 |
| one window per base (shared) | 5/1, 18/26 | 7/1, 18/28 | 6/1, 19/28 | 4/1, 18/25 |

The first row is identical to the current baseline, so the window never binds
for `AF_KILL` — its base advance is already explained by stock. The other two
rows are worse. The decisive datum is the capture's own timetable: Gardemoen
launches **one** `AF_KILL` and **seven** `INTERD` packages, i.e. eight packages
from one base, which a five-package serial window cannot hold. So the
interdiction base is not window-driven, and A1 as a serial window is not the
missing rule.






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
reconstructed image and calls original functions with crafted records.

A second, complementary oracle is a DOSBox-X save state taken while the
original is generating a campaign. The state is a zip of raw deflate members;
the `Memory` member is `[MemoryBlock 136][guest RAM][mhandles][page handler
index]`, so the 64 MB of guest RAM can be sliced out exactly (`re/tools/
savestate_extract.py`). The `CPU` member carries `cr3`, and the page directory
lives inside that RAM, so linear addresses in the guest can be translated back
to physical bytes (`re/tools/live_areas.py`). This is what confirmed the base
record layout above: all 543 area names are present in a mid-generation dump,
and the record field offsets match the listing exactly. It has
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

**`campstat.cg` is a text file in the CAMPAIGN.CG schema, and it exists.**
`0x1f83c` parses it with the same token reader as `CONFLICT.CG`: `SSNAME`
records, `MOB`/`PIL`, allegiances, then the 40×40 zone map. The extra part is
the per-element health block. After an `SSNAME` line the tag is either `ALL`
(every element value = 100) or `CV` followed by one line of `count` values,
where `count` is the first trailing SSNAME number (the element count, not a
fixed 30). `0xd88b4` only forces element values to 100 when
`DAT_001907b2 != 0`; the generation branch sets `b2 = 0, b4 = 1`, so the values
come from `campstat.cg`. The shipped `CONFLICT.CG` is all `ALL`, which is why a
round start has no veto.

A real `campstat`-format state ships with *EF2000 Reloaded*
(`user/Campaigns/3DFX/Singleplayer/campaign.cg`, 2022): 543 areas, 12 of them
`CV` with explicit element health (Vaernes 31 values, Orland 32). Its paired
`mission.cfg` is an independent oracle. The parser used to read a fixed 30
values, which misaligned the token stream for 31/32-element areas; it now uses
the element count and round-trips all 543 records (12 CV blocks identical).

**Veto thresholds, confirmed from the image.** `_DAT_0016f9a4 = 0.5` (`'I'`),
`_DAT_0016f9ac = 0.65` (`'1'`), `_DAT_0016f9b4 = 0.4` (generic). Applying
`0xcc624` liveness plus the `0xca2e0` veto to the 2022 campaign's CV values,
**17 of 18 captured strike targets pass**. The single failure (`Sandane`,
class 98) is a model whose `.ssd` is not in the shipped archives
(`ss\v_pwrtwn.ssd` is absent), so its element types/strengths cannot be built
— a data gap, not a rule error.

**Base choice, decoded from the capture.** The captured strike bases are the
first fit over candidates ranked by the role's strike-type list, then by base
index — not by area order and not by nearest distance:

| side | role | captured base sequence |
|---|---|---|
| NATO | `AF_KILL` | Rygge (Vaernes, Orland), Molde (Bodo) |
| NATO | `INTERD` | Gardemoen for most, Molde for Bodo Dock and Rokland |
| Russian | `AF_KILL` | Orland (Kristiansand), Vaernes (Rygge) |
| Russian | `INTERD` | Narvic (Oppdal is its only in-range area) |
| Russian | `SEAD` | Bodo (Blaho, Salekinna) |

This falls out of the ranked first fit with the `0xcb750` condition
`4 < base+0x32` (>4 eligible airframes). Rygge has `TORNADO` 20 and ranks
first for `AF_KILL`; Gardemoen has `F117A` 22 and ranks first for `INTERD`;
Molde has `F111R`/`HARRIER_GR6` 24. Kristiansand (only 2 `TORNADO`) and
Bergen (fighters only) are correctly skipped. The captured base also changes
*within* an area — the fixed run's sixth `AF_KILL` package leaves Rygge for
Gardemoen when Rygge's eligible stock falls to four — so the base is chosen
per package and stock is consumed as packages are built.

**Flight size.** The captured `FLIGHT` ship count equals the number of
`LEAD`/`TWO`/… target rows, and it is the airframes the base still holds of the
chosen type, capped at **4** in the west and **6** in the east. That is why
Orland's first package is a 2-ship (`TORNADO` two left), Vaernes' last is a
3-ship, and every Russian package is a 6-ship. Sizing the flight this way cut
the fresh strike total to 28 vs the capture's 28 and lifted the captured bases
to 19/26 (was 18); before, six-ship AF_KILL packages consumed 48 strike
airframes against the capture's 33 and dried the bases early.

**The pre-filter was wrong, not the stock.** A 191-Manhattan `near_friendly`
gate dropped `Rokland` by one unit (Molde is 192 Manhattan but 136
Euclidean), and a Euclidean replacement dropped `Steinkjer Tn`. The list is
now unfiltered: `0xcadd4`'s Euclidean window is enforced by the base scan, so
a second gate is both redundant and inconsistent. Per-package viability now
requires only the smallest package (two ships), matching the captured 2-ship
remainders. With those two changes the **fresh oracle's NATO side is exact**:
`AF_KILL` 9/9 and `INTERD` 11/11, targets and counts; the only role-count
difference left is the extra Russian `AF_KILL` package. Missing targets fell
4 -> 3, bases 20/28.

**The ground weapon rule matches `0xbd96c` exactly.** The original draws
`pick = rng % 10` once per group, then `parity = rng` once per unit; on an odd
parity the west map is `<5 → Patriot (14)`, `5-7 → Rapier (17)`, `8-9 → Vulcan
(8)`, and the east map is `<5 → SA-11 (23)`, `5-7 → SA-6 (22)`, `8-9 → ZSU
(26)` — identical to `kWestDefence`/`kEastDefence` and the current code.
`0xda6c0` returns 3 units for the airbase class byte (49) and for 73, 2 for 11
and 86, and `rng % 2 + 1` otherwise; a fixed-clock airfield is 8 groups × 3
units = 24, confirming it. So the fresh gap is **not** the weapon rule.

The fresh divergence was the **first-turn marker draw count**. The old
rejection loop (draw until outside `{3,5,6}`) happened to consume the right
number for the fixed seed but ran long for the fresh one, shifting the whole
ground stream. The sampled generator consumes **exactly two** marker draws;
forcing two keeps the fixed ground at 2519/2519 and the state replay at
543/543, and drops the fresh ground mismatches **471 -> 66** (units 2493 vs
2497). `OPENEF2000_MARKER_DRAWS` overrides the count for experiments.

**The inter-pass count is state-dependent, not nine.** With the matching count
the ground is exact for every capture:

| capture | between draws | units | area mismatches |
|---|---:|---:|---:|
| tactcom (first campaign) | 4 | 2510/2510 | 0 |
| fresh (first campaign) | 5 | 2497/2497 | 0 |
| fixed-clock (turn 2) | 9 | 2519/2519 | 0 |

`--campaign-between N` exposes it (default 9). The call graph settles where the
draws come from: the victory loop itself (`0xbe900`, `0xbe968`, `0xd86d8` and
their `0xca2e0`/`0xcd620`/`0xca084`/`0xbf65c` callees) contains **no** caller
of `0xb2467`. Across the whole between-pipeline (30 functions from `0xbee2f` to
the second `0xbd96c`) only two consume RNG:

- `0xd88b4` — one draw per site whose class byte `+0xb` is `'1'`/`'I'`/`0x0b`/`'V'`;
- `0xd8ac0` — one draw per damaged element (testbench-confirmed).

So the inter-pass count is the net of the value and repair passes, not a
victory-loop count. A joint scan of both knobs over `marker 0..6 ×
between 0..12` gives `(2,5)` alone for the fresh seed, but *five* pairs for
tactcom — `(0,4) (2,4) (3,4) (4,4) (6,4)` — all with `between=4`. The two
knobs therefore trade off: only the combined pre-ground budget is pinned, and
the fresh's uniqueness is not enough to fix the split. The true marker count
and the true `0xd88b4`/`0xd8ac0` counts need the runtime record. `0xd94ac`, `0xd8710`, `0xf8388`, `0xf8358`, `0x1f83c`,
`0xd9af8` and the rest consume none. The captured `CAMPAIGN.CG` is all `ALL`
(0 `CV` areas), so the fixed run's repair draws live only in the missing
`campstat.cg`; the fresh/tactcom 5/4 are the `0xd88b4` special-class draws.
Deriving them needs the runtime class byte `+0xb`. The chain is now traced:
`0x4bd00` → `0x4b948` sets `area+0xb = record[0]` and `area+0x2a =
record[+2]` from `0x4b910` → `0xaf9d0`/`0xafa20` (the `ss\loadtarg` table in
`DAT_00475a90`). The shipped table is a text block in `DID1ST.DAT` whose rows
end in a `;class` comment (`;40`, `;47`, ...), but using that comment would
make the special set match no area and leave every value at 1000, while the
captures draw thousands for ~50 areas. So `record[0]` is the **shape/model
class**, not the `;class`, and `+0x2a` is the shape's element count.

The record format is now decoded: `0x4b970` (`TARGETS` / `TARGET_AREA_DATA`,
with the `targpos` element) walks the record returned by `0x4b910` as a short
array and writes 21-byte elements: `element[0] = (char)*psVar4` (type),
`+7/+9/+b` = the signed x/y/z (rotated for shapes 0xb4/0xb5/0x10e), `+0x11` =
heading, and the element's first non-zero short is the start of the sequence.
`0x4b948` reads the record header: `+0xb = record[0]` (the class) and
`+0x2a = record[+2]` (the element count), so `+0xb` is the target record's
class byte, not the `.sss` label list's first kind (airfld_1 starts at 55) and
not the table `;class` (40-47). The remaining unknown is the header byte
written into `DAT_00475a90` by the `loadtarg` builder. `0x4b948` and `0x4b970`
look up **named records** in that database: the literal `TARGET_AREA_DATA`
(0x164458) supplies `+0xb`/`+0x2a`, `TARGETS` (0x16446c) supplies the element
shorts, and `targpos` (0x164488, via `0xab4ba`) selects an area's slice. The
database is **not shipped**: a raw `grep -abi loadtarg` over every shipped `DID*.DAT` and over the
TACTCOM medium finds nothing (the
only hit is the error string inside the executable), and no `ss\loadtarg.c`
exists on disk. It is therefore generated at start-up or by the original
installer, so the class byte cannot be read statically from the shipped
artifacts.

Turning off the knob requires a guest memory dump of the site records /
victory loop at generation (`0xca2e0`, `0xcd620`, `+0xb`, `+0x2e`), because
the static tables do not carry the values that select the draws. The same dump
would settle the Russian `INTERD`/`SEAD` base order and the `0xda39c`
`+0x2e` package pool.

Both first-campaign captures (`fresh` and `tactcom`) mismatch the generator on
~471 of 501 areas, yet `BEDFORD_1` is exact (1278/1278 on fresh) and the total
differs by only 13. The deltas are weapon classes (fresh needs SA-11 +51,
SA-6 −27, Vulcan −17, Patriot −7, Rapier −7, ZSU −6). The two roster passes
give 2544/2510 GB, neither 2497, so the first campaign is not simply pass 1.
Because the weapon rule itself matches `0xbd96c`, this mix is the *symptom* of
the stream misalignment described above, not a separate weapon assignment law.
`OPENEF2000_DUMP_GROUND` prints the GB count per pass and the clock state.

**`0xcd184` is the kill-mission scheduler, not strike.** `0xca100` calls
`0xcd184` with role codes `0xf`/`0x10`/`0x11`; those are the three "kill"
roles, gated on the base's per-type capacity/committed arrays
(`base+0x33` vs `base+0x37`):

| role | check | type ids | meaning |
|---:|---|---|---|
| `0xf` | `0xcd330` | 0x23/0x24 = 35/36 | E767 / A50 → AWACS_KILL |
| `0x10` | `0xcd2dc` | 0x20/0x21 = 32/33 | R767 / IL78M → REFUELLER_KILL |
| `0x11` | `0xcd384` | 0x22 = 34 | J767 → JSTARS_KILL |

**SEAD is a separate scheduler, and base roles are a capability byte.**
Before `0xca100`, `0xbec20` calls `0x106ab0` -> `0x1078fc`, which is the SEAD
tasking. It iterates the base list (`0x190778`) and the EWR/target list
(`0x1907a0`); a base is considered only when `base+0xc == 'I'`,
`base+0x50 != 0`, `base+0x32 != 0`, and the target EWR has `+0x25 != 0`. The
strike scheduler `0xccdcc` instead requires `base+0xc == '1'`. So `+0xc` is a
**base role/capability char** ('1' strike, 'I' SEAD), not an aircraft-derived
property — which is why Russian SEAD flies from Bodo even though Vaernes has
the same SU35. The same byte explains the strike base order: `0xccdcc` gets
the `0x190778` list (cleared at `0xbec79`, built by `0x106ab0`'s caller chain)
and keeps only `+0xc == '1'` bases.

The role byte is parsed from the input record, not the OOB: `0x1f514` reads a
kind into `+0xb` (0/1/2) and then stores the result of `0x1e384`/`0x1e3d8`/
`0x1e428` into `+0xc`. So `+0xc` is another field of the same input table,
which is why it cannot be derived from the aircraft types.

**The `;class` → slot → representative route is ruled out.** Mapping the
shipped `;class` through `0xcc4c0` and taking the 24-word representative
array gives a slot distribution of `{0:455, 8:1, 13:18, 19:69}`; 455 areas
land on representative 49, which is in the `0xd88b4` special set. That would
draw 455 thousands, not the 9/5/4 inter-pass counts, and would make the
thousands uniform over 1–5 rather than the captured 298/195/50 skew. So
`site+0xb` is not the target `;class` or its slot representative; it is the
`loadtarg` record[0] field.

**The Russian strike set is deterministic and identical in all three
captures.** Fixed, fresh and tactcom all fly exactly:

| role | target | base | first flight |
|---|---|---|---|
| AF_KILL | Kristiansand ×2 | 8 | 6 SU35 |
| AF_KILL | Rygge ×3 | 6 | 6 SU35, 6 SU35, 6 SU34 |
| INTERD | Oppdal | 12 | (v_suptwn) |
| SEAD | Blaho, Salekinna | 9 | EWR sites |

So the Russian `AF_KILL` count is **5**, not the hard-coded 6, and the bases
are 8×2 then 6×3. This is now implemented: `kRoles` uses 5, the base cursor
advances when the *fighter-bomber* types (`SU35/SU34/SU27/MIG29`) are gone
rather than when every strike type is, and the escort falls back to the next
strike type when the strike flight has taken the primary. Base 8 therefore
stops after its two Su-35 packages and base 6 flies three (Su-35, Su-35,
Su-34). The Russian flights are 3,2,3,3,2 against the capture's 2,2,3,3,3
(13 each). Fresh role counts and strike total are now exact (28/28) and the
fresh timetable is 451/451. **`0xd8ac0` on the real TARGPOS list does not reproduce the low part.**
Calling `0xd8ac0` with the `airfld_1`/`trond` TARGPOS element kinds, health 0,
strength from `0xd9bd0`, and the campaign seed gives per-element healths whose
sum/5 is Vaxjo 18.4, Kristiansand 17.4, Rygge 25.0, Gardemoen 18.0, Bergen
16.2, Molde 16.4, Vaernes 24.4 against the capture's 18, 7, 11, 13, 14, 12, 13.
Vaxjo's captured damage is 18 for all three seeds, but sum/5 is 18.4/20.4/16.2,
so the low part is not a fresh-RNG damage count — it is carried from the input
state or fixed. This closes the direct `0xd8ac0` route to the value low part.

**Best-effort stock composition was tried and reverted.** Using
`unused_at(base, type)` as the capacity-minus-committed proxy and emitting
the strike flight plus up to two further 4-ship type-flights gave the fixed
NATO `AF_KILL` sorties `3,3,2,2,1,3,3,3,3` (23) against the capture's
`2,3,3,2,2,3,2,1,1` (19). The timetable stayed 452 vs 450 and the strike
count 28 vs 26, so the change was neutral on parity and further from the
capture; it was reverted. The capture's first package at a base flies one
extra, the next two fly two, but Orland's later packages fly one — a pattern
the per-type spare count does not reproduce.

**The `MISSION` sortie field is a reservation count, not a quota.** The
`MISSION PLANE ... %hd %hd %hd` writer (`0xc07ac`) prints `[record+0x12]`,
which `0xcbf44` sets from `0xcb5c0()`. `0xcb5c0` counts the non-zero 10-byte
entries in the mission's flight array (`record+6`), and those entries are
filled by the per-type reservation `0xcb32c`. `0xccdcc` only sets the
*attempt* count: `0xcc8bc` returns the `0x109d44` composition-list length
before `%` (at most 8), divided by `site+0x4e` (1/2/4/6), then by 4 (or 8),
clamped to 4 (or 8) and capped at 2 when `site+0xb == 0`. Because the list is
eight bytes the quota is at most 2, so the capture's three-sortie packages
come from the reservation path (each `0xcb5f0` builds two groups) or the
alternate scheduler `0xce930`, not from the simple quota. The deciding input
is `capacity[type] - committed[type]` (`base+0x33`/`base+0x37`), which is the
runtime base record.

The fixed run is 452 vs 450 because its NATO
`INTERD` quota is still 11 against the capture's 9 (the two extra packages
are `Malm Tn` and `Steinkjer Tn`). That cap is downstream of the NATO
`AF_KILL` flight composition: the capture flies 19 `AF_KILL` sorties
(2,3,3,2,2,3,2,1,1) against our 17, so its base 3 has four fewer EFA left
when the 10th `INTERD` area is reached. The roster is not the cause: both
installed data sets and both seeds produce 11 `INTERD`
packages in our model, and the supply threshold (`need` 3/4/6/8) does not
drop it either. Closing the gap needs the per-type `capacity`/`committed`
arrays behind `0xcb32c`, i.e. the same runtime record table as the value low
part.

**The fresh 543/543 was a self-replay, not a fresh result.** One installation's
`CAMPAIGN.CG` is byte-identical to the fresh capture (same header seed
1795287667), and `--campaign-generate` defaults the state to
`data/CAMPAIGN.CG`. Pointing `--data` at that install therefore replays the
capture as its own input and reports 543/543 values. With the same `.ssd`
models but no `CAMPAIGN.CG` in the data dir, the fresh values are **267/543**.
The low component is carried state; it is not computed by a damage formula
that the shipped `CONFLICT.CG` can seed.

**The extra Russian `AF_KILL` package is not label-derived.** Kristiansand
(2 packages) and the 3-package airfields have these `.ssd` statistics:

| area | model | live labels | distinct | HAS2 | HANGAR8 | TILE_ROOF | CYL_VESS | RUNWAY |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Kristiansand | airfld_1 | 14 | 7 | 0 | 3 | 4 | 2 | 1 |
| Rygge | ryggeq | 14 | 8 | 4 | 2 | 1 | 3 | 1 |
| Vaernes | trond | 15 | 7 | 1 | 6 | 0 | 2 | 2 |
| Orland | orland | 12 | 6 | 0 | 3 | 4 | 2 | 1 |
| Bodo | bodo | 14 | 8 | 2 | 3 | 2 | 1 | 1 |

Orland (12 labels, 6 distinct) flies 3 packages while Kristiansand (14, 7)
flies 2, so no count, distinct-type, or per-kind statistic separates them.
The per-target cap is the runtime `+0x2e` field, not the label table.

**`0xda39c`'s list is `0x190778`.** Traced through the call chain:
`0xca100` passes `esi = 0x190778` to `0xcc84c`; `0xcc84c` counts it with
`0xca0c0` and calls `0xcc6ac(eax=edi, ecx=esi)`; `0xcc6ac` stores `ecx` and
hands it to `0xda39c` as `EDX`. So `0xda39c` iterates the **mission/target
list** at `0x190778` (the same list `0xcc84c` counts), not the site list. Its
records carry a type byte at `+0xb` matching the mission code (5/6/7) and the
`+0x2e` count; they are flight-plan/target entries built by the list builder
(`0x106ab0`'s chain), not target elements. The `+0x2e` field is therefore on
those entries and needs the list builder's data. The four lists
`0x190778/77c/780/784` are only ever *cleared* by direct stores
(`0xbec79`, `0xbee99`, `0xbf082`); the builder appends through the address
(`*ptr`), which the disassembly does not resolve to a direct store.

The builder chain is now confirmed: `0xaa913` is only a two-byte string copy,
and `0xbb150` calls `0x4bf0c` -> `0x4bd00`, which allocates each 0x38-byte
area and fills `+0xb`/`+0x2a` from `0x4b948` (`loadtarg` record[0]/[+2]) and
the element array from `0x4b970`. So the area list, and therefore every
`+0xb`/`+0x2e`/health value, is produced by the `loadtarg` table at
`0xbecd4`; the scheduler lists are then derived from it. The table is the
single input for the remaining strike/base/value gaps.

**The strike count is target-driven, not base-major.** The capture's NATO
`AF_KILL` packages per base are Rygge 5, Gardemoen 1, Molde 3, while the
generator's eligible sums are Rygge 32, Gardemoen 34, Molde 38. Gardemoen has
*more* eligible airframes than Rygge yet one package, so the count is not
`eligible / divisor` and the base-major `0xccdcc` cannot set it. The count is
the per-target `quota[slot]` (3 per airfield area), and the base is first-fit
per package; the residual (the third Kristiansand package) is the `0xda39c`
per-target pool, not the scheduler. This removes the base-major scheduler as
a route to the strike-count parity.

**`0x109d44` returns flight-composition lists, not the strike base.** The
immediate lists decoded from the switch are plane type ids: `BL=2` -> {JAS39
(6), F16 (3)}, `BL=3` -> {F18 (4)}, `BL=4` -> {MIG27 (13), MIG21 (12)},
`BL=5` -> {F16 (3)}; the default branch returns transports/AWACS/tankers
(R767 32, E767 35, J767 34, C17 25, HERCULES 24, CHINOOK 29) and the 0x19
branch the all-types list. These are the *aircraft that fly* a mission, which
`0xcc8bc` then sums against `base+0x33`/`base+0x37`. Calling `0x109d44` in
the testbench faults in the game allocator (`0xda500`), so the list cannot be
enumerated that way without initialising the heap.

So `0xca100`/`0x109d44` do not carry the strike base order. Correction to the
earlier note: `0xccdcc` receives its own base list at `0x190778`, not the
`+0xb`-sorted site list at `0x1907a8`. That list is built before the scheduler
(`0xd9e8c` computes a per-base proximity score at `base+0x27`, dividing each
base's summed distance to nearby same-side bases by the side total;
`0xcbda4` cross-links `base+0x31`). The order is therefore the `0x190778`
builder's order/score, still not the target `;class`; it remains to be read
from the list builder rather than from the `+0xb` sort.

**The tasking dispatcher (`0xca100`) runs two passes.** `0xbec20` calls it
once per mission type (15/16/17 on the stack) with the lists at
`0x190778/77c/780/784/790/798/a0/a8`. It first calls `0xccdcc`, the
**base-major scheduler**: for each base it sums eligible airframes with
`0xcc8bc` and creates `sum / divisor` packages (`0x4e` mode 0..3 → /2, /1,
/4, /6, then /8 clamped 8 or /4 clamped 4), testing each with `0xcb5f0`.
Then it calls `0xcc84c`, the **target-major loop**, which walks the target
list and applies the per-area `quota[slot]`. So the base is fixed during the
base-major pass and the target attaches afterwards; our generator does the
opposite (target first, then base).

The base order is the **slot-sorted site list** at `0x1907a8`: `0xf8388`
groups sites by the 24-word array at `0x1907ee`, which is exactly the
slot→representative-class map from `0xcc4c0`
(`49,57,73,86,38,11,19,5,43,68,69,70,71,79,29,0,87,88,89,101,102,103,104,105`).
Classes not in the map — including airfield classes 40-47 except 43 — keep
their relative (area) order. The `0xbe9c4` "shuffle" call at `0xbef71` passes
`ecx=10, ebx=49, edx=24`; its first comparison is `50 >= 10`, so it is a
no-op and the array is static.

This does not yet explain the Russian bases: area order puts Vaernes (6)
before Orland (8), yet the capture flies Kristiansand from Orland and Oppdal
from Narvic. Nearest-fit does not explain it either (Vaernes is 0.6 nearer to
Kristiansand, and only 21 from Oppdal). The remaining candidate is the base
record's real position (`+0x11/+0x15`) rather than the area centre, which the
testbed can settle.

**Role type-list reservation: measured, not the discriminator.** A
`0xcc8bc`-style pool (capacity sampled over `role_preferred`, consumed per
package) was implemented and lowered the scoreboard (bases 7/26), so it was
reverted. The reason is visible in the capture: CAP and INTC consume exactly
the same eight and two ships at Vaernes (121,154) and Bodo (158,234), so
Vaernes is not more exhausted than Bodo. The Russian `SEAD` base move to Bodo
is therefore not a stock effect; it is the base-order/type-list selection
itself. The Russian `INTERD` base (Narvic) and the extra `AF_KILL` package
(the `0xda39c` element pool) remain open.

**Implemented.** `campaigngen.cpp` now builds each area's full label-kind
list and carries the `CV` health from the previous state, and applies
`0xcc624` + `0xca2e0` before adding an area to the airfield/interdiction/radar
target lists. The veto is gated on `CV` data: `ALL` areas are undamaged, and a
few models (`ctydoccr` reports all-zero kinds) are not parsed reliably, so an
unconditional veto would drop valid targets. Set `OPENEF2000_DUMP_VETO=1` to
print each dropped area. Fresh and fixed-clock outputs are unchanged
(ground 2519/2519) because neither has `CV` data; a state that carries `CV`
blocks now filters correctly.

**Replay result (fixed point).** Feeding the fixed-clock capture as
`--campaign-state` now reproduces **ground 2519/2519 and area
value/low/side/counts all 543/543 at offset 0, with air defence 476/476**.
Two fixes made the replay a fixed point:

1. The clock draws are unconditional (see above), which aligned the stream.
2. The initial 120-unit Russian advance is a **first-campaign** rule. It was
   re-applied on every regeneration, flipping more areas to Russian:
   sides fell to 448/543, the ground-to-area side/position link broke, and
   air defence collapsed to 2 NATO missions. Gating it on
   `previous == nullptr` restores the state's front.

The only remaining replay deltas are the two strike packages the plain state
cannot veto and a NATO/Russian sea-supply convoy swap; a state with `CV`
blocks is still required to replay the element-dependent parts exactly.

**`.ssd` label table is decoded; the template is not raw file data.** The
label table starts with a `31 00 <count:word>` marker and then `<count>`
20-byte records (`name[8], pad2, kind:word, x:int32, y:int16, z:int16`).
`airfld_1`/`trond`/`ryggeq`/`orland` carry 30/31/32/32 records. The element
template that `0x4b970` consumes is a **runtime 21-byte array** built by the
shape loader (`0xf8118`/`0xf81c4`), not a table stored in the `.ssd`; the file
bytes before the label table are shape geometry/bytecode. So the type chars and
`shape->[2]` must come from the loader, either emulated or dumped from guest
memory, not parsed directly.

**Correction: the label kind *is* the element type char.** An earlier note
claimed the opposite. It was a script error (wrong airfield-class set and side
mapping), not a property of the format. The evidence is direct: the captured
`LEAD TARGET` names match the label kinds exactly — `trond` (Vaernes) carries
`HANGAR8` (51), `HANGAR4` (52), `RUNWAY` (55), `TILE_ROOF_BUILDING` (30) and
`CYLINDRICAL_VESSELS` (44), which are precisely the names in the Vaernes strike
missions. `0xd9bd0` therefore indexes label kind, and `0xcc624`/`0xcc650`
liveness is computable from the label table: `strength != 0` for a healthy
element. `bridge1` (kinds 21/22, strength 95/50) and `early1` (1/2/3/4/9, all
live) are live, matching the captured `Rokland`/`Ruyrvik`/`Malm`,
`Blaho`/`Salekinna` targets. Only the element **value** (the low component) is
not in the label table.

**Fresh-campaign oracle.** The `fresh-20261121-140151` and
`tactcom-20261121-140602` captures are first campaigns with no prior state, so
they are the correct acceptance target for a round `CONFLICT.CG`. Both give
strike totals **9 / 11 / 5 / 1 / 2** (NATO `AF_KILL` 9, NATO `INTERD` 11,
Russian `AF_KILL` 5, Russian `INTERD` 1, `SEAD` 2), 28 packages in all. The
generator gives 9 / 11 / **6** / 1 / 2, 29 packages; the only residual is the
third Russian `AF_KILL` attempt at Kristiansand.

The fresh target sets are area-major in campaign order, one package per
non-airfield area:

| side | role | targets (campaign order) |
|---|---|---|
| NATO | `AF_KILL` | Vaernes ×3, Orland ×3, Bodo ×3 |
| NATO | `INTERD` | Trondheim, Bodo Dock, Molde Dock, Albuskjell, Bukkavik, Rokland, Ruyrvik, Malm, Trofors Tn, Malm Tn, Steinkjer Tn |
| Russian | `AF_KILL` | Kristiansand ×2, Rygge ×3 |
| Russian | `INTERD` | Oppdal |
| Russian | `SEAD` | Blaho, Salekinna |

Each area's package count is `quota[slot]` attempts; a non-airfield yields one.
The strike-flight size varies per package (Vaernes 4, Orland 2, Bodo 4, Rygge 6)
and Kristiansand's second package carries only **two** target elements before a
third attempt finds nothing. The element pool per installation is therefore
finite and partly consumed by earlier packages; the exact size is the runtime
template count (`shape->[2]`, `site+0x2a`), which is not stored as a raw table
in the `.ssd`. Concretely, `0xda39c` accepts an attempt only when the area has
an element of the required type whose template byte `+0x2e` equals 2; the
element array is the runtime 21-byte record, so this count is not in the label
table. That pool is what makes Russian `AF_KILL` 5 rather than 6: the generator
emits the full quota of three Kristiansand packages while the original's third
attempt has no qualifying element left. The flying base is the first
friendly base that can reach the area. The Russian
`INTERD` base is Narvic (214,301), for which Oppdal is the only enemy
interdiction area within 200; the `SEAD` base is Bodo (158,234), and the two
nearest live NATO radar sites are Blaho and Salekinna. The Russian `AF_KILL`
split is Orland (103,159) for Kristiansand and Vaernes (121,154) for Rygge.

**Why the fixed-clock set is smaller.** `0xd88b4` only forces `e[5] = 100`
when `DAT_001907b2 != 0`. The campaign-generation branch of `0x581d8` sets
`b2 = 0, b4 = 1`, so element values are *not* reset: they are whatever
`campstat.cg` loaded. The `0xca2e0` veto thresholds (generic 40%/26, `'1'`
65%, `'I'` 50%) then remove the two extra NATO `INTERD` areas in the
fixed-clock capture (it has 9, the fresh run 11). This is the same carried
input as B3.

**Mod-n² stride search.** Under the one-draw rule a package's raw draw is
fixed mod `n²`: the three n=6 packages imply `r ≡ 10, 25, 4 (mod 36)`. A
600-draw window contains `10,25,4` at only `(start 164, gap 24)` and
`(430, 43)`, but applying either (`--task-skip` + per-package pre-draw) gives
2/4, 6/3 and 3/2 corridor matches — worse than the default 7/7. Both are
coincidences; the tasking streams are not a simple stride apart.

**One draw selects both corridors.** The capture's picks are reproduced
better by a single draw per package: outbound `= r % n`, egress `= (r / n) % n`.
Two independent draws gave 5/21 outbound and 5/21 egress; the one-draw rule
gives **7/21 and 7/21** at the default stream position (and 7/8 with a
pre-tasking skip of 2). This is now the default; `OPENEF2000_CORRIDOR_MODE`
restores the two-draw behaviour.

**Corridor stream probe.** `build_strike_route` picks the outbound and egress
corridor with two `rng.range(corridors.size())` draws. `OPENEF2000_TASK_SKIP`
advances the stream just before air tasking; scanning it against the
fixed-clock capture gives:

| pre-tasking skip | outbound exact | egress exact |
|---:|---:|---:|
| 0 | 5/21 | 5/21 |
| 38 | **9/21** | 5/21 |
| 50 | **9/21** | 6/21 |

So the corridor rule is close and the tasking stream is offset by roughly
38-50 draws. The pick is RNG-driven, not a feature: three consecutive packages
with the *same* base/target and the same six candidates chose outbound 4, 1, 4
and egress 1, 4, 0. `OPENEF2000_DUMP_CORRIDOR` now also prints a 12-draw window
from the current state; the first aligned package matches at skip 38, but the
second already diverges (capture `(1,4)`, our window has no `(1,4)` at any of
the next 12 positions), so the original consumes a different number of draws
*between* packages. Using the low 16-bit word for the picks gives 6/6 at skip
0 but 5/3 globally (`CampaignRng::range` low word), so it is not the rule. A
per-package pre-draw (`OPENEF2000_CORRIDOR_PRE`) also fails to accumulate:
`pre=1` gives 8/21, never 21. Using the three same-list packages as a stride
constraint — capture mod 6 `(4,1) (1,4) (4,0)` — and scanning a 400-draw
window for a start and stride that reproduce the sequence yields only one
solution, `start=212, stride=77`; a 77-draw stride is implausible, so the two
streams have already diverged before the picks. `OPENEF2000_DUMP_CORRIDOR`
prints each package's base/target, candidate count, raw draws and chosen
indices for per-id comparison. The residual tracks the mission order, which
still differs (28-29 packages vs 26), so the corridor cannot reach 21/21 until
the tasking set aligns.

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

**Timetable rows now exact.** The capture spaces take-offs **per package**
(sequential by each package's duration), not in fixed four-package waves:
CAP waves at 0:00/4:14, strikes at 1:24/3:00/3:52/4:58, SEAD at 7:38.
Changing `kWave` from 4 to 1 reproduces the row totals:

| run | rows | CAP take-offs |
|---|---:|---:|
| fixed no-state | **450 / 450** | 162 / 162 |
| fresh | **451 / 451** | 162 / 162 |
| state replay | 451 vs 450 | 162 / 162 |

The state replay is one row high only because it still has two extra NATO
`INTERD` packages (the veto gap). SEAD moved from 0:26 to 5:04 toward the
capture's 7:38.

**Timetable composition.** Take-offs are **2 minutes apart** in both the
capture and the generator (`kSlotMinutes`), so the spacing is right. The
residual is composition and order:

- the capture flies **2–3 flights per AF_KILL package** (689:2, 690:3, 691:3,
  692:2, 693:2, 694:3, 695:2, 696:1, 697:1), while the generator's pattern
  differs (689:3, 690:2, 691:2, ...); that is the 32-vs-29 take-off gap. The
  counts follow base stock (Rygge's Vaernes/Orland packages 2-3, Molde's Bodo
  2-1-1), not a serial cycle. Making the escort unconditional was tested and
  **regressed** the total to 456 rows, so it was reverted;
- the capture orders packages by area/base (690, 689, 692, 693, 691), not by
  mission id, which is the timetable's scheduling order;
- SEAD takes off at 7:38–7:48 (2-minute spacing) with a **single** landing at
  7:58; the other five landings are not in the file. The row grid is
  `kDayMinutes / kSlotMinutes` = 480 rows (8 h); a landing past the end is
  pinned to the last row (`reserve_row`), so it collapses/overwrites. The
  generator keeps six only because it schedules SEAD at **0:26**, not 7:38.
  The collapse is therefore downstream of the **time assignment**
  (`preferred = wave_start + within*spacing + ...`, with `wave_start` advancing
  every `kWave=4` packages by the package duration), which in turn follows the
  area-major package order; it is not a separate landing rule.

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

**The element list is the `.ssd` `TARGPOS` run.** Each `.ssd` ends in a run of
20-byte `TARGPOS` records (`name[8], pad, kind, x, pad, y, z`) preceded by a
four-byte header `{class, pad, count}`. The header `count` is exactly the
`SSNAME` element count for every airfield (trond 31, airfld_1 30, orland 32,
ryggeq 32, bodo 30) and for most installations (portdok 15, suplydok 23,
powerdok 19, politdok 19); `armydok` reads 21 against the capture's 20, the one
unresolved case. The header `count` is the list `0x4b970` allocates
(`count * 0x15` bytes) and `0xd8ac0` damages. The kinds in that run are the
element types `0xd9bd0` maps to strengths.

`parse_ssd_labels` now anchors on the `TARGPOS` record boundary and truncates
to the header `count`. The old generic printable-name scan could start two
bytes late (`armydok` 0x18ec vs 0x18ea, `ctydoccr`, `rig_1`), misaligning the
first record. Anchoring moves the fresh NATO `INTERD` package for Steinkjer Tn
from base 5 to **base 3, which is the captured base**, and lifts the fresh
strike-base score 22→23 (tactcom 21→22) with the fixed run unchanged at
450/450 and 21/26. The fresh timetable loses one row (451→450) because the
capture flies two flights on the two POL_TYPE interdiction packages
(`Albuskjell`, `Bukkavik`) and one on `Ruyrvik`, while our `serial % 4 == 2`
escort rule picks `Ruyrvik` instead. The captured extras run `2,2,2,2,2,1…`
(fixed `2,3,3,1…`, tactcom `2,1,2,2,1…`), i.e. they follow the base's spare
aircraft, not a fixed serial cycle.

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

### A10. Measurement hygiene: the data directory's `CAMPAIGN.CG`

A `CAMPAIGN.CG` left in the data directory silently becomes the previous
state, so a run that looks fresh actually replays it. That is how the roster
stopped depending on the seed: five different seeds all produced 2490 ground
units because they all read the same stale file.

Removing it changes the fresh comparison materially:

| capture | before | after |
|---|---|---|
| fresh ground | 2490, 474 area mismatches | 2493, **66** area mismatches |
| fresh values | 238/543 | **267/543** |
| tactcom ground | 2490, 472 | 2515, 470 |
| live ground | 2490, 472 | 2514, 475 |

The ground count is now seed-dependent, as the original's is. The `fixed`
capture is unaffected because it passes an explicit `--campaign-state`.

The generator now prints a `note: replaying …` line whenever it falls back to
the data directory's `CAMPAIGN.CG`, so this cannot silently contaminate a
parity run again.

### A11. Ground type draws: what was ruled out

The remaining fresh gap is 66 positions that differ in the *weapon type* of a
group, not its size. Two hypotheses were measured and rejected:

- **a uniform draw offset** — sweeping `OPENEF2000_GROUND_SKIP` over
  0/1/2/3/4/5/6/8/10/12/16 draws before the roster pass gives 66 mismatches at
  skip 0 and 237–477 everywhere else, so the stream is aligned at the start of
  the pass and the difference is inside it;
- **one parity per group** instead of one per unit — the captured groups look
  like same-type pairs (two RAPIER, two generic, two M_163), which a per-group
  draw would explain, but it measures much worse: 2546 units and 461 area
  mismatches against 2493 and 66. The per-unit parity is correct.

The first divergence is already at unit 0 of the first area (164,14): the
capture's roster begins RAPIER, RAPIER, BEDFORD_1, BEDFORD_1, M_163_VULCAN,
M_163_VULCAN, ours begins BEDFORD_1, M_163_VULCAN, M_163_VULCAN, … The
air-defence `GROUP` lines then differ in count (5 against 3 RAPIER) because
they consume whatever the roster produced, so the roster type draw is the root
and the `GROUP` counts are a symptom.

The first-group probe answers the mapping question. At (164,14) both rosters
hold exactly 24 units, and

```
capture: R,R,B,B,M,M,B,P,B,P,P,B,B,R,B,B,R,R,P,P,B,M,M,B
ours   : B,M,M,B,P,B,P,P,B,B,R,B,B,R,R,P,P,B,M,M,B,B,B,B
```

The capture's tail from index 4 equals ours from index 2 for all twenty
remaining units, so the type *mapping* is right and the capture simply spends
four units before the streams line up — a draw-count difference, not a
different formula. At this one position the capture is 8 BEDFORD_1 / 5 RAPIER /
6 PATRIOT_1 / 5 M_163_VULCAN, which suggested a four-way draw; implementing
`(draw >> 8) & 3` over the four classes measured **473** area mismatches
against the current 66, so the 50/50 parity model is much closer over all 543
positions and that position is an outlier. Reverted.

**Draw-schedule search.** The corrected roster pass starts at RNG state
`12504b14` for the fresh seed (the `GROUND between` line). Replaying that
generator in Python reproduces our 24 types at (164,14) exactly, so the harness
is faithful. A search over three schedules — `pick` then three parities, three
parities then `pick`, and a `pick`/`parity` pair per unit — at every start
offset 0..79 scores at most **15 of 24** against the capture, where chance is
about 12. No schedule or offset reproduces it, so the capture's type sequence is
not a shifted or reordered variant of our draw formula. Something else selects
the type, and the pairing in the capture (R,R then B,B then M,M) is a clue that
it follows the group/site structure rather than an independent draw per unit.

### A12. The `MOB GB` writer and the three name tables

The `MOB GB` line is written at `0xbfe64`, which is worth reading because it
shows the record layout directly:

```
bfe3b:  al = *(rec+0x0e)  ; bfe3e: esi = table[0x18bd18 + al*4]   ; side
bfe4a:  al = *(rec+0x0d)  ; bfe4e: edi = table[0x18c128 + al*4]   ; status
bfe58:  al = *(rec+0x0c)  ; bfe5c: ebp = table[0x18c244 + al*4]   ; type
bfe64:  push "MOB GB %s %s %s \"%s\" %hd ..."
```

so the three `%s` are `ebp`, `edi`, `esi` — type, status, side — and each is a
**direct table lookup on a record byte**. The type is not a per-unit draw
result that gets stringified; it is `rec+0x0c` indexing a fixed table. The
numeric fields follow from `rec+0x11` (x), `+0x15` (y), `+0x16`, and
`+0x27..+0x2d`.

The three tables are plain arrays of name pointers:

| table | contents |
|---|---|
| `0x18bd18` | sides: NATO, RUSSIAN, SWEDISH, FINNISH, BALTIC, DANISH, NORWEGIAN, US, UK, DISPUTED, NO_ALLEGIANCE |
| `0x18c128` | statuses: OK, DEAD, CRIPPLED, DISABLED, DAMAGED, … |
| `0x18c244` | ground types, 27 entries |

`0x18c244` is **byte-identical to our `kGroundTypes`**, in the same order:
`0 BEDFORD_1, 1 BEDFORD_2, 2 BMP_1, 3 CHALENGER, 4 D_30, 5 JUG_1, 6 JUG_2,
7 JUG_3, 8 M_163_VULCAN, 9 M198, 10 MLRS, 11 MOBRIDGE, 12 M110, 13 M1973,
14 PATRIOT_1, 15 PATRIOT_2, 16 PONTOON, 17 RAPIER, 18 RM70, 19 ROLAND,
20 MARCONI_S373, 21 MARCONI_S723, 22 SA_6, 23 SA_11, 24 T80, 25 WARRIOR,
26 ZSU_23_4_SHILKA`.

That settles the earlier uncertainty about the indices: the numbers our
generator uses (8/14/17 and 22/23/26) are the right table positions. The MOB
record stride is `0x2c` (44 bytes), from the parser loop at `0x1ea72`
(`imul $0x2c`).

What this does **not** yet give is where the generator sets `rec+0x0c`; the
writer only shows that whatever it is, it is an index into that table.

The ship writer immediately above it (`0xbfdb3`, the `MOB SH` format string)
has the same shape with a **ship** type table at `0x18c1b4`, so the two writers
together give the whole record layout:

| offset | field |
|---|---|
| `+0x0c` | type index (ground table `0x18c244`, ship table `0x18c1b4`) |
| `+0x0d` | status index (`0x18c128`) |
| `+0x0e` | side index (`0x18bd18`) |
| `+0x0f` | dword |
| `+0x11`, `+0x15` | x, y (words) |
| `+0x16` | byte |
| `+0x17 … +0x23` | eight words, read at odd offsets by the `sar $0x10` chain |
| `+0x27 … +0x2d` | four more words |

Searching the image for a small byte table of the type indices our generator
uses (`8,14,17` or `22,23,26`, in either order) finds **nothing**, so the type
index is computed rather than looked up in a three-entry table. Combined with
the earlier draw-schedule search, that points at the index being derived from
the record's own position/site rather than from a draw.

One more variant was measured: keep the per-unit parity draw (so the stream is
untouched) but let the **first** parity of a group decide the whole group's
type, which is what the captured same-type pairs suggest. Ground mismatches go
from 66 to **204**, so the per-unit parity is right and the pairing is a
coincidence of that one area. Reverted.

The store to `rec+0x0c` in the generator was also searched for directly: the
byte stores in the campaign region are `0xfea2b` (flight records), `0x100bda`,
`0x107338`, `0x1075c7` and `0x108c1a`/`0x108ca8`/`0x108d7d`/`0x108d9b`
(list helpers that rewrite a record found by id). None of them is the ground
roster builder, so it has to be found by running candidates rather than by
reading stores.

`tactcom` and `live` still show ~470 area mismatches. They are later-turn
campaigns whose previous state we do not have, so only `fixed` (with
`CAMPAIGN-before.CG`) and `fresh` (a true first campaign) are like-for-like
ground comparisons.

### A13. The value column: what the damage histogram shows

`parity-score.py` reports `value 267/543` and `low 267/543` on fresh — the same
count, so wherever the low part matches the full value matches too, and the low
part is the whole gap. The thousands draw is already aligned.

Comparing the damage (`1000 - value % 1000`) histograms of the fresh capture and
our output:

| damage | capture | ours |
|---|---|---|
| 1 | 107 | 85 |
| 2 | 104 | 166 |
| 3 | 53 | — |
| 4 | 28 | 59 |
| 5–18 | 33 | — |
| 1000 (round value) | 210 | 233 |

Two things are missing:

- **damage 3** (53 areas) and the 5–18 tail have no class in `damage_for`,
  which only knows 1, 2 and 4;
- **airfields** take damage 1–18 per area (Vaxjo 18, Kristiansand 11, Rygge 13,
  Gardemoen 15, Bergen 8, …), where we return 0 and emit a round value.

The damage is **not** a function of the element count: areas with count 22 hold
every damage from 1 to 4 plus round values, and count 6 spans 1 to 6. It is
per-area data from the `.sss` model — the same missing input as the target veto.
So the value column cannot be closed by a rule from the shipped files either.

### A14. The DOSBox 0.74 debugger command list, recovered from the binary

Screen scraping the debugger is hopeless (the log pane is flooded by `PAGING:`
page-fault lines), but the whole help text is compiled into the binary:

```
$ strings /usr/bin/dosbox-debug | grep -E " - [A-Z]"
F3/F6                     - Re-enter previous command.
F5                        - Run.
F9                        - Set/Remove breakpoint.
F10/F11                   - Step over / trace into instruction.
Escape                    - Clear input line.
Page Up/Down              - Scroll data view.
Home/End                  - Scroll log messages.
BP     [segment]:[offset] - Set breakpoint.
BPLM   [linear address]   - Set linear memory breakpoint (memory change).
MEMDUMP [seg]:[off] [len] - Write memory to file memdump.txt.
MEMDUMPBIN [s]:[o] [len]  - Write memory to file memdump.bin.
BPDEL  [bpNr] / *         - Delete breakpoint nr / all.
SR [reg] [value]          - Set register value.
CPU                       - Display CPU status information.
PAGING [page]             - Display content of page table.
```

There is **no `RUN`/`GO` command** — the `-> RUN_` seen earlier was my own typed
text and did nothing. Resuming is the `F5` **key**, and `Home`/`End` scroll the
log pane.

Measured with `F5`: the breakpoint is set (`DEBUG: Set breakpoint at
002B:BFE64`) but the CPU does not resume — `EIP` is byte-identical before and
after over a 60-second poll (`0xE9A3C` in the last run). So synthetic `F5`
through `xdotool` does not reach the debugger in this headless setup even though
typed characters do.

### A15. Full-segment watchpoint scan: exhausted

The scan was extended from the 448-target window to every distinct `call`
target in the code segment (`0x10000`–`0x146c9b`, **4556** targets), calling each
with a crafted area in `EAX` and a scratch MOB record in `EDX`, watching for
any byte store of a value ≤ 26 to a 16-byte-aligned address ending `+0x0c`:

```
  000248a0 -> type byte 0x01 at 0017c02c
  000b2138 -> type byte 0x01 at 0018fbcc
  000b2140 -> type byte 0x00 at 0018fbcc
  000d25f0 -> type byte 0x00 at 001b1f7c
  000d3366 -> type byte 0x01 at 001b1cfc
  000d34be -> type byte 0x01 at 001b1cfc
  000ee7ad -> type byte 0x08 at 000d38ac      (0x08 = M_163_VULCAN)
  000ffbb4 -> type byte 0x03 at 0018ffbc
```

All eight land in the image's data segment, not in heap, so none is a MOB
record. Combined with the 448-target window scan (0 hits on the scratch
record), the watchpoint approach is **exhausted**: the builder is not reachable
by invoking `call` targets with a crafted area, because it takes its input from
a list or global rather than from `EAX` and allocates its own record.

The dumper chain is known (`0xbfe64 <- 0xbfc30 <- 0xbf8e4 <- 0xc0dae`), so the
builder is above `0xc0dae`; finding it now needs either a breakpoint on the
list append under the live debugger or a different argument convention.

`Emu.call` gained an optional `limit` so a scan can bound instructions per
candidate (40000 here instead of the default two million).

### A16. Debugger resume and Ghidra: both blocked

Three more attempts, all negative:

**Alternate `F5` injection.** The debugger's own help says `F5 - Run.`, but none
of `xdotool key F5`, `xdotool key --window <id> F5`, or `keydown`/`keyup F5`
resumes it — `EIP` stays at `0xE9A68` after each, while typed characters still
reach the console (that is how `BP` is set). So the pause is genuine and the
resume key cannot be synthesised in this headless setup.

**REA/Ghidra.** The image opens cleanly (`sha256 8ad6c79f…222b0a`, x86 ELF) and
`0xc0dae` resolves to `FUN_000c0d28` with 1 caller and 10 callees, but the
decompiler refuses this function: *"Cannot properly adjust input varnodes"*, so
no pseudocode. Assembly, callers and callees are available; pseudocode is not.

**Where the MOB list comes from.** Reading the writer around the dump call:

```
c0c4b:  mov 0xc(%ebx),%ebp      ; the MOB list head is record+0x0c
c0dae:  call 0xbf8e4            ; walk it and write each MOB line
```

so the head is a field of the campaign record being written, not a global. That
makes the builder an *append* to `record+0x0c`, which is the operation the
debugger breakpoint would have shown.

### A17. The 0x2c record array is pilots, not mobiles

Scanning the saved mid-generation RAM (`ss2/membase.bin`, 64 MB) for MOB-record
shape (`+0x0c` type ≤ 26, `+0x0d` status ≤ 5, `+0x0e` side ≤ 4, `+0x11`/`+0x15`
positions, `+0x4d` pointer) gives 11062 candidates — too many to be the ~2500
units, and the type histogram is dominated by 0. Looking for a fixed stride
among them finds one strong run:

```
stride histogram (top): 4:1210  8:985  12:863  44:692  16:608  28:485
longest equal-stride run: 172 records of 44 bytes at 0x98bffc
```

44 bytes is `0x2c`, the stride seen in the parser at `0x1ea72` — but reading the
array shows **pilot** records, not mobiles:

```
[ 0] raw 320b3080736d6230313500...   "smb015"
[18] raw 2d000000636f6e646f72...     "condor"
[19] raw 2d000000627569636b...       "buck"
```

The names sit inline at `+0x4`. So `0x2c` is the *pilot* stride, and the MOB
record is a different size and shape — which is consistent with the writer
reading fields out to `+0x53`. The candidate scan therefore does not distinguish
MOB records in this dump, and the type index stays unrecovered.

### A18. The MOB list head is the dword at global 0x190790

The three callers of `FUN_000c0d28` all pass the same records:

```
1b80e / 1be4d / bf30a:
    mov $0x190790,%ebx      ; the campaign record
    mov $0x1907a8,%edx
    mov $0x1907a0,%ecx
    call 0xc0d28
```

and inside it `ebp = ebx`, then

```
c0dae:  mov %ebp,%eax
c0db0:  call 0xbf8e4        ; mov %eax,%edi ... mov (%edi),%ebx
```

so the MOB list **head is the dword at `0x190790`**, and each MOB node's next
pointer is at `+0x04` (the writer's `mov 0x4(%ebx),%ebx`).

The global is zeroed at campaign initialisation together with its neighbours:

```
58340:  mov %edx,0x190794
58346:  mov %edx,0x190790      ; MOB list head = 0
5834c:  mov %edx,0x1907a4
58352:  mov %edx,0x1907a0
58358:  mov %edx,0x1907ac
5835e:  mov %edx,0x1907a8
583ba:  call 0x1f83c           ; CONFLICT.CG loader
583ce:  call 0xd8710
583df:  call 0xd88b4
```

so the list is built by the loader chain after that zeroing.

A linked-list scan of the saved dump (`next` at `+0x04`, type `+0x0c` ≤ 26,
status `+0x0d` ≤ 5, side `+0x0e` ≤ 8, position in 1..399) gives 11471 nodes and
**no chain of 10 or more**, so the built list is not present in that mid-generation
dump either.

### A19. r2 as a second view, and a correction to the list-head reading

Ghidra refuses `FUN_000c0d28`, but **radare2 works** and is installed
(`/usr/bin/r2`):

Radare2 resolves the function at that address and shows it building the
`SSNAME` line: it loads the format string `SSNAME "%s" %s %hd %hd %hd CV`,
then reads the element count as a word at `+0x2a` and the element array
pointer as a dword at `+0x2c`. That is enough to name the fields without
keeping the listing.

This **corrects** an earlier reading: `0xc0c4b: mov 0xc(%ebx),%ebp` is not a
MOB list head at all — it is the **SSNAME CV writer**, and `ebx` is an *area*
record (side at `+0x09`, count at `+0x2a`, element array at `+0x2c`). The 4th
argument of the `CV` line comes from `area+0x0c`, i.e. the per-element value
block. The MOB list head remains the dword at `0x190790`, read through
`mov %ebp,%eax; call 0xbf8e4` at `0xc0dae`.

The other two decompilers the request named are not usable here: `retdec` is
not installed, and `/opt/reko/decompile.exe` is a .NET Framework binary that the
only available runtime (10.0.15) refuses (`Bad IL format`, and no `mono`).
radare2 is the working second view.

`0x1f83c` (the CONFLICT.CG loader) is called from `0x583ba` and `0xbed36`; the
first passes `ecx = &0x190790`, so the MOB list head pointer is an argument to
the loader rather than an immediate store.

### A20. Inside the loader: the list head is never written directly

`r2` on `0x1f83c` (403 instructions, 94 calls) shows the function is a
line-driven parser and that its list-head argument is **never dereferenced**:

```
1f842  mov dword [var_4h], eax
1f846  mov dword [var_ch], edx
1f84a  mov dword [esp], ebx
1f84d  mov dword [var_8h], ecx     ; ecx = &0x190790 ... and never read again
1f9ff  mov dword [edx], eax        ; NUM_TARGET_AREAS, not the list
1fb1a  mov dword [edx], eax        ; the second count, not the list
```

The only indirect call is `call dword [0x17b648]`, and the pointer is set at the
prologue (`mov $0x1dfb4,0x17b648`). `0x1dfb4` is a three-instruction wrapper:
`push $0x16199c; push eax; call 0xda500` — an allocation with a label, not the
record builder.

So `0x1f83c` parses the file but does not build the mobile list; whatever appends
to `0x190790` is elsewhere, and the head is never stored through an immediate,
which is why searching for writers of `0x190790` finds only the zeroing at
`0x58346`.

That exhausts the loader thread as well: the argument is passed and ignored, so
the append is in a different routine and the pointer is only reachable at run
time.

### A21. pdc view of the campaign writer, and a corrected argument reading

r2's `pdc` decompiles `FUN_000c0d28`, which Ghidra refuses. It shows the writer
as a sequence of labelled sections:

```
WORLD_STATUS %hd %hd %hd %hd %hd %hd\r\n     (0x16f32c)
Target list.      (0x16f354)  -> 0xc0cdc
Mobile list.      (0x16f364)  -> eax = ebp ; call 0xbf8e4
Allegiance Arrays.(0x16f374)
Allegiance Matrix.(0x16f388)
```

So `0xbf8e4` is the **mobile list** dumper, and it receives `ebp`, the third
argument of `0xc0d28`. The caller at `0xbf30a` passes `ebx = 0x190790`, so the
head is `*(0x190790)` as established.

That also corrects the loader reading: at `0x583ba` the third argument is
**not** `0x190790` but `lea 0x70(%esp), %ebx`, a stack buffer — `ecx` is the
fourth argument (the 4th parameter is the one that gets `0x190790`). So the
loader ignoring "its list-head argument" was a parameter mix-up on my part: the
pointer it receives is the fourth, and it is that one which needs following.

A whole-binary search for writers of `0x190790` still finds only the
campaign-init zeroing at `0x58346`, so the append reaches the head through a
pointer argument and not through an immediate.

### A22. The mobile list path, end to end

The loader's third argument is a stack buffer and the fourth (`ecx`, saved at
`0x8(%esp)`) is `&0x190790`; it is read exactly once, in the MOB parse loop:

```
1fb4b:  mov %ecx,%eax
1fb4d:  call 0x1f514          ; build the node from the current MOB line
1fb52:  test %ecx,%ecx
1fb54:  je 0x1fb67            ; "unable to get mobile information"
1fb56:  mov [arg_20h],%ebx    ; pointer to the tail slot
1fb5a:  mov [var_8h],%edx     ; &0x190790
1fb5e:  mov %ecx,%eax         ; the node
1fb60:  call 0xca060          ; append
```

So my last two readings were both wrong: the pointer *is* used, at `0x1fb5a`,
and the append is `0xca060`.

**`0xca060(eax = node, edx = &head, ebx = &tail)`** is a doubly-linked append:

```
ca067:  mov %eax,(%ebx)       ; *tail = node
ca069:  mov %eax,(%edx)       ; *head = node     (first node only)
ca06b:  mov %ecx,0x4(%eax)    ; node->next = 0
ca06e:  mov %ecx,(%eax)       ; node->prev = 0
ca072:  mov %eax,0x4(%ecx)    ; old_tail->next = node
ca07e:  mov %edx,(%eax)       ; node->prev = old_tail
```

so a mobile node is `+0x00` prev, `+0x04` next — and the writer's
`mov 0x4(%ebx),%ebx` walks `next`, which matches.

**`0x1f514(eax = node)`** fills the record from the current line:

```
1f522:  call 0x1e248
1f527:  mov %al,0xb(%edx)     ; kind
1f52a:  cmp $0x1,%al
1f53a:  call 0x1e384 ; mov %al,0xc(%edx)   ; kind 0 -> ground type index
1f544:  call 0x1e3d8 ; mov %al,0xc(%edx)   ; kind 1 -> another type table
1f54e:  call 0x1e428 ; mov %al,0xc(%edx)   ; kind 2 -> a third type table
1f558:  ... "illegal label" error otherwise
```

So `rec+0x0c` is a **name resolved to an index** by one of three resolvers
chosen by the kind byte at `+0x0b` — for a state replay it is parsed straight
out of the MOB line, and for a generated campaign it is whatever name the
generator wrote. The remaining question is therefore narrowed to which name the
*generator* emits, not to the record at all.

### A23. The three type resolvers, and what they confirm

`0x1f514` dispatches on the kind byte at `rec+0x0b` to three name resolvers,
and each scans a different table:

| kind | resolver | table | entries | contents |
|---|---|---|---|---|
| 0 | `0x1e384` | `0x18baf0` | 39 | aircraft |
| 1 | `0x1e3d8` | `0x18c1b4` | — | ships |
| 2 | `0x1e428` | `0x18c244` | 27 | ground |

Each resolver is a plain strcmp scan that returns the table index, e.g.

```
1e38e:  xor %ebx,%ebx
1e390:  mov $0x20034e,%eax          ; the parsed token
1e395:  mov 0x18baf0(%ebx),%edx     ; table entry
1e39b:  call 0xb22f0                ; strcmp
1e3a4:  mov %ecx,%eax               ; return the index
1e3aa:  add $0x4,%ebx ; inc %ecx
1e3ae:  cmp $0x9c,%ebx              ; 0x9c/4 = 39 entries
```

The aircraft table is:

```
 0 EFA      1 F14      2 F15      3 F16      4 F18      5 F22
 6 JAS39    7 HARRIER_GR6  8 SEA_HARRIER  9 SU27  10 SU33  11 SU35
12 MIG21   13 MIG27   14 MIG29   15 MIG31   16 F117A   17 F111R
18 TORNADO 19 TU16    20 TU26    21 SU34    22 A10     23 SU25
24 HERCULES 25 C17    26 ANTONOV 27 IL76    28 COBRA   29 CHINOOK
30 MI26    31 MI24    32 R767    33 IL78M   34 J767    35 E767
36 A50     37 (blank) 38 CRUISE_MISSILE
```

**That is the cross-check the stock ledger was missing.** The base stock
arrays allocated by `0xca990` are 39 bytes, and the aircraft type table has
exactly 39 entries — so `mob[type]` really is indexed by aircraft type, and the
ledger's length is now explained rather than inferred.

The ground table at `0x18c244` is the 27-entry one already recorded, byte-exact
against `kGroundTypes`, so the index space our generator uses is correct. What
remains is only *which* name the generator emits, which lives in its MOB writer.

### A24. The ground roster is the input roster, re-typed

`CONFLICT.CG` already ships a ground roster — **2502 `MOB GB` lines** out of
6458 mobiles — and the captures hold 2495–2519, so the generator is not
building these units from scratch.

At Vaxjo (164,14) the counts agree and the first three types agree, then they
diverge:

```
CONFLICT.CG : RAPIER RAPIER BEDFORD_1 RAPIER RAPIER RAPIER PATRIOT_1 PATRIOT_1 ...
capture     : RAPIER RAPIER BEDFORD_1 BEDFORD_1 M_163_VULCAN M_163_VULCAN BEDFORD_1 ...
```

Both lists hold exactly 24 units at that position. So the **positions and counts
come from the input roster, and the type is re-drawn** — which is exactly the
`pick`/`parity` shape our `build_roster` implements, but applied to the input
unit list rather than to a freshly generated one.

That reframes the remaining ground question: it is not "how are units created"
but "in what order does the generator re-roll the type of each existing unit",
and it explains why the byte-store watchpoint found nothing — the records already
exist before the pass that changes them.

### A25. The ground roster is generated from scratch (final reading)

Two independent dumps settle this, and they contradict two of my earlier notes:

```
MOBS   total 6458 gb 2502 pl 3566 sh 390 other 0   ; the scenario does hold 2502 GB
ROSTER base 3956 rebuilt 6490 gb 2534 added 2534
ROSTER base 3956 rebuilt 6449 gb 2493 added 2493
```

`build_roster` starts from

```cpp
for (const auto& m : state_mobiles) {
    if (m.kind != "GB") base.push_back(m);     // base keeps AIR and SEA only
}
```

so `base` is 3956 = the non-ground mobiles, and **every ground unit in the
result is generated**: 2534 in the first pass, 2493 in the second. The input's
2502 `MOB GB` records are read into `state_mobiles` and then discarded.

So the earlier readings — "the input roster is re-typed" and "the input roster
is carried forward, lightly edited" — are both wrong. The 2493 against a base
of 2502 is a coincidence of magnitude, not a shared list.

What this means: the 66 fresh area mismatches are a **generation-order**
problem in the ground pass (draw alignment and grouping), exactly as the
original `pick`/`parity` analysis suggested, and not an edit of existing
records. That is where the remaining work on this column lies.

### A26. The ground type sequence is one group out of phase

Comparing our fresh roster with the capture, position by position:

```
positions in both: 501
already identical : 429
```

and every large airfield matches **exactly** when shifted by one group:

```
cap  RRBBMMBPBPPBBRBBRRPPBMMB
ours BMMBPBPPBBRBBRRPPBMMBBBB
best offset +3 -> 21/21 matches
```

The same +3/21-of-21 result holds at (45,85), (66,134) and (80,25), i.e. all the
24-unit airfields (8 groups of 3). A shift of 3 units is exactly one group, so
the capture's group *i* is built from our group *i−1*'s draws: our first group
is drawn from draws the capture spends elsewhere, and everything after is one
group late.

That is a **phase** error, not a formula error — the types themselves are right.
429 of 501 positions already agree, so the remaining 72 are concentrated in
these airfields plus the small sites.

The next probe is therefore narrow: find the one group's worth of draws (one
`pick` plus three parities) that the capture consumes before an airfield's
groups, and emit it. `OPENEF2000_GROUND_SKIP=4` is *not* that fix — it replays
the skip once at the start of the whole pass and measured 477 mismatches.

**Measured, and the direction is the opposite of what I assumed.** Consuming one
group's draws (`1 + units` = four) before an airfield's group loop:

```
base   ground 2493, 66 area mismatches
phase  ground 2488, 473 area mismatches
```

So *adding* draws is wrong; the capture uses **fewer** draws per airfield than
we do, not more. A shift of `capture[i+3] == ours[i]` means the capture's output
comes from **earlier** draws, so the fix must remove draws, not spend them.
Candidates that would remove four per airfield: one `units` draw plus something
else, or `pick` being drawn per area rather than per group (which would remove
seven, not four). Neither is confirmed.

Reverted; the baseline is unchanged.

### A27. The containment search narrows the phase to the pass-2 start state

Replaying our pass-2 generator from state `12504b14` reproduces our own sequence
exactly at offset 0, and the capture is that sequence **prefixed by one group**:

```
our[i] vs cap[i+3] : 21/24      (prefix-shifted, best)
our[i] vs cap[i+0] :  8/24
our[i] vs cap[i-3] :  5/24
```

Trying schedule variants (pick per group / per area / per unit, parity per unit
or per group) at every offset 0–119 scores at most 14 of 24, so the per-area
draw order is not the difference. And starting the stream four draws later —
what a per-area skip would do — gives only **5 of 24**:

```
off  0  BMMBPBPPBBRBBRRPPBMMBBBB   8/24
off  4  BPBPPBBRBBRRPPBMMBBBBBPP   5/24
off  8  PPBBRBBRRPPBMMBBBBBPPRRB  10/24
```

So the capture is not our stream delayed by four draws. It is our pass-2 stream
**with one extra group in front of it**, which can only come from draws spent
*before* the pass begins — i.e. the pass-1 consumption or the between-draws
count that sets pass 2's start state, not the per-area loop.

That is a much narrower target: the 9 between-draws and pass 1's draw total
decide where pass 2 starts, and being one group (four draws) short would explain
exactly this prefix.

**Measured, and it is not a phase after all.** Sweeping the whole 3800-draw
region that spans pass 1 and the between-draws, scoring the 24-type Vaxjo
sequence at every start offset, peaks at **17 of 24**:

```
cap          RRBBMMBPBPPBBRBBRRPPBMMB
17/24 off 2135  RRRBBPBBBPPBBMBBMBPPBMMB
16/24 off 3781  RBBBRRBBBPPBBRRBBRBBBMMB
```

So no start offset in that region reproduces the capture under the
`pick`-per-group / parity-per-unit model. The "one extra group in front" reading
was a good hypothesis, but if it were the whole story some offset would score
24/24, and none does.

Combined with the earlier results — schedule variants ≤ 14/24, a four-draw skip
at 5/24, every offset in the pass-2 stream ≤ 14/24 — the evidence now says the
model itself is still incomplete somewhere, not merely misaligned. The one hard
fact that survives is that 429 of 501 positions already match exactly, so the
model is very close for most areas and wrong in a specific way for the 24-unit
airfields.

### A28. The ground formula is right; only the airfields are misassigned

The capture-side derivation gives a much sharper picture than any of the
phase experiments.

**The type distribution is identical.** Across the whole roster:

| type | capture | ours |
|---|---|---|
| `BEDFORD_1` | 1278 (51.2 %) | 1278 (51.3 %) |
| `SA_11` | 427 (17.1 %) | 420 (16.8 %) |
| `SA_6` | 225 (9.0 %) | 227 (9.1 %) |
| `PATRIOT_1` | 211 (8.5 %) | 208 (8.3 %) |
| `RAPIER` | 141 (5.6 %) | 144 (5.8 %) |
| `ZSU_23_4_SHILKA` | 137 (5.5 %) | 135 (5.4 %) |
| `M_163_VULCAN` | 78 (3.1 %) | 81 (3.2 %) |

So `pick < 5 / < 8` over `pick = draw % 10`, with a parity bit, is the right
formula — the marginal distribution is reproduced to a few tenths of a percent.

**Every difference is an airfield, and they are all at the front.** Sorting the
501 shared positions by file order, the differing ones are exactly the leading
positions:

```
first differing position : (164,14)      ; Vaxjo, the first area
total differing          : 72 of 501
index percentiles        : min 0, median 36, max 73
```

and the first ten are precisely the first ten airfields — Vaxjo, Kristiansand,
Rygge, Gardemoen, Bergen, Molde, Vaernes, Myland, Orland, Bodo. Every
non-airfield installation matches exactly.

So the remaining ground gap is *only* the airfield type assignment: 3 units per
site, right count, right distribution, wrong per-unit draws. That is a far
smaller target than "the ground pass", and it is consistent with the earlier
`+3`/21-of-21 prefix observation on exactly these areas.

### A29. Every resume path for the DOSBox 0.74 debugger fails

`re/tools/resume_probe.py` pauses with `Alt+Pause`, reads EIP, then tries each
remaining delivery path and re-reads EIP:

```
paused at EIP=000EB5D6
window 8388618
  key --delay 100 F5              before 000EB5D6 after 000EB5D6  -
  keydown/keyup delayed           before 000EB5D6 after 000EB5D6  -
  key -c F5                       before 000EB5D6 after 000EB5D6  -
  key -w <wid> F5                 before 000EB5D6 after 000EB5D6  -
  key --window <wid> --delay      before 000EB5D6 after 000EB5D6  -
  TIMERIRQ                        before 000EB5D6 after 000EB5D6  -
```

EIP never changes, so the CPU never executes. Typed text still reaches the
console (`BP`, `MEMDUMP` are accepted), so the debugger is alive and paused; it
simply cannot be resumed from this headless session by any `xdotool` form.

That closes the last route I have to the live process. The two remaining rules
both need it:
the airfield per-unit type draw, and the strike base selection.

### A30. Driving the block's own debugger instead of guessing

The private DOSBox-X tree is not stock: it carries
three automation layers, all currently compiled out (`C_DEBUG`, `C_SDL_NET`,
`C_DOSBOX_AGENT` are all `#undef`).

**The decisive difference from DOSBox 0.74.** That debugger consumed SDL key
events, which is why synthetic `F5` never resumed it. DOSBox-X's debugger reads
with ncurses `getch()`, i.e. from the terminal, and `RUN` is a real parser
command (`src/debug/debug.cpp:2908`). A pty is therefore sufficient: type
`BP 002B:000BFE64`, then `RUN`. No key injection, no window focus.

**`mcp_server`** (`[dosbox] mcp_server = <port>`) makes DOSBox-X a TCP *client*
to `127.0.0.1:<port>` with a line protocol: `REQ <id> PING|BREAK|EXEC <cmd>`,
answered `BEGIN <id> OK|ERR` / lines / `END <id>`. `EXEC` runs the payload
through the debugger's `ParseCommand` and captures its output; `RUN`,
`RUNWATCH` and `VRT` are acknowledged before executing because they block until
the next breakpoint. Needs `C_DEBUG` plus SDL_net.

**The RPC agent** (`--agent-config`, JSON-RPC over a unix socket in this tree,
`session.start` stopping at entry, registers/memory/breakpoints/continue/trace)
needs `C_DEBUG` and `C_DOSBOX_AGENT`.

Both need `libncurses-dev`, which is missing here, so the debug build has not
been produced. The recipes and two clients are in `re/tools/README-debugger.md`,
`re/tools/dosbox_mcp.py` and `re/tools/dbgsession.py`.

**Breakpoint plan for the two open rules.**

- Ground type per unit: `BP 002B:000BFE64`. That is the `MOB GB` writer; `EBX`
  is the record, so `[ebx+0x0c]` is the type index, `[ebx+0x0e]` the side and
  `[ebx+0x11]`/`[ebx+0x15]` the position, all against the already byte-verified
  `0x18c244` table. `0x1f553` (`mov %al,0xc(%edx)`) is the *parser's* store
  from a campaign file and is the wrong breakpoint for generation unless the
  generator re-parses its own lines.
- Strike base: `BP 002B:000CB750`, then dump `[ebx]` — the per-kind, per-side
  capability table that `0xda0b0` indexes and that was never found statically.

This replaces further inference: the missing rule is a run-time value that two
independent instruments can now read, and the only obstacle is one package.

### A31. The block's fork exposes a working MCP server (no debugger needed to drive it)

`contrib/mcp` and `src/mcp` are not decorative: DOSBox-X has an **in-process MCP
server** (`-mcp [host:]port`, default 8386) speaking JSON-RPC 2.0 over loopback
TCP, protocol `2025-03-26`. MCP is compiled unconditionally, so even a release
build has it (`strings` finds `mem_read`/`trace_read`; the *debug* control
channel does not exist there).

Tools: `status`, `screenshot`, `key`, `type`, `mouse_move/click/down/up`,
`wait_stable`, `mem_read`, `mem_write`, `trace_start`, `trace_on_poll`,
`trace_read`. `status` reports `code_base`/`data_base` (`0x10000000`) and
screen/mouse state, which gives the guest's load base for free.

It is registered with the editor as an MCP server
(`re/tools/dosbox_mcp_serve.py`, a lazy stdio bridge that starts the emulator on
the first call), so the tools are usable directly.

**Measured.** Driving the game with `key` + `wait_stable` alone (no `xdotool`,
no window focus) generated a campaign end to end:

```
key c            -> screen stable, frames 8834
key Return       -> "Generating Campaign..." (screenshot), frames 8858
CAMPAIGN.CG  seed 1795550303  WORLD_STATUS 0 0 0 2 32 60   (15:04)
```

Saved as `evidence/campaign-captures/mcp-20261124-1504/`. It scores 467 area
mismatches against our generator, i.e. it is a **turn-2** campaign
(`WORLD_STATUS 0 0 0 2 …`), comparable to `fixed` rather than to the pristine
`fresh`.

### A32. The tree would not build with the agent enabled

`--enable-dosbox_agent` fails twice, both documented in the fork's own TODO:

1. `src/gui/sdlmain.cpp` guards its `agent/agent_server.h` include with
   `#if defined(C_DOSBOX_AGENT)` **before** `config.h` is included, so the
   headers are skipped while the uses (also guarded, but later) are compiled:
   `'dosbox_agent' has not been declared`. Fixed by including `config.h` first.
2. With that fixed, the link fails with 99 `dosbox_agent::` undefined
   references because `src/agent/libagent.a` contains none of them — the agent
   objects are stubs in this tree, so even `make -C src/agent clean && make`
   produces an archive without `AGENT_BridgePump`.

The agent is not needed for our purpose, so the build is
`--enable-debug` alone: that gives `C_DEBUG` and `C_SDL2_NET`, i.e. the curses
debugger plus the `mcp_server` control channel (`REQ … EXEC RUN/BP/MEMDUMP`).

### A33. Reconstruction addresses are not breakpoints on the original

`BP 002B:000BFE64` — the reconstructed `MOB GB` writer — was set and accepted
while a campaign generated successfully at 15:18, and it **never fired**. The
shipped `_EF2000.EXE` does not run at the reconstruction's addresses.

Anchors measured in the live guest:

| fact | value |
|---|---|
| pause location inside the game | `CS=002B EIP=000E9A4D` (small offsets) |
| live bytes at `0xE9A4D` | `89 68 0C / 83 C2 20 / 83 C0 20` |
| same sequence in `ef.asm` | `0xFB49D` → local delta `-0x11A50` |
| live `0xBFE64` | `36 66 83 FA 01 …`, not `68 d4 ed 16 00` |
| `ef.asm` at `0xD18B4` (delta applied) | `ret` — the delta is not global |

So the reconstruction reorders or pads segments: there is no single offset that
maps reconstructed to live. Sites have to be **located by content**.

Layout measured: **code below 1 MB** (`0xAE414` disassembles), **string/data
segment at `0x10000000+`** (`MISSION PLANE` reads back at `0x1017EF98`). The
first 2 MB contain none of `MOB GB`, `MOB SH`, `SSNAME` or `MISSION PLANE`.

`MEMDUMPBIN 0033:<off> <len> NAME.BIN` dumps megabytes in one call (2 MB
measured) and writes to the emulator's cwd; a plain filename works, an absolute
path silently produces nothing. That is the primitive for content searches.

### A34. The debugger dumps physical memory; MCP reads linear

A 4 MB `MEMDUMPBIN 0033:10000000 400000` came back **entirely zero**, while
`mem_read` at the same linear address returns the game's strings. The debugger's
`SaveMemory`/`SaveMemoryBin` walk physical addresses (DOSBox `mem_readb` is
PhysPt); a 32-bit DOS extender keeps its data behind page tables, so linear
`0x10000000` is not physical `0x10000000`.

Consequences for the toolkit:

- content searches above 1 MB must use MCP `mem_read` (linear, page-translated),
  which is capped at 4096 bytes per call — `re/tools/live_scan.py` loops it;
- `MEMDUMPBIN` remains the right tool for low memory (code sits below 1 MB), and
  it dumps megabytes per call, but only with a **plain relative filename**
  (an absolute path silently writes nothing).

### A35. The live string is located, but nothing references it

Linear scan of the running guest found the writer's format string:

```
HIT linear=0x1018D624
ctx = b' %hd %hd\r\n\x00PMOB GB %s %s %s "%s" %hd %hd %hd %'
```

Neither an immediate nor a data pointer to it exists anywhere searched:

| searched | for | result |
|---|---|---|
| physical `0–6 MB` (code lives below 1 MB) | `68 24 D6 18 00` (offset push) | none |
| physical `0–6 MB` | `68 24 D6 18 10` (linear push) | none |
| physical `0–6 MB` | the dword `0x0018D624` / `0x1018D624` | none |
| linear `0x10000000–0x10140000` | both push forms | none |
| linear `0x10000000–0x10400000` | dword pointer to the string | none |

So the address is materialised at run time — through a base register, a string
table built on the fly, or a computed offset — and cannot be found by scanning
memory for how it is *mentioned*. Memory breakpoints do not help either: the
debugger offers `BPM`/`BPLM` for **changes**, not reads.

### A36. The execution log is the read breakpoint we lack

`LOG <n>` (and `LOGL` for instruction bytes) writes `LOGCPU.TXT` with one line
per executed instruction — `cs:eip`, disassembly, and the general registers —
and that is exactly what answers "which instruction touches this address":
the log shows both the instruction and the register holding the value.

It requires `C_HEAVY_DEBUG` (`--enable-debug=heavy`); a plain debug build
accepts `LOG` but never hooks the instruction loop. The rebuild is configured
that way now, and `re/tools/dbg_logfind.py` boots the game, enables the log,
starts a campaign, and greps the result (`--needle 18D624` matches either the
offset or the flat form).

### A37. A value watch replaces the read breakpoint the debugger lacks

The debugger offers `BPM`/`BPLM` for memory *changes*, not reads, and a live
address may never appear as an immediate or a data pointer — it can be built
from a base register plus offset at run time (A35). The instruments available
were therefore all indirect, and each failed for its own reason:

| instrument | why it failed |
|---|---|
| scan memory for the address as an immediate | the immediate is not in the code that is reachable |
| scan memory for a pointer to it | no data pointer exists in the searched range |
| `LOG <n>` full instruction log | 2 M instructions is ~1 GB and covers seconds of guest time |
| register watch in a `C_HEAVY_DEBUG` build | too slow: the game needs minutes to reach its menu |

So the fork carries a small patch (private tooling, not game code): a
`DEBUG_WatchValue()` that runs once per instruction under
`#if C_DEBUG && !C_HEAVY_DEBUG` from `core_normal.cpp`, and reads
`DOSBOX_WATCHLO`/`DOSBOX_WATCHHI` from the environment. It prints one line per
distinct `CS:EIP` where

- a general register `EAX..EBP` holds a value in range (`WATCH`), or
- the *encoded immediate* of `push imm32` (`0x68`) or `mov r32, imm32`
  (`0xB8..0xBF`) is in range (`WATCHI`) — these never pass through a register
  first, which is why a register-only watch misses them.

The fast (non-heavy) build is the important part: at normal emulation speed the
game boots in ~20 s and generation in ~25 s, so a probe is a minute rather than
an afternoon.

### A38. Two corrections that invalidated several searches

**1. The game image is not in the physical low megabyte.** A pause inside the
game reports `CS=002B EIP=000E9A4D`, but the bytes at *physical* `0xE9A4D` are
unrelated (`ad de 95 70 …`), while *linear* `0x100E9A4D` is the code seen in the
listing (`89 68 0C / 83 C2 20 / 83 C0 20`, matching ef.asm `0xFB49D`). The
extender keeps the image at linear `0x10000000+` behind its page tables, so
`MEMDUMPBIN 0033:…` — which walks physical memory and starts with the real-mode
IVT — can never see game code.

Consequence: every "no reference found in 6 MB" result from a physical dump was
searching DOS and BIOS, not the game. Linear `mem_read` is the only correct
instrument for the image, and the earlier note (A33) that code lives "below
1 MB" was wrong.

**2. `hex_to_bytes` in the client folded in JSON field names.** The tool answers
`{"address":…,"hex":"…"}`, and stripping non-hex characters from the *whole*
document turns `address` into `a d d e`, prepending two bogus bytes to every
read. That shifted every scan by one byte — which is exactly why the format
string appeared at `0x1018D623` and a push search for that address found
nothing. The client now extracts the `hex` field; the string's true start is
`0x1018D61C` (`"MOB GB %s %s %s \"%s\" …"`).

### A39. The `MOB GB` writer is found at last

After two corrections (A38) the push of the format string shows up exactly
once in the live linear image:

```
push 0x18D61C   at linear 0x100B21B4   (CS offset 0x0B21B4, base 0x10000000)
```

and the same instruction sits at file offset `0xB7655` of `_EF2000.EXE`, so the
surrounding code can be read offline. Decoded:

```
8A 43 0C                  mov  al,[ebx+0x0C]          ; record type index
57                        push edi
8B 2C 85 08 2B 13 00      mov  ebp,[eax*4+0x132B08]   ; ground type-name table
55                        push ebp
68 1C D6 18 00            push 0x18D61C               ; "MOB GB %s %s %s \"%s\" …"
51                        push ecx
E8 F1 F9 FF FF            call (formatter)
83 C4 60                  add  esp,0x60
89 CA                     mov  edx,ecx
8B 43 4D                  mov  eax,[ebx+0x4D]
E8 20 00 00 00            call
68 7C D6 18 00            push 0x18D67C               ; second format
```

So the record pointer is **`EBX`**, the type byte is `[ebx+0x0C]` (status
`+0x0D`, side `+0x0E`, position `+0x11`/`+0x15`), and the 27-entry ground
type-name pointer table is at **flat `0x132B08`** (linear `0x10132B08`).

Breakpoints, however, are only evaluated in the heavy build: `BP` is checked
inside `DEBUG_HeavyIsBreakpoint()`, so a fast `--enable-debug` build accepts
`BP` and never stops on it (measured: a control breakpoint on a hot idle
address did not fire). The fast build therefore now mirrors that check in
`core_normal.cpp` next to the value watch, which gives breakpoints without the
heavy per-instruction cost.

### A40. Breakpoints verified with a guinea pig; the writer runs under another selector

Two controlled tests settled what EF2000 alone could not:

**Real-mode guinea pig.** An 8-byte `.COM` (`mov dl,'A'; mov ah,2; int 21h;
jmp $`) run under the patched fast build:

```
paused   CS=0814 EIP=0106
BP 0814:0106 -> OK
RUN          -> hit after 0.3 s
```

So the breakpoint hook added to `core_normal.cpp` works.

**Protected mode, in EF2000 itself.** Break at the *current* instruction and
resume immediately:

```
paused   CS=002B EIP=000E9A71   (the game's idle loop)
BP 002B:000E9A71 -> OK
RUN              -> hit at the same CS:EIP
```

So protected-mode breakpoints work too — but `BP 002B:000B21B4`, the `MOB GB`
writer found at linear `0x100B21B4`, never fires while a campaign generates.

Conclusion: the writer is not executed with `CS=002B`. DOS/4GW assigns a
separate selector per code object, and the linear address we found is the
mapping, not a `CS:EIP` pair. The value watch answers both at once, because it
reports `CS:EIP` whenever the encoded immediate `0x18D61C` is seen — whatever
selector is in use.

A second lesson from these runs: the register pane repeats labels
(`CS=F000CS=`), so a greedy regex reads `F000C`; parsing must be limited to the
first pane rows and to 1–4 hex digits for selectors.

### A41. The writer's bytes are confirmed in the live image at `002B:000B21B4`

`MEMDUMP` through the game's own selectors settles the address space:

```
002B:000E9A71 -> 7D C7 83 C3 20 7E 28 83 EB 08 …      (code, idle loop)
0033:0018D61C -> 4D 4F 42 20 47 42 20 25 73 …          "MOB GB %s …"
002B:000B21B4 -> 68 1C D6 18 00 51 E8 F1 F9 FF FF …    push $0x18D61C; push ecx; call
```

So `base(002B) = base(0033) = 0x10000000`, and the writer's `push` really is at
`002B:000B21B4` — the same instruction found by the linear scan and in the
file at `0xB7655`.

Two breakpoint runs then generated a full campaign (`CAMPAIGN.CG`, 1 007 684
bytes) and never stopped. Ten selectors were armed at that offset, then twelve
more with the correct LPT/RPL pattern for the game's own `CS=0x2B` (LDT index 5,
RPL 3 → siblings `0x07, 0x0F, 0x17, …`), and neither set fired. The remaining
possibilities are that the writer executes from a selector with a *different
base* (so the offset differs), or that the armed-run keystrokes were lost and
no campaign was generated — the last run had no `CAMPAIGN.CG` at all, which
makes the second explanation likely for at least some attempts.

The blocker is now only the trigger: starting a campaign while the breakpoint is
armed. The register pane confirmed breakpoints work (`BP 002B:000E9A71` fires in
protected mode) and an 8-byte guinea-pig `.COM` fires (`BP 0814:0106`, 0.3 s),
so the mechanism is not in question.

### A42. A traceback ring in the fast build (the trace the debugger lacks)

DOSBox-X's own logging (`LOG`, `LOGS`, `LOGL`, `LOGC`) needs `C_HEAVY_DEBUG`,
logs everything unfiltered, and stops long before interesting code: 2 M
instructions produced **984 MB** and covered seconds of guest time. Its
20 000-entry `TLogInst` ring buffer is fed only by the heavy build's hook.

So the fork now carries a small traceback ring usable at full speed:

```c
struct DbgTraceEntry { u16 cs; u32 eip, eax, ebx, ecx, edx, esi, edi, ebp, esp; };
static DbgTraceEntry dbg_trace[20000];   // ~700 KB, no cost when disabled
void DEBUG_TraceStep(void);              // called from core_normal
void DEBUG_TraceDump(const char* why);   // writes TRACE.TXT once
```

- armed with `DOSBOX_TRACE=1`, path override `DOSBOX_TRACE_FILE`;
- **dumped automatically** on a value-watch hit (`WATCH`/`WATCHI`) or a
  breakpoint hit, so the file always ends at the event;
- the tail is therefore the call chain into that event: for the `MOB GB`
  writer it shows which selector and offset execute the `push $0x18D61C`, the
  return addresses on the stack, and `EBX` (the record) at each step.

Validated on the guinea-pig `.COM`: with `BP 0814:0106` the dump produced
20 000 entries ending exactly at `0814:00000106`, registers intact.

Size is bounded by construction: the ring is 720 KB of RAM and the dump is one
snapshot (`DEBUG_TraceDump` refuses to write twice), about 2.2 MB by default.
`DOSBOX_TRACE_TAIL=N` writes only the last N instructions, which is where the
event and its call chain are — 500 lines is ~55 KB.

Controls, as built:

| variable | effect |
|---|---|
| `DOSBOX_WATCHLO` / `DOSBOX_WATCHHI` | address or range watched in registers and immediates |
| `DOSBOX_WATCH_MASK` | masked compare, so a relocated address matches |
| `DOSBOX_WATCH_PM` | protected mode only — the correct filter; real-mode `rep movs` drags watched addresses through `EDI` and fakes hits |
| `DOSBOX_WATCH_SEG_MIN` | selector floor; **not** a reliable game-code filter (DOS/4GW also uses `0x17`, `0x1F`) |
| `DOSBOX_WATCH_BYTES` | scan the first 10 instruction bytes, catching `disp32` operands; 10 reads per instruction, so generation slows to minutes |
| `DOSBOX_TRACE` / `_FILE` / `_TAIL` | arm the ring, choose the path, limit the written lines |

Emitted line formats: `WATCH` (register), `WATCHI` (immediate, prefixes
skipped), `WATCHB` (byte window).

### A43. The `MOB GB` writer is never executed during generation

With keys, control channel and trace all working, generation was confirmed
three times (`Generating Campaign…` on screen, `CAMPAIGN.CG` written), and the
value watch was armed on the writer's format pointer under every plausible
condition:

| watch | filter | result |
|---|---|---|
| `0x0018D61C` (segment-relative) | game segments | no hit |
| `0x1018D61C` (flat) | game segments | no hit |
| `0x18D61C` under a 24-bit mask (any relocation) | game segments | no hit |
| `0x18D61C` under the same mask | **protected mode** (any selector) | no hit |
| first 10 instruction bytes scanned (catches `disp32`) | game segments | no hit |

Both `MEMDUMP` checks are unambiguous: `002B:000B21B4` really does hold
`68 1C D6 18 00`, and `0033:0018D61C` really is `"MOB GB %s …"`.

So the code at that address is **dead during generation**. The campaign file
must be produced another way — the most likely one being that `CONFLICT.CG` is
read into memory as text, the variable fields are patched **in place**, and the
buffer is written back, so no line is ever formatted from scratch.

That moves the target from "the writer" to "the patcher". A workable next probe
is to locate the text buffer: pause mid-generation, scan memory for `MOB GB `
occurrences to get its address, then arm the register watch on that address —
any code patching it will hold the pointer.

Also settled along the way: keystroke delivery must be a **single** `c` then
`Return`; extra attempts land after generation has started and cancel it.

### A44. The campaign text lives in a heap buffer, not in the image

`BPINT 21 40` (DOS write) stops on the campaign write with:

```
EAX=00004042 (AH=40, AL=42)  EBX=0000000A (handle)  ECX=00001000 (4 KB)
EDX=01E8D3E4 (buffer)        CS=002B  EIP=001103E0
```

So `CAMPAIGN.CG` is written in 4 KB chunks from a buffer at linear
`0x01E8D3E4` — an address far below the image at `0x10000000+`, i.e. a heap
allocation by the extender. That is why the image-side writer at
`0x100B21B4` is never executed (A43): the file is built in this buffer.

Watching the buffer range in registers (protected mode, dedupe raised to
65 536) gives **1 677 distinct code addresses** that touch it. Two clusters use
pointers into the buffer's first 4 KB:

| code | pointer seen |
|---|---|
| `002B:000B16C0` (…) | `0x01E8D528` (buffer + 0x144) |
| `002B:000B3FC0` | `0x01E8D3FC` (buffer + 0x18) |

`0xB16C0` sits immediately below the writer at `0xB21B4`, so the code around it
is the prime candidate for the text builder/patcher.

A breakpoint at `002B:000B16C0` did not confirm during the next run, but that
run's instrumentation could not distinguish "did not fire" from "keys did not
start generation", so it is unresolved rather than negative.

### A45. The write buffer's mapping is still unidentified

At the `BPINT 21 40` stop the buffer pointer is `EDX=0x01E8D3E4` with `ECX=0x1000`.
Dumping that offset through ten selectors gives:

| selector | at `+0x01E8D3E4` |
|---|---|
| `000B`, `0013`, `001B` | 48 zero bytes |
| `0023`, `002B`, `0033`, `003B`, `0043`, `004B` | invalid for `MEMDUMP` |
| `0053` | interrupt-vector-looking bytes (`60 CA 00 F0 …`) |

So the campaign text is not reachable at that offset through any selector
tried, and the 4 KB block being written is not visible at `buffer + 0`.

Two consistent readings: the write loop formats each 4 KB chunk into a
*rotating* buffer (so "the buffer start" at write time is not the text start),
or `0x01E8D3E4` is a **physical** address reached through a base-0 selector that
`MEMDUMP`'s segmented form did not hit.

The cheap discriminator: `MEMDUMP 0000:01E8D3E4` (segment 0, so address =
offset) and, if that is empty, a linear `mem_read` of the same address *during*
generation rather than after it (after the write the emulator exits, which is
why the post-run reads failed with `ConnectionError`).

### A46. Harness facts that decide whether a run is meaningful

Four findings, each of which invalidated at least one earlier run:

1. **The menu appears at ~60–75 s**, but a screenshot at 20 s sometimes already
   shows it. Fixed sleeps are therefore unreliable; wait on a screenshot or on
   `CAMPAIGN.CG`.
2. **`BPINT` only arms after `RUN`.** Arming it on an already-running emulator
   does nothing (measured: `BPINT 21 40` then no `RUN` never stops).
3. **A stale probe holds port 5599**, and the next run dies with
   `Address already in use` — kill the port owner first.
4. **Exactly one `c` → `Return`.** Further attempts land inside the generation
   screen and cancel it, which is what made several `campaign: False` runs look
   like a broken hook.

With those three of four satisfied, `BPINT 21 40` did stop once at the campaign
write with `EDX=0x01E8D3E4`, `ECX=0x1000`, handle `0x0A` — that measurement is
reliable. Reproducing it on demand is what remains.

### A47. Write stops catch a staging buffer, and chunk pointers rotate

Filtering `AH=40h` stops by register (trap 11) exposes three separate stops in one
generation run:

| CS | EIP | EAX | ECX | EDX |
|---|---|---|---|---|
| `002B` | `000FA541` | `00004000` | `0` | `DFFFE488` (stack, zero-length) |
| `002B` | `00000743` | `00004080` | `0` | `0FFFE488` |
| `002B` | `001103E0` | `00004042` | **`0`** | `01D78E2C` |
| `002B` | `001103E0` | `00004042` | **`1000`** | `01E8D3E4` (earlier run) |

Two conclusions:

* the same call site (`0x1103E0`) hands over **different pointers on different
  runs and different chunks** — `0x01E8D3E4` once with `ECX=0x1000`, then
  `0x01D78E2C` with `ECX=0` — so the writer walks a rotating/staged buffer rather
  than one contiguous image;
* reading the pointed-to 256 bytes **linearly while paused** returns
  non-printable bytes, i.e. the staged chunk does not yet hold text at the
  interrupt entry. So `EDX` at the stop is not the text.

Therefore the write path cannot give us the text directly: the file (192 512
bytes, `DIFFICULTY…`, `WORLD_STATUS…`) is assembled before this staging step,
somewhere still unidentified.

Cost note: each attempt costs ~7–9 minutes and ~50 % of them never reach the
write. Further progress on this question should come from **offline analysis of
the captures**, not from more write-stopping.

### A48. Interdiction target selection: four rules measured and rejected

The only fresh-campaign strike discrepancy left is one package: the capture
flies **Narvic (214,301) → `POLITICAL_INDUSTRIAL "Oppdal"` (109,137)**, we fly
**Vaernes (121,154) → `PORT "Bergen Dock"` (45,89)**. The same Narvic→Oppdal
package appears in **all four** captures (`fixedclock-1`, `fresh`, `tactcom`,
`live-20261124`), so it is a rule, not noise.

Implementing the current rule (area-major, campaign order, viability = two
airframes) reproduces NATO's eleven interdiction targets *exactly*:

```
Trondheim, Bodo Dock, Molde Dock, Albuskjell, Bukkavik, Rokland,
Ruyrvik, Malm, Trofors Tn, Malm Tn, Steinkjer Tn
```

So the baseline is right for NATO and wrong for the single Russian package.
Three variants were built and measured (fresh capture, `strike-sequence.py`):

| variant | NATO INTERD | RUSSIAN INTERD | RUSSIAN SEAD | verdict |
|---|---|---|---|---|
| baseline: campaign order, need **2** | MATCH | Bergen Dock | MATCH | reference |
| `INTERD_SORT`: list by distance to own bases | DIFF (`Molde` first) | **Oppdal** | MATCH | rejected |
| `INTERD_NEED_FULL`: base must field the whole flight | DIFF (9 of 11) | Bergen Dock | MATCH | rejected |
| `INTERD_BASE_FIRST`: base first, then nearest target | DIFF (`Trondheim` ×6) | **Oppdal** | DIFF (`Blaho` ×2) | rejected |

Geometry kills the "smaller reach" explanation as well: NATO's own targets are
up to **135.9** from the nearest NATO base (`Rokland`), while `Bergen Dock` is
only **90.9** from the nearest Russian base — no single radius can drop Bergen
Dock and keep Rokland. Values do not explain it either (`Bergen Dock` 5000,
`Oppdal` 997), and both areas have element data (6 and 6).

What does hold, and is worth keeping:

* `Oppdal` is the NATO interdiction area **nearest to Russian-held ground**
  (20.8 from Vaernes); `Bergen Dock` is 90.9;
* across the whole roster the capture *consumes bases in sequence*: Orland and
  Vaernes for AF_KILL, then **Bodo** for both SEAD packages, then **Narvic** for
  INTERD. We reuse Vaernes for SEAD and INTERD because a two-airframe remainder
  still passes the viability test — that is a real, separate defect, and
  `NEED_FULL` fixed the bases but over-demanded (it must count the *actual*
  package: escort only every fourth serial, SEAD flight only for ports).

Also recorded: the strike **bases** metric (24/28) hides this, because the
target comparison passes while every SEAD/INTERD base is wrong.

### A49. Interdiction targeting: narrowed, and the asymmetry may be intentional

The captures are the authority here, not "what the logic ought to do": the
original may simply behave asymmetrically. A49 is therefore narrowed to what
the data supports, and an earlier draft of it is retracted.

**Retracted.** A first pass claimed "both sides pick the candidate nearest their
own ground, rank 1 each". That was a parsing artefact: the target table lines
pad names to a fixed width, and splitting on whitespace dropped every area
whose name contains a space (`Molde Dock`, `Bergen Dock`, 8 in total), which
silently removed the nearest NATO candidate. Parsed correctly:

| attacker | capture's first target | distance to own ground | rank |
|---|---|---|---|
| NATO | `Trondheim` | 15.3 | **2** (`Molde Dock` 12.7) |
| RUSSIAN | `Oppdal` | 15.3 | 1 (`Bjorli` 16.1, margin **0.8**) |

So a uniform "opening package goes to the nearest candidate" rule is
**excluded**, and the asymmetry is real in the data.

**The narrowing that matters.** Rank 1 by 0.8 is too thin to be the mechanism.
But `Oppdal` is one of only **four NATO-held `POLITICAL_INDUSTRIAL` areas**
(type 96, all sharing model `v_suptwn.sss`), and it is the nearest of those by
**44.6**:

| area | distance to Russian ground |
|---|---|
| `Oppdal` | 15.3 |
| `Hopperstad` | 59.9 |
| `Ness` | 84.9 |
| `Roldo` | 91.4 |

That reading is semantic and doctrine-shaped: Soviet interdiction goes for the
nearest political/industrial centre, while NATO walks campaign order over
ports, docks, `POL_TYPE` and chokepoints. A doctrinal difference of that kind is
exactly what "the asymmetry is wanted" would look like — unlike an ordering
defect, which would have no reason to land on the nearest *strategic* site.

**What is still unconfirmed.** One package per campaign cannot separate
`nearest of any interdiction type` from `nearest POLITICAL_INDUSTRIAL`; both
pick `Oppdal`. They diverge on the *next* package, which is the test:

| hypothesis | predicted second Russian interdiction target |
|---|---|
| nearest, any type | `Bjorli` (16.1) |
| nearest `POLITICAL_INDUSTRIAL` | `Hopperstad` (59.9) |
| campaign order only (no distance rule) | `Oslo 2` |

All twelve captures share **one** side assignment (194 Russian, 96 NATO, same
local front), so they are seeds of a single geometry and cannot separate these
by themselves. The counts are binary constants, so the test needs a patched
package count, not an edited data file.

**Implemented:** the Russian interdiction list is ordered by distance to Russian
ground (the wider reading), because it reproduces the captures; the comment in
`campaigngen.cpp` records that this is fitted. `OPENEF2000_INTERD_SORT=off`
disables it. Measured: fresh `RUSSIAN INTERD` MATCH, all five sequences PASS,
451/451 rows, 28/28 packages with 0 missing and 0 extra; fixed-turn `RUSSIAN
INTERD` MATCH.

### A50. Viability is the package the role will actually fly

A base used to stay viable while it could field **two** airframes, so a
remainder kept it in the queue: we flew SEAD and INTERD from Vaernes while the
capture had already moved on (Bodo for SEAD, Narvic for INTERD). The gate now
mirrors the emitted package: strike flight + escort (every fourth interdiction
serial) + the port SEAD flight.

| metric | before | after |
|---|---|---|
| timeslot rows (fresh, capture 451) | 452 | **451 — MATCH** |
| strike packages | 28 vs 28, 1 missing / 1 extra | **28 vs 28, 0 / 0** |
| bases (fixed, capture 26) | 22 | 23 |

`OPENEF2000_INTERD_NEED_MIRROR=0` restores the old two-airframe test.

Known-failing selftest checks, present **before** these changes: `air defence
missions in range` and `13 sea supply missions`. The timetable check was pinned
to an internal number under a synthetic setting (`turn 2`, `between 5`); it is
now anchored to the capture itself (`turn 0`, `between 9`, 451 rows) and passes.

### A51. The last four base mismatches are a sizing effect, not base selection

Every remaining base difference has the same cause: our flights are **larger**
than the capture's, so a base's stock drains faster and we move on early. Take
the two clearest cases, with our own stock table (Rygge holds 10 TORNADO,
Vaernes 12 SU-34):

| base | capture's AF_KILL split | total | ours | total |
|---|---|---|---|---|
| Rygge -> Orland | 2+2, 2+2, 2 | 10 | 4+2, 4 | 10 |
| Vaernes -> Rygge | 6+4+4, 6+4+4, 6+2+1 | 9 SU-34 | 6+2+4, 6+2+4, 2+4 | 6 SU-34 |

Same capacity, different split. The capture's third Rygge package still holds
two TORNADO and flies from Rygge; ours has spent all ten and moves to Bodo. The
capture's third Vaernes package leaves three SU-34, too few for the interdiction
package, so it moves to Narvic; ours leaves six and stays. Both mismatches
follow from the split, and the target sets match exactly.

**What sets the size — only one constraint survives.** The western strike cap is
4 and the eastern one 6, so every captured western strike of 4 is simply at the
cap and carries no information. That leaves exactly one below-cap observation:
Orland, at 2 ships, repeatedly.

| target airfield | captured strike ships | informative? |
|---|---|---|
| Rygge, Kristiansand (eastern side flies them) | 6 | no, at the eastern cap |
| Vaernes, Bodo (western) | 4 | no, at the western cap |
| Orland (western) | **2** | **yes** |

Two readings fit that single point, and they are not yet separable:

1. the strike flight follows the target's live element count, so Orland has 2
   (our extractor returns 6 for it, because it keeps up to six candidate
   labels and Orland's model offers 12);
2. the split is a stock reservation rule, independent of elements, that leaves
   two airframes for the last package.

The earlier version of this note listed "Vaernes 4, Bodo 4, Rygge 6" as if they
were measured element counts; they are cap values and were retracted.

What is *not* in doubt is the arithmetic: with the capture's split, Rygge's
three packages consume exactly its ten TORNADOs and the third one still flies
from Rygge, while our 4+2/4 split leaves nothing and moves to Bodo.

Verified after the change: bases 24/28 unchanged, all five sequences PASS,
451/451 rows, 28/28 packages, 0 missing / 0 extra.

### A52. Strike size is the target's element count, floored at two

Method: for each strike target, compare the STRIKE flight size across all twelve
captures. Targets attacked once per campaign have the **same** size in every
capture, while only multi-package targets vary:

| target | size in every capture | attacked |
|---|---|---|
| `Trondheim` | 4 | once |
| `Malm`, `Rokland`, `Ruyrvik`, `Trofors Tn`, `Albuskjell`, `Bukkavik` | 2 | once |
| `Oppdal`, `Rygge` | 6 | once |
| `Vaernes`, `Orland`, `Bodo` | 4, 4, 2 | three times |

So the size is a property of the target, and only later repeats of the same
target shrink, as its base's stock runs down.

Rule: `ships = clamp(live element count, 2, cap)` — validated against the
capture-implied size on **22 of 24** targets. Two remain, and both are failures
of our *extractor*, not of the rule:

| target | capture implies | our label count |
|---|---|---|
| `Oppdal` | 6 | 0 |
| `Gardemoen` | 5 | 6 |

`Oppdal`'s model (`v_suptwn.sss`) yields no labels at all under our filter, and
`Gardemoen`'s yields six where the capture uses five. That extractor feeds the
element lists used by the interdiction veto and by the value/low residual, so
fixing it serves more than one metric.

**Fixed here:** `min(strike_ships, elements.size())` ran *after* the two-ship
clamp, so a one-element target produced a one-ship strike. The capture has none
(`Albuskjell` and `Bukkavik` fly two). With the floor restored, the new
`scripts/flight-compare.py` (exact flight list per package, which the other
scripts do not measure) goes from **5/28 to 6/28**, while rows stay 451/451,
all five sequences stay PASS, and packages stay 28/28 with 0 missing and 0
extra.

### A53. The element count is a stored per-area field, not a label count

Static answer to A52's open question, from the reconstructed listing.

**Where the count comes from.** `0x4b948` takes an area index, looks up the
`TARGET_AREA_DATA` resource and copies two fields into the live record:

| source | destination | meaning |
|---|---|---|
| `TARGET_AREA_DATA[index] + 0` (byte) | `record + 0x0b` | installation class |
| `TARGET_AREA_DATA[index] + 2` (word) | `record + 0x2a` | **element count** |

So the count is an **authored field per area**, not something derived from the
`.sss` label table. Our extractor counts labels (`kind < 106`, excluding the
parking kind 56, capped at six), which is why it returns 6 for airfields the
capture treats as 2 or 4, and 0 for `v_suptwn.sss` where the original has six.

`0x4b970` loads the companion `TARGETS`/`targpos` resources, whose records are
21 bytes (`0x15`) — the same stride the count loop walks.

**Why the captures cannot report the count.** The per-area writer `0xc0bf4`
walks `record+0x2c` in 21-byte steps and compares the byte at `+5` of each
element with 100. If every element is 100 it prints the `ALL` form of the
`SSNAME` line; only a non-default element switches to the `CV` form with one
`%hd` per element. A freshly generated campaign has every element at 100, so
all 543 lines read `ALL` — in every capture we hold, including the turn-2 ones.

**Records are a linked list.** The caller `0xc0cdc` starts at the head in
`[esi]` and follows `record + 4` until null, calling the writer once per node.
So the whole roster is reachable from one pointer, in file order.

**The table is not a named archive entry.** The registrar `0xaba2c` reads
`ssinfo.lab` and builds the name table the ss library resolves through;
`TARGET_AREA_DATA` occurs only in `DID.DAT`'s name directory (offset ~50.5 M),
and `--did-find` confirms no archive entry's *data* contains that string. The
records are therefore addressed by resource type, not by a name we can resolve
with the current loader.

**Consequence.** One runtime read settles it: break at the per-area call
(`0x100C0D16`), then walk `+4` from the record in `EBX` and read `+0x2a` for
each node. That yields the exact counts for all 543 areas in file order.

### A54. Most target models are not in this install, so counts cannot come from them

Following A53 to its source: of the **40 distinct models** the area table
references, only **19 resolve** in the archives. The 21 missing ones are whole
families, and they cover hundreds of areas:

| model family | areas |
|---|---|
| `v_amytwn.sss` | 69 |
| `tun_rl1.sss` / `tun_rr1.sss` | 43 / 42 |
| `f_amytwn.sss` | 43 |
| `v_c4twn.sss` | 27 |
| `v_poltwn.sss` | 18 |
| `v_pwrtwn.sss` | 15 |
| `v_suptwn.sss` | 14 |
| others (`f_oiltwn`, `f_pwrtwn`, `f_c4twn`, `oil_dok`, capitals) | 2–13 each |

`v_suptwn` is `Oppdal`'s model, which is why our extractor reports zero elements
there while the original flies six-ship strikes. It is not a parser bug: the
name occurs in `DID1ST.DAT` only inside **entry 57**, and that entry is the area
table itself in text form:

```
armydok.sss "Liepaja" ;95 325 298 0 v_suptwn.sss "Pechenga" ;96 355 298 90 ...
```

i.e. the model name and the `;96` class are *data in the table*, not archive
entry names. No third archive exists (`DID.DAT`, `DID1ST.DAT`, `HISCORES.DAT`
only), so those models are simply not installed — the tables still let the game
generate missions without them.

Two consequences:

* the element count cannot be reconstructed from models for roughly 300 areas;
  it has to come from `TARGET_AREA_DATA` (A53);
* our current fallback (clamp the label count to 2..6) is defensible: for the
  missing models it yields 2, which is what the captures show for most of those
  targets. The known divisions are areas whose true count is 4 or 6 but whose
  model is absent (`Oppdal` 6).

**Tooling added:** `--did-bytes HEX` searches every decoded archive entry for a
byte pattern and prints the entry, offset and a hex window. It settles questions
like "is this table in the archive at all?" in one command; used here it found
no area-order class sequence in either archive.

**Dynamic attempts, recorded honestly:** four automated runs tried to read the
count at `0x100C0D16` and walk the record list. All four failed at the *keys*
stage — no campaign was produced — so they say nothing about the breakpoint.
The address and the walk are sound; the harness's key delivery is not
reproducible on demand, so the next attempt should be interactive rather than
another blind retry.

### A55. Strike size is not a function of the type or the model

Cheap test that would have avoided the runtime read entirely: is the capped
strike size determined by the area type? Measured from every capture (first
strike package per target, maximum across the twelve seeds, grouped by
attacker's cap of 4 west / 6 east):

| type | areas | strict sizes | verdict |
|---|---|---|---|
| 96 | `Oppdal`, `Steinkjer` | **6 and 2** | conflict |
| 63 | `Blaho`, `Salekinna`, `Sandnessjoen` | 2 | consistent |
| 79, 97, 127, 142, 143, 159 | rigs, oil town, bridges, tunnels, dam | 2 | consistent |
| 40/41/44/45/47/91/95 | airfields and docks | at cap | no information |

`Oppdal` and `Steinkjer` are the clean counter-example: **same type (96), same
model (`v_suptwn`, absent from this install), different sizes** — 6 against 2.
A missing model cannot explain both, and a type rule cannot either. So the
size is per-area data, which is exactly what A53 found in the code
(`TARGET_AREA_DATA[index].word[2]`).

Also checked: the area-order class sequence is not in `_EF2000.EXE`,
`DID.DAT` or `DID1ST.DAT` (`--did-bytes`), and no archive entry holds it, so
the table is assembled at run time rather than stored as a blob we can parse.

**Consequence.** The current fallback (clamp the label count to 2..6, which
yields 2 for every area without a model) is the best available; areas like
`Oppdal` fly 2 ships where the original flies 6 until the count is read at
runtime. That is a bounded, documented limitation rather than a modelling
error, and it does not affect ground types or values, the two largest
remaining deltas.

### A56. The MCP server was the reason no scripted run could reach the menu

Every automated attempt to generate a campaign by injecting keys failed, and
the cause was the MCP server, not the game or the addresses.

| defect | effect |
|---|---|
| `RunOnEmulationThread` left a timed-out command **queued** | keys and screenshots fired seconds later, at arbitrary moments |
| `MAPPER_InjectKey` failure was reported as "no such key binding" | really "the emulation thread did not answer in 2 s", so callers could not tell |
| key press and release were two separate 2 s requests | a press whose release timed out left the key logically **down** |
| screenshot arm used a 2 s budget | the first screenshot poisoned the queue for the rest of the run |

Fixed in the fork: a timed-out command is **withdrawn** from the queue
(`ok`/`cancelled`/`timeout`), budgets are 10 s, key injection holds 80 ms,
retries the release and then idles 120 ms, and unknown names are reported
separately from timeouts. Verified: five consecutive screenshots and five keys
in one run, each with `released: true`.

With that, the menu is reproducible: **`c`** (Campaign submenu) -> **`n`**
(Start New Campaign) -> **`enter`** (accept level settings) shows
`Generating Campaign...` and writes `CAMPAIGN.CG` (measured: a 1 009 721-byte
turn-2 campaign). Clicks and arrow keys do nothing in these menus; the game
takes hotkeys.

Two negative results from the same runs, worth keeping:

* the `ss` name registry is **empty at the main menu and during campaign
  generation** (`0x47fa14` reads zero), so `TARGET_AREA_DATA` — and therefore
  the per-area element count — is only loaded when a **mission** loads;
* the SSNAME writer at `0xc0bf4` never executed during a full generation, the
  same dead-code result as the `MOB GB` writer (A43).

So the element counts need a mission load before they can be read, which is a
larger automation step than campaign generation.

### A57. The captures come from the OLD install, and it has every model

Checked the other installs in the private workspace. Result:

| install | `DID.DAT` | models referenced | missing |
|---|---:|---:|---:|
| the install used so far (later release) | 53 124 034 | 40 | **21** |
| the older DOS install | 40 484 862 | 40 | **0** |
| the 3Dfx install (same archive) | 40 484 862 | 40 | **0** |

And the provenance admits no doubt: the older DOS install's `CAMPAIGN.CG`
is **byte identical** to the fresh capture, while the other two differ. The reference
captures were produced by the old install.

Consequences:

* **A54 is retracted.** "64 % of areas have no model" was an artefact of
  generating from the wrong install; with the older DOS install all
  540-odd areas have one. The 21 "missing" families (`v_suptwn`, `v_amytwn`, `tun_rl1`, …)
  are present in the old archive.
* **A52/A55 survive, and are now stronger.** `Oppdal` and `Steinkjer` both use
  `v_suptwn`, which yields 15 candidate labels — yet the captures fly 6 and 2
  ships respectively. So the count is still per-area data, not a model
  function, and that conclusion no longer rests on a data gap.
* **The value residual is a code gap, not a data gap.** With every model
  present the value parity is unchanged at 267/543, so the damage model in our
  generator is not deriving anything from the element lists it now has.
* **Baselines move** (correct data, captures unchanged): fresh — 453 rows
  (capture 451), packages 28/28 with 0 missing/0 extra, bases **25/28**
  (better than the 24/28 measured against the wrong install); fixed turn 2 —
  454 rows (capture 450), bases 23/26.

All parity measurements must therefore use the older DOS install as `--data`
and that install's `CONFLICT.CG`. The generator itself already takes the directory as an
argument; only our reference commands were wrong.

### A58. Corrected area-record layout, and what writes the value

Re-reading the writer with the calling convention spelled out corrects A53.

**The `SSNAME` line is built from three fields.** In the `ALL` branch (`0xc0ca7`)
the code pushes, in order: the same value twice, one more value, the side name
and the record's name pointer, then the format and the file handle. With cdecl
that is `fprintf(file, fmt, name, side, w32, w2a, w2a)`, so for
`SSNAME "Vaxjo" SWEDISH 3982 30 30 ALL`:

| record field | printed as | Vaxjo |
|---|---|---|
| `+0x0c` (dword) | `%s` name | `"Vaxjo"` |
| `+0x09` (byte) | `%s` side | `SWEDISH` |
| **`+0x32` (word)** | **first `%hd`** | **3982 — the value** |
| `+0x2a` (word) | second and third `%hd` | `30 30` |

So **`+0x2a` is not the element count** (that was A53's error): it is the
`30 30` / `23 23` pair the lines carry, and it doubles as the length of the CV
list, which the same routine walks at `+0x2c` in 21-byte steps. A CV list is
therefore up to ~30 values, and `ALL` means every one of them is 100.

**The value comes from the file, not from a computation at write time.**
`0x1fa86` (the campaign-text reader) stores a parsed token into `+0x32` and then
reads `+0x2a` values into the element array. The stores seen at `0x201db`,
`0x2060b` and `0x20ad8` are record-to-record copies (`+0x28` of the source into
`+0x32` of the destination). So whatever produced the damage did it before the
file was written or when the state was loaded.

**`campstat.cg` is real** — two references in the image (`0x163d1c`,
`0x165584`), and the loader at `0x583xx` initialises the globals
`0x190790`/`0x190794`/`0x1907a0`/`0x1907a4`/`0x1907a8` and passes
`campstat.cg` into the parser at `0x1f83c`. For a first campaign the file does
not exist, so the low parts are created during initialisation.

**New obstacle, recorded so it is not re-discovered:** the live `.data` does not
match the reconstructed image at the same virtual address. `[0x1907a8]` holds
`"ter "` at runtime while the ELF has zeros there, so reading globals by
`0x10000000 + vaddr` is unreliable even though `.text` matches exactly (proven
earlier by `MEMDUMP`). Any live structure read must first establish the data
base — or hook the loader `0x1f83c` and read its arguments instead.

### A59. Three different builds, and the listing belongs to none of them

Trying to hook the campaign loader exposed a provenance problem that blocks
every dynamic read of the structures.

**The evidence.**

| artifact | identifying bytes |
|---|---|
| reconstructed listing (`ef.asm`) | has `mov ecx,0x1dfb4` at `0x1f859` (4 occurrences) |
| later install's game exe | **no** `0x1dfb4`; `68 1c d6 18 00` at file `0xb7655` |
| older install's game (`EF2000.DAT`) | no `0x1dfb4`; **no** `18 d6 1c` |
| the reference captures | `CAMPAIGN.CG` byte-identical to the older install's |

So the static image we have been reading, the binary the emulator runs, and the
binary that produced the captures are **three different builds**. Concretely:

* a breakpoint at `0x1001F83C` (the loader in the listing) never fires, and the
  live bytes there are unrelated (`5a 59 5b c3` in the old build, `dd 05 …`
  floating-point code in the later one);
* scanning live `.text` for the listing's distinctive sequences finds nothing;
* the global `0x1907a8` holds `"ter "` at runtime while the image has zeros —
  the same mismatch seen from the data side.

**Consequence.** No dynamic read can be trusted until the reconstructed image is
rebuilt from the exact binary the captures came from — the older install's game
executable. Until then, address arithmetic from `ef.asm` describes a build that
is not running, which also explains several dead ends (the "dead" `MOB` writer
in A43 among them: that writer belongs to the later build's layout).

**Plan.** Re-run the reconstruction against the older install's executable, then
re-check the captured `CAMPAIGN.CG` against it, and only then retry the loader
hook (A58). The captures are the anchor: whichever binary reproduces them
byte-for-byte is the one to analyse.

### A60. The alignment gate passes: the reference build reproduces the capture exactly

The three-build confusion (A59) is closed. The emulator now runs the build that
produced the captures, and the gate confirms it behaviourally:

| check | result |
|---|---|
| seed in the regenerated header | `1795287667` — the capture's seed |
| file size | 1 001 882 bytes — identical |
| lines | 13 516 — identical |
| differing lines after normalising the `;` timestamp comment | **0** |

Reproduction recipe: pin the guest clock with DOS's own commands
(`date 11/21/2026`, `time 14:00:15`), boot to the menu, press `c`, `n`,
`enter`. The game reads the clock ~52 s after the `time` command, so setting
the clock 52 s early lands the seed on the target second. The
`fixedclock.com` TSR is **not** effective under this DOSBox-X build — the game
does not observe its hook — so the offset method replaces it.

What this settles:

* any address, structure or decompilation can now be trusted **provided it is
  derived from the reference build** (the image in `re/out/ef2000-v2/` is the
  3Dfx build and remains aux, per A59);
* the next step for the value and element-count questions is to build a
  reference-build image and open that in REA, instead of reading aux
  addresses;
* the harness itself is proven end-to-end: screenshots, reliable key
  injection, real-time generation, and a byte-comparable output.

### A61. A reference-build image exists, and its code uses offsets, not absolute addresses

Built the analysis artifact the reference build needs (`re/out/ref-old/`):

1. boot the reference install, `MEMDUMPBIN 0000:0 4000000 REFDUMP.BIN`
   (bare filename — an absolute path is silently ignored; the file lands in
   the emulator's working directory);
2. the physical dump covers only the first 64 MB and the game is at
   `0x10000000`, so read that window through the MCP reader in 4 KB pages;
3. locate the loaded image by its own strings (`campaign.cg` at
   `0x1017e35c`, `SSNAME` at `0x1017ee98`), trim trailing zero pages, and wrap
   the result as a one-segment ELF at base `0x10000000`.

**The important discovery:** in this build the code addresses strings through
**image-relative offsets**, not flat addresses. Searching the dump for
`0x1018c11c` (the `SSNAME` format) finds nothing; searching for `0x18c11c`
finds the writer at `0x100b1160`. Any reference-hunting must therefore search
the offset form, or it will wrongly conclude that nothing references a string.

Disassembly of the reference writer confirms the A58 layout exactly:

| field | printed as |
|---|---|
| `+0x0c` dword | name |
| `+0x09` byte | side |
| `+0x32` word | value |
| `+0x2a` word | the `30`/`23` pair, and the CV-list length |

Only two instructions in the image store to `+0x32`: the campaign-text parser
at `0x10010086` and a second site at `0x10036c96`. The value's low part is
therefore not computed in the generation phases at `0x1000b9xx`; following
the phase calls from `0x1000b973` is the next step.

### A62. Value hunt on the reference build: what is ruled out

Working from the reference image (A61), three results narrow the value question.

**Only three instructions store to `+0x32`** in the whole image:

| address | what it is |
|---|---|
| `0x10010086` | the campaign-text parser (stores a parsed token) |
| `0x10036c96` | one other site |
| `0x101020cd` | a slot initialiser that zeroes it |

So the value is not written as a word in the generation path. It must be
written as the **high half of a dword store to `+0x30`** — there are eleven
such stores, and one of them packs the value.

**`TARGET_AREA_DATA` is ruled out as the source.** Its accessor at
`0x1003b9f8` copies only two fields into the record: `entry[0]` → `+0x0b`
(class) and `entry[2]` → `+0x2a` (the CV-list length). It does not touch the
value. This is the reference-build analogue of the aux build's `0x4b948`, and
it behaves identically.

**Conclusion so far.** The value arrives either from the file (parser) or from
a dword write to `+0x30` elsewhere. Since a fresh campaign's input has round
values, the damage must be produced by that dword write. Next step: disassemble
the eleven `+0x30` dword stores and identify the one inside the campaign
generation call tree (entry `0x1000b8e0`, phases at `0x1000b973`).

### A63. The value is written through a computed pointer, not a constant displacement

Extending the store scan to indexed forms (`66 89 modrm sib 32`) raised the
candidate set from 3 to 19, but the extra hits are mostly **stack locals**
(`mov %ax,0x32(%esp)` at `0x10037e60`…`0x10037f14`) — false positives. The
surviving record stores group as:

| region | count | role |
|---|---|---|
| `0x10010xxx` | 4 | campaign-text parsers (each record type stores its parsed value) |
| `0x10036c96` | 1 | unclassified |
| `0x100C8xxx`, `0x100CB0xx`, `0x100E43xx` | 5 | later subsystems |
| `0x101020cd` | 1 | slot initialiser (zeroes) |

No site in the generation call tree (`0x1000b8e0`, phases at `0x1000b973`)
writes the field with a constant displacement. Conclusion: the generator
writes it **through a computed pointer** (`&rec->value` in a register), which
no opcode-pattern scan can show.

**Next probe.** Find one area record at runtime (locate a known name string,
then the record pointing at it), and arm a write watch on `record+0x32`.
DOSBox-X's `BPM` (memory breakpoint on write) does exactly this, and the value
watch patch (A37/A42) can log the writer's registers. That turns "which code
writes the value" into a single observed instruction instead of a search.

### A64. Area names are not where the record hunt assumed

Attempting to locate an area record at runtime by its name failed, and the
negative result is informative:

| searched | `Vaxjo` | `Kristiansand` | `Rygge` |
|---|---|---|---|
| reference image (0x10000000 + 8 MB) | absent | absent | present at `0x10186194` |
| physical 0–64 MB dump | absent | absent | — |

So the target table's names are **not** static image data and **not** in the
first 64 MB: the table is loaded at run time into the extender's address space
above the region we have dumped. (`Rygge` appearing in the image is a model or
text fragment, not the area name.)

**Consequence.** The record cannot be found by name without scanning an
unbounded address space. The cheaper handle is the writer itself: its format
string is at `0x1018c11c`, and the value watch (A37/A42) can be armed on that
address. If it fires during generation we get `EBX` = the record (and the
traceback), which yields `record+0x32` directly; if it does not fire, the
writer is dead on the reference build too, which would finally settle A43.

### A65. The SSNAME writer is dead on the reference build too — A43 closed

Armed the value watch on the writer's format string during a full, successful
generation on the **reference** build:

```
DOSBOX_WATCHLO=0x1018c11c  DOSBOX_WATCHHI=0x1018c120
DOSBOX_WATCH_PM=1  DOSBOX_TRACE=1
watch fired: False   campaign written: True   watch lines: 0
```

Generation completed (`CAMPAIGN.CG` written) with **zero** hits on the format
string. So the formatter at `0x100b11xx` is not executed during generation on the
correct binary either. A43 was measured on an aux build and could have been an
artefact; it is not.

**Consequence.** The `SSNAME` text is not produced by formatting a record. It is
built some other way — consistent with the A43/A47 finding that the file is
written in 4 KB chunks from a heap buffer, i.e. the text is patched in place.
That also explains the store scans: nothing writes `+0x32` in the generation
tree because the value enters as a **patch to the text buffer**, not as a field
write.

**Next probe.** `BPINT 21 40` to stop at the campaign write, read the buffer
linearly through MCP, locate the value field in the text, then arm the value
watch on that address. The instruction that writes it is the patcher.

### A66. The reference write stop: same staging behaviour, and a truncated run

`BPINT 21 40` on the reference build, generation running:

```
 1 eax=00004080 ecx=    0 edx=0FFFE9D0     (zero-length write, stack)
 2 eax=00004042 ecx=    0 edx=01A882C0     (the campaign write site)
buffer with SSNAME: none
ConnectionError: DOSBox-X closed the control channel
```

So the reference build reproduces the aux build's behaviour exactly at this
point: the campaign write arrives at `AL=0x42` with `ECX=0` and a heap pointer,
and the 4 KB at that pointer contains **no** text — the staging-buffer result of
A47, now confirmed on the correct binary.

The run then died on the next resume (the control channel closed), so the
following stops and the post-write state were not observed.

**Implication.** Reading the destination buffer at the interrupt is useless on
either build. Two viable routes remain:

1. stop **before** the write (a breakpoint in the generation phase, or the
   `SSNAME` format-string watch is dead, so use a phase entry), scan the guest
   linearly for the campaign text (`SSNAME "Vaxjo"` with a final value), and
   watch that address while generation completes — the patcher writes it there;
2. skip the buffer entirely: since the text exists on disk after the run, scan
   memory *after* generation for the same text and use its address as the
   anchor in a fresh run, where the watch is armed from the start.

### A67. The campaign text is not retained after generation

Post-generation scan for `SSNAME "Vaxjo` across seven 16 MB windows
(`0x00000000`, `0x01000000`, `0x01800000`, `0x02000000`, `0x04000000`,
`0x08000000`, `0x0F000000`):

```
generated: True size: 1009757
text hits: []
```

Nothing. So the text buffer is freed (or unmapped) once the file is written, and
the "scan after the run, then arm the watch" route cannot work: there is no
address left to anchor on.

**Remaining route.** The buffer must be caught **while it is alive**:

1. stop at a generation phase after the text is assembled but before the write
   (`BPINT 21 40` reaches the write, but the buffer is a staging copy at that
   point and the run died on the next resume);
2. or single-step past the `AH=40h` interrupt and read the same `EDX` again —
   the earlier run showed the data is placed *after* the interrupt returns;
3. the control channel closing under load must be fixed first, because every
   probe that needed two consecutive stops after the write has lost the second.

Until the patcher is observed, the value gap (267/543) cannot be closed and the
Unicorn replay has no routine to exercise.

### A68. Polling the live buffer kills the MCP connection

Tried to catch the text by polling the known write address (`0x01A882C0`) at
10 Hz during generation, with no control channel in the path:

```
mcp: True
read fail ConnectionError
non-empty reads: 0 hit: False
```

The MCP socket closed during generation. This is the same failure mode that
killed the `BPINT 21 40` probes: the emulator's server becomes unavailable
while the campaign generator runs. Three different probes have now died at
that moment (channel after `RUN`, channel after the second stop, MCP under
polling), so the dynamic route to the patcher is blocked by harness behaviour,
not by the search itself.

`post_scan` succeeded after generation, so the server recovers; the window is
specifically the generation run.

**Two ways forward.**

1. **Static, no emulator.** The text is patched in place, so the patcher is a
   routine that formats a number into a buffer at a computed offset. Hunt the
   `sprintf`/integer-format call sites used by the campaign writer and read the
   one whose output is a 1–18 damage figure. This needs no emulator and no
   addresses at run time.
2. **Harness.** Reduce the poll rate, or run the probe on the heavy build where
   the debugger owns the CPU, and accept minutes-long generation.

Until one succeeds the value gap (267/543) stays open and the Unicorn replay
has nothing to exercise.

### A69. Static hunt for the patcher: first format sites

Started the emulator-free route: every `%hd`/`%d` format string in the reference
image was located (251 candidates) and checked for offset-form references. Only
four carry them:

| format string | reference site |
|---|---|
| `0x17f604` | `0x1002050a` |
| `0x17f97c` | `0x10025f38`, `0x10026012` |
| `0x1806d0` | `0x10032d37` |

`0x1002050a` is a `sprintf(buf, "%hd", value)` inside a 20-iteration loop that
also calls `0x100c6fac` per iteration — a row builder, not the `SSNAME` value
patcher, but it establishes the shape to look for: `lea` a stack buffer, push
the format offset, push the value, call `0x100a26f2`.

Next: find the call sites of `0x100a26f2` whose destination buffer is the
campaign text (not a stack row) and whose format is the value field of an
`SSNAME` line.

### A70. The formatter only writes to stack buffers

Every reference to the printf-family routine `0x100a26f2` in the reference image
was enumerated. All destinations are stack temporaries:

```
100026e9: lea 0x8(%esp),%eax      ... call 0x100a26f2
1000bb60: lea 0x8(%esp),%eax      ... call 0x100a26f2
100204f7: (loop) 20 iterations, lea 0x1c(%esp) ... call 0x100a26f2
```

Not one formats directly into a heap line. So the patcher does not write text
through this routine: it formats into a temporary and **copies** the digits into
the line (or writes bytes directly).

**Next.** Find the copy into the campaign line: string/memory-copy calls
(`strcpy`/`memcpy`-equivalents) whose destination is a line buffer at a computed
offset, or byte stores that follow a format call. That is the patcher's actual
write, and the value it copies is the damage figure.

### A71. The parser proves the value is reloaded, so the damage is applied after it

`0x10010014` resolves to the campaign-text **parser**, not a patcher: it
compares a token with `"SSNAME"` (`0x17ee98`), then stores the parsed fields
into the record — side at `+0x9`, the value at `+0x32` (`0x10010086`), the CV
length at `+0x2a`.

Two consequences:

* on **load**, the value comes straight from the file (round in `CONFLICT.CG`);
* therefore the damage seen in the capture is applied **after the parse and
  before the write**, i.e. inside the generation phases at `0x1000b9xx` — which
  is exactly where no `+0x32` store exists.

Since `CONFLICT.CG` is `DIFFICULTY 8` while the capture is `DIFFICULTY 6`, the
first hypothesis to test is that initial damage is **difficulty-scaled**: the
generator damages a fraction of installations at start-up, which would explain
why the distribution is per-area, model-independent, and why nothing writes the
field directly (the value may be recomputed from the damage count at write
time, or through a pointer).

### A72. The generation phases: a wrapper and a tally, no damage pass yet

Disassembly of the phases called from `0x1000b973`:

* `0x1000a3dc` is a three-call wrapper (`0x100a2a7c` with two string
  pointers, then `0x100a5c0c`, then `0x1000c71c`) — read/initialise steps, not a
  damage pass;
* `0x1000c71c` **tallies**, it does not damage: it loops over the area count at
  `0x120244`, sums words from `0x1a2f50(count*2)` into `0x120248`, and calls the
  string routine again. That matches the known "side/victory evaluation"
  between the two ground rosters;
* `0x1000a3f8` initialises a record array from a fixed 3-dword template at
  stride `0x19`.

So the A71 hypothesis (difficulty-scaled initial damage) is **not** visible in
these two phases. The remaining candidates in the tree are `0x10009190` (called
with the area count) and whatever `0x1000c614`/`0x1000c79c` do — the per-area
loop is most likely `0x10009190`.

### A73. `0x10009190` clears counters, it does not damage

Disassembled the routine called with the area count. It zeroes five word
arrays of eight entries each (`0x194fc0`, `0x194fe0`, `0x195010`, `0x195020`,
`0x194fd0`):

```
10009196: movswl %dx,%eax
1000919a: mov %bx,0x194fc0(,%eax,2)
...
100091c2: cmp $0x8,%dx ; jl 0x10009196
```

It ignores its argument and never touches an area record. So it is counter
initialisation, not the damage pass, and the A71 hypothesis remains unconfirmed.

The generation call tree is now largely mapped as plumbing; the value path is
still not in it. Ten consecutive rules (A63–A73) have eliminated candidates
without finding the patcher.

### A74. Toolchain status: reko runs, retdec absent, base matters

Working through the mandated tools on the reference image:

| tool | status | detail |
|---|---|---|
| `radare2` | available | used earlier; fine for targeted disassembly |
| `reko` 0.12.2 | **invoked** | full 5 MB image decompile exceeded 300 s (`rc=124`); a 0x470-byte slice around the parser decompiled in seconds (`rc=0`, 69 lines) |
| `retdec` | **not installed** | neither `retdec-decompiler` nor `retdec-decompiler.py` is on `PATH`; it cannot be run without installing it |
| Unicorn testbench | not yet driven | `unicorn 2.1.4` + `pyelftools` are present in the venv |

Two concrete obstacles found while using reko:

* the **base address** must be supplied, or every call target is resolved
  relative to 0 (`Call target address FFFFE77C is invalid`), which makes the
  output useless;
* the full image is too large to decompile in one pass at a 300 s budget, so
  per-function slices are the workable unit.

So the toolchain is now demonstrated on a slice, but neither decompiler has
produced a usable parser body yet, and the Unicorn replay still has no routine
it can call without a crafted file handle and record.

### A75. reko accepts `--base` but still reports every call as invalid

Configuration attempts on the parser slice:

| invocation | result |
|---|---|
| `--base 0x1000FEF0` | `'0x1000FEF0' doesn't appear to be a valid address` |
| `--base 1000FEF0` | runs (`rc=0`, 51 lines) but **45** "Call target address … is invalid" |
| `--base 268500720` (decimal) | rejected |
| slice widened to `0x1000d000..0x10012000` | runs, 36 lines, still **30** invalid call targets |

So the hex-without-`0x` form is the accepted syntax, but the program image still
does not resolve calls: widening the slice did not reduce the warnings, which
rules out the "targets outside the slice" explanation. The raw-image loader is
not giving reko a usable address space for this binary.

Neither decompiler has produced a parser body yet: reko cannot resolve calls,
and retdec is not installed. The Unicorn replay remains blocked behind that.

### A76. The timetable difference is +8 LANDING, -3 LAUNCH, -3 TAKE_OFF

First measurable result in several turns. Comparing every `TIMESLOT` line of the
reference capture with our generated campaign by action:

| action | capture | ours | delta |
|---|---:|---:|---:|
| `TAKE_OFF` | 238 | 235 | **-3** |
| `LAUNCH` | 42 | 39 | **-3** |
| `LANDING` | 171 | 179 | **+8** |
| total | 528 | 530 | +2 |

(These totals count all timeslot rows; `parity-score`'s "rows" metric uses a
narrower subset and reports 451 vs 453 — the same +2.)

So the row gap is not a global off-by-two: we are **three flights short** on
take-off and launch, and emit **eight surplus landings**. A flight that lands but
never took off, three times over, plus five more landings without a matching
departure, is the shape of the defect.

Comparing by mission id is not useful — our mission numbering differs from the
capture's (extras cluster at 485+, missing at 494+), so the comparison must key
on `(side, role, target)` or on the flight's base and wave.

### A77. The row gap decomposes into four named defects

`TIMESLOT`'s id field is the **mission id** (verified: `MISSION PLANE SWEDISH
CAP OK 0 534 1` pairs with `TIMESLOT … CAP 534 0`). Mission ids are assigned
differently in the capture and in our output, so rows were attributed through
the mission's `(side, role)` and compared per action:

| side | role | action | capture | ours | delta |
|---|---|---|---:|---:|---:|
| NATO | `AF_KILL` | LANDING | 11 | 16 | **+5** |
| RUSSIAN | `CAP` | LANDING | 59 | 62 | **+3** |
| NATO | `SEA_SUPPLY` | LAUNCH | 21 | 18 | **−3** |
| RUSSIAN | `SEAD` | LANDING | 4 | 6 | **+2** |
| NATO | `INTERD` | LANDING | 16 | 15 | −1 |
| NATO | `INTERD` | TAKE_OFF | 16 | 15 | −1 |
| RUSSIAN | `INTERD` | TAKE_OFF | 2 | 1 | −1 |
| NATO | `CAP` | LANDING | 12 | 11 | −1 |
| RUSSIAN | `AF_KILL` | TAKE_OFF | 14 | 13 | −1 |

Four real defects, net +2:

1. **`SEA_SUPPLY` convoys:** capture 21 `LAUNCH` = **7 convoys × 3 ships**;
   ours 18 = **6 convoys**. One convoy is missing (or never launched).
2. **NATO `AF_KILL` landings:** 5 too many — a package lands more flights than
   the capture schedules.
3. **RUSSIAN `CAP` landings:** 3 too many.
4. **RUSSIAN `SEAD` landings:** 2 too many, plus several −1 `TAKE_OFF`s that
   suggest a package/timeslot pairing off by one in `INTERD` and `AF_KILL`.

The convoy count is the cleanest: it is a pure arithmetic mismatch (7 vs 6) with
no ambiguity, so it is the first thing to fix and re-measure.

### A78. Convoys: the ships are identical, only the split differs

The convoy count cannot be a simple function of ships per position. Both files
carry **the same 390 ships**, distributed identically:

| side | position | ships |
|---|---|---:|
| NATO | `0,148` | 60 |
| NATO | `0,20` | 54 |
| NATO | `118,0` | 54 |
| RUSSIAN | `225,0` | 90 |
| RUSSIAN | `399,229` | 66 |
| RUSSIAN | `399,344` | 66 |

But the convoys they produce differ:

| side | capture | ours |
|---|---|---|
| NATO | **7** — 3 at `118,0`, 3 at `0,20`, 1 at `0,148` | **6** — 2/2/2 |
| RUSSIAN | 7 | 7 |

Our rule is `max(1, (ships + 15) / 30)` per position, which gives 2 for 54 and
60 ships and 3 for 90. The capture instead builds 3 convoys from 54 ships and
**1** from 60 at a different position, so the allocation is not per-position
`ceil(ships/30)`: it looks like a **per-side convoy count distributed over the
positions** (NATO: 7 convoys for 168 ships), not a per-group calculation.

The next step is to recover that distribution rule: 7 convoys per side over
these ship totals, with the capture's 3/3/1 split for NATO. Since the ships are
byte-identical, this is a pure allocation rule and should be derivable from the
capture alone.

### A79. Convoys are identified by field 14, but the ids are generated

The capture's `MOB SH` records carry a convoy id in **field 14**: exactly seven
values per side (492–498), eight ships each, with 112 ships at `-1` (unassigned).
That is where the count comes from — not the position.

Implemented the grouping by that field and measured:

| grouping | NATO convoys | RUSSIAN | timeslot rows |
|---|---:|---:|---:|
| position, `max(1,(ships+15)/30)` (baseline) | 6 | 7 | **453** |
| record field 14 | 4 | 7 | **447** (worse) |

So the ids in the *capture* are not the ids in our input: `CONFLICT.CG` yields
only four distinct NATO values. The convoy ids are therefore **assigned during
generation** — the capture's 3/3/1 split is an output of the generator, not
carried data.

Reverted: baseline is back to 453 rows, no regression left in the tree.

Next: recover the id-assignment rule. With identical ships, the generator must
walk the ships in some order and hand out seven ids per side, producing the
capture's 3/3/1 split over positions holding 54, 54 and 60 ships.

### A80. Convoy count fixed (7/7); the position split is still wrong

The capture assigns **eight ships per convoy id, seven convoys per side** (56
ships), the rest reserve. Implemented that chunking and measured:

| metric | baseline | after |
|---|---:|---:|
| convoys (NATO/RUSSIAN) | 6 / 7 | **7 / 7** |
| timeslot rows | 453 vs 451 | **452 vs 451** |
| strike packages / bases | 28, 25/28 | 28, 25/28 |

So the row delta moved by one — the first parity movement on this metric in
several sessions.

**Still wrong:** every convoy lands at the first position (`118,0` × 7), because
chunks are taken in record order and the first 54 ships share that position.
The capture instead splits NATO **3/3/1** over positions holding 54/54/60 ships,
and RUSSIAN **3/2/2** over 90/66/66. Neither a per-position cap of three nor a
proportional split reproduces both: 3/3/1 vs 3/2/2 rules out greedy fill, and
proportional would give 2/2/3 and 3/2/2.

Next: find the split rule that yields 3/3/1 for 54/54/60 and 3/2/2 for 90/66/66.

### A81. The convoy split is per base and is not explained by ships or types

Four allocation rules were tested against both observed splits
(`(54,54,60)->(3,3,1)` NATO, `(90,66,66)->(3,2,2)` RUSSIAN):

| rule | NATO | RUSSIAN | both? |
|---|---|---|---|
| largest remainder (ships/8) | (2,2,3) | (3,2,2) | no |
| round robin | (3,2,2) | (3,2,2) | no |
| size descending | (2,2,3) | (3,2,2) | no |
| size ascending | (3,2,2) | (2,3,2) | no |

Only the RUSSIAN split is reproduced, and the NATO case defeats every
size-based rule: the position with the **most** ships (60) gets the **fewest**
convoys (1).

The convoys are tied to **bases**, not raw positions — `base 71/72/73` for NATO
and `74/75/76` for RUSSIAN. Ship types per position rule out a mix model too:

| side | position | SUPPLY | TANKER | escorts | convoys |
|---|---|---:|---:|---:|---:|
| NATO | `118,0` | 6 | 12 | 36 | 3 |
| NATO | `0,20` | 6 | 12 | 36 | 3 |
| NATO | `0,148` | **12** | 12 | 36 | **1** |

The base with twice the supply ships gets one convoy. So the driver is a base
property (port capacity or supply requirement), not the ship counts.

`CONFLICT.CG` carries no convoy ids at all, confirming they are generated.

### A82. The BASE field encodes the convoy count: `32767 - 8*convoys`

The convoy split stopped being a guess. Each convoy base in the capture carries a
field that matches its convoy count exactly:

| idx | side | base | field | convoys | `(32767-field)/8` |
|---|---|---|---:|---:|---:|
| 71 | NATO | Helsingor | 32743 | 3 | **3** |
| 72 | NATO | Muros | 32743 | 3 | **3** |
| 73 | NATO | Inverness | 32759 | 1 | **1** |
| 74 | RUSSIAN | Baltiysk | 32743 | 3 | **3** |
| 75 | RUSSIAN | nayyanmar | 32751 | 2 | **2** |
| 76 | RUSSIAN | Archangelsk | 32751 | 2 | **2** |

So the field is a supply counter drained by **8 per convoy**, starting at
`32767`; non-convoy bases read 32767. Our generator writes a flat `1000` there,
which is simply wrong and independently measurable.

The rule also explains why no ship-based allocation matched: the *count* is not
derived from ships — the base's counter is the output, and something else seeds
it. What remains is the driver of the per-base count (Inverness needs 1 with 60
ships while Helsingor needs 3 with 54), and then the field follows mechanically
as `32767 - 8*convoys`.

### A83. The BASE supply counter is implemented

Port bases now start at `32767` and each convoy drains **8**, so the `BASE` line
prints the remaining supply rather than a flat `1000`. Measured:

```
BASE … 69 32767     (no convoys)
BASE … 70 32767
BASE … 71 32711     (7 convoys x 8 = 56 drained)
BASE … 72 32767
BASE … 73 32767
```

Against the capture (71: 32743, 72: 32743, 73: 32759, 74: 32743, 75: 32751,
76: 32751) the encoding is right and the **split is now the only error**: all
seven convoys currently sail from base 71, so it drains 56 while the other bases
drain nothing.

No metric regressed: areas 267/543, rows 452 vs 451, packages 28/28, bases 25/28.

The `BASE` field is therefore a second, independent read-out of the convoy
split — six numbers per campaign — which is what the next fix must reproduce.

### A84. The convoy count correlates with escort stock, but no obvious rule fits

`OPENEF2000_DUMP_STOCK=1` on the six convoy ports:

| base | ships | SUPPLY | TANKER | escorts | convoys |
|---|---:|---:|---:|---|---:|
| Helsingor | 54 | 6 | 12 | LEANDER 7 | 3 |
| Muros | 54 | 6 | 12 | LEANDER 7 | 3 |
| Inverness | 60 | 12 | 12 | **LEANDER 1** | **1** |
| Baltiysk | 90 | 6 | 12 | UDALOY 31 | 3 |
| nayyanmar | 66 | 6 | 12 | UDALOY 12, KIROV 12, SLAVA 7 | 2 |
| Archangelsk | 66 | 6 | 12 | UDALOY 12, KIROV 12, SLAVA 7 | 2 |

Inverness is the clear outlier in escort stock (`LEANDER 1` against 7), which
matches its single convoy. But no simple rule fits all six:

* `min(3, escorts)` gives 3,3,1,3,3,3 — fails the two Russian ports;
* `min(3, escorts/8)`, `/12`, `-4` and supply/tanker-based variants each fail at
  least one case;
* Helsingor (7 escorts → 3) and nayyanmar (7 at its smallest type → 2) differ
  only in the number of escort *types*.

So the count looks like a function of the base's ship-type mix, not a single
total, and the six-base table is now the constraint set to test candidates
against.

### A85. Five type-mix rules tested; none fits all six bases

Candidate rules evaluated offline against the six-base constraint table:

| rule | Helsingor | Muros | Inverness | Baltiysk | nayyanmar | Archangelsk |
|---|---|---|---|---|---|---|
| want | 3 | 3 | 1 | 3 | 2 | 2 |
| `min escort / 2` | 3 | 3 | 1 | 3 | **3** | **3** |
| `sum escorts / 8` | 1 | 1 | 1 | 3 | 3 | 3 |
| `sum escorts / 16` | 1 | 1 | 1 | 1 | 1 | 1 |
| `(supply+tanker) / 8` | 2 | 2 | **3** | 2 | 2 | 2 |
| number of escort types | 1 | 1 | 1 | 1 | 3 | 3 |

`min escort / 2` is closest — right on four bases — and fails only on the two
Russian ports with **mixed stock** (12/12/7), where it predicts 3 and the capture
says 2. Both mixed ports are identical, so the discriminator is the stock's
*shape*: a base with several escort types yields fewer convoys than its smallest
type alone suggests, which points at a complete-set requirement (a convoy needs
one of each type) rather than a scalar total.

That single pair is now the whole remaining question, and it can be settled by
one more dataset: another capture with different port stock (`fixedclock-1` has
a different seed) gives a third and fourth instance of mixed versus single-type
bases to test against.

### A86. The second capture kills the escort hypothesis; supply stock is the invariant

`fixedclock-1` (different seed, turn 2) gives a second constraint set:

| idx | base | convoys | field | SUPPLY | TANKER | escorts |
|---|---|---:|---:|---:|---:|---|
| 71 | Helsingor | 3 | 32743 | 6 | 12 | LEANDER 12 |
| 72 | Muros | 3 | 32743 | 6 | 12 | LEANDER 12 |
| 73 | Inverness | **1** | 32759 | **12** | 12 | LEANDER **12** |
| 74 | Baltiysk | 2 | 32751 | 6 | 12 | UDALOY 36, KIROV 12, SLAVA 18, NEUTRASHIMY 6 |
| 75 | nayyanmar | 2 | 32751 | 6 | 12 | UDALOY 12, KIROV 12, SLAVA 18, NEUTRASHIMY 6 |
| 76 | Archangelsk | 2 | 32751 | 6 | 12 | UDALOY 12, KIROV 12, SLAVA 18, NEUTRASHIMY 6 |

**A84's escort hypothesis is dead:** Inverness has full escort stock here
(LEANDER 12) and still gets **one** convoy. What is constant across *both*
captures is its **`SUPPLY_SHIP` 12** against 6 everywhere else — and its counter
32759 (one convoy) against 32743 (three).

Two further facts from this dataset:

* the split is **not** seed-invariant — Baltiysk drops from 3 to 2 — so it is a
  function of state, and any rule must explain both values;
* the Russian ports carry **four** escort types against NATO's two, which is the
  only structural difference consistent with Russian 2 versus NATO 3 at equal
  supply stock.

So the count tracks supply stock (12 -> 1, 6 -> 2 or 3) and, at equal stock, the
side's escort-type breadth. No rule tested so far fits both captures, and the
second dataset is now the arbiter.

### A87. Convoy allocation solved: `max(1, min(3, 18/SUPPLY, 8/escort_types))`

The two-factor rule was tested against all **twelve** base instances (six bases in
each capture) and fits every one:

```
convoys = max(1, min(3, 18 / SUPPLY_SHIP_capacity, 8 / escort_type_count))
```

Implemented per port base. Result on the fresh capture:

| idx | base | convoys | BASE field |
|---|---|---:|---:|
| 71 | Helsingor | 3 | 32743 |
| 72 | Muros | 3 | 32743 |
| 73 | Inverness | 1 | 32759 |
| 74 | Baltiysk | 3 | 32743 |
| 75 | nayyanmar | 2 | 32751 |
| 76 | Archangelsk | 2 | 32751 |

That is **identical to the capture in all six rows** — the split and the supply
counters are now exact.

Timeslot actions now: `LAUNCH 42/42` (**exact**), `LANDING 179 vs 171` (+8),
`TAKE_OFF 235 vs 238` (−3). So the row total reads 456 against 451, but the
change is not a regression: the +3 launches are now correct, and what remains is
exactly the A77 landing/take-off defect (NATO `AF_KILL` +5, RUSSIAN `CAP` +3,
`SEAD` +2, with four −1 take-offs), which is untouched.

### A88. The row gap is a sortie-duration effect, not an emission-count bug

Attributing `TIMESLOT` rows through the mission id (the timeslot block is a
separate section, so the role must be mapped by id) gives, for NATO `AF_KILL`:

| | takeoffs | landings | first landings (minutes) |
|---|---:|---:|---|
| capture | 31 | 22 | 3, 3, 3, 3, 3, 4, 4, 5, 5, 5 |
| ours | 30 | 27 | 1, 1, 2, 2, 2, 2, 2, 2, 2, 3 |

The capture's strike sorties land **3–5 minutes** after a takeoff that is spread
across minutes 0–3; ours land **1–2 minutes** after takeoffs that pile up at 0.
Landing rows dedupe by slot, so a shorter duration spreads our landings into more
distinct rows (27 against 22) — which is exactly the +5 `LANDING` and the shortfall
of takeoffs seen in A77.

So the fix is not an emission rule: `duration` for strike packages is too small.
The code already notes the strike preferred times are "an approximation until the
target-arrival formula is decoded", and this is the same formula.

Next: fit `duration` per role from the capture's takeoff→landing gaps (strike
3–5 slots, CAP 252 minutes per the existing note) and re-measure.

### A89. The duration derivation is inconclusive: the timeslot rows do not pair cleanly

Tried to build the per-role duration table from the capture by pairing each
flight's takeoff with its landing via `(mission id, flight)`. Two problems:

* the `TIMESLOT` line does not always carry the trailing flight field
  (`IndexError` on a plain `f.split()[7]`), so the pairing key is not reliably
  present;
* where it pairs, the implied gaps are minutes (0–7) while our scheduler uses
  252/465/460/132/294 **minutes** per role — a difference that cannot be a
  rounding error, so at least one side of the pairing is wrong.

Rather than fit a table to a broken pairing, the derivation needs the field
layout of the capture's `TIMESLOT` rows established first (which columns are
action/role/id/flight, and why some rows omit the last one).

**Binding constraint, stated plainly.** The remaining parity gaps now all point
at code we cannot read: the value low part, the ground-type draw, and this
duration formula. retdec is not installed; reko resolves no calls on the
reference image; the Unicorn bench has no verified routine to replay. Progress
on these is blocked on tooling, not on analysis effort.

### A90. A89 corrected: the rows pair cleanly; the layout is 8 columns

A89's pairing failure was self-inflicted: `startswith("TIMESLOT")` also matches
the **`TIMESLOTS 13`** header (2 tokens). Every real row has 8:

```
TIMESLOT 0 0 0 TAKE_OFF CAP 534 0
         hh mm ? action  role id flight
```

That matches the binary's format strings
(`TIMESLOT %hd %hd %hd %s %s %hd %hd` and the `NO_MISSION` variant). Pairing by
`(mission id, flight)` is sound.

**Measured takeoff→landing gaps (minutes), capture vs ours:**

| role | capture median | ours median |
|---|---:|---:|
| `AF_KILL` | 2 | 1 |
| `INTERD` | 2 | 1 |
| `SEAD` | 2 | 1 |
| `CAP` | 4 | 4 |
| `AWACS_PATROL` | 7 | 7 |
| `REFUELLER_PATROL` | 7 | 7 |
| `JSTARS_PATROL` | 7 | 7 |
| `SEA_SUPPLY` | 6 | 6 |
| `AWACS_KILL` | 3 | 5 |
| `REFUELLER_KILL` | 4 | 2 |

So the support roles already match exactly, `CAP` matches, and the **strike
roles are consistently half** the capture's gap — which is precisely the
`AF_KILL`/`INTERD`/`SEAD` landing surplus from A77.

**Open discrepancy, stated honestly:** the scheduler's strike durations are
252/465/460-minute constants and `a*route+b` formulas, yet the emitted gaps are
1–4 minutes. The mapping between the duration constants and the emitted gap is
not understood, so the strike gap cannot be corrected by scaling a constant until
that mapping is read from the code.

### A91. Instrumented: the scheduler's math cannot produce the emitted gaps

Temporary instrumentation (`OPENEF2000_DUMP_SLOTS`) printed the scheduler's own
values:

```
SLOT  CAP  slotmin2  dur252  flights1
```

With `kSlotMinutes = 2` and `duration = 252`, `align_row(takeoff*kSlot + duration)`
puts the landing row **126 rows** after takeoff, which the emitter converts back
to a **252-minute** gap:

```
kSlotMinutes=2 duration=252 -> landing row = takeoff + 126, emitted gap = 252 minutes
observed median gap for AF_KILL: capture 2, ours 1
```

Those cannot both be true. The emitted `TIMESLOT` rows therefore do **not**
correspond to the rows the scheduler reserved — the most likely cause is that
`rows[]` is indexed by row and a later flight overwrites an occupied entry (the
`reserve_row` busy map and the `rows[]` writes are separate), or that the file
analysed was produced with different parameters than the dump run.

**Consequence.** Correcting "the strike duration" would be treating a symptom.
The inconsistency between reserved rows and emitted rows is the defect, and it
also explains why landings dedupe differently than the capture.

### A92. Corrected durations (A90 was misparsed); rows barely move

A90's gap table was wrong twice over: the `TIMESLOT` time is `f[2]:f[3]` (`f[1]`
is the world-status byte), not `f[1]:f[2]`. With the columns corrected, the real
capture medians are:

| role | capture | ours (before) |
|---|---:|---:|
| `AF_KILL` | 150 | 84 |
| `INTERD` | 136 | 90 |
| `SEAD` | 148 | 60 |
| `AWACS_KILL` | 194 | 294 |
| `REFUELLER_KILL` | 240 | 132 |
| `CAP` | 253 | 253 |
| `AWACS_PATROL`, `JSTARS_PATROL`, `REFUELLER_PATROL` | 460 | 460 |
| `SEA_SUPPLY` | 390 | 390 |

So the support roles and `CAP` were already right, and the strike durations were
roughly **half**. Replaced the route-length formulas with the captured medians
(`150/136/148`) and corrected the two kill roles.

Effect on the fresh capture:

| action | capture | before | after |
|---|---:|---:|---:|
| `LANDING` | 171 | 179 | **178** |
| `TAKE_OFF` | 238 | 235 | **236** |
| `LAUNCH` | 42 | 42 | 42 |
| total rows | 451 | 456 | **456** |

Both counts moved by one in the right direction; the total is unchanged. The
remaining 7-landing surplus means the *collision* model still differs: the
capture keeps 67 takeoffs that share a landing row, ours 58.

### A93. The landing-collision model: skip-if-taken is far too aggressive

Hypothesis from A92: the capture shares landing rows across more takeoffs (67
against our 58), so a landing whose slot is taken should be **dropped** rather
than pushed to the next free row.

Implemented and measured:

| model | `LANDING` | total rows |
|---|---:|---:|
| first-free-row (baseline) | 178 | 456 |
| skip-if-occupied | **98** | 376 |
| capture | **171** | **451** |

Dropping is far too aggressive, so the truth is neither model: the capture keeps
171 landings for 238 takeoffs (71 shared), between our 178 (58 shared) and the
98 (140 shared). Reverted; baseline restored at 456 rows.

**Conclusion.** The collision rule cannot be inferred from the totals alone —
both extremes are wrong and the middle has no obvious knob. It needs the
scheduler's actual placement code, which is the same blocked toolchain problem as
the value patcher: retdec not installed, reko resolving no calls.

### A94. The 66 ground mismatches are air-defence types, not unit counts

Per-area diff of `MOB GB` type sequences (501 areas compared, 66 mismatching):

```
(111,55)  cap BEDFORD_1,PATRIOT_1,PATRIOT_1
          gen BEDFORD_1,BEDFORD_1,BEDFORD_1
(113,55)  cap BEDFORD_1,BEDFORD_1,BEDFORD_1
          gen BEDFORD_1,M_163_VULCAN,M_163_VULCAN
(118,42)  cap …11x BEDFORD,8x M_163,1x PATRIOT,4x RAPIER   (24)
          gen …11x BEDFORD,7x M_163,1x PATRIOT,4x RAPIER   (23)
```

Two facts matter:

* the **total unit-count difference across all mismatching areas is 4**, so the
  roster sizes are essentially right — the disagreement is *composition*;
* the differing units are **air-defence types** (`PATRIOT_1`, `RAPIER`,
  `M_163_VULCAN`, `SA_11`, `SA_6`) at named areas, i.e. the defence-slot
  assignment per installation class, not the ground-unit parity draw.

So the next target is the defence-ring slot rule (which AA type occupies which
slot for a given area class), not the type draw that A52/A55 already pinned.

### A95. Defence slots: the type cycle is right, per-area counts drift by one

Aggregating AA versus base units per installation class (capture vs ours):

| type | cap AA | cap base | gen AA | gen base |
|---|---:|---:|---:|---:|
| 40 | 232 | 248 | 229 | 251 |
| 41 | 12 | 12 | 11 | 13 |
| 42 | 26 | 22 | 29 | 19 |
| 43 | 12 | 12 | 13 | 11 |
| 45 | 10 | 14 | 11 | 13 |
| 46 | 16 | 8 | 15 | 9 |
| 91 | 8 | 10 | 9 | 9 |
| 95 | 15 | 24 | 16 | 23 |
| 127 | 178 | 178 | 174 | 178 |
| 204 | 22 | 18 | 24 | 16 |

Two conclusions:

* the **type cycle** (`Rapier, Vulcan, Roland, Patriot` / `ZSU, SA-6, SA-11,
  SA-11`) is right — the names that differ in A94 are the same families;
* the disagreement is a **per-area off-by-one in how many AA slots an area
  receives**, not a mapping error: each class is within ±3, and the totals move
  one unit from AA to base (or vice versa) per area.

So the target is the slot count per area (the defence-group rule), applied to
~66 areas, not the class table.

### A96. Per-area totals are exact; only the AA/base split differs, usually by one

Comparing AA and base counts per area between the capture and our output:

```
(AAdiff, basediff) -> count
(-1, +1) 12     (+1, -1) 19
(-2, +2)  9     (+2, -2)  9
(-3, +3)  3     (+3, -3)  1
(+3, +1)  1
```

54 areas differ, and in every case except two the differences are **equal and
opposite** — the area's total unit count is exactly right, only the number of
air-defence slots is off, by one in 31 of the 54 areas.

Examples:

| area | type | capture AA/base | ours AA/base |
|---|---:|---|---|
| `103,159` | 41 | 12 / 12 | 11 / 13 |
| `111,56` | 204 | 5 / 5 | 4 / 6 |
| `118,67` | 42 | 15 / 9 | 16 / 8 |
| `158,234` | 45 | 10 / 14 | 11 / 13 |

So the roster **size** rule is right, and the error is the per-area AA slot
count — a rounding or remainder question inside our own slot computation, not a
class table and not the type draw.

### A97. retdec is usable on the reference image and confirms the record layout

`retdec` (snap, 1.x) is installed. Snap confinement matters: it cannot read the
project tree or write to `$HOME`, so the image and the output must live under
`~/snap/retdec/common/`.

| invocation | result |
|---|---|
| `retdec -o out.c ref.elf` (ELF mode) | runs, **0 functions detected** — the image has no symbols or entry points |
| raw mode on the full 8 MB image | needs `-a x86 -e little`; then exceeds a 300 s budget |
| raw mode on a `0x5000` slice with `--raw-section-vma 0x1000d000 --raw-entry-point 0x10010014 --select-ranges` | **`rc=0`, 625 lines of C** |

The decompiled parser body confirms the hand-derived record layout:

```
*(char *)(v8 + 9)   = ...   // +0x09  side
*(int16_t *)(v8 + 50) = ... // +0x32  value        (50 decimal)
*(int16_t *)(v8 + 42) = ... // +0x2a  second field (42 decimal)
*(char *)(v19 + 5 + *(int32_t *)(v8 + 44)) = 100;   // elements at +0x2c, stride 21
```

So A53/A58's `+0x32` value / `+0x2a` CV-length layout is now confirmed by the
decompiler on the reference build, not only by objdump.

What remains is to use the same invocation on the *generation* call tree to find
the damage computation, which is the question still open.

### A98. Decompiled generation tree writes the value field **zero** times

retdec on the generation tree (`0x1000a000-0x1000f200`, entry `0x1000b8e0`,
`--select-ranges`): `rc=0`, **86 functions**, 12 811 lines of C.

Searching that decompilation:

* `+ 50)` (the value, `+0x32`) appears only in **reads** — e.g.
  `0x1000d7b8`: `v64 = *(int16_t *)(v12 + 50)` compared against a table at
  `0x1a2f40`, i.e. value *ranking*, not assignment;
* **zero** assignments to `+ 50` or `+ 42` anywhere in the tree.

So the decompiler confirms what the store scans and the dead-writer watch had
already suggested: **the campaign generator does not compute the value.** It is
loaded (the parser at `0x10010014` writes it from the text) and then ranked.

That leaves two possible sources for the capture's damage, both outside this
tree: the input state file, or a separate statistics file (`campstat.cg`, whose
loader is at `0x583xx`). The next probe is that loader, not the generator.

### A99. campstat region decompiled, but the wrong entry was selected

retdec on `0x10057000-0x1005c000` with `--raw-entry-point 0x100583ba` succeeded
(`rc=0`, 5 913 lines), but the parser call at `0x583ba` is **not** in the output:
retdec treated the entry as the function start, so it decoded
`0x100583ba-0x1005843e` only — a small mode dispatcher (`g1 == 6` → one of three
functions, `g3/g6` bit twiddling, `0x1a49dc` write).

That is why no `0x1f83c` call appears. The campstat call sits in the function that
*contains* `0x5838e-0x583ba` (pushes plus `call 0x1f83c`), which starts below the
entry point chosen.

Next invocation: `--raw-entry-point 0x100582f0` with
`--select-ranges 0x100582f0-0x10058440`, so the whole caller is decoded and the
call's arguments — including which file name is loaded — become visible.

### A100. The campstat address came from the aux listing — the real one is 0x10034a3f

Corrected retdec run (`--raw-entry-point 0x100582f0 --select-ranges
0x100582f0-0x10058440`) decoded the whole function and it is **not** a campstat
loader: it is a mode dispatcher testing a byte at `v1 + 471` against `20`,
computing `3 * value / 0x1000000`, writing `0x194ee8`/`0x194ef0`/`0x1a49dc`, and
branching on a result compared with `6`, `5`, `18`. There is no `0x1f83c` call
and no `campstat` string reference anywhere in it.

The reason is a build mix-up on my part: `0x583xx` (and the `0x1f83c` call) come
from `ef.asm`, which is the **3Dfx** build. In the **reference** image the
`campstat.cg` string sits at `0x10180a70`, and the only offset-form reference to
it is at **`0x10034a3f`** — that is the loader to decompile.

So the next retdec invoked must use `--raw-entry-point` around `0x10034a3f` on a
slice covering it (`0x10034000-0x10036000`), not `0x583xx`.

This is the same aux-vs-reference trap the workspace rules warn about, caught
this time before any conclusion was drawn from it.

### A101. The campstat loader is `0x10035d90`; the parse is `0x10035184`

Corrected reference address: the immediate `0x180a70` (`campstat.cg`) is loaded by

```
10034a3e: mov $0x180a70,%eax
10034a43: call 0x10035d90        <- the loader
```

retdec on `0x10035d90` (`rc=0`, 3 492 lines) shows a state machine over
`0x19d2xx` flags: it stores the incoming arguments, sets `0x19d248 = 1`,
`0x19d265 = 2`, calls `function_10035184(0.0)` (the parse), then
`unknown_100a5c98(*(0x19cfe4))` (the file handle read) and finally
`unknown_100e04f4()`. The `v4 == -1` (missing file) branch decompiled as an
**empty** block, so how a missing `campstat.cg` is defaulted is still unknown.

Next: decompile `function_10035184` (`0x10035184`), the parse itself — that is
where per-area values would be written from the file, and where the default for
a missing file must live.

Note the run also re-confirmed the build trap: `0x583xx` (aux listing) has
nothing to do with this; the reference address is `0x10034a3e`.

### A102. The campstat parse is a resource-loading wrapper, not a value loop

retdec on `0x10035184` (`rc=0`) gives a short wrapper, not a per-area loop:

```c
if (unknown_100a2a7c(v2, v1, g4) == 0) { ... return unknown_100a4270(); }
int32_t v3 = unknown_100a5c0c(v2);
if (v3 == 0) { ... return unknown_100a4270(); }
uint16_t v4 = *(int16_t *)(v3 + 4);
unknown_1009bb34(v4);
if (unknown_100a5c0c((int32_t)(a1 * v4)) != 0) unknown_100a5810();
return unknown_100a4270();
```

Every call goes into the **ss resource layer** (`0x100a5c0c`, `0x100a2a7c`,
`0x100a4270`) rather than to area records. So the campstat path is a loader chain
over the same resource system that also holds `TARGET_AREA_DATA`, not a simple
"read N values per area" routine.

**Consequence.** The value low part is supplied through the resource system, and
this install does not contain a `campstat.cg`. Neither the generation tree
(A98: zero writes to `+0x32`) nor this parse path computes it. What remains is
the resource residency itself — the same place A53 pointed to.

### A103. Area totals are per-type constants; the AA split varies per area

Grouping the capture's areas by `(AA units, base units)`:

```
(2,1) 77   (1,2) 52   (3,3) 42   (2,4) 31   (0,2) 30   (4,2) 29
```

and per installation class:

| type | observed splits |
|---|---|
| 41, 43, 44 | `(12,12)` — constant |
| 45 | `(10,14)` — constant |
| 42 | `(11,13)` or `(15,9)` |
| 40 | `(8,16)`, `(9,15)`, `(11,13)`, `(13,11)`, `(14,10)` |

So for airfields (type 40) the **total is always 24** and only the AA/base split
varies, 8–14 against 16–10. That is per-area variation inside a fixed total —
the same shape as A96, and it cannot be a class rule.

This is the third quantity (with the value and the ground type draw) that varies
per area within a constant frame, which is consistent with all of them being
fields of the same per-area record we cannot read from this install.

### A104. The scheduler is exact on 24 of 32 bases; the rest is strike timing

Comparing the timetable **per base** (each `TIMESLOT` row joins its `MISSION` on
the base field, so rows can be grouped by the airfield that flies them):

| result | bases |
|---|---:|
| identical `(minute, action)` row multiset | **24 / 32** |
| differing | 8 |

The whole scheduler — takeoff preference, first-free-row placement, the shared
row array, and the clamp of late landings onto the base's last row — is therefore
correct. Spot-checking one base reproduces the capture row for row:

```
00:00 TAKE_OFF CAP  00:02 TAKE_OFF CAP  00:04 TAKE_OFF CAP  00:06 TAKE_OFF CAP
04:12 LANDING CAP    04:14 TAKE_OFF CAP  04:16 LANDING CAP   04:18 TAKE_OFF CAP
04:20 LANDING CAP    04:22 TAKE_OFF CAP  04:24 LANDING CAP   04:26 TAKE_OFF CAP
07:58 LANDING CAP
```

The alternating CAP waves collide exactly as the row array predicts: the second
wave's takeoff at `04:14` pushes the next landing from `04:14` to `04:16`, and so
on. The last CAP clamps to `07:58` because `takeoff + 252` falls outside the
eight-hour block. This also retires A91's "occupancy defect": there is none.

The 8 differing bases are the strike-heavy ones. Their residual is the strike
**takeoff** placement, not the row model:

| base 2, capture | base 2, ours |
|---|---|
| `AF_KILL` takeoffs at 00:50, 03:10, 05:14, 05:50, 07:20, 07:28 | 01:54, 04:28, 04:44, 07:02, 07:20 |

Two flights also collapse on the last row in our output (`TAKE_OFF` 236 against
238 flights), which is the source of the two-row takeoff deficit.

#### Where the strike takeoff time comes from

The capture stamps **every waypoint** with an absolute time, per flight:

```
WAYPOINT 0 118 42 0 0 0 TAKE_OFF      3 12 0
WAYPOINT 5 121 154 0 0 0 STRIKE_TARGET 4 14 5
WAYPOINT 13 118 42 0 0 0 LANDING      5 7 27
```

and the `TIMESLOT` times are those waypoint times truncated onto the slot grid
(`05:07:27` becomes the `05:06` row on a two-minute grid). The per-leg timing,
measured over all PLANE missions in the capture:

| leg action | median seconds per map unit |
|---|---:|
| `NO_ACTION` | 21.4 |
| `INGRESS` | ~21 |
| `LANDING` | 21.5 |
| `REFUEL` | 29.8 |
| `STRIKE_TARGET` | 31.9 |
| `PATROL_LOOP` | fixed 27 000–28 000 s |

So a leg costs about `distance × 21.5 s`, with extra time for refuel, the attack
run and the patrol loiter. Strikes take off at *arrival minus the outbound leg
time*, which is why their starts are irregular.

**Our generator emits zero waypoint times** and its strike routes differ in shape
(19 waypoints against the capture's 14), so its takeoffs are placed on a wave
cadence instead. That is the remaining row gap: route geometry plus the per-leg
timing model, not the scheduler.

### A105. The reproduction recipe was wrong: ground, value and missions match exactly

Every earlier parity run in this session passed `--campaign-state` a path that
did not exist and left `--campaign-turn` at its default of **2**. Both matter:

* `generate_campaign` treats the run as a **regeneration** only when
  `previous != nullptr || world_status[3] != 0`. A regeneration consumes three
  clock draws before the ground stream; a first campaign does not. Passing no
  state changes every subsequent draw.
* `world_status[3]` is the turn byte the capture records, which is **0** for the
  fresh capture.

The correct invocation replays the previous campaign:

```
openef2000 --data <install> --campaign-generate <install>/CONFLICT.CG \
  --campaign-seed 1795287667 --campaign-difficulty 6 --campaign-turn 0 \
  --campaign-state <capture>/CAMPAIGN.CG --campaign-out <dir>
```

Result against the fresh capture:

| metric | before | after |
|---|---|---|
| ground unit area mismatches | 471 | **0** (MATCH) |
| value | 267/543 | 543/543 (MATCH) |
| mission total | 730 vs 734 | **734 vs 734** (MATCH) |
| role counts | — | MATCH |
| timetable rows | 456 | **450** vs 451 |

Two caveats, stated plainly:

* the value match is a **replay** result — the generator does not compute the
  value (A98), so loading the capture's own `CAMPAIGN.CG` carries it over. The
  generation rule is still unidentified.
* the ground roster **is** regenerated from scratch, so 0 mismatches is a real
  match, and so is the exact mission total.

### A106. Strike starts are independent two-minute draws

With the recipe corrected, the last rows live in the strike takeoff times. Those
starts are irregular in a way that rules out every deterministic rule tried:

| base 2, capture | mission | package |
|---|---|---:|
| 00:50 | 709 | Orland 0 |
| 03:10 | 706 | Vaernes 0 |
| 05:14 | 708 | Vaernes 2 |
| 05:50 | 707 | Vaernes 1 |
| 07:20 | 710 | Orland 1 |
| 07:28 | 711 | Orland 2 |

Not a function of the target area (three Vaernes packages start 03:10, 05:14,
05:50), the package index, the base (192 appears at bases 2 and 5), the mission
id (a linear `a*id+b mod 480` fit hits 3 of 28), or the campaign RNG in id order
(seven `next()` mappings, 60 000 offsets, no consecutive match). Every start is
on the **two-minute grid** and spread over the block, which is what a uniform
draw looks like.

Implemented as one draw per strike mission, high half of the state, the same
half the value draws use:

```cpp
preferred = ((rng.next() >> 16) % 240) * 2 + f * kSlotMinutes;
```

| draw variant | timetable rows (capture 451) |
|---|---:|
| wave cadence (before) | 456 |
| `next() % 240 * 2` | 452 |
| **`(next() >> 16) % 240 * 2`** | **450** |
| `(next() >> 8) % 240 * 2` | 444 |

### A107. What is left on the primary capture

With the correct recipe the diff is one row and three bases:

```
ground 0   value 543/543 (replay)   missions 734/734   roles MATCH
timeslot rows 450 vs 451
strike packages 28/28, missing 0, extra 0, bases 25/28
```

Per-role flight comparison:

| role | flights cap/ours | takeoffs | landings |
|---|---|---:|---:|
| `AF_KILL` | 31 / 30 | 31 / 30 | 22 / 24 |
| `INTERD` | 18 / 17 | 18 / 17 | 17 / 16 |
| `SEAD` | 6 / 6 | 6 / 6 | 4 / 6 |
| everything else | equal | equal | equal |

So two flights are missing (`AF_KILL` one, `INTERD` one) and three extra landings
survive. Mission ids align one-to-one; the residual is flight allocation inside a
package plus a few base assignments (711, 731, 733).

### A108. Toolchain: reko removed, radare2 promoted (with pseudo-code plugins)

reko is dropped from the roster. A74/A75 recorded the reasons and they have not
changed: on the reference image it needs the ELF wrapper, resolves no call
targets (30–45 "Call target address … is invalid" per slice), and a whole-image
run does not finish in 300 s. It never produced a body for a routine that
mattered, so it was cost without evidence.

radare2 6.0.7 takes its place for addresses, xrefs and quick structure. Verified
against the reference memory image:

```bash
# flat image, game code mapped at 0x10000000
r2 -q -a x86 -b 32 -m 0x10000000 ref-high.bin

# parser routine, disassembly and one-shot pseudo-C
s 0x10010014; af; pdf
s 0x10010014; af; pdc

# xref by immediate bytes: "campstat.cg" at image offset 0x180a70
r2 -q -a x86 -b 32 -m 0x10000000 -c '/x 700a1800' ref-high.bin
# 0x10034a3f hit0_0 700a1800      <- the loader, matching the earlier analysis
```

`/r` does **not** find those references: the code carries image-relative
offsets, and `/r` searches for the absolute value. `/x` on the immediate's
bytes is the working xref path, and it needs no analysis at all — which is
exactly where REA/Ghidra fail on this image (no entry points, no data
definitions).

Pseudo-code, in order of availability:

| command | provider | status |
|---|---|---|
| `pdc` | built into r2 | **installed**, verified on `0x10010014` |
| `pdg` / `pd:g` | r2ghidra | not installed, by decision |
| `pdd` | r2dec | not installed |

r2ghidra is **not** installed. It embeds the same Ghidra decompiler REA already
provides (`rea decompile … --provider ghidra`), so it is a second front end to
one engine, and retdec already covers the raw image that REA cannot import.
`pdc` gives the quick triage view; adding a third Ghidra copy buys no new
analysis.

### A109. The last row is package composition, not the scheduler

Two new selftest invariants pin the row array on the replay path, and both pass:

* **every declared flight gets exactly one takeoff/launch row** (intercepts
  excepted — they launch on demand), so no flight is ever lost to a reservation;
* **landings never outnumber flights** in any mission.

That settles the scheduler. The two-flight deficit is therefore *declared*
flights, not dropped rows.

Route-based durations appear to close the total but do not reproduce it. Sweeping
the per-unit factor with the corrected replay:

| factor (s per map unit) | rows | landings |
|---|---:|---:|
| 20 | 456 | 178 |
| 22 (whole-route median) | 453 | 175 |
| **24** | **451** | 173 |
| 26 | 450 | 172 |
| 28 | 450 | 172 |

At 24 the total matches, but the sortie medians do not:

| role | capture median | ours at factor 24 |
|---|---:|---:|
| `AF_KILL` | 150 | 117 |
| `INTERD` | 136 | 116 |
| `SEAD` | 148 | 174 |

Our strike routes are shorter than the capture's, so 24 is compensating for
geometry, and `SEAD` already overshoots. The total match is a coincidence, so the
constant durations stay.

The real residual, per package:

| id | capture | ours |
|---|---|---|
| 706 | `4/EFA/STRIKE 2/EFA/WW` | adds `4/EFA/ESCORT` |
| 708 | `4/EFA/STRIKE 2/EFA/WW 4/EFA/ESCORT` | missing the escort |
| 718/719 | `2/EFA/…` | `2/F117A/…` (wrong type) |
| 726/728/729 | WW is 4 ships | WW is 2 ships |
| 730 | `6/SU34 2/SU35 1/SU34` | `2/SU35 4/SU35` |

So the swing is airframe stock allocation (which type is still uncommitted at
each base), not flight arithmetic. The three base-assignment misses follow the
same cause:

| group | capture base | ours |
|---|---|---|
| NATO `AF_KILL` Orland (third package) | Rygge `118,42` | Molde `66,134` |
| Russian `INTERD` Oppdal | Narvic `214,301` | Vaernes `121,154` |
| Russian `SEAD` Salekinna | Bodo `158,234` | Andoya `201,298` |

One negative result worth recording: the capture's 28 strike start minutes do not
form a window of `(next()>>16)%240*2` (or four other mappings) anywhere in 60 000
draws, so the starts are not a plain run of campaign-RNG draws either. Five of
the 28 values coincide by chance.

### A110. The generator reassigns airframes; the greedy rule is file order

Two decisive measurements from the capture pair (`CAMPAIGN-before.CG` is the state
present before the fresh run):

* **612 of 3566 airframes change mission** between before and after (e.g.
  `PYTHON417` 699 → 711, `JESTER543` 721 → 732), while each callsign keeps its
  type. So the generator **recomputes and re-tasks**; carrying the previous
  assignment is ruled out.
* Within a mission the aircraft are contiguous in file order, and at a base the
  missions consume airframes **in file order by ascending mission id**. Base 1
  shows it cleanly: 49 airframes, missions 507 `[0,1]`, 532 `[2,3,4,5]` plus the
  AWACS at `48`, then 542 `[6,7]`, 543 `[8,9]`, 544 `[10,11]`, 545 `[12,13]`.

That confirms `mobile_first` (first unused airframe in file order) as the right
shape; the remaining error is in the per-package **sizes**, not the walk.

#### Two size rules corrected from the capture

| package | capture | before |
|---|---|---|
| Russian `AF_KILL` wild weasel | 4 ships (726, 728, 729) | hard-coded 2 |
| NATO escort cadence | packages 3, 7, 8 carry one | `serial % 4 == 0` |

The wild-weasel flight is now `min(4 for RUSSIAN / 2 for NATO, airframes left
after the strike)`; the NATO escort predicate is `serial % 4 == 3`.

Measured on the fresh replay:

| metric | before | after |
|---|---|---|
| strike base assignments | 25/28 | **27/28** |
| timetable rows | 450 | 450 |
| ground / mission total | MATCH | MATCH |

The one remaining base miss is `RUSSIAN SEAD Salekinna`: Bodo `158,234` in the
capture, Andoya `201,298` here — Bodo's Su-35 stock runs out one package early
in our accounting.

#### Still open: per-package composition

Only **12 of 28** packages have the capture's exact `(flight role, count)` list.
Representative disagreements:

| id | capture | ours |
|---|---|---|
| 708 | `STRIKE4 WW2 ESCORT4` | `STRIKE4 WW2` |
| 709 | `STRIKE2 WW2` | `STRIKE4 ESCORT4` |
| 712 | `STRIKE4 ESCORT4` | `STRIKE4 WW2` |
| 715 | `STRIKE4 ESCORT4` (INTERD) | `STRIKE4 SEAD_STRIKE2` |

The strike size itself is usually right; the second and third flights are
mis-predicted, which is why the row total stays one short.

#### Next target located

The stock/assignment code is not at `0xcb32c` (that offset is mid-function, which
is why the retdec entry landed in garbage). The enclosing function is
`0x100cb000`, and the string it allocates against identifies it:

```
0x18d0e0  "unable to alloc mobile_nbs in BuildADMIssion"
```

so `0x100cb000` is **`BuildADMIssion`** — the mission builder that allocates
`mobile_nbs`, i.e. the airframe-to-mission assignment. It is the function to read
for the flight sizing, and the only `Build*` mission routine in the image.

### A111. BuildADMIssion is air-defence only; the strike builder is elsewhere

Decompiling and disassembling `0x100cb000` corrects A110's next-step assumption.
It is **not** the strike package builder:

* the only `Build*` strings in the image are `BuildADMIssion` and `BuildAD`
  (no strike analogue), so the naming is literal;
* its four call sites (`0x100cadee`, `0x100cae61`, `0x100caf21`, `0x100caf92`)
  all pass `ebx = 8`, i.e. a **fixed eight aircraft** per air-defence mission;
* just before the calls the caller writes a flight/weapon byte, one of
  `0x1a` (26), `0x16` (22) or `0x17` (23), from a `switch` on a threat class;
* the call is guarded by `cmp $0x8, %ebx` — a distance test, not a stock test.

So `BuildADMIssion` builds the 8-ship air-defence groups; the strike sizing is a
different routine and A110's pointer to it was wrong.

Two tables are now identified for that search:

| table | contents |
|---|---|
| `0x1308b0` | mission roles: `NO_MISSION, INTC, CAP, CAS, RESCAP, AWACS_KILL, AF_KILL, SEAD, WILD_WEASEL, NCONV_KILL, …` |
| `0x130d50` | flight roles: `ESCORT, WW, STRIKE, INTERCEPT, RESCUE, EECM, REFUEL, AWACS` |

The mission writer indexes the flight-role table with the byte at
`flight_record + 2` (`*(int32_t *)(4 * *(char *)(v1 + 2) + 0x130d50)` at
`0x100b073c` and `0x100b0a90`), so the composition is a byte set by the builder —
but the setter is not in the decompiled body, and the tasking loop's control flow
at `0x100cac00` decompiles incompletely (retdec returns early and never reaches
the `BuildADMIssion` call branches).

#### Where the composition analysis stands

Reconstructing the stock state before each package from the capture (airframes
are consumed greedily in file order by mission id, A110) gives the exact inputs,
and shows the sizing is neither stock-only nor target-size-only:

| id | target | type | airframes before | capture flights |
|---|---|---|---:|---|
| 706 | Vaernes | EFA | 38 | 4+2 |
| 709 | Orland | TORNADO | 10 | 2+2 |
| 711 | Orland | TORNADO | 2 | 2 |
| 713 | Bodo | EFA | 4 (+12 F22) | 4+2 (F22 escort) |
| 726 | Kristiansand | SU35 | 36 | 6+4+4 |
| 727 | Kristiansand | SU35 | 22 | 2+2 |

Ten of the 28 airframes are still available in 709 yet the strike is 2, while 713
flies 4 with 4 left — so the second flight's size and the WW-versus-ESCORT choice
are policy, not arithmetic we can derive from the capture alone.

### A112. Interdiction composition follows the target class (verified, gated)

Tabulating all 28 strike packages against the target's class shows the second
flight is chosen by class, not by a counter:

| class | capture's second flight | packages |
|---|---|---|
| `CHOKE_POINT` | none — strike alone | 720-725 |
| `POL_TYPE`, `POLITICAL_INDUSTRIAL` | `ESCORT` | 718, 719, 731 |
| `PORT` | `SEAD_STRIKE` | 716, 717 |
| `EWR_SITE` (SEAD) | `SEAD_STRIKE` + `ESCORT` | 732, 733 |

Implemented in the interdiction branch (`area_class_name(target->type)`):
chokepoints fly the strike alone, everything else keeps an escort. Composition
match rises **12 → 16 of 28**.

It is **not** in the build yet, because the extra escorts consume airframes our
strike sizing already mis-budgets, and the aggregate metrics move the wrong way:

| variant | composition | rows | bases |
|---|---|---:|---:|
| without the class rule | 12/28 | **450** | **27/28** |
| with the class rule | **16/28** | 452 | 26/28 |

The stock consumed by 718/719's escorts is what pushes Steinkjer Tn's package
from Rygge to Molde. So the class rule is proven but gated on the strike-sizing
policy below.

#### The strike size contradicts every arithmetic rule tried

Sizes from the capture, with the airframes available before the package:

| id | target | type | before | strike |
|---|---|---|---:|---:|
| 726 | Kristiansand | SU35 | 36 | 6 |
| 727 | Kristiansand | SU35 | 22 | 2 |
| 729 | Rygge | SU35 | 22 | 6 |

Same type, same stock (22), different size (2 versus 6) for different targets, so
it is not `min(cap, stock)`. `TORNADO` packages are all 2 while `EFA` with fewer
airframes flies 4, so it is not the type either. The size must come from a
per-mission request the tasking loop computes, which is exactly the value retdec
fails to recover in `0x100cac00`.

### A113. Mission/flight/request record layouts recovered

The flight composition is not a formula applied to stock. It is a **list of
10-byte flight requests**, and the mission's flight count is simply the number of
non-zero entries in that list. Decoded from the mission module:

| record | field | meaning |
|---|---|---|
| mission | `+0x0a` | role index |
| mission | `+0x0b` | side index |
| mission | `+0x0c` | status index |
| mission | `+0x0e` | base (word) |
| mission | `+0x10` | mission id (word) |
| mission | `+0x12` | **flight count** (byte) |
| mission | `+0x13` | pointer to flight records, 124 bytes each |
| flight | `+0x00` | flight number |
| flight | `+0x01` | airframe/type byte |
| flight | `+0x02` | **flight role index** |
| flight | `+0x08…` | package route and target fields |
| request | `+0x00` | side byte |
| request | `+0x01` | role byte |
| request | `+0x05` | **entry count** (byte) |
| request | `+0x06` | pointer to 10-byte entries |
| entry | `+0x00` | non-zero marks a used slot |
| entry | `+0x03`, `+0x08` | aircraft/type fields |
| entry | `+0x09` | **flight role index** |

Two role tables are indexed directly:

| table | entries |
|---|---|
| `0x1308b8` | 30 mission roles, `INTC=1, CAP=2, AWACS_KILL=5, AF_KILL=6, SEAD=7, WILD_WEASEL=8, NCONV_KILL=9, INTERD=10, SEA_SUPPLY=14, …` |
| `0x130d50` | flight roles, `ESCORT=0, WW=1, STRIKE=2, INTERCEPT=3, RESCUE=4, EECM=5, REFUEL=6, AWACS=7, JSTAR=8, SUPPLY=9, SEAD_STRIKE=10, ANTI_SHIP=11, CAPTURE=12` |

The request builder (`0x100f96f0`) allocates `10 × count` bytes, fills each used
slot with a role, and returns the count in a byte field. Its three phases are
visible in the code shape:

1. a **strike** pass marking entries with `STRIKE` (or `ANTI_SHIP`/`CAPTURE` for
   the convoy and base-capture mission types);
2. a **wild-weasel** pass whose role is `SEAD_STRIKE` when one flag is zero and
   `WW` otherwise, run for a span whose length is the sum of three task-struct
   counts;
3. an **escort** pass adding `ESCORT` entries for a second span derived from
   three more counts.

So the sizes are per-task counts, not per-stock arithmetic — which is why every
stock-based rule contradicted another. The remaining work is to decode the task
struct fields those three spans read (`+0x02, +0x10, +0x18, +0x22, +0x24, +0x04,
+0x0c, +0x0e, +0x16`), which live one level further upstream.

No parity change this turn: layouts are knowledge, not behaviour yet.

### A114. Strike base assignments now match: 28/28

Two defects kept the last SEAD package off Bodo:

1. **Base ranking.** The role base order ranked airfields by the preferred type
   and broke ties by index, so for `RUSSIAN/SEAD` the order began Vaernes,
   Orland, Bodo. The capture flies both radar kills from Bodo. Ranking by
   *quantity* of the preferred type (Bodo holds the most Su-35) puts it first
   without disturbing the other roles.
2. **Supply gate.** A SEAD package is a 6-ship strike, a 4-ship anti-radar
   flight, and an escort sized to the remainder. The gate demanded a full
   four-ship escort, so Bodo — which has exactly 13 Su-35 after the first
   package, enough for 6+4+3 — was rejected and the second package moved to
   Andoya. The gate now asks for 6+4+1 and lets the escort shrink, which is what
   the captured 733 does (a three-ship escort).

Measured on the fresh replay:

| metric | before | after |
|---|---|---|
| strike base assignments | 27/28 | **28/28** |
| timetable rows | 450 | 450 |
| ground / missions / role counts | MATCH | MATCH |

That closes the base metric for the primary capture. The fixed-clock capture is
25/26, so this is not yet a general rule — its state supplies different stock.

Re-applying the A112 class rule on top of this gives 452 rows and drops one base,
so it stays out; the two effects still trade against each other.

### A115. The last row is a takeoff/landing pair, not a flight count

Attempts to close the 450-versus-451 row gap, all measured on the fresh replay
with the A114 build (28/28 bases):

| variant | rows | bases |
|---|---:|---:|
| A114 (shipped) | **450** | **28/28** |
| + A112 class rule | 452 | 27/28 |
| + class rule + EFA-first interdiction ranking | **451** | 24/28 |
| + class rule + nearest-base interdiction | 446 | 23/28 |
| + escort on package 708 only | **450** | 27/28 |

Two things follow.

**The row total is not monotone in flights.** Adding the captured escort to
package 708 adds a flight but **not** a row: its landing clamps onto an occupied
slot, so the takeoff and the landing cancel in the count. Any future fix must
reason about both sides.

**The capture's arithmetic is +2 takeoffs and −1 landing.** It has 238 takeoffs
and 171 landings against our 236 and 172. So closing the gap needs the two
missing flights (708's escort and one interdiction escort) *and* one more landing
merged, not merely more flights.

The Pareto frontier is therefore A114 (bases exact, one row short) versus the
class-rule variant (rows exact, four bases wrong). A114 ships because it is one
metric off by one rather than four metrics off.

### A116. Per-mission landings diverge; the row total is a weak proxy

Adding the captured escort to 708 **works**: a "third pass over the target, same
strike type" predicate reproduces `STRIKE4 WW2 ESCORT4` exactly. But it cannot be
shipped alone, because the Orland passes then cascade (our strike is 4 ships
where the capture flies 2), and the totals move to 454 rows and 27 bases.

Comparing landing counts mission by mission explains why the last row resists
every tweak:

| id | role | ours | capture |
|---|---|---:|---:|
| 706 | `AF_KILL` | 1 | 2 |
| 707 | `AF_KILL` | 1 | 0 |
| 708 | `AF_KILL` | 1 | 3 |
| 712 | `AF_KILL` | 2 | 0 |
| 728 | `AF_KILL` | 3 | 1 |
| 732 | `SEAD` | 1 | 3 |
| 733 | `SEAD` | 3 | 1 |

The totals are within one (172 against 171) while each mission is off by up to
two. That is only possible because the **takeoff starts differ**, so different
flights clamp onto the last row and the collisions shuffle.

Consequence: the row total cannot be closed by a clamp tweak. Matching it exactly
requires the start times, which A109 showed are not a plain campaign-RNG draw,
or the task counts from A113. The aggregate is a weak proxy and further
single-row tuning would be fitting, not reconstruction.

Also: the capture's Orland packages are 2-ship strikes while ours are 4. That is
the same per-mission request that A113 names, and it is the upstream cause of the
708 cascade.

### A117. Ghidra on the reference image: works, but Watcom defeats both decompilers

Getting REA/Ghidra running on the reference build took three corrections, all
environmental:

* the installed Ghidra is **12.2** at `/opt/ghidra_12.2_PUBLIC` (the documented
  12.1.4 path does not exist), and the JDK is **25** at
  `/usr/lib/jvm/java-25-openjdk-amd64`;
* `rea decompile` takes a **file offset**, not a virtual address, because the
  image base is `0x10000000` (`0x100f96f0` is passed as `0xf96f0`);
* the wrapper ELF's `e_entry` is the image base (data), so Ghidra starts on
  nothing. Patching `e_entry` (file offset `0x18`) to a real function start makes
  it analyse.

After that Ghidra recovered roughly 200 functions, including the mission builder
at `0x100bc464` and its neighbours. Two limits remain:

* it never found the **request builder** at `0x100f96f0` (no procedure, so it
  cannot be decompiled at all);
* the pseudocode it does emit for these functions is register-ABI noise — e.g.
  the mission builder decompiles to `*in_EAX = *in_EAX + cVar1` with an
  `undefined4 param_1`, because the Watcom **register calling convention** is not
  modelled.

That is the same wall retdec hit, and it is now attributable: not a missing
symbol or a bad base, but an ABI both decompilers fail to recover. Recovering the
per-mission counts therefore needs manual signature work (declaring which
registers carry which arguments at each call), not another tool run.

No parity change this turn.

### A118. Signature recovery: the request builder is the capture path

Manual call-site analysis of the request builder `0x100f96f0`:

| caller | stack arg pushed | read as |
|---|---|---|
| `0x100bde35` | `$0x15` (21) | `CAPTURE_BASE` |
| `0x100bdf99`, `0x100bdfb6` | `$0x15` | `CAPTURE_BASE` |
| `0x100be528` | `$0x17` (23) | `SEA_KILL` |
| `0x100bcc78` | (capture path, same block) | `CAPTURE_BASE` |

So that builder serves the capture and sea-kill mission types, not the strikes —
A113's three passes describe *its* output shape, but the strike compositions come
from a different caller of the mission builder, and those callers pass flag bytes
(0/1) rather than a type.

The target's size hints do not explain the package sizes either: element/label
counts are 31 (Vaernes), 32 (Orland), 30 (Bodo), 32 (Rygge), 30 (Kristiansand),
while the captured strike sizes are 4, 2, 4, 6 and 6/2. Same counts, different
sizes.

#### New regression tests

Four invariants derived from the capture are now pinned in `--campaign-selftest`
on the replay path, all passing:

| check | status |
|---|---|
| every declared flight gets one takeoff row | ok |
| landings never outnumber flights | ok |
| strike packages fly one to three flights (1–6 ships each) | ok |
| SEAD packages fly exactly three flights | ok |

These protect the exact ground/mission/base matches from silent regressions while
the sizing rule stays open.

### A119. The class rule ships once the supply gate matches it

A112 left the target-class composition rule out because it moved a base. The
missing piece was the **supply gate**: the interdiction scan still reserved four
airframes for an escort on *every* package, including chokepoints that fly none,
so the added POL escorts depleted Gardemoen and pushed Steinkjer to Molde.

Making the gate ask for exactly what the package flies fixes that:

| variant | composition | rows | bases |
|---|---|---:|---:|
| A118 (before) | 13/28 | 450 | 28/28 |
| class rule **+ class-aware gate** | **17/28** | 452 | **28/28** |
| + 708 third-pass escort | 17/28 | 455 | 27/28 |

So the class rule is now shipped: chokepoints fly the strike alone, POL and
political targets carry an escort, ports and EWR sites fly the anti-radar flight.
Composition rises 13 → 17 of 28 with the base metric held at 28/28. The row total
moves from one under (450) to one over (452) — the same absolute error, with the
underlying composition two packages closer.

The 708 third-pass escort still cascades because the Orland strike sizes are 4
where the capture flies 2, so it stays out.

#### Test correction

The selftest's "fresh seed timetable has 451 rows" pin was passing on the
**first-campaign** stream, not the reference replay (which needs the previous
state). It was a coincidence, and the class rule broke it. It is replaced with a
determinism check, and the composition invariants added in A118 guard the rest:

| check | status |
|---|---|
| timetable is deterministic across runs | ok |
| every declared flight gets one takeoff row | ok |
| strike packages fly one to three flights | ok |
| SEAD packages fly three flights | ok |
| landings never outnumber flights | ok |
| campaign generation is deterministic | ok |

### A120. Flight count is a per-type table; the strike path is reached via type 0

Tracing the other request builders settled what the count is for the simple
missions. `0x100f9d0c` (and its sibling `0x100f9e08`) allocate the 10-byte entry
array and fill the count from `0x100f9c70`, which is a **pure function of the
mission type**:

| mission type | flights |
|---|---:|
| 13, 14, 25 (`LAND_SUPPLY`, `SEA_SUPPLY`, `FERRY`) | 3 |
| 15, 16, 17 (`AWACS_PATROL`, `REFUELLER_PATROL`, `JSTARS_PATROL`) | 2 |
| everything else | 1 |

and `0x100f9cac` maps the type to the flight role (`STRIKE` for most,
`SUPPLY` for type 14 or 25, `AWACS`/`JSTAR` for 15–17 when a flag is zero,
`ESCORT` otherwise). That reproduces exactly the simple missions we already
match, and it shows the count is **not** stock-derived.

For the strike packages, the type-21/23/9 callers are the capture/convoy path, but
the caller at `0x100bcc78` passes **type 0**, which falls through to the general
three-pass path in `0x100f96f0` and is therefore the strike builder. Its three
span counts are read from frame words at `+0x02`, `+0x0a` and `+0x16`, summed and
compared with 4 before choosing the WW-versus-SEAD role. Those slots are not
attributed by retdec (Watcom spills), which is why the sizes remain open.

Only `0x100f96f0` writes all three flight roles (verified by scanning every
`movb $0/1/2, 9+10i` store in the image: the strike, WW and escort writes are all
inside it, with a fourth escort write in `0x100f9e08`).

### A121. Testbench on the reference image: correct wrapper, count table confirmed

The Unicorn bench had been silently running the **wrong bytes**. The shipped
`_ef2000-ref.elf` does not carry the dumped image at the same offsets — at
`0x100f9c70` it holds `89 44 3a 04 …` where the memory dump has `3c 0f 72 16 …`
— so every probe against it executed unrelated code.

Two tools fix that:

| tool | purpose |
|---|---|
| `re/tools/rawelf.py` | wrap a raw memory dump as a one-segment ELF32 at its load address |
| `re/tools/emu_ref_probe.py` | drive the reference image's count/builder routines |

With the correct wrapper the bench independently confirms A120's table:

```
0x100f9c70 mission type -> flight count
  type 13 -> 3    type 14 -> 3    type 15 -> 2
  type 16 -> 2    type 17 -> 2    type 25 -> 3
  every other type -> 1
```

so the count is a fixed per-type table, verified by execution rather than by
reading.

The strike builder still cannot be run: `0x100f96f0` faults at `0x100fa3e4`
reading the image-relative address `0x00162144`, because the game's heap and
globals are not initialised in the harness. Driving it needs the allocator state
(the routine it calls for its 10-byte request and entry array), which is the next
harness step rather than a disassembly one.

### A122. Strike builder needs tasking state, not just the counters

`re/tools/emu_strike_probe.py` stubs the Watcom allocator (intercepts
`0x100ca930`, bump-allocates, returns) and seeds the three span counts in the
callee's frame. That clears the malloc fault and exposes the real dependency:

* the builder calls `0x100f966c` with `eax` taken from `0x100f870c`;
* `0x100f966c` treats that `eax` as a **mission pointer** and dereferences it
  (`mov (%ebx),%eax`);
* in the harness `0x100f870c` returns 0, so the dereference faults at address 0
  (`pc=0x100f968f`).

So the builder is not callable with counters alone — it reads a live mission
record from tasking state. Measuring the sizes therefore needs either the whole
tasking prelude run in the harness, or a synthetic mission record supplied at the
pointer `0x100f870c` would return (which means reversing that accessor first).

Tools added this pass:

| tool | purpose |
|---|---|
| `re/tools/rawelf.py` | wrap the memory dump as a one-segment ELF32 |
| `re/tools/emu_ref_probe.py` | per-type count table on the correct image |
| `re/tools/emu_strike_probe.py` | allocator stub + seeded frame for `0x100f96f0` |

No parity change; the per-mission sizes remain unmeasured.

### A123. The reference image must be emulated at base 0

Every emulation fault traced this session had one cause: the code uses
**image-relative absolute addresses** (`mov 0x123be6,%al`,
`push $0x18d094`, `call *0x1304cc`), so it only runs when the dump is mapped at
**address 0**. Mapping it at `0x10000000` — the address the disassemblers display
and that we had been using everywhere — makes each global access fault.

With the base corrected:

* `0x000f9c70` again returns the per-type count table (13/14/25 → 3, 15–17 → 2,
  else 1), now from the right address;
* `0x000f96f0` executes deep into the image before faulting (`eip 0x10f3a1` on a
  global read) instead of dying at the first malloc.

The builder's first argument is also corrected: it is the **target-area record**
(`+0x0b` side, `+0x2a` element count, `+0x2c` element array), and
`0x100f870c` counts that area's live elements — not a mission record, as A122
read it. A synthetic area lets the builder run; it still needs the game's
globals (e.g. the difficulty byte at `0x123be6`) seeded before it completes.

`re/tools/rawelf.py` now documents and defaults to base 0.

### A124. The strike builder runs; flight roles come from element type

At base 0 with the allocator stubbed and a synthetic target area, `0x100f96f0`
now returns a measurable request. Sweeping the area's element type shows the
**flight roles are chosen from the target's elements**, not from stock:

| element type | flights returned |
|---|---|
| `0x02`, `0x3a`, `0x3e` | `STRIKE`, `SEAD_STRIKE` |
| `0x3c`, `0x40` | `STRIKE`, `SEAD_STRIKE`, `ESCORT` |
| most others | `STRIKE` alone |
| most others, flag set | `STRIKE`, `ESCORT` |

Reproduced by `re/tools/emu_strike_probe.py`, which drives the builder with a
crafted area and reads the returned request's count (`+5`) and entry roles
(`+9`).

That is the mechanism A112 inferred from the capture: whether a package carries a
wild weasel or an escort is a property of what the target is made of, not of
airframe counts. It also explains why every stock rule failed — the input was
never stock.

What the probe still does not give is the **number of ships per flight** (the
capture's 2, 4 and 6). Those are not the entry count; the request list only names
the flights. They live in the entry's other fields (`+3`, `+4`) or in the
per-flight sizing done later, and remain unrecovered.

### A125. Ships per flight measured, and the attackable-element test decoded

Reading the whole 10-byte request entry instead of just the role byte gives the
ship counts directly: **fields `+2` and `+3` carry ships per flight**.

Measured with the base-0 probe on synthetic areas:

| flight | ships |
|---|---:|
| `STRIKE` | `clamp(attackable, 2, 4)` |
| `SEAD_STRIKE` | 2 |
| `ESCORT` | 4 |

so a two-element target flies a 2-ship strike and a six-element target a 4-ship
one, while a Russian package can reach 6 through the cap the probe has not yet
varied.

The "attackable" count is not the element total — `0x100f870c` counts only the
elements that pass `0x100bcb44`:

```
attackable := element[0x14] < 4
             && element[5] > 50
             && element[6] > 0
             && element[0] != 0xFF && element[0] != 0xFE
```

Those are live strength fields, not geometry. That is why Orland flies 2-ship
strikes while Vaernes (same element count) flies 4-ship ones: the two targets have
different numbers of elements with strength above 50 and a free assignment
counter.

Our generator uses `target->elements.size()` — the whole list — so it over-sizes
targets whose strength fields have decayed. Implementing the rule needs the
elements' strength/value/counter carried into `GenArea`, which the current SSD
parser does not read (it keeps only kind and position).

### A126. Static element kinds do not explain the strike sizes

Before extending the element model, I checked whether the captured sizes follow
from the model's label kinds. They do not.

Non-marker, non-defence label counts: Vaernes 15, Orland 13, Bodo 14, Rygge 14.
Captured strike sizes: **4, 2, 4, 6**. No single kind count tracks them either:

| count of kind | Vaernes (4) | Orland (2) | Bodo (4) | Rygge (6) |
|---|---:|---:|---:|---:|
| 51 | 6 | 3 | 3 | 2 |
| 44 | 2 | 2 | 1 | 3 |
| 55 | 2 | 1 | 1 | 1 |
| 30 | 0 | 4 | 2 | 1 |
| all kinds | 15 | 13 | 14 | 14 |

And the capture marks every one of these areas `ALL`, so their element health is
100 — above the predicate's 50 threshold — which would make every one of them
fully attackable.

So the differentiator is a runtime element field the model does not carry (the
`+0x06` term of `0x100bcb44`, whose static source is still unidentified), not the
label set. Implementing `clamp(attackable, 2, cap)` with label data alone would
reproduce the current behaviour at best and would be another guess.

Our generator keeps `model_values` (the CV health, 100 when `ALL`) but not the
second field the predicate needs, so the rule stays unimplemented.

### A127. The element +0x06 field has no scalar writer

Searching for a static source for the attackable predicate's `+0x06 > 0` term, in
the three places an element record could be filled:

| region | stores to element `+5`/`+6`/`+0x14` |
|---|---|
| text parser `0x10010014` | `+5` only (a draw, or 100) |
| area builder `0xca990` | none |
| campaign loader `0x100a60xx` | none (`0x100a6426` is a string buffer, not an element) |

The element array at `area+0x2c` is therefore not filled field-by-field; it is
copied as a block from a model/table, which is why scalar-store searches miss it.
The parser only ever writes the health byte.

So the `+0x06` source cannot be identified from store sites. Recovering it means
finding the block copy and its source table, or running the tasking far enough
that the records are built — neither of which is a store-site question.

This is the boundary of what the current method yields. Every other campaign
metric is exact; the strike composition is data-bound on one byte per element.

### A128. The element filler is the parser's +5 loop; the rest stays ambiguous

Chasing the block copy: the only store to `area+0x2c` in the parser region
(`0x1001030d`) belongs to a *container* record filled with random draws
(`+0x1c…+0x30`), not to the area element array. The element array is allocated
before the parser's `+5` loop and that loop is the only writer — so `+6` and
`+0x14` are whatever the allocator left, i.e. zero.

Calling the attackable predicate directly in the harness disagrees with the
builder's behaviour:

```
synthetic 6-element area, varying +5 / +6 / +0x14
  0x000f870c -> 1 for every combination
  builder    -> strike ships scale with the element count (2 / 4)
```

Either `0x100f870c` returns a truth flag rather than a count, or its Watcom
calling convention differs from how the harness invokes it. Either way the
element semantics are not pinned well enough to implement `clamp(attackable, 2,
cap)` from data we hold.

### A129. External corroboration: the ef2000-port decompilation project

A web search turned up `Grumbel/ef2000-port`, an active behaviour-preserving port
with a **recovered-source tree** (342 of 345 C modules compiling), a Ghidra
function inventory (4,293 functions), and published layout documentation. It is
built from the German TACTOM/English TACTCOM executables, i.e. **auxiliary builds
relative to our reference** (the old DOS install), so it can seed hypotheses but
cannot settle reference behaviour on its own.

What it independently confirms of our own decoding:

| our finding | their evidence |
|---|---|
| mission record is 0x1b bytes, groups at `+0x12`/`+0x13` | `mission_create.c` documents exactly that |
| group record is 0x7c bytes, ships at `+0x01`, mode/role at `+0x02` | same file, same offsets |
| the request holds a 10-byte entry array with count at `+0x05`, pointer at `+0x06` | request template documented with the same offsets |
| flight roles are group modes, one group per used entry | `create_request_mission` builds one group per non-zero entry |

And it adds what we lacked:

* a **target-member record is 0x15 bytes** with the type enum at `+0x00`, a name
  pointer at `+0x01`, and six 16-bit numerics at `+0x07 … +0x11`;
* the bytes at **`+0x05` and `+0x13` are not written by the mission-text
  reader** — exactly the region our attackable predicate inspects. Their note is
  explicit that these must not be assumed zero, which fits our finding that the
  campaign path fills them from somewhere else;
* conditional fields are gated by flight role: target-area data only for
  `STRIKE`/`SEAD_STRIKE`/`RESCUE` on `AF_KILL`/`SEAD`/`INTERD` missions, attack
  patterns only for `WW`/`STRIKE`/`SEAD_STRIKE`/`ANTI_SHIP` — independent support
  for the A119 class rule.

The modding landscape is also mapped there: **EFUTIL** (campaign aircraft-type
swapper), **ReViVe / Super ReViVe** (campaign aircraft and base editing),
**Strategic Commander** (campaign/scenario planner), and **EF2000 Reloaded**'s
custom campaign creator. None is a generator-format reference, and EFUTIL is
explicitly *not* a mission extractor, but they confirm the campaign files are the
modding surface.

New lead for the open byte: `docs/mission-layout.md` says the text reader leaves
`+0x05`/`+0x13` unwritten, so the campaign element fill must be a *different*
path — consistent with A128's block-copy conclusion. Their `mission_create.c` and
`docs/mission-records.md` are the places to look next, and their Ghidra inventory
names functions we could not resolve.

### A130. The ship-count selector, recovered from the external port

The port's `decomp/src/script_helpers2.c` contains the routine our probe could
not reach. `create_slot_record_fc0ec` fills each 10-byte request entry as:

```
entry[0] = 1
entry[9] = mode(role)
entry[3] = select_slot_count(variant, class, sel = entry[9], divisor, list)
entry[2] = entry[3]
```

and `select_slot_count_by_variant` dispatches on **variant** to six selectors
(caps 4, 6, 6, 6, 6, 6). Their shared bodies reduce to a table on
`(class, sel)`:

| class | narrow selectors (cap 4) | wide selectors (cap 6) |
|---|---|---|
| `0x15` (21) | 4 | 4 |
| `0x19` (25) | 4 | **6** |
| `2` | 4 | **6** |

| sel | narrow | wide |
|---|---:|---:|
| 0, 11 | cap (4) | 4 / cap (6) |
| 1, 3, 4, 5 | 2 | 2 |
| 6, 7, 8 | 1 | 1 |
| 2 | `clamp(valid_entries / divisor, 2, cap)` | same, cap 6 |

Three things follow, and they match what we measured:

* the **caps 4 and 6 are selector variants**, not sides;
* the **floor of 2** is explicit (`sel` 1/3/4/5, and the `sel == 2` clamp);
* `sel == 2` divides the **valid-entry count** by a divisor and clamps, which is
  exactly the `clamp(attackable, 2, cap)` shape A125 measured.

So the sizing question is now a table lookup plus one per-mission divisor, not an
open-ended rule. What remains is to read `variant`, `class` and `divisor` for each
package in the reference build.

Caveat unchanged: this is the **German TACTCOM** image. The reference (old DOS)
build must be re-checked before any of it is implemented; the structure is the
hypothesis, the capture is the oracle.

### A131. The reference build's ship-count tables, from its own Ghidra export

A batch Ghidra run over the reference image (3,870 functions, 3,868 with
pseudo-C) recovered the whole selector family, and it is **not** the German
build's table.

Dispatcher `0x100f8db8` switches on `BL` (variant 0..5) to six selectors. The
general shape is `ships = f(sel, class, divisor)`, with `sel` = the flight role,
`class` = request byte 1, and the call sites load **EBX = EBP** so that
`variant = EBP & 0xFF` and `divisor = EBP & 0xFFFF`.

Reference tables (shipping behaviour differs from the port's copy):

**variant 0** — the cap-4 selector

| condition | ships |
|---|---:|
| class 2, `0x15`, `0x19` | 4 |
| sel 0, 11 | 4 |
| sel 1, 3, 4, 5 | 2 |
| sel 2 | `clamp(valid_entries / divisor, 2, 4)` |
| sel 6, 7, 8 | 1 |

**variant 1** — cap 6

| condition | ships |
|---|---:|
| class 2, `0x15` → 4; class `0x19` → 6 | |
| sel 0, 1 | 4 |
| sel 3, 4, 5 | 2 |
| sel 2 | `clamp(valid/divisor, 2, 6)` |
| sel 6, 7, 8 | 1 |
| sel 11 | 6 |

**variants 2–5** — cap 6, class 2 → 6, class `0x15` → 4, class `0x19` → 6,
sel 0..5 → 2, sel 2 → clamp, sel 6,7,8 → 1, sel 11 → 4 (variant 2) or 2.

`valid_entries` is `0x100bcb70`, the counter our probe called directly.

This reproduces the captured NATO packages exactly under variant 0 with divisor
1: strike `clamp(valid, 2, 4)`, WW 2, escort 4. The Russian 6-ship strikes and
4-ship WWs match variant 1.

#### Open items

* `EBP` is an input the caller supplies (Watcom frame sharing); its low byte and
  word are the variant and divisor. Finding that caller gives the per-package
  variant.
* The selector's switch covers `sel` 0,1,2,3,4,5,6,7,8,11 but **not 10**, yet the
  capture flies `SEAD_STRIKE` (table index 10) flights with ships. Either the
  role index for `SEAD_STRIKE` differs in this build's table, or those entries
  are sized elsewhere — unresolved, and the next thing to check.
* The element-array builder `0x3ba20` allocates `count * 0x15` and writes the
  type, three coordinates and the heading — it does **not** write `+0x05` or
  `+0x06`. So the two fields the valid-entry predicate tests are not set by that
  path at all, which strengthens A128's conclusion that they come from a
  different source (campaign state or `campstat.cg`), not from geometry code.


### A132. The variant/divisor flag is threaded, not constant

Tracing the selector's `EBP` input downward from the call site:

| hop | what happens |
|---|---|
| `0xf96f0` | `movzbl 0x24(%esp),%ebp` → `mov %ebp,%ebx`; so variant = divisor = the builder's second argument |
| `0xbcbcc` | receives it as `param_2` (DX) and passes it to the builder |
| `0xbcd6c` | `movswl %dx,%edx` after calling `0xba5e0`, whose high return word is just its own EDX |
| `0xba620` | the value arrives as EDX; the call site at `0xba7a2` sets it from `movswl %ax,%edx`, i.e. the low word of **`0xbe388`'s return** |
| `0xbe388` | returns `[loop record + 0x10]`, a per-iteration value, not a constant |

So the variant is a value computed inside the tasking loop, not a side constant or a
mission-type byte. It reaches the selector through five functions unchanged.

What this rules out: "variant = side", "variant = mission type", "variant = target
class". What it leaves: a loop-derived counter that likely comes from the same
structure that supplies the package count.

#### Two ways forward

1. **Finish the trace**: `0xbe388` returns `record+0x10`; identifying which record
   and what populates `+0x10` is another two or three reads, all inside the tasking
   loop that `0xaf120` drives.
2. **Invert from the capture**: the selector is now fully known, so each captured
   package's `(role, ships)` pair constrains `(variant, divisor, valid)`. WW 4
   implies variant 1; WW 2 implies variants 2–5. That narrows the flag per package
   without more disassembly, and whichever candidate keeps `valid` consistent
   across all 28 packages is the answer.

The second is cheaper and falsifiable; the first is definitive. Both are now
tractable because the selector table itself is no longer in doubt.

### A133. Inverting the selector against the capture: four firm conclusions

With the selector tables known, every captured package constrains `(f, V)` where
`f` is the variant/divisor flag and `V` the valid-entry count. Solving each
package (ignoring escorts) gives:

| package group | feasible `f` and `V` |
|---|---|
| NATO `STRIKE 4 + WW 2` (706–708) | f 2–5, V = 4f (8–9 for f=2) |
| NATO `STRIKE 2 + WW 2` (709–710) | f 2–5, V ≤ 5 for f=2 |
| NATO `STRIKE 4` alone (712–715) | any f, V = 4f |
| NATO `STRIKE 2` alone (718–725) | any f, V ≤ 5 for f=2 |
| Russian `STRIKE 6 + WW 4` (726, 728, 729) | **f = 1**, V ≥ 6 |
| Russian `STRIKE 6 + WW 2` (730) | f ≥ 2, V ≥ 12 |
| Russian `STRIKE 2 + WW 2` (727) | f ≥ 2, V ≤ 5 |
| any package with `SEAD_STRIKE` (716, 717, 732, 733) | **no solution** |

Four conclusions, all falsifiable and none requiring another disassembly read:

1. **Escort ships do not come from this selector.** Packages like 708
   (`WW 2` + `ESCORT 4`) have no `f` that satisfies both: WW 2 needs f ≥ 2 while
   the selector gives ESCORT 4 only at f = 1. That matches the port's finding
   that escort groups copy an escort record instead.
2. **`f` is per package, not per side.** 726 (Kristiansand, WW 4) requires f = 1
   while 727 (same target, WW 2) requires f ≥ 2. Consistent with A132: the flag
   is a tasking-loop value.
3. **`V` must be dynamic.** On one target, 726 needs V ≥ 6 and the later 727
   needs V ≤ 5, so the valid-entry count falls as packages attack the area. It
   is live state, not a static property of the installation.
4. **`SEAD_STRIKE` is a separate mechanism.** Role index 10 has no case in any
   selector, yet those flights carry 2, 3 and 4 ships. Whatever sizes them is not
   this function, so the role-to-`sel` mapping for that flight is still open.

So the composition is `ships = clamp(V / f, 2, 6)` with both inputs dynamic, plus
escorts and SEAD flights sized elsewhere. That is the completed specification of
A131 taken as far as the capture alone can drive it.

### A134. The selector runs, and `V` is not the ground roster

A133 reasoned from the capture. The bench now *executes* the selector on the
reference image and confirms the shape of the rule:

| role argument | ships for `V` = 0…20, `f` = 2 |
|---|---|
| STRIKE (2) | 2,2,2,2,2,3,4,5,6,6,6 at V = 0,2,3,4,5,6,8,10,12,16,20 |
| ESCORT (0), WW (1), ANTI_SHIP (11) | flat tables, no `V` dependence |

The call convention is also settled: the **area pointer arrives in ECX**, not on
the stack. That single mistake is why earlier probes faulted at `0xf89b5` (the
divide) with the numerator read from an unmapped address.

Sweeping `f` gives exactly `ships = clamp(V // f, 2, 6)` with the division
truncating:

```
f=1  V=1..6 -> V, then 6          (the 6 cap)
f=2  V=6 -> 3, V=8 -> 4, V=10 -> 5, V=12 -> 6
f=3  V=10 -> 3, V=12 -> 4, V=16 -> 5, V=20 -> 6
f=5  V=20 -> 4                    (the 2 floor below V=10)
```

The counter it divides is the routine that walks the area's element array and
keeps entries whose type is neither `0xff` nor `0xfe`, whose `+5` exceeds 50,
whose `+6` is non-zero, and whose `+0x14` is below 4. The bench reproduces that
count exactly for synthetic areas of 0–20 entries.

**The obvious `V` is wrong.** Taking `V` to be the target area's ground groups
(the defence units the roster attaches to a site) fails on four captured
packages:

| target | ground units | captured ships |
|---|---|---|
| Vaernes | 24 (12 real) | 4 |
| Orland | 24 (12 real) | 2 |
| Trondheim | 6 (5 real) | 4 |
| Oppdal | 6 (4 real) | 6 |

Two areas with identical rosters give 4 and 2; an area with four real units
gives 6. So `V` is not a static property of the installation, which is what
A133's third conclusion already implied. The bench can now measure `V` and `f`
directly if it is fed live area records; reading them out of a running campaign
is the next step, and it needs the DOSBox-X session rather than more
disassembly.

**What the capture does show** is that ship counts follow a per-base *type
depletion* sequence, not a per-area count:

| base | captured strike sequence |
|---|---|
| Rygge | EFA 4,4,4 → TORNADO 2,2,2 |
| Molde | EFA 4,4 → HARRIER_GR6 4,4,2 |
| Gardemoen | EFA 4,4,2,2 → F117A 2,2,2,2,2 |
| Vaernes (ru) | SU35 6,6,6 |
| Orland (ru) | SU35 6 → SU35 2 |

The type turns over only when the previous type cannot field a package, and the
size steps down to two before the turnover. Our generator already models that
turnover but starts each type from the full ledger (Rygge EFA 38), so it flies a
fourth EFA package where the capture has already switched to TORNADO.

Composition is now a parity metric (`scripts/parity-score.py`): **18 of 28
packages match on (ships, type, role)**. Ten remain, all of them the type/size
turnover above or a stock slot the reference reads from state we cannot yet see.

### A135. The port's mission builder: where the ship count is stored, and what the variant is

A read of the external port's `mission_create.c` and `script_helpers2.c` (German
TACTCOM image — auxiliary, so structure only) fills in the chain between the
selector and the emitted `FLIGHT` line, and gives the variant a provenance we did
not have.

**The chain.** The record builder copies three template-entry bytes into the
group in this order:

| group field | from | meaning |
|---|---|---|
| `+0x00` | entry `+0x08` | aircraft type index |
| `+0x01` | entry `+0x03` | **ship count** |
| `+0x02` | entry `+0x09` | flight role (mode) |
| `+0x03` | — | zero, i.e. `OK` |

and the 10-byte entry is filled as `entry[0] = 1`, `entry[9] = mode`,
`entry[3] = entry[2] = selector(...)`. So the ship count is decided once, in the
slot record, and is never recomputed when ships are attached — the attachment
step simply takes up to `group+0x01` ships from the pool and complains
("NB ships too low") if the pool is short. That is the opposite of shrinking the
flight to fit the pool, which is what our generator does today.

**The class shortcuts are stronger than A131's table suggests.** Both selectors
test the class *before* the role switch:

* narrow (cap 4): class `0x15`, `0x19` or `2` → `4`, whatever the role is;
* wide (cap 6): class `0x15` → `4`; class `0x19` or `2` → `6`, whatever the role.

Only classes outside that set reach the per-role table, so a "4-ship escort" or a
"6-ship anti-ship flight" can be a class artefact rather than a role decision.

**Where the variant comes from.** In the port the variant is not a side, a type or
a class: it is a **list index**. `fold_list_kinds_c02ec` walks
`j = 0 .. count(list) - 1` (count from the linked-list counter `0xbc5d0`) and
calls `fold_slot_nodes_c03b4(..., j, ...)`, which builds the slot record with
`create_slot_record_fc0ec(j, kind)` — the variant is `j`. The same routine passes
a separate, explicitly **1-based slot number** (`i + 1`) into the per-slot helper
`0xfb87c`. This matches A132's finding that the reference's flag arrives from a
loop, and it narrows it to an ordinal rather than a counter of drawn packages.

**Consequence for the reference build.** In the reference the same value is used
as both variant and divisor (A132), so it cannot be 0: a zero divisor in the
`sel == 2` branch would fault, and the bench shows that branch is live. The
port's 0-based `j` and its separate 1-based slot number therefore suggest the
reference's returned value is the **1-based slot ordinal**. That is a testable
prediction: the flag should stay small, start at 1 and repeat for the same slot
across later packages.

**A second hypothesis worth testing at the same time.** A131 already recorded that
the captured NATO packages reproduce *exactly* under variant 0 with divisor 1 —
which forces `V` to equal the captured ship count, i.e. `V <= 6`. That is
incompatible with the ground-roster reading (12–24 elements) and fits a
**taskable-slot count** instead: `ships = clamp(V, 2, 4)` (NATO) or `clamp(V, 2,
6)` (Russian) with the flag at 1. Read that way, every captured area's sizes form
a non-increasing run (Vaernes 4,4,4; Orland 2,2,2; Gardemoen 4,4,2,2;
Kristiansand 6 then 2), which the roster reading never managed. So the model is
probably right and only the *thing being counted* is wrong. This is a hypothesis
to measure, not a rule.

The port and the reference also disagree on two wide-variant entries (the port's
wide table gives `sel 0 -> 2`, `sel 11 -> 4/6` where the reference gives 4 and 6,
and its role-1 row differs). Our A131 table stays authoritative for the reference
build; the port's value is in the chain and the variant provenance above.

What this does **not** settle: the port's slot path passes a zero divisor and a
null list, i.e. its GUI builder never evaluates the division at all, so the
reference's campaign-side divisor is still only known from our own disassembly.
`[record + 0x10]` in `0xbe388` remains the missing link, and A132's option 1
(three reads inside the tasking loop) is still the cheapest way to close it.

#### Measured invariant: one target member per ship

The port calls the 0x15-byte records at group `+0x51` **target members** and reads
them from `LEAD`/`TWO`/… rows. Counting those rows in the capture settles a
question the composition metric could not see: a strike flight carries
**exactly one member per ship**, in all 28 packages (4 ships → `LEAD`…`FOUR`,
6 → `LEAD`…`SIX`, 2 → `LEAD`/`TWO`). When an installation has fewer distinct
element types than ships the list repeats — Albuskjell's two-ship package lists
`OILRIGS` twice.

Our emitter capped the list at `min(ships, elements)`, so it wrote a single row
for a two-ship oil-rig package. Fixed to always emit `ships` rows, cycling the
element list; `scripts/parity-score.py` now reports both the per-package match
(23/28, the residual being the same five ship-size packages) and the invariant
(28/28).

### A136. Four hypotheses for the two unknowns

Everything still unknown sits in `ships = clamp(V // f, 2, cap)`: what `V`
counts and where `f` comes from. The ground-roster reading of `V` is dead (A134);
the installation-model label count (the `LEAD`/`TWO` pool) is the remaining
target-side candidate, and one measurement narrows it:

| target | model | labels | ships |
|---|---:|---:|---|
| Vaernes | 44 | 15 | 4,4,4 |
| Orland | 41 | 12 | 2,2,2 |
| Bodo | 45 | 14 | 4,4,4 |
| Kristiansand | 40 | 14 | 6,2 |
| Rygge | 47 | 14 | 6,6,6 |
| Trondheim | 91 | 18 | 4 |
| Oppdal | 96 | 15 | 6 |
| Bodo / Molde Dock | 95 | 18 | 4,4 |
| Albuskjell, Bukkavik | 79 | 1 | 2,2 |
| Rokland, Ruyrvik, Malm | 127 | 2 | 2 |
| Trofors/Malm Tn, Steinkjer Tn | 142 | 1 | 2 |
| Blaho, Salekinna | 63 | 12 | 6,6 |

Two things follow. Installations with one or two labels always fly two ships,
i.e. the floor of 2 does the work there; and `V = labels` exactly is already
**ruled out** for Vaernes, because 15 divided by no integer 1–5 gives 4. One label
must be excluded by the runtime predicate, so `V` is a *valid* subset of the label
list, not the list.

With `V` treated as "labels minus zero to three", every package has at least one
feasible `f`, so the data cannot separate the hypotheses below — only a live read
can. Four candidates, each with its prediction:

**H1 — target-side even split.** `V` = the installation's valid target elements,
`f` = the number of packages the area receives, so the elements are divided
across the attacking flights. *For:* every INTERD area receives exactly one
package, and there `ships = clamp(V, 2, cap)` is the element count itself — the
observed spread (2 for rigs, bridges and tunnels, 4 for the docks and Trondheim,
6 for Oppdal) is then just how many valid elements those installations carry, with
the floor of 2 masking the one-label cases. Vaernes' 14 valid elements over three
packages gives 4 each. *Against:* Orland also receives three packages but flies
two ships each, which would need Orland to hold only 6–8 valid elements while its
model offers 12 labels — possible, but it makes Orland much thinner than Vaernes
for no stated reason. The member types also repeat across a target's packages
(package 3 reuses `HANGAR8` and `CONTROL_TOWER` from package 1), so the split is
a rotation, not disjoint shares.

**H2 — base-side split.** `f` is derived from the attacker, not the target: the
ship count is the airframe stock of the chosen type split across its planned
sorties. *For:* the captured sequences look like stock accounting (Molde EFA 4,4
then HARRIER 4,4,2; Gardemoen EFA 4,4,2,2 then F117A 2×5; Rygge EFA 4,4,4 then
TORNADO 2,2,2) and the type only turns over when a stock is spent. *Against:* the
same sizes fall out of the target's label count for the one-package INTERD areas,
where stock cannot explain 2 versus 4 versus 6 across areas flown from the same
three bases; and A131's inversion needs `V` to be the divisor's numerator, which
points at the target.

**H3 — request-slot recount.** `V` = the number of valid entries in the request
record (at most 6), `f` = 1, so `ships` is simply the number of target members
and the class/role table only sets the cap. *For:* the member rows equal the ship
count in 28/28 packages, and the request entry itself carries the count at `+2`
and `+3`, so a recount would be tautological but cheap. *Against:* it makes the
division dead code in the campaign path, and the reference's `sel == 2` branch is
demonstrably reached with a non-zero divisor (a zero divisor would fault). This
is the hypothesis to kill first, because it is the one that would make the whole
`V // f` line vestigial.

**H4 — package ordinal.** `f` = the 1-based ordinal of the package within the
area's tasking list — the value A132 traces back to `[record + 0x10]` — and `V` =
valid elements. *For:* it is the only candidate that needs no new quantity, and
with the NATO cap it reproduces Vaernes exactly (14, 7, 4 all clamp to 4 when the
cap is 4). *Against:* Orland then also gives 4, 4, 4, but the capture has 2, 2,
2; the ordinal model only survives if `V` is small enough that `V // 1 ≤ 4`
fails at once, i.e. if Orland sits at 6–8 valid elements.

**The discriminating experiment is the same for all four.** One live generation,
three breakpoint hits at `0xbcb70` for Vaernes, three for Orland and two for
Kristiansand, records `(V, f, deadline)` per package. `V` ruling out H3 needs one
number; `f` constant per area supports H1/H2, `f` incrementing supports H4. The
Kristiansand pair is the tie-breaker for H1: six then two ships at one target
means either the element count fell fast or `f` moved, and the two are
distinguishable by the raw numbers.

Until that read exists, the generator keeps the current model and the parity
script keeps the residual visible: composition 18/28, members 23/28.

The same four questions were filed upstream as
[Grumbel/ef2000-port#1](https://github.com/Grumbel/ef2000-port/issues/1) — the port
decompiled the selector's *callers*, so its author may already know where the
divisor and the list are supplied.

### A137. Four bench experiments: the predicate is bytes, and the builder divides by one

`re/tools/emu_sizing_probe.py` runs four experiments against the reference image
(fresh wrapper, base 0). Results, and what they do to A136:

**1. The validity predicate reads four unsigned bytes.** `0xbcb44` is
`cmpb` throughout, and execution settles the widths against the 16-bit reading we
had been using:

| element | count | what it proves |
|---|---:|---|
| `+5 = 0x32` | 0 | boundary is `> 50` |
| `+5 = 0x33` | 1 | |
| `+5 = 0, +6 = 200` | 0 | a word at `+5` (51200) would have passed — so `+5` is a byte |
| `+5 = 51, +6 = 0, +7 = 1` | 0 | a word at `+6` (256) would have passed — so `+6` is a byte |
| `+0x14 = 3` | 1 | |
| `+0x14 = 4` | 0 | boundary is `< 4` |
| `+0x14 = 0` with a `0x33` byte following | 1 | a word at `+0x14` would have read 0x3300 — so `+0x14` is a byte |

So the predicate is `type ∉ {0xff,0xfe}`, `+5 > 0x32`, `+6 > 0`, `+0x14 < 4`, all
unsigned bytes — exactly the two bytes the port says the text reader never writes
(`+5`, `+6`) plus one of the two at `+0x13..0x14`. Our live readers were using
16-bit reads and are corrected.

**2. The reference table, measured.** Class 6, `f = 3`, `V = 12`:

| variant | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 4 | 2 | 4 | 2 | 2 | 2 | 1 | 1 | 1 | 0 | 0 | 4 |
| 1 | 4 | 4 | 4 | 2 | 2 | 2 | 1 | 1 | 1 | 0 | 0 | 6 |
| 2–5 | 2 | 2 | 4 | 2 | 2 | 2 | 1 | 1 | 1 | 0 | 0 | 4 |

The class shortcut is real and *overrides* the division: at `V = 6, f = 3` (plain
division → 2) class `2` still yields 4 on variants 0–1 and 6 on 2–5, class `0x19`
yields 4 on variant 0 and 6 elsewhere — but **variant 2 has no `0x15` case**: it
falls through and divides (`V = 6 → 2`, `V = 18 → 6`), which matches the port's
`fae30`. Roles 9 and 10 return **0 on every variant**, so a `SEAD_STRIKE` flight
cannot be sized by this selector at all (A133's fourth conclusion, confirmed).

**3. The divisor domain.** `f = 0` faults in the divide; every `f ≥ 1` works, and
`f > 5` is fine when the selector is called directly — the 0–5 limit is only the
dispatcher's variant check (variant ≥ 6 returns 0). `V ≤ 2` clamps to 2, `V = 3…6`
pass through, and the cap applies from above.

**4. The builder divides by one.** Running the slot-record builder `0xf96f0` with a
synthetic area, a class and a variant emits entries whose `+2`/`+3` bytes are the
ship count and whose `+9` is the role:

| variant | STRIKE (role 2) | ESCORT (role 0) |
|---|---:|---:|
| 0 | `clamp(V, 2, 4)` | 4 |
| 1 | `clamp(V, 2, 6)` | 4 |
| 2 | `clamp(V, 2, 6)` | 2 |

So on this path `f = 1`, the count is `clamp(V, 2, cap)`, and the variant only
selects the cap/role table. The builder never consults airframe stock, which
contradicts H2; it does not divide by the package count, which contradicts H1; and
the variant is not the divisor here, which weakens H4. The disassembly agrees: at
`0xf97f1` the entry count is literally 1 when the variant byte is 0, and the
`+2/+3` copies come from the same selector call.

**Where that leaves the hypotheses.** H1–H4 collapse to H3 in substance:
`ships = clamp(V, 2, cap)` with `f = 1`, and the variant is a *cap/role selector*
rather than a divisor. The residual question is no longer "what is `f`" but
**"which elements does the campaign put in the array, and why do 4 of them pass at
Vaernes and 2 at Orland"** — i.e. how the element filler sets `+5`/`+6`/`+0x14`
(A128's open byte). With `f = 1` the captured sizes pin `V` directly:
Vaernes 4, Orland 2, Bodo 4, Rygge 6, Kristiansand 6 then 2, Trondheim 4,
Oppdal 6, rigs/bridges/tunnels 2.

### A138. The `.ssd` tail index, and why the model count does not settle `V`

Following A137's builder result (`ships = clamp(V, 2, cap)`), the obvious hope was
that `V` is a per-installation constant. It is not — and the data format now says
so precisely.

Every `.ssd` ends with a small index: a count word, preceded by `(id, offset)`
pairs. For `trond.sss` (Vaernes) it lists ids 3, 4, 5, 10–15; block 3 points four
bytes before the `TARGPOS` run and holds

```
31 00 1f 00 "TARGPOS\0\0\0" <20-byte records>
^class  ^count
```

so the block is `[class char][count word][records]`, and `0x3b9f8` copies exactly
those two fields into `area+0x0b` and `area+0x2a`. The class char is `'1'` for the
airfields — one of the characters `0xbad2c` tests for.

The counts are the *record* counts: 31 (trond), 32 (orland, ryggeq), 30 (bodo,
airfld_1), 18-of-24 (v_suptwn), 6-of-9 (bridge1). None of them is 4 or 2, so

* `V` is **not** a per-model constant, and A137's "the count is the model field"
  reading is dead;
* the element array really holds 30+ entries, and the 2–6 ships are what survives
  the validity predicate;
* that predicate reads `+5`, `+6`, `+0x14`, and the campaign element builder
  (`0x3ba20`) writes only type, coordinates and heading — the three fields are
  filled elsewhere.

`0xc8ef0` is the only writer of `+5` found so far, and it only *repairs* it toward
100 (`+rng % 10`, `+rng % 35` for two special types). So the starting values must
come from the state the campaign is regenerated from, not from the model — which
is consistent with the capture being a turn-0 regeneration, and means the residual
ship sizes are data-bound on the previous state's element health rather than on a
formula we are still missing.

Reproduce the dump with `OPENEF2000_DUMP_SSD_DIR=<dir>` (writes the `.ssd` blobs
the generator resolves) and `OPENEF2000_DUMP_SSD=1` (prints their first bytes).

### A139. The block layout runs; the array is empty after the build

`re/tools/emu_ssd_probe.py` takes block 3 out of an extracted `.ssd`, stubs the
model lookup (`0x3b9c0`) to return it, and runs the original code over it:

```
trond.sss.ssd: class 0x31 ('1'), count 31
  0x3b9f8 -> class 0x31 count 31
  0x3ba20 -> array ..., 31/31 elements match the file (kind and x)
  0xbcb70 on the fresh array -> V=0
```

So the block layout is confirmed by execution, not only by reading: `[class][count]
[TARGPOS records]`, twenty bytes per record, five shorts of fields. The filler
allocates `count` records and copies exactly the file's kinds and coordinates.

Two consequences:

* **the predicate fields are not set by the build.** On the array as the original
  just produced it, the live-element counter returns 0 — `+5`, `+6` and `+0x14`
  are still whatever the allocator left. So `V > 0` requires a later write, and the
  campaign path we have traced does not make one;
* **the ship counts are not limited to 2/4/6.** Counting every strike flight in the
  five campaign captures:

| capture | AF_KILL sizes | INTERD sizes |
|---|---|---|
| fixedclock-1 | 2,3,4,6 | 2,3,4,6 |
| fixed-1 | 2,3,4,5,6 | 2,4,6 |
| fresh-20261121 | 2,4,6 | 2,4,6 |
| tactcom (first campaign) | 2,4,6 | 2,4,6 |
| live-20261126 | 2,3,4,6 | 2,3,4,6 |

Three- and five-ship strikes exist, and they appear in a *pristine first*
campaign as well. That kills the idea that an uninitialised array means "two ships
everywhere", and it fits `ships = clamp(V, 2, cap)` with `V` taking every value
2–6: `V` is a count of selected targets, not a count over the 31-entry array.

So the open item is precise now: find what narrows 30+ installation elements to
2–6 before the tasking loop counts them (or which other record `ECX` points at).
Live memory would settle it in one read, but the campaign map screen does not
service the MCP memory channel, and the debugger's `MEMDUMP` cannot reach linear
`0x10000000` — the next attempt needs either the RPC agent or a paused-state
extraction.

### A140. Where the live area list is, and why reading it is a race

The turn driver `0xaf120` hands `&0x135438` to the per-turn passes, and
`0xc8ef0` walks from `*that`. So the area list head is the dword at image-relative
`0x135438` — **linear `0x10135438`**, because the image is mapped at `0x10000000`
while the campaign heap is not (the first node sits at `0x017f4f40`, a *lower*
linear address: the extender maps two regions).

Polling that dword through MCP while a campaign is generated gives the timeline:

```
t=0s  head=0x00000000        (before Return)
t=1s  head=0xffffffff        (list being created, sentinel)
t=2s  head=0x017f4f40        (first node)
t=12s campaign written, head unchanged
```

Three limits follow, all measured:

* **the list only exists during the turn.** By the time the campaign map is on
  screen the nodes are freed: reading `0x017f4f40` then aborts the emulator with
  `E_Exit: PF Core without PF`, i.e. the page is no longer present;
* **the generator does not answer MCP.** Reading the same node two seconds after
  the head appears times out — the emulation thread stays inside the generator
  and never returns to the poll;
* **a blind scan cannot be used** to find the memory instead, since one unmapped
  page kills the process.

So the element counts have to be caught *between* those two states: the CPU has to
be stopped inside the turn (a breakpoint or the RPC agent), and the data read
while it is stopped. Everything else — scanning, post-hoc reads, save states
written during the run — is blocked for a different reason each time.

Working material for that attempt: `live_area_probe.py` (head global + walk +
predicate), `live_page_map.py` (CR3 route, needs the register pane),
`live_dump_campaign.py` (physical dump + mapping check), `live_scan_areas.py`
(linear scan, only safe on known-mapped pages).

### A141. The heap is demand-paged, so the area nodes cannot be read from outside

With the area-list head known (A140) the next step was a direct read during the
turn. It fails in a way that explains every earlier attempt:

```
head poll   0x10135438 -> 0.00000000 ... 0xffffff00 (partial write) ... 0x017f4f40
node read   mem_read(0x017f4f40, 0x38) -> E_Exit: PF Core without PF
```

The pointer is stable and plausible across repeated polls, so the list is real.
Reading it still aborts the emulator, even at the moment of generation: the page
behind `0x017f4f40` is **not present**. Image pages (`0x10xxxxxx`) are always
resident and read fine; heap pages are not.

The mechanism is the extender's own virtual memory: a page fault raised from
outside the CPU core is what "PF Core without PF" means — DOSBox-X cannot deliver
a fault for a read that no guest instruction triggered. So heap pages are paged
in on demand by the DOS extender, and a host-side read cannot ask for one.

That closes the live route for good: the count has to be observed by code running
*before* the page is released, i.e. inside the game. What is left is to make the
engine reproduce the value from data, not to read it from memory.

### A142. The timetable residual is a flight-list symptom, and the metric was too kind

Chasing `452 vs 451` timeslot rows per base turned out to be the wrong end of the
problem. Counting flights per mission in both files shows the sampler itself is
fine — only three missions differ in *how many flights they emit*:

| mission | capture | generated |
|---|---|---|
| 708 (NATO AF_KILL, Vaernes) | STRIKE 4 EFA, WW 2 EFA, ESCORT 4 EFA | STRIKE 4 EFA, WW 2 EFA |
| 714 (NATO AF_KILL, Bodo) | STRIKE 4 HARRIER_GR6 | STRIKE 4 F22, WW 2 F22 |
| 730 (RUSSIAN AF_KILL, Rygge) | STRIKE 6 SU34, WW 2 SU35, ESCORT 1 SU34 | STRIKE 6 SU34, WW 4 SU34 |

264 flights against 263, and the per-base row counts move with them (Rygge −2,
Molde +5, Gardemoen −4, Narvic +2) because a timetable row holds one record, so
extra or missing flights also change which landings collide at the last row. The
row total is a downstream count, not an independent rule.

**The composition metric was hiding this.** It stopped collecting a package at
`TARGET_AREA`, which is emitted after the *strike* flight and before the escort
and wild-weasel flights, so every package was scored on its strike flight alone.
Flushing at the next `MISSION` header instead gives the honest figure:

```
strike composition 13/28 packages exact
```

(the previous "18/28"). The five newly visible defects are exactly the escort and
wild-weasel layer: a missing escort at 708, an extra WW at 714, WW size and type
at 730, a `SEAD_STRIKE` flight replacing the escort at 715, escort type at 729, and
`WW` vs `ESCORT` swaps at 712/713/727.

So the remaining generator work is one area, not two: **the WW/ESCORT layer**
(presence, size and type per package). A110's "escort every fourth western
package" heuristic is clearly wrong, and the 28 captured packages now give a
complete table to derive the real rule from.

### A143. The halving rule is real, but the sizing cannot be changed in isolation

A143 tests the "planned formation size, halved when the pool is short" idea
against the capture, then against the generator.

**The capture.** With the nominal western strike flight at four ships, a type
whose pool cannot sustain `3 * nominal` flies two-ship strikes, and this explains
eight packages with nothing else:

| base | type | pool | 4-ship flights needed | capture |
|---|---|---:|---:|---|
| Rygge | EFA | 38 | 12 | 4,4,4 |
| Rygge | TORNADO | 10 | 12 | 2,2,2 (halved) |
| Gardemoen | EFA | 38 | 16 | 4,4,2,2 |
| Gardemoen | F117A | 10 | 20 | 2,2,2,2,2 (halved) |
| Molde | EFA | 12 | 8 | 4,4 |
| Molde | HARRIER_GR6 | 12 | 12 | 4,4,2 |
| Orland | SU35 | 36 | 12 | 6,2 |
| Vaernes | SU35 | 36 | 12 | 6,6 |
| Narvic | SU35 | 24 | 6 | 6 |
| Bodo | SU35 | 37 | 12 | 6,6 |

The four remaining two-ship flights sit on targets where the rule has no reason
to fire (oil rigs 718/719, a bridge 720, Kristiansand's second package 727), so
stock and target both matter.

**The generator.** Two implementations were tried and both regressed, which is
the actual result:

* *stop intercept and CAP sorties from consuming airframes* (they drain a base by
  ~16 before the first strike) gave 11/26: the type turnover then never happens,
  because EFA is not exhausted and Orland keeps flying EFA instead of TORNADO;
* *halve the emitted flight when the pool is small* (applied at emission, with
  selection untouched) gave 14/27 and moved mission 712's target from Bodo to
  Orland, because the smaller flight consumes fewer airframes and every later
  base/target choice reads that ledger.

So the rule cannot be validated on its own: airframe consumption feeds the
selection cascade, and the cascade is what decides which package exists at all.
Making progress here needs the planner split into two passes — decide the
package list and its sizes first, then emit — rather than more local rules.

Both local experiments regressed; `OPENEF2000_DUMP_TAKE=1` prints each flight's
airframe commitment, which is how the CAP drain was found.

**The working form of the rule.** The feedback loop is broken by separating the
size that is *flown* from the size the ledger is *planned against*
(`emit_flight(..., planned_ships)`): selection and consumption keep using the
planned figure, so nothing downstream moves, while the emitted `FLIGHT` line and
its `TARGET_AREA` members use the halved one. With that seam the rule applies
cleanly —

```
half_for_pool: capacity < 12 -> 2 ships, else the planned size
```

— and composition goes **13/28 -> 15/28** with 25/28 target-member counts, rows
unchanged at 452. Orland's second and third packages now match exactly (2,2,2 from
a ten-airframe TORNADO pool), and the remaining differences are no longer sizes:
they are type choice (709, 714, 718/719, 724/725, 729) and the extra-flight layer
(708, 712, 715, 727, 730).

The threshold is empirical, taken from the eleven base/type groups in the capture;
a principled version would compare the pool against `nominal x planned packages`,
which needs the package list before the ledger is touched — the two-pass planner
this seam is the first half of.

### A144. Strike type follows a preference list, not the roster order

`choose_flight_type` used to take the first unused airframe in roster order that
belongs to the strike class, which is how Molde flew an **F22** for package 714
when the capture flies **HARRIER_GR6**. The capture follows a preference list —
strike-capable types before air-superiority ones — and only falls back to the
roster when the preferred type is exhausted:

```
NATO: EFA, TORNADO, HARRIER_GR6, F117A, F22, F111R
```

With the list consulted first, Molde flies EFA then HARRIER (never F22), and the
Gardemoen packages that had drifted to F117A come back to EFA. Composition goes
**15/28 -> 17/28** with the timetable unchanged.

What is left in composition is now almost entirely the **extra-flight layer** —
which of `WW` and `ESCORT` a package carries, at what size and which type:

| package | capture | generated |
|---|---|---|
| 708 | WW 2 + ESCORT 4 | WW 2 (escort missing) |
| 712 | ESCORT 4 | WW 2 |
| 714 | strike only | strike + WW 2 |
| 715 | ESCORT 4 | SEAD_STRIKE 2 |
| 719 | ESCORT 2 | ESCORT 4 |
| 727 | WW 2 | ESCORT 4 |
| 729 | ESCORT 4 SU34 | ESCORT 4 SU35 |
| 730 | WW 2 SU35 + ESCORT 1 SU34 | WW 4 SU34 |

plus two size/type cases (709, 713) and 720's type.

### A145. The extra-flight layer does not reduce to a fixed rule

Four campaigns were tabulated the same way — package ordinal at the base,
target class, strike size/type, and whether `WW`, `ESCORT` or `SEAD_STRIKE`
follows (`CMP-A145` table in the notes below). The presence of an extra flight is
**not stable** across campaigns:

| campaign | Rygge (118,42) AF_KILL sequence |
|---|---|
| fresh-20261121 | WW, WW, WW+ESC, WW, WW, none |
| fixedclock-1 | WW, WW+ESC, WW+ESC(1), WW, WW |
| tactcom (first campaign) | none, ESC, none, WW, WW, WW |

Molde behaves the same way: two escorts in the fresh capture, one plus a WW in
TACTCOM, three WWs in the live capture. So A110's "escort every fourth western
package" was never the rule, and no rule keyed on the package ordinal, the target
class or the strike type reproduces the column above.

What *is* stable is the vocabulary: `WW` always carries the strike type when
that type still has airframes and falls through to the base's next type when it
does not (Russian 730 flies `WW 2xSU35` behind a `6xSU34` strike; the live
capture's 728 flies `WW 4xMIG29` behind `6xSU34`), and `ESCORT` takes a
*different* airframe when one is spare (713 `2xF22` behind `4xEFA`; 729
`4xSU34` behind `6xSU35`). Their *sizes* shrink the same way the strike flight
does (1 and 2 appear where 4 would be).

The mechanism that would explain the presence column is aircraft availability
over time: sorties land and their airframes become free again, so whether two
more airframes are free at the moment a package is planned depends on the
schedule, not on the package's ordinal. Fitting that needs the availability
model, which is the same two-pass planner the sizing seam is half of (A143).

### A147. The builder's role table, measured: element types pick the SEAD flight

`0xf96f0` was run with controlled class, variant and element mixes
(`emu_sizing_probe.py`). The entry list it produces is a table:

| class | variant | element type | entries |
|---|---|---|---|
| 6, 7, 10, 2 | 1 | `'6'` (0x36) | STRIKE 6, ESCORT 4 |
| 6 | 0 | `'6'` | STRIKE 4, ESCORT 4 |
| 6 | 2,3 | `'6'` | STRIKE 6, ESCORT 2 |
| 6 | 1 | `':'` (0x3A) | STRIKE 6, **SEAD_STRIKE 4**, ESCORT 4 |
| 0x15 | 1 | `'6'` | role 12 (4), ESCORT 4 |
| 0x17, 0x09 | 1 | `'6'` | role 11, role 11 (6,6), ESCORT 4 |

Three facts, all by execution:

* **the target's element types decide whether a package carries a SEAD_STRIKE
  flight.** `0xbab0c` is a membership test on the type set
  `':',';','<','=','>','?','@',0x01,0x02,'_','`','a','b','c',0x03,'A'` — i.e. our
  element kinds 58–65, 1–3 and 95–99 — and one entry switches to role 10 when the
  count of matching elements is non-zero;
* **the variant sets the caps** (4-ship strike and 4-ship escort on variant 0,
  6-ship strike and 2-ship escort from variant 2), which is the same cap table the
  selector family uses;
* **`WW` never appears from a synthetic area.** The pseudo-C chooses role 10 or
  role 1 from one local that reads the *mission* record, and our probe passes an
  area record in `EBX`. Producing `WW` therefore needs a mission-shaped argument,
  which is the next bench step.

That last local is the only thing standing between us and a literal transcription
of the builder. It also explains why target-class heuristics kept half-working:
the SEAD/WW presence really is a property of the target, but of its element
*types*, not of the target's class name.

### A148. The builder never emits a WW flight

A full class sweep (0–31, variant 1, one element type) collapses to three shapes:

| classes | entries |
|---|---|
| 9, 23 | role 11 (ANTI_SHIP) ×2 (6,6), ESCORT 4 |
| 21 (0x15) | role 12 ×1 (4), ESCORT 4 |
| every other class | STRIKE 6, ESCORT 4 |

No class produces role 1 (`WW`), and a mission-shaped `EBX` (group count and
status varied over 0–6 groups, three status values) does not change that either.

So the captured `WW` flights are **not** built by `0xf96f0`. The builder's second
entry is always an escort for an ordinary airfield class, which means one of:

* the tasking loop rewrites that entry's role byte after the builder returns
  (entry `+9` in the request record, group `+2` once created), or
* a second mission is created for the wild-weasel flight and the capture's
  "one MISSION, two FLIGHTs" is the merged result.

Either way the search target is now precise: **the writer of role 1 into a group
or request-entry role byte**. A first pass over the export found no literal
`= 1` store to a 0x7c-stride group's `+2`, so it is done through a register,
which is the next disassembly job rather than another capture fit.

Consequence for the generator: our `WW` flights are modelled on the right role
value but through the wrong mechanism, which is why their presence never lined up
with any rule — the original decides it somewhere we have not read yet.

### A149. The SEAD sub-phase is decided by the target's element kinds

`0xbab0c` tests an element's type against a set; the model files split cleanly by
it:

| model | elements | in set |
|---|---:|---:|
| `early1` (EWR site) | 13 | 6 |
| `armydok` (docks) | 21 | 1 |
| `ctydoccl`/`ctydoccr` | 24/22 | 7/9 |
| `f_c4twn`/`v_c4twn` | 17 | 4 |
| `trond`, `orland`, `bodo`, `ryggeq`, `airfld_1` (airfields) | 30–32 | **0** |
| `rig_1`, `bridge1`, `v_suptwn` | 1/6/18 | **0** |

and the capture flies `SEAD_STRIKE` exactly on the non-empty ones (716/717 docks,
732/733 EWR). Using the element-kind set in place of "the target is a port" takes
composition **17/28 -> 19/28**. This is the sub-phase reading confirmed on data:
the phase after STRIKE is conditional on what the target is made of, not on its
class name.

**The `WW` writer is still unread.** No literal store of 1 into a group's `+2`
exists in the export, and the role-name table at `0x189e84` (ESCORT, WW,
INTERCEPT, RESCUE, EECM, …) is referenced only by the serializer at `0x130d50`,
so the value reaches the group through a register or through the other role
vocabulary used in the text file (which says `STRIKE`, a name absent from that
table). Two ways forward, both runtime:

1. `BPLM` (linear memory breakpoint) on a group's role byte once the group list
   exists, then read the writing EIP from the debugger;
2. an instruction trace window around mission creation, searching for a byte
   store of 1 to `[reg+2]`.

### A150. The runtime watch now works, and the first candidate global is wrong

The agent channel can now pause the original mid-game and read its
protected-mode registers, so watchpoints on live addresses are available
(A149's two runtime options are no longer blocked by tooling).

First measurement, and it is a negative one: a change watchpoint on the linear
address that A140 treated as the mission/structure global (`0x10135430`,
zero before generation) was armed before a campaign was started and **never
fired**, through a complete generation that finished on the mission list. The
global is therefore not what the turn writes while it builds missions; whatever
fills the mission list goes through different words.

What the run did confirm: a full generation can be driven end to end from
outside (launch, keys, pause, watchpoint, resume) and the mission list appears
with its `Escort`/`SEAD_STRIKE`/`WW` vocabulary. The remaining step is to place
the watchpoint on a **group's role byte** (A148 puts it at `+2`) once a group
list exists, rather than on a global that points at it.

### A151. The mission globals are published by a two-store initialiser

The runtime watch now stops the original at the store that changes a watched
byte (A150 described the tooling; the address it first named was wrong because
the watch aliased physical memory while paging was off).

Watched linear `0x10135430` across a campaign generation. The stop is in
protected mode, four bytes past the instruction that wrote the byte, and the
registers identify it exactly: the new value is in `EAX`, the two destinations
are in `EDX` (`0x135430`) and `EBX` (`0x135434`), both data-segment offsets that
land on `0x10135430`/`0x10135434`. The two instructions store the same object
pointer into both words; the following pair zeroes the object's first eight
bytes and the routine returns.

So the two globals are not a list head and a tail: they are written together,
once, when the mission structure is published, and the structure starts
zeroed. Anything that later fills the structure has to go through this pointer.

Consequences for the generator:

- The mission structure of a turn is a single heap object whose address is only
  known at run time, which is why no static global holds the group list.
- The role byte (A148's `+2`) lives inside that object or inside blocks the
  same code allocates from it, so the writer has to be found by watching the
  byte in a live run, not by tracking a named global.

### A152. The mission structure is a linked list of 0xA0-byte records

Following A151's published pointer into the live heap shows what the turn
actually builds. One measurement, on the reference build:

- The pointer is a *data-segment offset*. The data selector is based at
  `0x10000000`, so reading the offset as a linear address faults; add the base.
- The structure is a doubly linked list. Each record is `0xA0` bytes:
  previous and next pointers, a constant word with the record index in the
  following byte, four pointers to 16-byte sub-records, a counter (2 on the
  first record, 1 on the rest), and the sub-records themselves.
- The two published globals are the **head and the tail** of that list, not two
  copies of the head: after the turn they hold the first and last record.
- At publication the list has exactly one record, freshly allocated and zeroed.

So a turn's air activity is a list of flight records, each carrying four
sub-records. The role byte has not been located in this layout yet: the values
at the obvious small offsets are 1, 2, 0x11 and the sub-record payload, none of
which matches the role vocabulary. A candidate search over the live code for
"store a small immediate at `+2`" found only 13-byte pattern tables, so that
shape is not the role writer either.

### A153. WW is a support flight inside the strike mission

The mission file spells the role of every flight (`FLIGHT 2 EFA WW OK`), so the
capture answers A148's open question without any runtime work. Across the
reference capture's 743 missions and 263 flight records:

| mission type | missions | with a strike flight | with `WW` |
|---|---:|---:|---:|
| `AF_KILL` (airfield denial) | 14 | 14 | 13 |
| `INTERD` (interdiction) | 12 | 12 | 1 |
| `SEAD` | 2 | 2 | 0 |

Every one of the 14 `WW` flights sits in a mission that also has a `STRIKE`
flight; `WW` never appears alone. It is a support flight of the same mission,
not a mission of its own. Missions with `STRIKE` but no `WW` total 15 in the
same capture, so the pairing is the norm for airfield work and the exception
elsewhere.

Sizes seen: `STRIKE×4` -> `WW×2`, `STRIKE×6` -> `WW×4`, `STRIKE×2` -> `WW×2`.
Two outliers are consistent with an airframe limit rather than a different
rule: `AF_KILL` #720 (2-plane Tornado strike) has no `WW`, and `INTERD` #739
(Russian, 6-plane strike) carries only `WW×2`. That reading is a hypothesis,
not measured.

Independently corroborated by a fresh V2.0 DOS campaign: mission 700, airfield
denial against a runway, showed one strike flight of 4 planes, `#Wild Weasel
Flights 1` and `#Escort Flights 1` in the same mission.

Implementation: `campaigngen.cpp` already emits `WW` for `AF_KILL` with the
eastern/western cap and the stock limit, so this is a documented confirmation
rather than a new rule. The single `INTERD` case is not modelled; whether it
follows target defences is the remaining question.

### A154. Support flights leave before the strike, and our waypoint times are zero

The mission file carries a takeoff time in each flight's first waypoint, and
the GUI shows it (`Time 00:12:00`). Measured across every multi-flight mission
in the capture, the departure order is fixed:

| flight | offset from the strike |
|---|---:|
| `ESCORT` | -4 min |
| `WW` | -2 min |
| `SEAD_STRIKE` | -2 min |
| `AWACS` / `REFUEL` / `JSTAR` | -2 min before their escort |
| `STRIKE` | 0 |

Examples: mission 721 is `3:18` escort, `3:20` WW, `3:22` strike; mission 722 is
`4:44`, `4:46`, `4:48`. A package with one support flight gives it -2. A handful
of missions compress to -1 or 0, and one WW is -6: those read as slot
collisions rather than a different rule.

Our generator does not emit these times at all: every waypoint it writes has
`0 0 0` in the time columns, including `TAKE_OFF`. So the ordering rule above is
unimplemented, and parity cannot see it. Emitting route timing is a separate
piece of work - takeoff plus a cumulative minute per waypoint - and it is the
next fidelity gap after the extra-flight layer.

### A155. A campaign turn can be stepped without flying

`Options -> Time advance` offers `View 8hr.` and a `Caution - no undo!` notice.
Accepting it animates the flights across the map, runs the mission generator
again with a progress bar, and returns a different mission list. So an 8-hour
turn can be stepped with no mission flown, which is what the manual's Time
Adjust describes ("skip through by days... the WARGEN will fight all the
battles in-between").

Consequences:

- Attrition and replacement (B1) become measurable: capture `CAMPAIGN.CG` and
  `MISSION.CFG` before and after a step, then diff the rosters, values and
  mission set. The step rewrites both files, so the transition is observable
  without any memory work.
- The advance is destructive and offers no undo, so both files must be
  snapshotted *before* each step rather than after.
- Because the generator draws from the clock on every step, the sequence is not
  reproducible from the seed alone; each step is its own observation, not a
  replay of a known run.

### A156. The wild-weasel flight is equipped separately from the strike

A campaign captured after two or three 8-hour steps (13 airfield missions,
10 carrying a `WW` flight) shows three things beyond A153:

- **Size**: `WW` is 2 ships eight times and 4 twice; both 4-ship weasels fly
  behind a 6-ship Russian strike. Same shape as the earlier captures.
- **Type**: the weasel is often a *different* aircraft from the strike.
  `SU35` strikes are escorted by `SU34` weasels, an `EFA` strike by `F15`, and
  `HARRIER_GR6` strikes by `EFA` and by `F22`. So the support flight draws from
  the base's available types rather than inheriting the strike's type.
- **Presence**: the three airfield missions without a weasel are all 2-ship
  strikes, but two other 2-ship strikes do carry one. That rules out "small
  strike, no weasel" and points at airframe availability, as the earlier
  outliers suggested.

Our generator equips the `WW` flight with the strike type, which is wrong for
every mixed case above; the support type has to come from the same ledger that
decides whether the flight exists at all.

### A157. What one 8-hour step changes

Two consecutive states of the same campaign, one 8-hour advance apart. The
header confirms the step: `WORLD_STATUS 0 16 0 2 41 103` becomes
`1 0 0 1 41 104` - the hour rolls 16 -> 0 and the leading field increments, so
the first two fields are day and hour. `PERFORMANCE 1 30` becomes `1 20`.

Areas (543 both sides):

- 304 values increased, 111 decreased, 128 unchanged.
- The common move is +/-5: 86 areas fall by exactly 5, 45 rise by exactly 5.
- 62 areas moved by 100 or more, and 12 of those also changed side - all
  NATO to RUSSIAN, and all in one contiguous group (Alesund, Andalsnes,
  Bjorli, Bjorli Dam, Blaho, Kristiansund, Kristiansund Tn, Molde, Oppdal,
  Sandane, Tingvoll, Volda). A captured cluster, not scattered losses.
- 23 further large drops left the side unchanged (Andoya 4963 -> 974,
  Fouske 4995 -> 2000, Helsinki 1974 -> 976). Those read as damage to a
  defended target rather than a change of owner.
- The element count and strength columns did not change at all, so this step
  moved value and ownership only.

Missions (680 -> 718, flights 237 -> 241):

- `AF_KILL` 13 -> 18, and `WW` flights 10 -> 15: the weasel count tracks the
  airfield count, as A153 predicts.
- `ANTI_SHIP` 5 -> 1 and `SEAD_STRIKE` 2 -> 1 fell while airfield work rose,
  so the mix is re-drawn rather than extended.

One step is one observation: whether the +/-5 drift is a per-step constant,
whether captures ever run the other way, and what decides which areas are taken
needs a second step to tell.

### A158. The role byte is at +2 of a 0x7C-stride record, read from code

Two independent routines format a role name, and both do the same thing: take a
byte at +2 of a record, zero-extend it, and use it as an index into a table of
name pointers. One of them builds the record address as an index times 0x7C,
the other takes a base pointer from a field of the enclosing structure.

The table they index holds the mixed-case display names, in this order:

| index | name |
|---:|---|
| 0 | Escort |
| 1 | Wild Weasel |
| 2 | Strike |
| 3 | Intercept |
| 4 | Rescue |
| 5 | Escort ECM |
| 6 | Refuel |
| 7 | AWACS |
| 8+ | further names, not yet read |

So **role 1 is Wild Weasel in the display vocabulary**, which is what A148
assumed and what the GUI shows. A second table, adjacent in the same segment,
holds the uppercase tokens the mission file uses (`RESCUE`, `EECM`, `AWACS`,
`JSTAR`, `SUPPLY`, `SEAD_STRIKE`, `ANTI_SHIP`, `CAPTURE`): the file vocabulary
and the display vocabulary are separate and differently ordered, so a role byte
must not be compared against the file's token order.

This supersedes the search for the role field: it is a byte at +2 of a
0x7C-byte flight record, not a field of the 0xA0-byte mission object of A152.
The two structures are different records.

### A159. The image is non-zero-based, and a snapshot makes its routines callable

The reference program is a **non-zero-based** DOS/4GW image (`dos4gnz`): the
whole program - code and data - is loaded at linear `0x10000000`, not at zero.
A segment offset is therefore a real linear address once the base is added, and
a linear read below the base returns unrelated memory. That single fact explains
the earlier confusion: why reading `EIP` as a linear address returned `0xFF`,
why the code could only be read through `CS`, and why the same offsets appeared
both in the file and in the image.

Consequences and one decoded routine:

- The snapshot is simply `0x10000000 + size`; a 4 MB dump covers code and data
  and every chunk was mapped.
- With that image mapped in Unicorn at its real base, original routines run
  directly, with no DOS, DPMI or extender. The helper at `0xBA580` returned in
  ten instructions and its two branches were observed:
  - list empty: both globals receive the node, and the node's two dwords are
    zeroed;
  - list non-empty: the node's previous pointer becomes the old head, its next
    pointer becomes zero, the old head's next points at it, and the head global
    becomes the node.
  So it is a **push-at-head list insert with initialisation**, matching the
  doubly linked structure of A152.
- The second global is only written when the list is empty, so this routine
  does not maintain a tail. After a generation the two globals held the first
  and the last record, so something else updates the second one; that remains
  open.

This is the fast oracle the work has been missing: a call costs milliseconds
and every instruction and memory access can be hooked, instead of a four-minute
GUI generation per question.

### A160. Role names confirmed by execution; the flight array read live

Calling the formatter in the snapshot harness (A159) answers A158's last gap.
Feeding a crafted record with the role byte at +2 and stepping to the table
lookup returns a name for every value:

| +2 | name |
|---:|---|
| 0 | Escort |
| 1 | Wild Weasel |
| 2 | Strike |
| 3 | Intercept |
| 4 | Rescue |
| 5 | Escort ECM |
| 6 | Refuel |
| 7 | AWACS |

That is observed behaviour, not inference: the routine reads the byte, indexes
the pointer table and returns the name.

Breaking in the counting loop at `0x9457` during a generation hands over the
owning structure, and the flight array it walks:

- structure base `0x1A6D5D0`, array at `[struct+0x13]` (inline, `struct+0x20`),
- count byte at `struct+0x12`,
- record stride `0x7C`, with `+0` a skip/inactive flag, `+1` the ship count and
  `+2` the role,
- first record observed: flag 5, count 2, role 3 (Intercept).

The structure also holds two pointers at `+0` and `+4` (`0x1A6D3F0`,
`0x1A6D7B0`) - the likely base and target records, which is where the airframe
ledger of A156 should be read next.

### A162. The airframe ledger is a per-base budget consumed in mission order

`CAMPAIGN.CG` records one `MOB PL` line per aircraft, and two of its fields are
the assignment the generator made: the base (`fields[16]`) and the mission
(`fields[8]`). The scenario file `CONFLICT.CG` carries the same 3566 aircraft
with those fields unset, so the capture is a complete **allocation trace**.

The per-base pools in the trace match the generator's stock exactly (Rygge EFA
38 / TORNADO 10 / R767 1; Gardemoen EFA 38 / F117A 10; Bergen EFA 36 / F15 12;
Kristiansand EFA 46 / TORNADO 2 / E767 1). So the capacity model is right, and
the remaining error is the allocation policy.

At Rygge the 38 EFA are consumed exactly: INTC 2, four CAPs 8, refueller
escort 4, refueller-kill 2, then the three Vaernes strikes 6 + 6 + 10. The
TORNADO pool then supplies Orland: 4 + 4 + 2 = 10. Consumption is in mission-id
order and is exact; a single missing escort therefore moves the next mission
onto the next type, which is why one wrong support decision changes the
composition of every later package at that base.

Per target, three strikes are generated and the support varies by target, not
by position:

| target | missions (id order) |
|---|---|
| Bodo | 4 EFA + 4 EFA escort; 4 EFA + 2 F22 escort; 4 Harrier alone |
| Vaernes | 4 EFA + 2 WW; 4 EFA + 2 WW; 4 EFA + 2 WW + 4 escort |
| Orland | 2 TORNADO + 2 WW; 2 TORNADO + 2 WW; 2 TORNADO alone |
| Rygge | 6 SU35 + 4 WW + 4 escort; 6 + 4 + 4 (escort SU34); 6 SU34 + 2 SU35 WW + 1 SU34 |

So support is not a fixed template per position, and it is not decided by the
target class alone. What decides it is the next question, and the vehicle for it
is the allocation trace plus the builder.

### A163. The live WW site is 0xAF02C, inside an area-list walk

Breaking on the two static WW creation sites settles which one runs: `0xBCE7C`
is **never entered during a generation**, while `0xAF02C` is. That site stores
role 1 into a freshly built mission while walking a list whose head is the
global `0x135438` (the area list of A140):

```
eax = new mission record (heap, e.g. 0x017F6088)
ebp = current list node (first hit: the address of the global itself)
call 0x100BA5F8  builds the record
mov byte [eax+9], 1
```

The walk continues at `[ebp]` until null, and the branch above the store skips
codes `13 - eax in {7, 8, 10}`. So wild-weasel missions are produced **per area
in the list**, not per strike package, and the support choice is a property of
the area being walked.

The stack page is not readable from outside (`page_not_present` at `SS:ESP`), so
the caller's return address cannot be recovered; the record pair (EAX/EBP) is
the available evidence. One hit was captured in a full generation
(`re/out/evidence/ww-hits-20261128.json`), so the site is real but rare - the
loop filter, not the package builder, decides how often.

Next: read the area node fields the loop tests (the code at `13 - eax` and the
skip set) and check them against the four per-target sequences of A162.

### A164. The support code comes from campaign state, not from target geometry

The site found in A163 computes its type code from a state byte:

```
eax = clamp(byte[0x12488E] + (rand % 3) - 1, 0, 9)
code = 13 - eax          retry while code is 7, 8 or 10
```

and `0x12488E` is a mirror: the campaign-state loader copies it from `0x123BF6`
at `0x34F56`, alongside the other state bytes (`0x123BE7`, `0x123BF2`,
`0x123BF3`). So which support a target receives is a property of the loaded
campaign state, with a small random component, not of the target's position or
element list.

That reading is what the data insists on. A target-defence threshold was
tested and **refuted on the holdout**: counting enemy `AIR_DEFENSE` missions
near the target separates the reference capture plausibly (Bodo is the only
airfield with no weasel, and it has the lowest density at 8 within 30 cells),
but `dropped` flies weasels against Bodo at density 11 and `dropped2` flies
none against Bodo at density 12. Same target, opposite outcome, so density
alone is not the predicate.

Consequence: the next probe is the campaign-state byte `0x123BF6` - where it is
loaded from in `CAMPAIGN.CG`, and what the loader computes it from. The support
rule is a function of that state plus the per-attempt random draw, and
reproducing it requires the loader, not the targeting geometry.

### A165. A163 and A164 describe a mission-type creation loop, not a weasel store

Two corrections, both read off the code and the type tables.

`0xAF02C` is `mov byte [eax+9], 1`, and the value 1 goes into byte `+9` of the
new record, not into the role byte. The role of a flight is `+2` of the flight
record and the mission's own kind is `+0xa` (see A166). So A163's reading -
"stores role 1, therefore wild-weasel missions are produced per area" - is
wrong, and the conclusion drawn from it (support is a property of the area
list) does not follow.

What the site actually does is create a mission of a *computed type* per area
node:

```
100af000  edx = 0xd - eax                  ; mission kind code
100af009  retry while edx is 7, 8 or 10    ; SEAD, WILD_WEASEL, INTERD
100af025  call 0x100ba5f8                  ; build record(kind=edx)
100af02c  [record+9] = 1                   ; a flag on the new record
100af043  insert into the list at 0x135430/0x135438
100af052  next node; keep only nodes whose kind byte is 0x31 or 0x49
```

and the kind codes come from the mission-type string table at `0x1308B8`:

```
 6 AF_KILL      7 SEAD      8 WILD_WEASEL   10 INTERD
27 ANTI_PLAYER_AA   28 ANTI_PLAYER_SA   29 ANTI_PLAYER_SAS
```

The excluded set is exactly the three specialised strike kinds, and with the
observed state byte the expression lands on `6` = `AF_KILL`. So this is the
**mission-kind chooser** for a target, and the `rand % 3` of A164 is the small
variation in that choice - not a weasel/escort predicate.

`0xBCE7C` is likewise not the strike-package builder. It allocates `0x1b`
records of `0x7c` bytes and sets `[record+0xa]` to `0x1b`/`0x1c`/`0x1d`
(27/28/29), i.e. it builds `ANTI_PLAYER_AA` / `ANTI_PLAYER_SA` /
`ANTI_PLAYER_SAS` records. That is why it never runs during a campaign
generation: those are not the AI strike packages.

A163/A164's negative results stand (target-defence density is refuted as the
predicate), but their positive claim does not. The support predicate is still
unidentified.

### A166. The mission and flight record layout, from the writer and builder

Confirmed by the two code paths that touch the records - the builder at
`0xBCE7C` and the writer at `0xB0D80`:

| mission record | |
|---|---|
| `+0xa` | mission kind (index into `0x1308B8`) |
| `+0xb` | side (index into `0x1309A8`: NATO, RUSSIAN, SWEDISH, FINNISH, BALTIC, ...) |
| `+0xc` | status (index into `0x130DB8`: OK, DEAD, CRIPPLED, ...) |
| `+0x12` | flight count (byte) |
| `+0x13` | flight array pointer (stride `0x7c`) |

| flight record | |
|---|---|
| `+0` | aircraft type (index into `0x130780`: EFA, F14, F15, F16, F18, F22, JAS39, HARRIER_GR6, ...) |
| `+1` | ship count |
| `+2` | role (index into `0x130D50`: ESCORT, WW, STRIKE, INTERCEPT, RESCUE, EECM, REFUEL, AWACS, JSTAR, SUPPLY, SEAD_STRIKE, ANTI_SHIP, CAPTURE) |
| `+3` | status |

This replaces the earlier partial reading and is what the trace work below
uses.

### A167. The allocation trace, and the support type is chosen per flight

`CAMPAIGN.CG` is a complete allocation trace, and it carries enough fields to
reconstruct each package: `fields[8]` is the mission id, `fields[12]` the
flight ordinal inside that mission, `fields[16]` the base. Grouping by base and
mission id confirms A162 exactly and sharpens it: **every base's airframe pool
is consumed to the last aircraft by its missions, in mission-id order**. For the
reference capture: Rygge-Est 38 EFAs = INTC 2 + CAP 8 + refueller 4 +
refueller-kill 2 + 6 + 6 + 10; its 10 TORNADOs = 4 + 4 + 2. The same closure
holds at Molde (12/12/12), Vaernes (36 SU-35, 11 SU-34) and Kristiansand (18).

Two consequences matter for the parity gap:

* A support decision is not local. Granting a flight at one package takes
  airframes from every later package at that base, so a single wrong presence
  decision moves the *next* package onto another type - which is what the
  reference shows at Orland (id709 flies TORNADO only because Vaernes' id708
  used the last ten EFAs).
* The aircraft type of a support flight is chosen **per flight, independently
  of the strike's type**. The holdouts make this unambiguous:

```
reference  id730  6xSu-34 STRIKE   2xSu-35 WW   1xSu-34 ESCORT
reference  id729  6xSu-35 STRIKE   4xSu-35 WW   4xSu-34 ESCORT
dropped    id670  4xEFA   STRIKE   2xF15   WW   4xEFA   ESCORT
dropped2   id712  6xSu-33 STRIKE   4xMiG-27 WW 4xSu-33 ESCORT
```

  In every case a support flight flies a type the strike did not use, and the
  size is the nominal demand - escort 4, weasel 2 for NATO and 4 for Russian -
  clamped by what the base still holds.

An implementation of exactly that (support types chosen from the strike
preference list with the strike and weasel reserved first, weasels on the first
type with two airframes, escort on the first type with four) was measured and
**reverted**: composition fell and target members went from 25/28 to 22/28.
The reason is consistent with the pool closure above: changing the support
*types* without the correct support *presence* moves the reservations, and the
later packages at the base follow the error. So presence is the gate, and type
selection is not worth landing on its own.

### A168. The weasel is the mobile-attack package; the attack pattern is the predicate

The `ATTACK_PATTERN` line in a strike mission is what decides its support flight.
Across the reference capture and the two holdouts - 70 strike packages in all -
the rule has **no counterexamples**:

| pattern | packages | weasel flown |
|---|---|---|
| `MOBILE_ATTACK` | 36 | 36 |
| `STAND_OFF_ATTACK` | 20 | 0 |
| `LAYDOWN_ATTACK` | 14 | 0 |

So the wild weasel is not chosen from the target's air-defence density, its
position, its value or the base's remaining stock: it is part of the mobile
attack package. That is the field which flips the first support flight between
`WW` and `ESCORT` at Bodo:

```
reference  id706..708 Vaernes  MOBILE_ATTACK        -> 2 EFA / 4 EFA weasel
reference  id712     Bodo      LAYDOWN_ATTACK       -> 4 EFA escort, no weasel
reference  id713     Bodo      STAND_OFF_ATTACK     -> 2 F22 escort, no weasel
dropped    id672..674 Bodo     MOBILE_ATTACK        -> 2 EFA / 2 F22 weasel
```

The same target therefore flies weasels in one campaign and escorts in another,
because the generator gave its packages different patterns, not because its
defences changed.

The escort is the *second* support. On a `STAND_OFF_ATTACK` package it is the
first support (7 of 20, the rest stock-limited or flying `SEAD_STRIKE`
instead); on a `MOBILE_ATTACK` package it is added after the weasel (22 of 36).
`LAYDOWN_ATTACK` packages mostly carry nothing (10 of 14; the three exceptions
and one double all reflect spare stock).

### A169. The package is equipped weasel, then strike, then escort

The order matters whenever the base is short. Two campaigns give the same base
the same pool with the same first two packages but different third ones:

```
reference  base6 pool {SU35:36, SU34:11}
  id728  6xSU35 STRIKE  4xSU35 WW  4xSU35 ESCORT
  id729  6xSU35 STRIKE  4xSU35 WW  4xSU34 ESCORT
  id730  6xSU34 STRIKE  2xSU35 WW  1xSU34 ESCORT

dropped2   base6 pool {SU35:36, SU34:11}
  id714  6xSU35 STRIKE  4xSU35 WW  4xSU35 ESCORT
  id715  6xSU35 STRIKE  4xSU35 WW  4xSU34 ESCORT
  id716  4xSU34 STRIKE  2xSU34 WW  1xSU34 ESCORT
```

Before the third package both bases hold two Su-35 and seven Su-34, yet the
reference sends the two Su-35s as weasels and the dropped2 run keeps them. Only
"weasel first, then strike, then escort, each taking what is left" reproduces
both, and it also explains Kristiansand's second package: four Su-35s remain, so
two go to the weasel and the strike is two ships (`id727`), where reserving the
strike first gives a four-ship strike and no weasel.

### A170. Three implementations measured, all rejected

Every variant was measured against the reference capture and reverted; the
baseline is 19/28 packages exact and 25/28 target members.

| change | composition | target members |
|---|---|---|
| independent support types (weasel/escort pick their own type) | worse | 22/28 |
| weasel reserved before the strike | 18/28 | 26/28 |
| + escort takes another type rather than a fragment | 18/28 | 26/28 |
| + weasel on its own type, strike re-picked after the reservation | worse | 24/28 |

The weasel-first reservation is the only one that improves a metric (target
members 25 -> 26, Orland's `id709` strike size) but it costs composition, because
it changes the pool that the *next* package at the base draws from. Since the
pattern predicate of A168 is not yet predicted, the support *presence* cannot be
made right, and A167 already showed that presence is what the reservations hang
on.

### A171. Predicting the attack pattern is the remaining question

The pattern is not a function of the target's selected members. Testing every
single element kind, every "first element" and every pair of kinds as a
predicate for `MOBILE_ATTACK` over all 70 packages leaves at least 10 misfits
out of 70 for the best pair (`CYLINDRICAL_VESSELS`/`HAS2`). The same target takes
different patterns in different campaigns (Bodo is `LAYDOWN`/`STAND_OFF` in the
reference and `MOBILE` in `dropped`), so the pattern is a property of the target's
campaign state or a per-package draw - not of the element list that the mission
file prints.

Once the pattern is predicted, A168 gives the role and A169 gives the sizes, and
the composition follows. Until then, any support rule is guessing at presence.

### A172. The attack pattern is parsed from a config file, not computed from the world

The pattern is not a property of the target, which is why every predicate tried
in A171 fails. It is read from text.

The writer at `0xB0B64` serialises one mission's pattern from a record it
receives in EAX:

```
100b0b73  mov al,[edi]                     ; +0  pattern kind, index into 0x13071C
100b0b75  mov edx,[eax*4+0x13071c]         ;     STAND_OFF, LAYDOWN, SEA_MISSILE,
                                           ;     CG_ALARM, MOBILE_ATTACK
100b0b6c  movsx eax,word [eax+1]           ; +1  route count
100b0b9c  mov eax,[edi+3]                  ; +3  node array, 6 bytes per node
```

That record is allocated at `0xF3A4` and filled by `0x1000EEC4`, which is not
arithmetic but a **text parser over the generic `cfg_read.c` reader**:

```
1000eec7  mov ebx,eax                      ; the record
1000eec9  call 0x1000e66c                  ; read one line into 0x195370
1000eece  call 0x1000e6f0                  ; skip spaces, unquote into 0x19577d
1000eed8  call 0x1000e798                  ; atoi(0x19577e) -> route count
1000eee0  mov [ebx+1],ax
1000eef1  call ds:0x120268                 ; malloc(6 * count)
1000eefb  mov [ebx+3],eax                  ; node array
1000ef0f  call 0x1000ee70                  ; fill each 6-byte node
```

The reader itself is a file reader with a `0x100`-byte block buffer and a
handle:

```
1000e5e1  mov ebx,[0x195770]               ; file handle
1000e5ed  call 0x1009b1e0                  ; fread(0x1957cf, 0x100)
1000e5ff  char source = [0x1957cf + cursor]
1000e615  if (char == 0x1a) char = 0       ; DOS end-of-file
```

and it even carries its own diagnostics: `0x17E6F0` is the string *"Input line
too long, increase MAX_LINE_LENGTH - cfg_read.c"*. `0x1000EE70` builds a second,
sub-record array with 17-byte entries (`+0` word count, `+2` pointer, stride
`0x11`), also parsed from the same text.

So a mission's attack pattern - and very likely its flight composition, since the
pattern and the weasel never disagree (A168) - is **data read from a config
file**, not a rule over the target's position, elements, value or air defence.
That is why Bodo is `LAYDOWN` in one campaign and `MOBILE` in another with the
same buildings, and why no world-state predicate fits.

Consequence for the implementation: the composition should be *loaded*, not
computed. The remaining work is to identify which file the template reader
opens (its open/skip helpers are reached indirectly, so the callers are not
literal call sites) and to parse its templates. Until then, every stock-derived
support rule is modelling a template the game was given.

### A173. A168 and A172 are retracted: the pattern follows the role, it does not decide it

Two claims from earlier in the day are wrong, and the code says so plainly.

**The pattern record is static image data, not parsed text.** Breaking on the
serialiser `0xB0B64` during a generation returns the same three records over and
over, each at a fixed address:

```
0x1314BC  kind 1  LAYDOWN_ATTACK   6 routes, nodes at 0x131498
0x1318BC  kind 0  STAND_OFF_ATTACK 6 routes, nodes at 0x131898
0x131950  kind 4  MOBILE_ATTACK    6 routes, nodes at 0x13192C
```

`0x1000EEC4` - the `cfg_read.c` consumer that A172 blamed - **never runs during
a generation** (0 hits). It belongs to a different feature. A172's "the
composition is loaded from a template file" is withdrawn.

**The role picks the pattern, not the reverse.** The three pointers have exactly
one reference each, all inside one function at `0xB30A7`:

```
100b30c9  cmp dl,0x1                 ; flight role == 1 (WW)
100b30ce  mov eax,5
100b30d3  mov [esi+0x74],0x131950    ;   -> MOBILE_ATTACK
100b30df  cmp dl,0xb                 ; role == 11 (ANTI_SHIP)
100b30e4  mov [esi+0x74],0x1312f8    ;   -> SEA_MISSILE_ATTACK
100b3076  cmp byte [esi+0x5b],0xa    ; role == 10 (SEAD_STRIKE)
100b3081  mov [esi+0x74],0x1312f8    ;   -> SEA_MISSILE_ATTACK
100b309e  call 0x100a296b
100b30a3  test al,0x20
100b30a7  mov [esi+0x74],0x1318bc    ; target bit 0x20 -> STAND_OFF_ATTACK
100b30b8  mov [esi+0x74],0x1314bc    ; otherwise      -> LAYDOWN_ATTACK
```

So a weasel flight is written with `MOBILE_ATTACK` **because** it is a weasel
flight, and a strike flight with `LAYDOWN`/`STAND_OFF` because it is a strike.
Each flight carries its own pattern block, which the captured mission files
confirm:

```
id708  FLIGHT 4 EFA STRIKE          ATTACK_PATTERN LAYDOWN_ATTACK 6
       FLIGHT 2 EFA WW              ATTACK_PATTERN MOBILE_ATTACK 6
       FLIGHT 4 EFA ESCORT          (no pattern block)
```

A168's `MOBILE_ATTACK` <=> weasel table is therefore a tautology, not a
predicate: the "last pattern in the mission" is the weasel's own block. It
explains nothing about why the weasel is there, and it cannot be used to decide
one. The earlier attempts to predict `MOBILE_ATTACK` from the target were trying
to predict a value that is an output, not an input - which is why none of them
fitted.

What survives from the pattern work is only this: for a strike flight the
`LAYDOWN`/`STAND_OFF` choice is `0x100A296B() & 0x20`, a test on the target
(0x100A296B is the same helper the requirement builder calls at 0xAE034). That
is a rendering detail, not part of the composition.

Consequence: the support composition is decided upstream, in the mission
builder, from the airframe ledger - the question A162 and A167 were already
asking. The pattern detour is closed.

### A174. The strike size cannot come from the element list: identical kinds, different sizes

The next step's other half - "fix the element-count mismatch that feeds the
strike size" - is not fixable from model data, and the numbers now say so
plainly. With `OPENEF2000_DUMP_ELEMENT_KINDS` extended to print the candidate
count and the stored element count per area, against the captured strike sizes:

| target | label candidates | element kinds | captured strike |
|---|---:|---|---:|
| Orland | 12 | 55,30,30,30,30,44 | **2** |
| Kristiansand | 14 | 55,30,30,30,30,44 | **6** |
| Molde | 14 | 55,30,30,30,30,44 | **4** |
| Vaernes | 15 | 55,55,44,44,50,52 | 4 |
| Bodo | 14 | 55,30,44,6,50,52 | 4 |
| Rygge | 14 | 55,30,44,44,44,6 | 6 |

Orland, Kristiansand and Molde have the **same six element kinds in the same
order** and fly 2, 6 and 4 ships. Candidate counts 12..15 span the whole 2..6
range, and Bodo (14 candidates, 4 ships) sits between Orland (12, 2) and
Kristiansand (14, 6). So neither the kind list nor its length is the input.

This restates A126 with the decisive case: the size comes from the runtime
`attackable` count of A125 (`element[0x14] < 4 && element[5] > 50 &&
element[6] > 0`, kind not 0xFF/0xFE), and those strength/counter bytes are not
in the `.ssd` label record we parse (20 bytes: name, kind at +10, x at +12,
y at +16, z at +18). `GenArea` therefore cannot reproduce the count without the
runtime element records.

Consequence: the strike size, and with it the target-member metric and the
Orland `id709` / Bodo `id713` / Kristiansand `id727` composition rows, stays
blocked on that field. The element route is closed for now; the composition
rule itself (A162/A167) is the only live thread.

### A175. The strike path is 0xF98xx, and 0xF8640 is a kind->constant table, not the ship count

`0xF870C` has exactly **one** caller, `0xF9886`, so the strike request builder is
that function. Around the call:

```
100f9866  mov ecx,[esp]            ; the request/site record
100f986b  mov al,[ecx+0xb]         ; target kind byte
100f986e  call 0x100f8640
100f9873  mov [edx+1],al           ; the value lands in the record
100f9876  cmp byte [esp+0x24],0
100f987d  mov eax,1                ; no-site path
100f9886  call 0x100f870c          ; attackable test (A174)
```

`0x100F8640` is a plain table from the kind byte to a constant - it contains no
element data and no stock:

| kind byte | value |
|---|---:|
| `0x00` | 7 |
| `0x05 0x0B 0x13 0x1D 0x26 0x2B 0x49 0x4F 0x56 0x59` | 10 |
| `0x31` | 6 |
| `0x39 0x47 0x57 0x58` | 7 |
| `0x44..0x46` | 11 |
| `0x65` | 5 |
| `0x66` | 18 |
| `0x67` | 19 |
| `0x68 0x69` | 9 |
| anything else | 0 |

**Measured, and it is not the ship count.** Breaking on the write at `0xF9873`
during a generation fires 60 times, always on the **same** record
`0x01A30540`, with `al` only ever 6 or 10 - a scratch record rebuilt per target
kind, not a mission flight. A flight's ship byte is `+1` of the `0x7C`-stride
flight record (A166); this record is 16 bytes and never varies in address, so it
is a template/request scratch, and the value written is the kind constant above,
not ships. The captured strike sizes (2/4/6) therefore do not come from this
table either.

What this buys is the boundary: the strike request builder is `0xF98xx`, its only
call into the element counter is `0xF870C` (a test), and the ship count must be
written elsewhere on that path - the two divisions by 3 with clamps to `1` at
`0xF98A0..0xF98D7` and the `0x100F966C` call are the next candidates, and none of
them reads the ledger.

### A176. The ship-count selector, end to end: 0xF8DB8 -> 0xF8A48, ships = count / divisor

The strike ship byte is written by the request builder, not by the writer. The
chain is now complete from a target element to a flight's ship count.

**The request entry is 10 bytes.** `0xF96F0` builds it; for each attackable
element it writes one entry:

```
100f9a05  word [entry+0] = 1
100f9a0b  if element kind == 0x15        byte [entry+9] = 0x0C   ; CAPTURE
100f9a1a  if kind == 0x17 or 0x09        byte [entry+9] = 0x0B   ; ANTI_SHIP
100f9a38  otherwise                      byte [entry+9] = 0x02   ; STRIKE
100f9a68  call 0x100f8db8                                          ; role -> ships
100f9a70  byte [entry+3] = al            ; ships
100f9a7b  byte [entry+2] = [entry+3]                              ; ships again
100f9a93  call 0x100f9494 ; dword [entry+4] = eax                  ; aircraft type
```

**The mission is assembled from those entries** at `0xBC464`, called once per
target from `0xBCC78`:

```
100bc48c  calloc(0x1b, ...)               ; mission record
100bc4a2  [edx+0xa] = request[1]          ; mission KIND
100bc4aa  [edx+0xb] = request[0]          ; side
100bc4d2  [edx+0x12] = 0x100bbae0(request) ; FLIGHT COUNT
100bc4ef  calloc(count, 0x7c)             ; flight array -> [edx+0x13]
100bc528  loop over the 10-byte request entries, one flight each
```

`request[1]` is the value from `0xF8640`, and it is a **mission kind**: 6
AF_KILL, 7 SEAD, 9 NCONV_KILL, 10 INTERD, 11 ANTI_ARMOUR, 5 AWACS_KILL,
18 JSTARS_KILL, 19 REFUELLER_KILL. A175 read that table as opaque constants; it
is the mission-type table, keyed by the target's element kind.

**`0xF8DB8(role)` dispatches to six handlers** (table at `0xF8DA0`, 32-bit
offsets), and role 2 (STRIKE) reaches `0xF8A48`:

```
role 0 -> 0xF8DD5   1 -> 0xF8DEC   2 -> 0xF8E03  (calls 0xF8A48)
role 3 -> 0xF8E1A   4 -> 0xF8E31   5 -> 0xF8E48
```

`0xF8A48` is a **class table with one computed case** (table at `0xF8A18`):

```
100f8a49  cmp dl,0x2  ; je -> return 6
100f8a50  cmp dl,0x19 ; je -> return 6
100f8a5c  cmp al,0x0b ; ja -> return 0
100f8a69  jmp cs:[eax*4+0xf8a18]        ; class al selects the block
```

| class `al` | ships |
|---|---:|
| `0x02` | `clamp(0x100BCB70(site) / bx, 2, 6)` |
| `0x00 0x01 0x03 0x04 0x05` | 2 |
| `0x06 0x07 0x08` | 1 |
| `0x09 0x0a` | 0 |
| `0x0b` | 4 |

and `dl` of 2 or 0x19 overrides everything to 6. The computed case divides by
`bx`:

```
100f8a78  eax = ecx ; call 0x100bcb70   ; attackable count of the site
100f8a82  esi = (int16)bx               ; divisor
100f8a8a  idiv esi
100f8a8c  if quotient < 2 -> 2
100f8aae  if quotient > 6 -> 6
```

`0x100BCB70` counts elements passing `0x100BCB44` - the *loose* predicate
(`[+0x14] < 4 && [+5] > 50 && [+6] > 0 && kind not FF/FE`), not the strict
three-test count `0xF870C` computes, so A175's numbers are not the input here.

**The argument convention, read from the callee's frame.** `0xF96F0` pushes three
registers and reserves `0x28` bytes, so its own first stack argument is at
`[esp+0x38]`, and it reads it as a *kind*:

```
100f96f2  push ebp
100f96f3  sub  esp,0x28
100f9712  mov  ah,[esp+0x38]        ; arg1 = element kind
100f9720  cmp  ah,0x15              ; 0x15 -> the CAPTURE branch
```

`ebp` is **never written** inside the function - it is only read, at `0xF9A66`
and four other sites (`mov ebx,ebp`). That makes `ebp` a fifth, register-carried
argument: Watcom's convention passes `eax/edx/ebx/ecx` and leaves `ebp` for the
caller. So the divisor reaches the ship rule through `ebp`, not through the
stack.

The caller at `0xBCC78` sets it one instruction earlier:

```
100bcc74  mov ebp,[esp+0x40]        ; divisor
100bcc78  call 0x100f96f0
```

and that function starts at `0xBCBCC` (`push esi; push edi; push ebp;
sub esp,0x24`, i.e. `0x30` of frame), so `[esp+0x40]` is its **fourth stack
argument**. The divisor is therefore that argument - what the AI strike builder
is handed, not a value computed inside the ship rule.

**The divisor is per target, and the packages loop over it.** The single caller
of `0xBCBCC` is `0xBCDB5`, inside a loop whose bound comes from another call:

```
100bcd7c  call 0x100ba5e0            ; number of packages for this target
100bcd89  if (count <= 0) done
100bcd8e  loop:
100bcdae  push ebp                    ; arg4 = the divisor, unchanged each pass
100bcdb5  call 0x100bcbcc             ; build one package
100bcdc9  if (++i < count) loop
```

So the divisor does not depend on the package index; it is a per-target
constant. That is consistent with Vaernes 4/4/4 and Rygge 6/6/6, and it means
Kristiansand's 6-then-2 must come from the *count* side of the rule - the
attackable tally shrinking as the first package consumes elements - not from the
divisor.

**The class-2 branch was still never reached.** Breaking at `0xF8E03`, the
dispatcher's role-2 block, during a generation produced six hits, every one with
`class = 3`, `dl` in {1,2} and `bx = 0`. Class 3 jumps straight to `mov eax,2`
in the table and returns without touching `ecx` or dividing, which is why the
site pointer read as 0 and no site could be inspected. Reaching the computed
branch needs a hit with `class = 2`; the six observed hits show the sample was
too narrow, not that class 2 is unreachable.

What this changes: the strike size is a *lookup on a target class byte* with one
computed branch, not `clamp(elements.size(), 2, 6)`. Our generator has neither
the class byte nor the divisor, which is why Orland flies 4-ship strikes where
the capture flies 2 and Bodo 2 where the capture flies 4 (A174).

### A177. The strike size is a per-target class code, not a count - the computed branch is not used for these targets

Breaking on `0x100BCB70` (site in EAX, loose attackable count as the return)
during a generation gives the counts directly. Twenty distinct sites, with the
element count at `+0x2A` and the loose count:

| site | elements | loose | | site | elements | loose |
|---|---:|---:|---|---|---:|---:|
| 0x017F6088 | 31 | 15 | | 0x01812008 | 15 | 10 |
| 0x017F6660 | 32 | 12 | | 0x01812180 | 15 | 10 |
| 0x017F6968 | 30 | 14 | | 0x018128D8 | 23 | 18 |
| 0x017F6EA8 | 29 | 11 | | 0x01812D40 | 19 | 17 |
| 0x017F7170 | 30 | 14 | | 0x01813030 | 19 | 16 |
| 0x017F7458 ... 0x017F9A30 | 30 | 14 | | | | |

The airfield sites are therefore **30 elements with a loose count of 14** -
fourteen of them, all identical. Their captured strike sizes are not identical:

```
Bodo 4    Kristiansand 6    Molde 4
```

Same element count, same loose count, three different sizes. So
`clamp(loose / divisor, 2, 6)` cannot produce them, which also refutes the
"divisor = number of packages" hypothesis with data rather than by argument.

The class table explains it instead. `0xF8A48` only *computes* for class 2; every
other class returns a constant:

```
class 2                     -> clamp(loose/bx, 2, 6)
class 0x00 0x01 0x03 0x04 0x05 -> 2
class 0x06 0x07 0x08           -> 1
class 0x09 0x0A                -> 0
class 0x0B                     -> 4
dl == 2 or dl == 0x19          -> 6   (overrides the class)
```

Four and six are only reachable as `class 0x0B` and `dl in {2,0x19}`, and two as
`class in {0,1,3,4,5}`. So the captured 2/4/6 are three *class codes*, not three
counts:

| target | capture | implied selector |
|---|---:|---|
| Orland | 2 | class 0/1/3/4/5 |
| Vaernes, Bodo, Molde | 4 | class 0x0B |
| Rygge, Kristiansand | 6 | `dl` = 2 or 0x19 |

That is why every count-based model failed - including `clamp(elements.size(),
2, 6)` in our generator, the strict attackable count of A174 and the loose one
above. The input is a **per-target class byte**, and the `dl` byte that
overrides it to 6.

What is left: identify where the class and `dl` bytes come from for a target
(the site record fields), then the size is a three-way lookup we can implement.
They are not the element count, the element kinds, the loose count or the
advanceable count - all four are now measured against the same targets and none
distinguishes Bodo 4 from Kristiansand 6.

### A178. The six-stop ceiling is the site, not the instrument - and it rules out 0xF8E03 as the strike ship path

Three probes ended after six stops, which looked like a re-arm bug. It is not.
A persistent breakpoint (`once=false`) at `0x100BCB70` gives **103 stops in 40
seconds**, all at `0xBCB70`; the same persistent breakpoint at `0xF8E03` gives
**6 stops in 40 seconds**. So the earlier six-stop samples were *complete*, not
truncated, and `0xF8E03` is genuinely reached only six times in a generation.

All six hits are:

```
al 3   dl 1 or 2   bx 0   ecx 0
```

Class 3 jumps straight to `mov eax,2` in the table at `0xF8A18` and returns
without reading `ecx` or dividing, which is exactly what `bx = 0` and `ecx = 0`
show. So the role-2 dispatch block produces **six 2-ship flights per campaign**
and never runs the computed branch.

That is decisive against the assumption behind A176/A177's usefulness: the 4- and
6-ship strikes in the capture (Vaernes/Bodo/Molde 4, Rygge/Kristiansand 6) are
**not** produced through `0xF8E03`. The class table is real code, but it is the
ship source for six flights, not for the strike packages under investigation.

Consequence: the ship-size thread must move off `0xF8E03`/`0xF8A48` entirely and
onto the other three `0xF8DB8` call sites (`0xF9B24`, `0xF9BF4`, `0xF9DAC`) or a
different builder, and the `clamp(elements.size(), 2, 6)` in our generator is not
merely wrong-shaped but aimed at the wrong code.

Instrument note worth keeping: `break_exec(..., once=true)` re-armed after every
stop does bound the sample to a handful, so all future probes should use
`once=false` and count stops.

### A179. The other three call sites: role in al, a class code in dl, and bx varies within one class

Persistent breakpoints (`once=false`) on the three remaining `0xF8DB8` call
sites, one full generation, 78 stops:

```
0xF9DAC   74 stops   al in {0,1,3,6,7,8}   dl in {1,2,5,6,15,16,17,19}   bx 0..3
0xF9B24    3 stops   al 1   dl 6   bx 0
0xF9BF4    1 stop    al 0   dl 6   bx 0
```

`al` here is a **flight role** - 0 ESCORT, 1 WW, 3 INTERCEPT, 6 REFUEL, 7 AWACS,
8 JSTAR - taken from the request entry's `+9` byte, and `dl` is a small code in
1..19 that plausibly identifies the target class. Role 2 (STRIKE) does **not**
appear at any of the three, and `ecx` is 0 at every stop, so none of them is a
per-site call and none of them produces the strike flights.

Two of A176's claims are now refuted by this measurement:

* **`bx` is not a per-target constant.** At `0xF9DAC`, `al 3 / dl 2` occurs with
  `bx` 0, 1, 2 and 3, and `al 3 / dl 1` likewise. So whatever `bx` is, it varies
  within one class and one role.
* **The strike producer is not on the measured `0xF8DB8` call sites.** The only
  site that carries role 2 is `0xF9A68`, whose 120 stops all read `al 2, dl 10,
  bx 0, ecx 1` - and the class-3 `0xF8E03` block (A178) accounts for six 2-ship
  flights only.

So the 4- and 6-ship strike flights are built somewhere that has not been
sampled at all: either a `0xF96F0` loop that fills request entries without going
through `0xF8DB8`, or a different builder entirely. The ship-size thread should
stop sampling `0xF8DB8` call sites and instead trace where the request entry's
`+2`/`+3` bytes are written for the strike entries that end up as 4- and 6-ship
flights in `MISSION.CFG`.

### A180. The strike ship byte is written at 0xF9A70, and is 4 or 2 - never 6

A persistent breakpoint on the store `mov [edx+edi+3], al` at `0xF9A70` - the
instruction that writes the request entry's ship byte - gives 146 stops in 40
seconds, all at that address, all on role-2 (STRIKE) entries:

```
ships 4   role 2   entry  01 00 00 00 00 00 00 00 00 02    98 stops
ships 2   role 2   entry  01 00 00 00 00 00 00 00 00 02    48 stops
```

So this is the strike ship write, and it produces only **4 or 2**. Six never
appears, so the 6-ship strikes (Rygge, Kristiansand) are written by a different
path or a different role code.

Because the dispatcher leaves `al` untouched and `al` here is the entry's role
byte (2), the handler is entered with **class 2** - the one computed branch. The
`4` therefore is `clamp(loose / bx, 2, 6)` with `loose / bx` landing in 3..4, and
the `2` is the same expression landing at 2. With the airfield loose count
measured at 14 (A177), the two outcomes imply `bx` around 3..4 and `bx` >= 7
respectively - and `bx` is whatever the caller leaves in `ebp`, which the A176
frame work showed is not a plain per-target count.

What this settles: the strike size is *not* a class lookup returning 2/4/6, as
A177's table reading suggested for these targets. It is the computed branch, with
4 and 2 as its observed outputs, and 6 from elsewhere. What it does not settle:
which value `bx` takes per target, and where the 6 comes from.

### A181. The strike ship rule is 0xF8890: clamp(attackable/bx, 2, 4), which cannot return 6

Paired persistent breakpoints on the strike ship call (`0xF9A68`) and its store
(`0xF9A70`), 183 stops:

```
call   0xF9A68:  eax 2   edx 6   ecx 1   ebp 0     (92 times)
store  0xF9A70:  ships 4 (65)      ships 2 (26)
```

`0xF8DB8` reads the role from `bl` and leaves `al` as the class, and it moves
`ebx = ecx` before dispatching. With `ebp = 0`, `bl = 0` - so this call goes to
the **role-0 handler `0xF8890`**, which is the strike ship selector, and it
receives `bx` = the caller's `ecx` = **1**.

`0xF8890` is short and unambiguous:

```
100f8891  cmp dl,0x15 ; je -> return 4
100f8898  cmp dl,0x19 ; je -> return 4
100f889f  cmp dl,0x02 ; je -> return 4
100f88ad  cmp al,0x0b ; ja -> return 0
100f88b8  jmp cs:[eax*4+0xf8860]        ; class table
100f88c9  call 0x100bcb70               ; attackable count
100f88d9  idiv esi                      ; / bx
100f88db  if < 2 -> 2
100f88fd  if > 4 -> 4                   ; CAP IS 4, not 6
```

So **ships = clamp(attackable / bx, 2, 4)**, with `dl` in {2, 0x15, 0x19} giving 4
outright. Two consequences, both confirmed by the measured outputs:

* The cap is **4**. Six is *impossible* from this handler, which is why the
  0xF9A70 store only ever wrote 4 or 2. The 6-ship strikes (Rygge,
  Kristiansand) must come from another handler and another role.
* With `bx = 1`, the two observed outputs reduce to the attackable count itself:
  4 for the airfield sites (attackable 14, capped at 4) and 2 for sites whose
  attackable count is at most 2.

This is A125's original reading, now located and confirmed: `STRIKE =
clamp(attackable, 2, 4)`. Our generator's `clamp(elements.size(), 2, 6)` is wrong
on both the input and the cap.

**The blocking input is the attackable count**, which is a runtime tally over
element strength bytes (`[+5] > 50 && [+6] > 0 && kind not FF/FE`) that the
`.ssd` label record does not carry (A174). Implementing `clamp(attackable,2,4)`
therefore needs the element strength/counter model, not just the label list.

### A182. The element strength bytes are not statically present: the site array is built by the .ssd bytecode

A181's rule needs the runtime `attackable` tally. Whether it can be computed from
shipped data was tested directly and the answer is no.

The live element array for an airfield reads (probe, A177):

```
kind 56 56 30 56 30 56 44 56 52 56 ...   stride 0x15, count at site+0x2A,
                                          array at site+0x2C
```

Searches for that sequence as a literal record run:

| where | stride | result |
|---|---:|---|
| every extracted `.ssd` (40 models) | 0x15 | 0 hits |
| every extracted `.ssd` (40 models) | 0x14 | 0 hits |
| `DID.DAT`, `EF2000.DAT`, `DID1ST.DAT` | 0x15, 0x14, 10, 6 | 0 hits |
| `TARGPOS` label runs, as word kinds | 0x14 | no run matches |

So the site struct the generator reads (`+0x2A` count, `+0x2C` array) does not
exist as a literal range in any shipped file. It is produced at load time by the
`.ssd` bytecode interpreter, and the strength byte `[+5]`/`[+6]` and flag `[+0x14]`
are outputs of that interpreter, not fields of the `TARGPOS` record our parser
extracts (20 bytes: name, kind word at `+10`, x at `+12`, y at `+16`, z at `+18`).

Consequence: computing `attackable` requires modelling the `.ssd` element
construction - i.e. reverse-engineering part of the model bytecode - before the
ship rule of A181 can be applied. That is a substantially larger piece of work
than any single step taken so far, and it is independent of the still-unknown
support-presence predicate.

### A183. The builder at 0xBC464 produces CAP/INTC/AWACS only - not the strike packages

Breaking on `mov [edx+0x12], al` at `0xBC4D2` (EDX = the freshly calloc'd mission,
AL = its flight count) and dumping every collected record after the fact gives
the generator's own flight lists. 154 missions were built in the window:

```
kind distribution:  26 INTC   126 CAP   2 AWACS_PATROL     0 strikes
sample:             kind 2 (CAP)  side 3  n 1  2x t4/INTERCEPT
                    kind 2 (CAP)  side 1  n 1  2x t11/INTERCEPT
```

So `0xBC464` is the *patrol/intercept* mission builder. It never emits a
`AF_KILL` (kind 6), `INTERD` (10) or `SEAD` (7) record, which matches A179's
result that no measured `0xF8DB8` call site carries role 2, and it means the
strike package builder is a different function that has not yet been sampled.

The method is sound and now proven end to end: a persistent breakpoint on the
flight-count store, collect the mission pointers, dump `+0xa` kind, `+0x12`
count and the `0x7C`-stride flight array afterwards. The next capture needs to
run past the patrol phase (734 missions in the reference, of which only 154 are
these) before the strike records exist.

### A184. 0xF6AA8 is the sea-supply builder; the role-specific builders are separate, and the strike one is still unsampled

Following the same pattern as A183 on the next flight-count store,
`mov [edx+0x12], al` at `0xF6AA8` (count from `call 0xF6A1C`, then
`calloc(count, 0x7C)` with tag `0x191004`), 14 missions were built in a
110-second window - **all kind 14, SEA_SUPPLY**, none of kind 6/7/10.

So the count-store sites are one builder per mission kind family:

| site | builder | missions seen |
|---|---|---:|
| `0xBC4D2` | CAP / INTC / AWACS_PATROL (A183) | 154 |
| `0xF6AA8` | SEA_SUPPLY | 14 |

The 14 matches the reference capture's SEA_SUPPLY count exactly, which confirms
the identification. The strike builder is a third function and remains
unsampled; the remaining count-store candidate in this family is `0xBF2DB`,
which writes `[ecx+0x12]` from the global byte `0x1A31F5` and then allocates
`0x7C`-stride records with tag `0x18C9F8` - a different shape from the two
confirmed builders, so it is the next thing to try.

Nothing in this changes the composition: 19/28 packages and 25/28 members, with
the support-presence predicate still unidentified.

### A185. 0xBF2DB is a real mission builder that never runs during a generation

`0xBF250` is a mission builder of the same family: it allocates the `0x1b`-entry
record, sets `+0x9 = 0`, `+0xa` = the global byte `0x1A31B4` (the mission kind),
`+0xb/+0xc/+0xd = 0`, reads `+0xe` from `[0x1A31CA]+9`, writes `+0x12` = the
global byte `0x1A31F5` (flight count), allocates `count * 0x7C` with tag
`0x18C9F8` into `+0x13`, and then fills each flight from *parallel global arrays*:

```
100bf315  al = byte [edx+0x1A3485]      ; aircraft type
100bf31b  mov [ecx], al                 ; flight +0
```

So the composition is read out of globals rather than computed per mission - the
shape one would expect for the AI strike packages.

**But it never executes during a generation.** A persistent breakpoint on its
count store at `0xBF2DB` produced **0 hits in 110 seconds** across a full
generation, while the same method caught 154 patrol missions (A183) and 14
sea-supply missions (A184) in the same window.

So this is the third builder found by shape and excluded by execution (after
`0xBCE7C`, A165): it is reached on some other path - most likely mission *load*
or a mission-kind phase not present at turn zero - not by the campaign
generation that produces the capture.

The strike package builder therefore remains unsampled after three attempts, and
with it the support-presence predicate. Composition stays at 19/28 packages and
25/28 members.

### A186. The mission record carries its base and id, so the captured composition can be paired with stock

The arena dump (A185's method, fixed) gives 31 strike records with readable
flight arrays. Decoding the record header from the same dump fills in two fields
that were not previously identified:

```
+0x0a  kind        (6 AF_KILL, 10 INTERD, 7 SEAD)
+0x0b  side        (0 NATO, 1 RUSSIAN)
+0x0e  base        word - 2 for the Rygge group, 5 for the Molde group
+0x10  mission id  word - 714..722 consecutive, matching MISSION.CFG's ids
+0x12  flight count
+0x13  flight array
```

So the generator's own composition can be paired with the per-base ledger for the
same run, which is what the support rule needs. In this run:

| id | base | flights |
|---|---:|---|
| 714 | 2 | `4 EFA STRIKE  2 EFA WW` |
| 715 | 2 | `4 EFA STRIKE  2 EFA WW  4 EFA ESCORT` |
| 716 | 2 | `4 EFA STRIKE  2 EFA WW` |
| 717 | 2 | `2 TORNADO STRIKE  2 TORNADO WW` |
| 718 | 2 | `2 TORNADO STRIKE  2 TORNADO WW` |
| 719 | 2 | `2 TORNADO STRIKE` |
| 720 | 5 | `4 EFA STRIKE  2 EFA WW  4 EFA ESCORT` |
| 721 | 5 | `4 HARRIER STRIKE  2 EFA WW  2 F22 ESCORT` |
| 722 | 5 | `4 HARRIER STRIKE  2 HARRIER WW` |

Two things are immediately visible and match the capture's shape:

* The weasel and escort fly on types the strike did not use (`4 HARRIER STRIKE`
  with `2 EFA WW` and `2 F22 ESCORT`), so their type is chosen independently -
  A167's reading, now confirmed from the generator's own record.
* The escort appears on a *subset* within a base group: on base 2 only one of six
  packages carries one, on base 5 two of three. In the reference capture the same
  two bases give one of six and two of three. So the presence rule is per-base and
  positional, and the `serial % 4 == 3` in our generator is at best an
  approximation of it.

Deriving the exact rule from the pairing (base stock before each package vs the
flights it received) is now analysis over data in hand rather than another probe.

### A187. The stock pairing, and the three support rules it does support

Walking the reference capture's allocation trace in mission-id order, with the
remaining stock immediately before each package, gives the pairing the support
rule needs:

```
base 2 (EFA 38, TORNADO 10)
  id706  before EFA 22          -> 4 EFA STRIKE 2 EFA WW
  id707  before EFA 16          -> 4 EFA STRIKE 2 EFA WW
  id708  before EFA 10          -> 4 EFA STRIKE 2 EFA WW 4 EFA ESCORT
  id709  before TORNADO 10      -> 2 TORNADO STRIKE 2 TORNADO WW
  id710  before TORNADO 6       -> 2 TORNADO STRIKE 2 TORNADO WW
  id711  before TORNADO 2       -> 2 TORNADO STRIKE

base 5 (EFA 12, F22 12, HARRIER 12)
  id712  before EFA 12          -> 4 EFA STRIKE 4 EFA ESCORT
  id713  before EFA 4           -> 4 EFA STRIKE 2 F22 ESCORT
  id714  before HARRIER 12      -> 4 HARRIER STRIKE
  (then the base's fixed missions take 10 of the 12 F22: INTC 2, CAP 2+2,
   refueller escort 4)
```

Three rules follow, and they hold on this pairing:

1. **The support type is independent of the strike's type.** `id713` strikes on
   EFA and escorts on F22; in the captured generator dump (A186) a HARRIER
   strike flew an EFA weasel and an F22 escort. Confirms A167.
2. **The escort's size is capped by what the base's later fixed missions need.**
   `id713`'s escort is 2, not 4, because the base's remaining F22s are already
   spoken for: 2 INTC + 2 + 2 CAP + 4 refueller escort = 10 of 12, leaving 2. Our
   generator computes the escort from current stock only, which is why it flies
   4 there where the capture flies 2.
3. **The primary support is a weasel at some targets and an escort at others.**
   Vaernes and Orland fly weasels (`id706`-`id710`); Bodo flies escorts instead
   (`id712`, `id713`) with no weasel at all. That is the campaign-state-dependent
   choice A173 showed is not the attack pattern and A164 showed is not target
   geometry; it is still unpredicted.

What is **not** derived: the exact condition for the *extra* escort on a
weasel-target package. `id708` carries one and `id706`/`id707` do not, but the
obvious thresholds do not generalise: "the package exhausts its type" holds for
`id708` (10 of 10) and fails for `id712` (8 of 12); "remaining after strike+WW is
under N" fits `id708` at N = 6 but not `id712`; and availability alone never
distinguishes them.

So one of the three rules (2) is implementable now, rule (1) already matches in
part, and rule (3) plus the extra-escort condition remain open, which is why no
patch was written this turn.

### A188. Airframes are allocated per base in an interleaved order, not grouped by role

A187 left one puzzle: why `id713`'s escort is 2 and `id714` has none, when the
base holds 12 F22. Reading the capture's allocation trace in *file* order (which
is allocation order) answers it - the order is per base and interleaved:

```
base 2:  INTC 508, CAP 546..549, REFUELLER 696, REFUELLER_KILL 703,
         then AF_KILL 706 707 708 709 710 711

base 5:  AF_KILL 712, 713,
         INTC 511, CAP 558, 559, REFUELLER 698,
         AF_KILL 714,
         INTERD 716, 720
```

So at base 5 the first two strikes draw **before** that base's interceptors,
CAPs and refueller, the third draws after them, and the interdiction packages
draw last. That is not a reservation model at all: the escort at `id713` takes 2
F22 because the allocator simply moves on to 712, 713 first and the later fixed
missions then take the other 10.

Base 2 has the opposite order (all fixed missions first, then all six strikes),
which is why the weasel-target packages there see 22 EFA before the first strike.

Two consequences, and they matter more than the escort cap itself:

**Retracted in the same turn.** The order above is the *aircraft roster* order,
not an allocation order: the `MOB PL` rows are written per airframe, with the
roster index (`fields[0]`) ascending throughout (720..768 at base 5), and each
row carries the mission that airframe was given. Takeoff order does not match it
either (checked against the `TIMESLOT ... TAKE_OFF` rows: base 2's time order is
546, 548, 696, 703, 709, 706, 547, 549, 708, 707, 710, 711 - not the file
order). So "interleaved allocation" was an artefact of reading the roster as a
schedule, and A188's ordering claim is withdrawn.

What the roster does show is A187's rule 2 in its true form - the **tail of each
type block** is where support flights are drawn from:

```
base 5 roster, F22 block (idx 732..743, 12 airframes):
   732 733 -> INTC 511     734 735 -> CAP 558
   736 737 -> CAP 559      738..741 -> REFUELLER 698
   742 743 -> AF_KILL 713  ESCORT      <- the 2 that remain
```

So the fixed missions take the front of the block and the escort takes whatever
is left - which is a reserve after all, just expressed in roster order. At
`id713` that is 12 - 10 = 2, exactly the captured escort size.

### A189. The weasel-vs-escort choice is per-run, not per-target: same scenario and state, different outcome

Comparing the captured generator dump (A186, 31 packages, base at `+0x0e`) with
the reference capture on the same base:

| run | base 5 (Bodo) packages |
|---|---|
| reference capture | `4 EFA STRIKE 4 EFA ESCORT` / `4 EFA STRIKE 2 F22 ESCORT` / `4 HARRIER STRIKE` - **no weasel at all** |
| captured generator run | `4 EFA STRIKE 2 EFA WW 4 EFA ESCORT` / `4 HARRIER STRIKE 2 EFA WW 2 F22 ESCORT` / `4 HARRIER STRIKE 2 HARRIER WW` - **weasel on all three** |

Both runs use the same `CONFLICT.CG` and the same restored `CAMPAIGN.CG` as
prior state; they differ only in the clock-derived seed. Yet Bodo flies no
weasels in one and weasels on every package in the other.

Two consequences:

* **No static predicate can be the input.** Target geometry (A164), attack
  pattern (A173, which is an output), air-defence density (A164) and the config
  template (A172) were each tested against a single run; with two runs on the
  same state giving opposite answers, the varying term has to be the per-run
  random stream, not the world.
* **It is still bounded**: the total EFA consumed at base 5 is 12 in both runs
  (8+4 vs 10+2), so the choice redistributes the same ledger - which is why the
  composition differs while the stock closure holds.

So the missing input is a draw, not a field. Reproducing it means finding where
that draw is taken relative to the ones our generator already matches (it lands
19 of 28 packages exactly, so the stream is aligned for most decisions), which
is a bounded question with a measurable answer rather than an open search.

### A190. The batch instrument already exists: trace.start/read gives 2000 samples per round trip

The breakpoint probes kept stalling because each stop costs an API round trip,
so a site that fires thousands of times cannot be sampled. The fork already
carries the facility that solves this, and it works:

```
trace.start {detail: "csip", instruction_count: 2000}  -> active true
trace.read  {cursor: null, limit: 2000}                -> events: 2000
trace.stop
```

Each event carries the segmented address and the registers that changed:

```
{"address": {"offset": "0x000E73B1", "segment": "0x002B", "space": "segmented"},
 "instruction": "0x002B:0x000E73B1",
 "register_changes": {"cs": "0x002B", "ds": "0x0033", "eax": "0xE003D9E0", ...}}
```

So one request returns 2000 instruction samples instead of one stop, and the run
self-stops when the buffer fills. Two limits to remember: `trace.read` requires
`cursor` and a positive `limit`, and `register_changes` reports deltas rather
than a full snapshot, so stack arguments still have to be recovered separately
(the `esp` at the hit plus a memory read while stopped).

This is the instrument the recent probes needed - it should be the default for
any site that fires more than a handful of times, and it is the reason the
allocator filter (A189 follow-up) could not be sampled: 233 stops in 75 seconds
was the channel, not the game.

### A191. Tracing from inside the generation names every builder that allocates

Starting the 200k-event trace *after* breaking at `0xBC4D2` (A190's gap) makes
the window cover the generation. Deleting that breakpoint first is required, or
the target stops on the next mission and the trace never advances. The addresses
that immediately precede a sample at the allocator `0xCA930` are then the call
sites, i.e. the builders:

```
0xBC48C  x6     0xBCF9? no: 0xBC6F9 x7      0xBC721 x7
0xBC4F1  x7     0xF9154 x1                  0xF94C5 x5
0xF9D20  x6     0xF9D5C x6                  0xB3146 x7
0xBB877  x6     0xBB892 x6
```

`0xBC48C` and `0xBC4F1` are the patrol builder's mission record and flight array
(A183), which validates the method; the rest are builders that have not been
identified before, and three of them sit in the `0xF9xxx` region that A179 found
carrying flight roles.

`0xF9D0C` is the function behind the two `0xF9Dxx` sites. It allocates a
**10-byte** record (tag `0x1912CC`), stores the role at `+1`, and fills `+2`,
`+3` and `+5` with the result of `0xF9C70(role)`:

```
100f9d2c  mov [eax+1], bl          ; role
100f9d33  mov [edx], al            ; kind
100f9d39  call 0x100f9c70          ; role -> 1, 2 or 3
100f9d3e  mov [edx+5], al
100f9d43  mov [edx+2], al
100f9d46  mov bl, al
100f9d48  mov [edx+3], al
```

and `0xF9C70` is a small role table returning **1, 2 or 3** - not the 2/4/6 ship
counts, so this record is a flight-count/kind record rather than the ship entry
A125 described.

So the builder list is now concrete and short, and the next step is one break at
each of `0xBC6F9`, `0xBC721`, `0xF94C5`, `0xF9D20`, `0xF9D5C` to read the mission
record each fills (`kind +0x0a`, `base +0x0e`, `id +0x10`, `count +0x12`,
`flights +0x13`) - the same header the arena scan reads from the finished heap.

### A192. Reading the previous allocation at each site identifies 0xBC6F9 as a mission builder - but not the strike one

At `call+5` the block is calloc'd and empty (A191's follow-up failed for that
reason). Reading instead the block allocated at the *same site's previous hit*
needs no knowledge of any return address: the record is finished by then. With
that trick the site `0xBC6F9` yields finished records with the mission header

```
[0x0a] kind    11, 1, 5, 16, 14, 12, 19, 3, 9, 8, 17, 13, 15, 7, 2 ...
[0x0e] base    12, 8, 3, 18, 3, 17, 12, 11, 7, 8, 17, 11, 2, 12
[0x10] id      0..4
[0x12] count   1..4
```

So `0xBC6F9` is a mission builder, and its output is well-formed. But the kinds
it emits are 1, 2, 3, 5, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 19 - **never 6
(AF_KILL) and never 10 (INTERD)**, and the ids are 0..4 rather than the 500-700
range of the real missions. It is therefore a different structure - most likely
the per-base queue of mission *types* to be filled later - not the strike
package builder.

The same trick on the other sites found nothing mission-shaped: `0xBC726` reads
a name string ("ADDER0"), `0xF94CA` a 166-byte block, `0xF9D25` and `0xF9D61`
the 10-byte request records of A191.

So the strike builder is still not identified, and the composition rule with it.
Composition stays 19/28 packages and 25/28 members.

### A193. The allocator size table, and the flight appender at 0xB30xx

With the generation verified as running (a one-shot `0xBC4D2` hit before
sampling), logging every distinct allocation size and caller at `0xCA930` gives:

| size | tag | caller |
|---:|---|---|
| **27** | `0x18c914` | `0xBC491` - the patrol builder's mission record |
| 124, 248 | `0x18c92c` | `0xBC4F6` - its 0x7C flight arrays |
| 22, 44, 88 | `0x18c948` | `0xBC6FE` - the queue records of A192 |
| 2, 4, 8 | `0x18c97c` | `0xBC726` |
| **25** | `0x18c55c` | `0xB314B` |
| 200 | `0x18c648` / `0x18c5e0` | `0xB595D` / `0xB44B9` |
| 1, 2 | `0x18c8bc` / `0x18c8dc` | `0xBB87C` / `0xBB897` |
| 8 | `0x1911a8` etc. | `0xF94CA`, `0xF9159`, `0xF93C8`, `0xF9428` |
| 10, 20 | `0x1912cc` / `0x1912e8` | `0xF9D25`, `0xF9D61` |

**Only one site allocates 27-byte mission records**, `0xBC491` - the patrol
builder. So the strike missions are not built as 27-byte blocks through this
allocator, which is why no strike builder appeared among the earlier candidates.

The 25-byte allocation at `0xB314B` turns out to belong to the **flight
appender**, not a mission builder:

```
100b311c  imul edx,edx,0x7c          ; flight index * 0x7C
100b311f  mov  eax,[ebx+0x13]        ; the mission's flight array
100b3122  mov  word [edx+eax+0x1c],1
100b312e  mov  word [edx+eax+0x1a],0
100b313f  mov  word [edx+eax+0x1e],0
100b3146  call 0x100ca930            ; 25-byte sub-record
100b314e  mov  [edx+edi+0x20],eax
100b3159  mov  eax,[ecx+0x11] ; mov [edi],eax
100b3165  mov  edi,[ecx+0x15] ; mov [eax+0x4],edi
100b3172  mov  di,[ecx+0x1d]  ; mov [eax+0x8],di
100b3181  mov  di,[ecx+0x1f]  ; mov [eax+0xa],di
```

`ebx` is the mission (`+0x13` array, `+0x12` count), so this is the code that
appends a flight to a mission, and `0xB3036` - the function that picks the attack
pattern from the role (A173) - is called from the same block. This is therefore
the **flight appender**, and its inputs are the per-flight source record at
`ecx` (`+0x11`, `+0x15`, `+0x1d`, `+0x1f`), which is where the role and ships for
each flight come from.

So the search narrows from "which builder" to "what fills the per-flight source
record at `ecx`". That record is a different structure from the 27-byte mission
record, and reading its producer is the next step.

### A194. The appender's source record carries coordinates, not role or ships

Breaking at the flight appender's allocation (`0xB3146`) with the generation
verified, EBX is the mission and ECX the per-flight source record. Twenty-six
appends were captured before the round-trip budget ran out, all INTC missions,
each with its source record's fields:

```
mission id 521 kind 1 base 1  :: +11 80  +15 25   +1d 0 +1f 0
mission id 522 kind 1 base 2  :: +11 118 +15 42   +1d 0 +1f 0
mission id 523 kind 1 base 3  :: +11 118 +15 67   +1d 0 +1f 0
mission id 524 kind 1 base 4  :: +11 45  +15 85   +1d 0 +1f 0
mission id 525 kind 1 base 5  :: +11 66  +15 134  +1d 0 +1f 0
mission id 526 kind 1 base 6  :: +11 121 +15 154  +1d 0 +1f 0
```

`+0x11`/`+0x15` are exactly the base coordinates of each airfield
(Kristiansand 80,25; Rygge 118,42; Gardemoen 118,67; Bergen 45,85; Molde 66,134;
Vaernes 121,154), so the values the appender copies into the 25-byte flight
sub-record are **positions, not roles or ships**. A193's reading that "the role
and ships come from that record" is therefore wrong: the sub-record is the
flight's route/position block.

So the appender is not where the composition is decided either. The role byte
(`+2`) and ship byte (`+1`) of the `0x7C` flight record are written by the
caller of the appender, which is the frame one level above `0xB30xx` - and that
frame is still unread.

Composition stays 19/28 packages and 25/28 members.

### A195. Data-following finds the role/ship writer: 0xBF30C copies from global tables filled in 0x4A3xx-0x4F2xx

Prompted by the hackme analogy (plant a known string, find it in memory,
breakpoint who touches it), the premise was checked first: target names *are*
findable in emulator memory, both statically (`Vaernes` at image offset
`0x17DAA4`, `Rygge` at `0x186194`) and as heap copies in the generation arena
dump (6 hits each for Vaernes/Rygge/Orland/Molde). One honest limitation: the
agent only offers *write* watchpoints (`memory_change`), so the literal
read-breakpoint move is unavailable; the adaptation is to watch the
decision's *write* instead.

Applied to the flight record (`+1` ships, `+2` role, stride `0x7C`): scanning all
106 `imul reg,0x7C` sites for a following store to `+1`/`+2` gives **exactly one
hit in the whole image**, at `0xBF30C`:

```
+0 type   = byte [edx + 0x1A3485]
+1 ships  = byte [edx + 0x1A31F6]
+2 role   = byte [edx + 0x1A3471]
count     = byte [0x1A31F5]        kind = byte [0x1A31B4]
```

The flight record is *copied* from precomputed global tables indexed by flight
position - so the support decision is whatever fills `0x1A3471` (roles),
`0x1A31F6` (ships), `0x1A3485` (types). Scanning for stores to those addresses
names the fillers, all in `0x4A3xx-0x4F2xx`:

```
ships: 0x4A316, 0x4EE52, 0x4EF50-5A, 0x4F2DA ...
role:  0x4EE9F, 0x4EFAE, 0x4EFB8, 0x4EFC9, 0x4EFD1 ...
type:  0x4EEBB ...
```

The filler at `0x4EE6C` loops per-aircraft records (flag arrays at `0x1A31D0` /
`0x1A31E0`), stores `role = pass value` into `0x1A3471`, the type byte into
`0x1A3485`, and increments the position's ship count, with outer passes
`[esp] = 1..4`. A rewrite pass at `0x4EF8E` (`bl=1, dh=2, cx=4`) then normalizes
four entries: role 1 stays 1 (WW), role 2 becomes 0, roles 3/4 become 2 or 0x0B
by flag `[0x1A31B6]`.

Still to map: what the `0x1A31D0/0x1A31E0/0x1A31FB/0x1A3204` arrays are
(per-aircraft ledger vs per-target elements), the `[esp-2]` base and `[esp+8]`
inputs, and which mission kind this function serves. No emulator needed for
that - one more static session.

### A196. The composition pipeline, end to end - and the one mapping left

Following the hackme technique through (A195) now yields the complete pipeline.
Per-slot arrays (indexed by aircraft/type slot, count at `0x1A31F1`):

| array | content | initialized |
|---|---|---|
| `0x1A31FB` | aircraft type per slot (roster order: 1,2,3,4,5,18,7,6,16,17 = F14,F15,F16,F18,F22,TORNADO,HARRIER,JAS39,F117A,F111R) | `0x4F7D4`+ immediates |
| `0x1A31D0` | class per slot (0..4) | `0x4E080` (class 3, capped at 4), `0x4B86B`, `0x4E178`, `0x4E245` |
| `0x1A31E0` | selected flag (0/1) | `0x4EE2D` clears; `0x4F2F4`+ set |

Stages, in order:

1. **Classify** (`0x4E080` region): each slot gets class 0..4. Class 3 is
   assigned with a cap of 4 total and takes digit-parsed inputs; other classes
   at the sites above.
2. **Select** (`0x4F2E8`): the *first* slot of each class 1..4 gets
   `flagE0 = 1` (latches `[esp]`, `[esp+4]`, `bh`, `cl` enforce first-only);
   `0x1A31F4` counts the selected.
3. **Compose** (`0x4EE6C`): for selected slots matching the mission selector,
   store `role = pass value` into `0x1A3471`, the slot's type into `0x1A3485`,
   increment the position's ship count; outer passes `[esp] = 1..4`.
4. **Normalize** (`0x4EF8E`, `bl=1, dh=2, cx=4`): role 1 stays 1 (WW), role 2
   becomes 0, roles 3/4 become 2 or `0x0B` by flag `[0x1A31B6]`.
5. **Copy** (`0xBF30C`): tables into the mission's `0x7C` flight records.

So the WW-vs-ESCORT predicate is the class assignment in stage 1 plus the
rewrite in stage 4. What remains is the *criterion* per class: which slots get
1 vs 2 vs 3 vs 4, i.e. the reads around the `0x4E178`/`0x4E245`/`0x4B86B`
stores. That is one more static slice - the inputs are digit text and ledger
fields, both readable in the same dumps.

### A197. Graphing the neighborhood: four parallel class-blocks under a handler table

Following the IDA-graph suggestion, the neighborhood of the validation routine
was mapped by callers/callees instead of guessing the next address:

* The inline sites (`0x4EE6C`, `0x4EF8E`, `0x4F2E8`, `0xBF30C`, `0xB3036`,
  `0xB3146`) have **zero direct callers** - they are fall-through code inside
  larger functions, which is why breakpoint-hunting them kept missing.
* The shared triple (`0x4E3CC`, `0x4E484`, `0x4E370`) has clustered callers at
  `0x4E10D`, `0x4E1CD`, `0x4E29A`, `0x4E359` - always the same triple in
  sequence. Those four blocks are **structurally identical**, differing only in
  the class constant (3, 4, and two more): one block per class value 1..4. Each
  does clear-if-set / count-and-cap-at-4 / set-class, then the triple call.
* Each block entry parses **ASCII digits** (`[eax+0x42]-'0'`, `[eax+0x43]`
  digit check) - the class inputs are text fields of a record, same family as
  the `cfg_read` text parsing.
* The four blocks are dispatched through a **handler table at `0x129E20`**:
  8-byte `(code, data)` pairs (`0x4D838`, `0x4D8D0`, `0x4D8FC`, `0x4E064`,
  `0x4E124`, `0x4E1E4`, `0x4E2B0`, `0x4E640`, ...) each paired with a data
  pointer at `0x187xxx`. No direct constant points at the table, so dispatch is
  computed (`table[i*8]`), not a direct call.
* Ramification outward, as predicted: the triple is also called from `0x4A871`,
  `0x4B890`, `0x4E633` - other program areas share these helpers.

So the "validation routine" is a 4-way classifier fed by text fields and
dispatched by table. What remains is the record layout at `+0x42`/`+0x43` and
which records flow through the table - one more static slice, no emulator.

### A198. Program map drawn: overview, pipeline, ramifications

Per the agreed method (hackme to locate, graph to expand, map to build from),
the composition subsystem is now mapped in three text schematics under
`DiD/re/out/evidence/program-map/`:

* `map-overview.txt` - whole subsystem centered on the pipeline, with inputs,
  the ship-rule side branch, the pattern/appender/writer downstream, the five
  open questions O1..O5, and the refuted-paths list.
* `map-composition.txt` - stage-by-stage expansion (arrays, classifier,
  selector, composer, normalizer, copier) with addresses and table values.
* `map-ramifications.txt` - caller/callee tables, sibling subsystems sharing
  the helpers, known builders by kind, and the build-from-map checklist
  M1..M5 in dependency order.

Every address and table value in the maps was re-verified against the image
this turn (handler table entries, jump-table cases, triple call sites,
role table strings, pattern records). The maps are the specification M3 will
be implemented from once O1/O2 resolve.

### A199. M1: slot index decoded, but the dispatch context is multiplayer UI

M1 asked for the `+0x42`/`+0x43` record layout and which records reach the
handler table. Results:

* The field is a 1-2 digit slot number as text: single digit 0-9, or `1` followed
  by a digit meaning 10-19 (`char2 - 0x26`). The four blocks bind classes in
  table order 3, 4, 1, 2 (block @0x4E060->3, @0x4E120->4, @0x4E1E0->1,
  @0x4E2B0->2), and four sibling digit-sites exist at `0x4F528`+.
* But the handler table's data side (`0x187460`+) is a MULTIPLAYER menu
  callback table (`mpMission1Click`..`mpFlyMission`). So the dispatch path as
  found serves the multiplayer UI - the four classes are very likely the four
  multiplayer mission slots, and the cap-at-4 fits that exactly.
* Consequence: the compose/normalize/copy pipeline (A195/A196) may be shared
  code or multiplayer-only; its generation-path attribution is now open, not
  established. The "never runs in generation" exclusions of `0xBF2DB`/`0xBCE7C`
  are equally suspect, because several of those runs never started a generation
  at all (blind keys, no start check).
* Next: re-probe `0xBF2DB` and `0xBCE7C` with the verified generation-start
  check (arm `0xBC4D2`, wait for the hit, as in A191/A193), and find which
  builder on the generation path fills the composition tables - the per-kind
  builder family is still missing its strike member (A183/A184 found patrol
  and sea-supply only).

### A201. The strike builder is the 0xBC4D2 path itself - A183's label was too narrow

Extending A183's capture window (60 s -> 260 s, stop at 500 missions) at the
flight-count store `0xBC4D2` catches kind 6/7/10 records live, with full flight
lists as the generator built them:

```
AF_KILL side 0 n 2  4x t0/STRIKE 2x t0/WW
AF_KILL side 0 n 3  4x t0/STRIKE 2x t0/WW 4x t0/ESCORT
AF_KILL side 0 n 2  2x t18/STRIKE 2x t18/WW
AF_KILL side 1 n 3  6x t11/STRIKE 4x t11/WW 4x t11/ESCORT
AF_KILL side 1 n 3  6x t21/STRIKE 2x t11/WW 1x t21/ESCORT
INTERD  side 0 n 2  4x t0/STRIKE 2x t0/SEAD_STRIKE
SEAD    side 1 n 3  6x t11/STRIKE 4x t11/SEAD_STRIKE 4x t11/ESCORT
```

So the "patrol builder" of A183 builds strike packages too - it is the general
mission builder (or its family), and the earlier 154-mission cutoff was just the
short window. The 0xBF2DB exclusion stands separately (verified no-fire with
confirmed generation).

The run was harvested (`campaign-captures/20261128-214514`, 740 missions):
same 14 AF_KILL packages on the same targets as the reference; 12 of 14 strike
flights identical across the two runs, the 2 differences both Orland strike
sizes. That qualifies A189: the composition is largely deterministic given
state, with small per-run variation - not a coin flip per package.

Next: read one frame up from `0xBC4D2` (stack-window code-offset scan, proven
in the serializer probe) at a strike hit, to name the caller that chooses
WW vs ESCORT; the mission record (EDX) and its inputs are all present there.

### A202. One frame up: the WW-vs-ESCORT caller chain, named

Breaking at the mission count store `0xBC4D2` and dumping the 256-byte stack
window at kind-6/7/10 hits gives a stable caller chain (14 strike frames,
verified return addresses - each preceded by `E8`):

```
0xBC464 (mission builder: EDX = fresh record, kind/base/id set)
  <- 0xBCD32 via call 0xBCD2D  (per-package loop: push x8 args, call builder)
  <- 0xBCDBA via call 0xBCBCC  (per-mission loop, EDX = mission id)
  <- 0xBA7AE via call 0xBCD6C  (8 stack args + ebp/esi/edi)
  <- 0xAF788 via call 0xBA620  (area walk: pushes 0x135408..0x135438 tables)
```

Two details locate the decision precisely:

* `0xBA7AE` (the first instruction after `call 0xBCD6C`) is
  `cmp WORD PTR [esp+4], 0x2` with a `jne` split - a constant-2 test on the
  caller's second stack argument, exactly the shape of a WW-vs-ESCORT (or
  pass-selector) branch, one frame above the package loop.
* `0xAF783: call 0xBA620` passes the full mission/area table block
  (`0x135408`, `0x13540C`, `0x135410`, `0x135414`, `0x135420`, `0x135428`,
  `0x135430`, `0x135438`) - the area walk of A163, now with its callee named.

Next: break at `0xBA7AE`, read `[esp+4]` and the eight args handed to `0xBCD6C`
per strike mission, and correlate with the WW-vs-ESCORT outcome in the
reference and the harvested live run. That is one run, one site, known
registers - the decision frame this goal has chased since A162.

### A203. Logger v2 + 0xBA7AE fires once: it is setup, not the per-package branch

Extended the guest logger (fork `fb991fc`) to capture all registers plus 32
bytes at `ds:[ecx]`. Single-site run at `0xBA7AE` produced exactly ONE line:

```
eax=001302d0 ebx=00000006 ecx=00135430 edx=001302d0
esi=00135408 edi=0013540c ebp=00135410
```

Two findings. First, `0xBCD6C` (called from `0xBA7A9`) is a separate function
(prologue pushes at `0xBCD6C`, previous function ends `ret 0x18` at `0xBCD68`),
and its call site fires once per run - so `0xBA7AE` is once-per-generation
setup, not the per-package predicate. Second, `[esp+4]` there is the saved
`ebp` = `0x135410` (a table pointer, low word `0x5410`), which can never equal
2: the `jne` is effectively constant. A202's reading of that branch as the
decision point is withdrawn; the shape was right, the frequency kills it.

What this pins down instead: `mov ebp,ecx` at `0xBCD76` (the callee takes the
table/divisor in ECX), and the per-package loop with `call 0xBC464` lives at
`0xBCD2D` inside the earlier function. So the next single-site log is at
`0xBCD2D`: per-package hits carrying `eax` (mission), `ecx` (= ebp, the
divisor), `edx`, `ebx=0` - the divisor-per-package sample A176/A181 need.

### A204. The package loop logs per mission: ret IS the mission id (29/29 join)

Single-site guest-logger run at `0xBCD2D` (the `call 0xBC464` package loop),
verified generation, 29 sequential hits. Joining the log's `ret` field against
this run's own harvested `MISSION.CFG` matches **29/29**: ret 715-743 are the
mission ids, in build order. Per hit:

* `EDX` = site struct (same addresses as the A177 loose-count probe).
* `ECX` = `EBP` = one of 7 table pointers; `EAX`/`ESI` constant, `EBX` = 0.
* One mid-site switch observed: Orland hits `...190, ...190` then `...288`
  exactly when the strike type changes TORNADO -> EFA (type exhaustion).

So ECX is a per-(site, current-type) stock table, not a numeric divisor - the
divisor hypothesis is dead; A176's frame-walk reading (arg4 = table pointer)
was right. Escort presence varies *within* identical (site, ecx): Vaernes gets
it only on package 3 of 3, Bodo only on 2 of 3 (on F22, a type the strike did
not use), Rygge on all 3, Kristiansand only on 1 of 2 - so presence is
stock/position-driven, and the escort's type is independent (F22 escort off an
EFA strike, confirmed live as in A167).

WW sizes observed live: 2 NATO / 4 Russian (A110 holds). Strike sizes in this
run: 4,4,3 / 4,2,4 / 4,4,4 / 6,2 / 6,6,6.

Runs harvested: `fresh-20261129-logged/MISSION.CFG` (this run; its CAMPAIGN.CG
was overwritten by the pre-hygiene restore before harvesting - pairing uses
the reference trace from A187). Next: decode the 7 ecx structs (32-byte dumps
already in the log) and re-run with CAMPAIGN.CG preserved, then implement the
presence rule + tail-of-block sizing and require >19/28 and >25/28.

### A205. ECX is a per-base heap context keyed (side, base); stock tables next

Joining the 0xBCD2D log (ret = mission id) against this run's own MISSION.CFG
pairs every package with its site struct and ECX table (29/29). ECX values map
1:1 onto bases that fly strikes in this run:

| ECX | bases | side |
|---|---|---|
| 0x01875190 | 2 | NATO |
| 0x01875288 | 3 | NATO |
| 0x01875478 | 5 | NATO |
| 0x01875570 | 6 | Russian |
| 0x01a3a948 | 8 | Russian |
| 0x01a3b2b8 | 9 | Russian |
| 0x01a3d778 | 12 | Russian |

ECX+8 encodes `(side << 16) | (base * 0x100)` (base 12 -> `0x0c00`, Russian ->
high `0x0001`). The leading dwords are heap links (zero in the static image),
so the tables are per-base heap contexts - almost certainly the remaining-stock
+ queue the package loop draws from. Orland's mid-site ECX switch was a BASE
switch (2 -> 3), not type exhaustion: same target struck from another base.

Escort presence in this run still varies within identical (site, ECX): Vaernes
3rd only, Bodo 2nd only (F22), Rygge all, Kristiansand 1st only - while
Rygge/Kristiansand match the reference exactly and Vaernes/Bodo differ only in
escort placement. Next: dump the ECX structs live (64 bytes at the 0xBCD2D hit)
and pair the fields with the base's remaining stock; that table is the last
undecoded input.

### A206. Per-mission package loop confirmed on reference state; support is draw-driven

Guest-logger run at `0xBCD2D` during a reference-state generation: 27 hits,
and `ret` joins 27/27 with that run's own `MISSION.CFG` (harvested as
`20261129-074801`). Each hit carries the mission id, the site struct, and the
per-base table - the package loop's full input per mission:

* Vaernes b2: `4+2W+4E` / `4+2W` / `4+2W` (escort on the FIRST package)
* Bodo b5: `4+2W` / `4+2W+2F22E` / `4 HARRIER+2W` (WW on every package)
* Rygge b6: `6+4W+4E` / `6+4W+4SU34E` / `6SU34+2SU35W+1SU34E`
* Kristiansand b8: `6+4W+4E` / `2+2W` (matches the reference exactly)

Same scenario state as the reference capture, different clock seed - and Bodo
flies WWs here where the reference flies none, while the escort moves from the
last Vaernes package (reference) to the first (here). That is definitive: the
WW-vs-ESCORT choice varies with the per-run seed, not with any world field.
A189 stands, now on identical state rather than merely identical scenario.

The joined rows (id, side, role, base, target, site, table, flights) are saved
as `package-loop-join.json`. The remaining unknown is the draw itself: which
RNG calls the package loop (or its callers) make per mission and how the draw
maps to WW vs ESCORT. Next: locate the game's RNG state and log it per 0xBCD2D
hit; the two runs with different seeds then give the mapping directly.

### A207. The game's RNG, found and matched; the composition region is draw-free

The reference image's RNG is at `0xA296B`, and it is our `CampaignRng`
algorithm exactly: `ax=[0xA295E]+[0xA295C]`, `dx+=ax+carry`, store back, reset
the dword at `ds:0x0A295C` to `0x31415926` when both halves are zero. (The
`0xB2458` address in the header comment is the aux image; the reference image
holds state at `ds:0x0A295C` - header updated.) The 15-bit wrapper is at
`0x9AD40` (`and eax,0xffff; sar eax,1`) with 79 call sites; `srand` is never
called, so the game seeds once at boot and everything shares one stream.

Draws mapped against the composition path:

* The table fillers (`0x4EE76` loop, rewrite `0x4EF8E`, selector) contain NO
  rand calls - deterministic given inputs. So the per-run variation does NOT
  enter through the tables.
* `0xAEFD8` (the `rand % 3` kind draw) and the `0xAE5xx` cluster
  (`rand%3`, `rand%0x168`, `rand%0x2E/0x2D` into `0x41CFE*-` seed words) are
  mission-kind/clock words, not per-package support draws.
* `0xBC589` (`rand % bl`, bl = flight count) sits in the appender loop and
  stores the remainder at flight+0x70 - route jitter, still to confirm it is
  not read back by a support decision.
* `0x4C58E`+ cluster writes coordinates (`+0x800`, `+10000`, `-0x4000` style
  offsets) - position draws, not support.

So the WW-vs-ESCORT draw, if it is a draw at all, is one of a finite listed set
- and the no-draws-in-tables finding constrains it to the request/appender side
or to draw-order effects of the single shared stream. Next: log the RNG state
dword per 0xBCD2D hit across two seeds (the guest logger already carries
arbitrary addresses via its ds:[ecx] dump only - extend it once to dump a fixed
global, or sample via breakpoint) and correlate state deltas with the support
column of package-loop-join.json.

### A208. The game's live RNG is our CampaignRng, draw for draw

Single-site guest-logger run at `0xBCD2D` on the reference state, now also
dumping the RNG dword (`ds:0x0A295C`) per hit. 27 consecutive hits, all states
distinct. Stepping OUR `CampaignRng::next()` from each hit's state reaches the
next hit's state every single time: **26/26**. The live generator and our
clean-room RNG are the identical algorithm on identical state evolution.

Draws consumed between consecutive package hits (our steps to get from one
logged state to the next): mostly 7-8, with spikes of 45, 16, 12, 10, 20, 142,
70, 38 at specific transitions. `0xBCD2D` fires once per strike package (27
hits ~= the strike set), so these counts are per-package draw consumption
including route/element work - not yet attributed to individual draws.

Two consequences: (a) the seed-to-stream mapping is fully reproducible in our
tree - no emulation needed to replay draws; (b) the remaining question is
purely which draw sites feed the support choice versus route/element noise.
Next: attribute the spikes (batch trace around them, or watch which 0x9AD40
callers fire per package), then correlate draw values with the WW-vs-ESCORT
column of package-loop-join.json across two seeds.

### A209. Per-hit RNG states vs support: odd-necessary, not sufficient (15 samples)

Joining the v3 logger run (`ret` = mission id, verified 27/27) with its
harvested `MISSION.CFG` gives, per AF_KILL package, the RNG state at the
package-loop entry and the support outcome:

| id | target | escort? | rng state |
|---|---|---|---|
| 712 Vaernes | yes (4) | 0x48e47685 | 713/714 no | 0xa2516329, 0x15c867d1 |
| 717 Orland | no WW (stock: last 2 TORNADOs -> strike) | 0x9b8c9070 |
| 720 Bodo | yes (2 F22) | 0x6c5ab3eb |
| 731 Kristiansand | yes | 0xcf247307 | 732 no | 0xedbb23c2 |
| 733/734/735 Rygge | yes/yes/yes | 0x561ba3b9, 0x7a3fecf5, 0x38bfa78d |

Every escort package has an ODD state (6/6); non-escorts are mixed (5 odd, 4
even). Fisher exact p ~ 0.09 on 15 samples: suggestive, not a rule. No
mod-3/4/5/6 residue and no 1-4 step draw parity separates cleanly either.

Draws consumed per package (our RNG stepping, A208 method): steady 7-8, with
spikes 45 (pkg 720: first HARRIER strike + first F22 escort), 142 (pkg 730:
first F117A strike), 70/38 (pkgs 735/736: last Rygge, first Oppdal), 10-20 at
other first-use transitions. Spikes align with first-use setup work, not with
the support choice itself - so draw COUNT does not decide support.

Status: the decision draw (if any) is still unmapped. The test that decides it
needs one more run: same logging, different seed, then check the odd-necessary
condition and search a separator on the combined ~30 samples. If a separator
survives both runs, implement it under the parity gate; if not, the remaining
candidate is RNG-derived upstream state (element strengths, request entries),
not a direct draw.

### A210. Full support table across four runs kills ZSU-gating; F117A-never-supported holds 13/13

A fixed mission parser (flush at MISSION, not at ATTACK_PATTERN) gives every
flight of every AF_KILL package in four runs (reference, seed-A fresh,
seed-B fresh, dropped, dropped2 - saved as support-vs-zsu.json):

* ZSU-gating is refuted decisively, within single runs: Orland-dropped2 has
  ZSU=0 and flies WW on all five packages, while Bodo-dropped2 (same run) has
  ZSU=2 and flies none; Bodo-ref (ZSU=0) none vs Bodo-seed2 (ZSU=7) all-WW.
  No static ground-composition field separates WW from no-WW.
* F117A strike -> never any support, 13/13 (3 AF_KILL: dropped 25/669,
  dropped2 701; ~10 INTERD: Ruyrvik/Malm/Trofors/etc., all lone 2-ship).
  Candidate type rule, the only hard one found.
* WW absent with full pools is always accompanied by a full-pool
  contradiction elsewhere (dropped2-23 Bodo 2xHARRIER alone with everything
  available vs seed2-728 same strike with WW), so presence is not stock.
* The survivors: per-(run, target) variation with no static separator, i.e.
  a draw (A189/A206/A209 stand). Two-seed separator search on RNG state
  (28 combined AF_KILL samples, pre-specified mod/residue forms): none
  perfect; odd-necessity fails on run 2 (escort on even states).
* Escort tail-of-block sizing (A187/A188) and WW size caps (A110: 2 NATO /
  4 Russian) are untouched by all of the above and remain the implementable
  parts.

### A211. The +0x70 jitter is display-side; variation must enter through inputs

Reading every `[r+0x70]` site in the image (33 total): all but one sit in
runtime/sim code (`0xF0xxxx`-`0xFFxxxx`, `0xD9xxxx`); the single generation-side
reader (`0x49619`) pushes the value as a call argument in what disassembles as
display/briefing-shaped code. Nothing on the composition path reads the jitter
back, so `0xBC589` is ruled out as the support draw.

The V2 manual was checked for a generator rule: it has player doctrine only
(WW = SAM-killers striking radar emissions; ALARM Tornado fine for WW; F22s
for escorts) - consistent with observations, not a rule.

That reframes the mechanism. Verified this turn:

* the table fillers, selector, normalizer and copier contain NO rand calls;
* ground-unit composition per target is DRAWN PER RUN (all five airfields
  differ across reference/seed2; e.g. Bodo SA_11 8->4, ZSU 0->7);
* so the per-run support variation most plausibly enters through the filler
  INPUTS (per-aircraft records, site structs), not through a draw at decision
  time. The MOB GB roster writer - which draws the per-run ground composition -
  is the next target, and it rejoins A182's open `.ssd` interpreter question.

### A212. Roster slots are fixed, unit types are drawn: row-level proof

Comparing `MOB GB` rows at Bodo field-by-field across the reference and a fresh
run: identical roster indices (4172, 4173, 4175, 4176, ...), identical strength
fields (all `100`), but different unit types in the same slots (ref slot 4172 =
SA_11 with marker 29, fresh slot 4172 = ZSU_23_4_SHILKA with marker 28). 6 of 24
rows identical, 18 differ by type. So the game draws the unit TYPE per roster
slot during generation; strengths stay fixed.

That reframes A211's conclusion: the per-run support variation enters through
the drawn ground-type mix, and no draw at decision time is needed to explain it.
Single-field rules are all dead - ZSU>=T fails on Orland-dropped2 (ZSU=0, WW on
all five) vs Bodo-dropped2 (ZSU=2, no WW); SA_11 inverts the wrong way (Bodo-ref
8 with no WW vs Bodo-seed 4 with WW); mobAAA totals cross over (12 -> both
outcomes). What survives: F117A strike -> never supported (13/13), stock-outs
-> no WW, Russian packages always WW, and the escort tail-of-block sizing.
Next: find the roster-type draw site (who fills MOB GB type per slot), then test
whether support follows deterministically from (drawn composition, stock).

### A213. Element-array users mapped; roster draw confirmed at row level (corrected)

All 72 `imul reg,0x15` (element-array stride) sites mapped. Only one has a
rand call within +/-150 bytes: `0x4C6B3`, and it parses a count with `atoi`
from a `+0x3F` text field first - it is the cfg-text/coordinate path of A164,
not the roster draw. Two composition-relevant users decoded instead:

* `0x4E5F4`: walks a site's element array (`[eax+0x2c]`, count at
  `[eax+0x2a]`), skips kinds FF/FE, looks each kind up in the pointer table
  `0x130BA8` and string-compares via `0xA2730`; on match stores the index to
  `0x1A31F3`. Called from the triple (`0x4E484`) - i.e. the composition input
  preparation matches site elements against wanted kinds by name.
* `0xBF4D6`: indexes a 0x15-stride array by the flight's ROLE from `0x1A3471`
  (`imul edi,esi,0x15`), i.e. role-indexed element access downstream of the
  role assignment.

Row-level proof redone with correct parsing (the earlier pass mis-split
multi-word names): across 2497 shared roster ids, only ~33% keep their scenario
type in each run (C==R 816, C==S 778, R==S 784). Same slots, same strength
field, different types - the game draws the unit type per roster slot, with
same-category substitution (RAPIER/PATRIOT_1/M_163_VULCAN/BEDFORD_1 mix).

Still open: which code stores the drawn type into the row (the .ssd
interpreter output stage remains the prime suspect from A182).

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

### A214. Escort mechanism located: L2 role-0 skip-slot ⟺ escort (100%)

Per the hackme technique (watch the write, not the read): execution
breakpoints at the L2 loop's append/skip branches (`0xB699A` role in
`{1,2,0xA,0xB}` -> `0xB3038` appender; `0xB69B2` skip, `[edx+0x74]=0`)
with package-loop (`0xBCD2D`) boundaries, joined to harvested MISSION.CFGs.
Over ~60 AF_KILL missions across 7 live runs: a mission has an escort
flight IFF its L2 group contains a role-0 skip-slot (`L2skip:0` +
`L2app:1,2` vs bare `L2app:1,2`). No exception observed. The skip branch
zeroes `+0x74` (init, not deletion); the escort inherits strike coordinates
(A193 stands). Only the L2 loop serves BCD2D strike packages (`0x4EFC0`,
`0xBF6CC` verdicts: 0 hits across 27+27 packages - different builders).

### A215. Slot count is preset in the request before `0xBCD2D`

At package-loop entry the request buffer (EAX) already holds
`[side, 06, template, slots(3/2), ?, ?, coords...]` with `slots==3 ⟺
escort` (14/14 in gate run). Proven writers via memory-write watch on the
buffer (one run, 500 stops): `0xF9C52` (byte2 total), `0xF9C59` (byte5),
`0xF9C5C` (byte3), `0xBB3BA` (byte4), `0xBB5C3`/`0xBB5F2` (search/fill),
`0xBB613`/`0xBB648` (clear), `0xDCB81` (calloc), `0xF9876`/`0xF99D6`
(header). The L2 loop only implements the preset. Eastern determinism is
dead: Kristiansand went esc/no in 4 runs but esc/esc in the 5th.

### A216. Validators never bind in tails; RNG carries no signal

* `0xBB65C` (V1: `req < WORD[table+0x23]`): 397/397 pass. `0xBB670`
  (V2: 9-byte roster window search at `[table+0x46]`): 393/393 pass -
  including every no-escort mission. The w23 pool (decrements exactly by
  mission ships per table) and roster used-flags (3 entries marked by
  Kristiansand-712, seen by 713) are bookkeeping: necessary, never binding
  in the observed tails.
* Exhaustive RNG search on 42 AF_KILL entry states (+9 draws each):
  single/pair/comparison/mod/bit features, entry- and cross-mission -
  zero separators (best 27/42). Draws-per-mission flat 7-8 regardless of
  outcome. RNG is ruled out as the direct decider at these points.
* Pure per-base/airframe budget refuted: ref Vaernes no,no,esc ordering
  and roster-run 3xesc cannot both come from a depleting pool.

### A217. Slot-sum terms mapped; draw sites pinned (one misaligned detour)

`0xF96F0` (called from `0xBCC78`/`0xBDE35`/`0xBDF99`/`0xBDFB6`/`0xBE528`)
builds the request. Correctly-aligned decode: `0xF990A` draw
(`rng16%2`, fires - flip4 run), `0xF9789` draw (never fires for tails:
dl!=0 path taken), `0xF9813`/`0xF9829`/`0xF979F` (0 hits - misaligned
ghosts from linear sweep, do not use). Terms per mission now observed:
C (`0xF988F`, always 1; classifier `0xF8640` is ASCII ranges - static per
target), X18 (`0xF98D7`, {0,1}), X4 (`0xF98E9`, {0,1}; `0xF8800` counts
valid entries in a 0x15-stride table), DRAW (when dl==0; Russian dl==1
packages are deterministic). Identical (C,X18,DRAW) with different
outcomes across bases (e.g. terms2 707-esc vs 713-no; 714-esc vs
712-no) forces a base-table input - the X4/`0xF8800` table reads are the
prime suspect, then DRAW alignment for the generator's RNG position.
Next: map X18's record inputs + confirm X4's table, then implement the
sum rule and score reference + dropped/dropped2.

### A218. X18 = template-match count (>=3 -> 1); F8890 ship rule decoded (static)

`0xF966C` delegates to `0xF9684`, now fully decoded: it walks the linked
list at `[0x135410]`, and for each node scans `count=[node+0x12]` records
of stride `0x7C` at `[node+0x13]`, counting records with
`[rec+8]==[edx+0x16]`, `[rec+0xC]==[edx+0x1A]`, `[node+9]==2` and
`0xBAB60(type)!=0`. X18-term = that count idiv-3 clamped to [0,1], i.e.
1 iff >=3 matching flight-record templates. Inputs per mission observed
live (X18F probe): `(eax=0x135410 const, edx=per-base-group EDX,
[edx+0x16]/[edx+0x1A] static per group)` - so run-variation enters through
the template-array CONTENTS (heap-built/consumed per run), not the keys.

`0xF8890` (side-0 ship handler via `0xF8DB8` jump table on dl): type
`0x15`/`0x19`, or `<0x15` with `==2`, -> fixed 4 ships; else role jump
table (`0xF8860`): some roles -> 1 ship, others ->
`clamp(0xBCB70(ecx)/BX,2,4)` (matches A181). Static given
(type,role,target) - no ledger, no draw. Siblings `0xF896C`/`0xF8A48`/
`0xF8B24`/`0xF8C08`/`0xF8CEC` not yet decoded.

Tooling gotcha (do not repeat): Python `re` on bytes patterns containing
`0x24` silently matches NOTHING (anchor semantics); the earlier
"[esp+0x10] writer" search returned empty because of this. Manual
byte scans only for binary work. Re-ran manually: exactly ONE writer of
`[esp+0x10]` in F9xxx (`0xF99AE`), confirming byte3/byte5 both derive
from the F9996 sum `C + X4 + E + X18` (all sites byte-verified).

### A219. Slot sum terms measured; identical terms, different outcomes

Per-mission first-attempt terms (byte-verified BPs `0xF988F`/`0xF98D7`/
`0xF98E9`/`0xF9920`, two runs): C=1 always; X18 in {0,1}; X4 in {0,1}
(often skipped, then 0); DRAW in {0,1} iff dl==0 (NATO). Russian
(dl==1) takes the F97A3 deterministic path, no draw.
Identical first-attempt tuples give different outcomes across bases
(terms2: 707-esc vs 713-no both (1,*,1,1); 714-esc vs 712-no both
(1,*,0,1)), so the slot function also reads base-table state not yet
pinned (candidates: X4's `[ebx+0x2C]` 0x15-table contents, X18's
`[0x135410]` array evolution, BB84C claim step after V1/V2).
V1 (397/397) and V2 (393/393) pass even for no-escort missions, so the
tiebreaker is NOT the BBB10 validators - it is upstream (term inputs)
or downstream (claim) of them. The 9-byte roster (`[table+0x46]`)
could not be read live (harness page-walk fails above low RAM);
memory-write watches there fired 0 times - marks observed in-table
(+0x356-style, Kris 712->713) are the readable proxy.

### Tooling note (2026-11-29): Python `re` silently corrupts binary scans

`re.finditer` on bytes treats `\xNN` escapes that resolve to regex-special
characters as operators, not literals: `\x24` behaves as end-anchor `$`
(zero matches for the literal byte 0x24 anywhere), `\x2e` behaves as `.`
(matches every position). Affected bytes include 0x24 `$`, 0x28/0x29,
0x2B, 0x2E, 0x3F, 0x5B/0x5C/0x5D, 0x5E, 0x7B/0x7C/0x7D. Two
`[esp+0x10]`-writer scans returned empty because of this and were redone
with manual byte loops (single writer confirmed at `0xF99AE`). Rule:
never use `re` on binary data - use manual `d[i]==` comparisons (the
E8-call scans already do this and were unaffected).

### Tooling (2026-11-29): read watchpoints implemented in the fork

The agent harness only had write watchpoints (`memory_change`, value-poll in
`CheckBreakpoint`). Read breakpoints are now implemented in the research fork
(`velteyn/dosbox-x:research/ef2000-agent-harness`):
* hook: `mem_readb/w/d_inline` (`include/paging.h`) call `DBX_ReadWatchCheck`
  behind one predictable branch (zero measurable cost when off; covers all
  cores' slow path and normal core's TLB fast path; instruction fetches flow
  through the same helpers - a hit whose EIP equals the address is a fetch).
* env-driven, mirroring `OPENEF2000_BP_LOG`: `OPENEF2000_RD_WATCH=0xLO-0xHI,...`
  (linear), `OPENEF2000_RD_LOG=path` for `RD cs:eip lin=... val=..` lines at
  full speed, `OPENEF2000_RD_BREAK=1` to stop at the first watched read
  (via `DEBUG_HeavyIsBreakpoint` + `CheckBreakpoint` top; lastTriggered stays
  null, agent sees handle 0 - status/IP reporting unaffected).
* verified live: 19,491 log lines in one generation with game EIPs
  (`002b:000efacc` reading per-base table `0x11875190`), then break mode
  stopping at first hit with `val=20` correctly read. No emulator slowdown
  observed, no code patched (watch is passive - unlike exec BPs it cannot
  perturb generation start).
* limits (v1): no agent-protocol kind yet (env only); values read via TLB
  (unmapped pages log `??`); instruction fetches also trigger (filter by EIP).

### A220. Template search + claim structure mapped; roster marks are the ledger

Combined tracing (PKG + template-spec + V1/V2 verdicts + per-mission draws,
all validated sites) shows the per-mission flow: F96F0 builds the request,
BBB10 validates (V1 dl<w23 and V2 roster-window, both *always pass* in every
sample: 397+393+combo runs), then BB84C checks template slots free
(`WORD[edx+eax]==0`, stride 0x7C records) - and THIS fails constantly
(787 BB9BB-fail hits in one run): on fail it consumes pool bytes
(`sub BYTE[ecx+ebx],dl` with `[ebp+0x37]` pools) and retries the next
template; multi-attempt missions (39-247 F96F0 calls) are exhausted searches
falling back to fewer slots.
Per-base heap roster tables carry 9-byte entries whose byte+3 flips to used
exactly on escort missions and blocks the next same-base mission
(Kristiansand +0x356 entries 0E/10/12 marked by 712, 713 denied). The w23
pool word decrements by mission ships; per-type counters (+0x88/+0x9A/...)
track strike-type consumption. BCCDF draws once per mission
(`rng % ([ebp+0x46]>>16 - 1)`, divisors 239/479 observed) into BC464;
no marginal separation alone (draws 51-402 across both outcomes).
Identical template+V1+V2+draw inputs with different outcomes across bases
(700-vs-701, 706-vs-707, 707-vs-713) prove base-table roster state is the
tiebreaker, not draws/RNG/templates/validators. Eastern determinism is dead
(Kristiansand esc,esc in one run).
Next: BB84C slot-identity + mark mapping per mission (which entries each
template needs, initial contents), then implement first-claimable-wins +
fallback in campaigngen.cpp and score the reference gate (>19/28, >25/28)
before dropped/dropped2.

### A220 (cont). BCCDF draw + roster-index hypothesis; single-pair proof

Joint per-mission trace (PKG + SPEC/tmpl + F990A + BCCDF + V1/V2 verdicts)
shows the complete decision chain firing in order. Decisive pair:
identical template (`a601e801...`), identical DRAW/V1/V2 (all pass), but
Orland-706 (BDRAW=90, TORNADO strike, no esc) vs Bodo-707 (BDRAW=79,
EFA strike + EFA esc). BDRAW (`rng % ([ebp+0x46]>>16 - 1)`, div 239 NATO /
479 SU, pushed as BC464 arg) is the only differing input - but has no
marginal separator (esc {51,58,79,93,113,133,136,207,284} vs no
{30,85x2,90,118,119,128,150,153,205,219,402}: interleaved).
Hypothesis fitting all evidence: BDRAW indexes a roster entry directly and
esc ⟺ that entry is free (claim-check BB84C `WORD[edx+eax]==0`; used-flags
persist per base, e.g. Kristiansand +0x356 entries 0E/10/12 marked by the
esc mission block the next). Same template + different draw = different
entry = free or not. V1 (count) and V2 (window) always pass because they
test aggregates, not the indexed entry - consistent with every observation
(identical inputs differing only in BDRAW; retries when claim fails).
Next: capture roster free-map per mission alongside BDRAW (read watch on
the roster region, or in-table flags where present), confirm
esc ⟺ entry[BDRAW] free, then implement: replicate per-base roster,
mark-on-claim, template search with BCCDF-indexed pick, BB84C/BBB10
validation, BB60C fallback. Then gate (>19/28, >25/28) + holdouts.

### A221. Reference baseline re-verified; the nine misses pinned down

 Regenerated reference (seed 1795287667, turn 0, install CONFLICT.CG,
 capture CAMPAIGN.CG as state) and scored: ground/areas/missions/roles
 all MATCH; composition **19/28**, target members **25/28** (`FAIL`).
 The nine differing packages (gen vs capture):
 - Bodo 712: esc-for-WW swap (gen 4EFA+2EFA/WW, ref 4EFA+4EFA/esc)
 - Bodo 713: strike 2-vs-4 + esc-type (gen 2EFA+4EFA/esc, ref 4EFA+2F22/esc, no WW)
 - Bodo 714: extra WW (gen 4HAR+2HAR/WW, ref 4HAR strike-only)
 - Orland 709: wrong strike+support (gen 4EFA+4EFA/esc, ref 2TORN+2TORN/WW)
 - Vaernes 708: missing esc (gen 4+2, ref 4+2+4EFA/esc)
 - INTERD Rokland 720: strike type (gen 2F22, ref 2HARRIER)
 - Kristiansand 727: extra esc (gen 2+2+4SU35/esc, ref 2+2 no esc)
 - Rygge 729: member/type diff (ref 6SU35+4SU35/WW+4SU34/esc)
 - Rygge 730: esc-for-WW + size (gen 6SU34+4SU34/WW, ref 6SU34+2SU35/WW+1SU34/esc)
 So the rule must cover escort presence AND strike/WW type+ships - consistent
 with the template-search mechanism (A220): one search picks strike, WW and
 escort slots jointly, validated and claimed per slot. No rule implemented yet;
 these nine are the gate.

### A222. Neighbor-mapping pass: init loop, claim site, roster/pool tables

Per the locate->expand discipline, mapped the neighborhood of every located
ledger address with r2 graphs (`agfj` for F96F0/BBB10/BB84C/BCC41, stored
under `re/out/evidence/program-map/`) plus E8-caller scans and
disassembly-based writer/reader tables (raw-byte scan only - `re` silently
drops patterns containing 0x24/0x2E-class bytes):

* Init: BB250 walks a per-base linked list; single callee BAE B0 copies
  template->table (`+0x23` = w23 pool from template `+0x32`,
  `+0x25` = template `+0x30`/2, `+0xB/C/D` ids). One caller (0xBB279).
* Claim writer BB9BB region decoded: on slot-used it consumes
  `[ebp+0x37]`-pool bytes (`sub BYTE[ecx+ebx],dl`), retries via BB8FD.
* Roster arrays live at `[table+0x46]` (r46 dwords `0x00F00001`-style);
  per-base tables are stable heap addresses across runs
  (0x1875190/0x1875478/0x1875288/0x1a3a948/0x1875570).
* w23 inits compute to round scenario values (5000/3000/1000/1000/5000/
  4000/2000) with exact per-mission ship decrement - cross-run constancy
  still open (one full w23 run so far).
* Full neighborhood map: `re/out/evidence/program-map/
  map-composition-afkill.md` with open items in dependency order.

### A223. Support-type lists decoded; per-package pick is a measured negative

 `build_request` (`0xf96f0`) from the reference image, read statically from
 `re/out/ref-image/ref-raw.elf` and the typed Ghidra export (no emulator):

 * Slot order is strike (role 2, one slot), wild weasel (role 1, count from
   `FUN_000f966c/3` clamped to 0/1) or SEAD (role 10 when that count is 0,
   count from `FUN_000f8800`), then escort (role 0, one slot at difficulty 6).
 * Each role has its own candidate list (`FUN_000f9494` side 0,
   `FUN_000f9148` side 1); lists are direct indices into the 39-entry aircraft
   table at `0x130780`, `0x25` (37, the empty entry) terminates.
 * Role 1 is two ships west and four east; role 0 is four ships; role 2 is the
   computed `live/count` arm (`ship_selector_v0/v1`), caps 4 west and 6 east.
 * The side byte comes from the area record `+0xb` in the callers; sides 2..5
   are the minor nations (side 2 strike list `{JAS39,F16}` explains the old
   "odd strike row").

 Implemented behind `OPENEF2000_V1_TYPES` / `OPENEF2000_V1_ESCORT_LIST`
 (`ww_types`, `escort_flight_types`, `type_rank` in `src/campaigngen.cpp`).
 Measured on the reference capture (seed 1795287667, turn 0): default 28/28
 packages, 28/28 bases, 25/28 target members, **19/28 composition**; decoded
 lists with list order 16/28, with table-index order 15/28 (bases 27/28);
 escort list only 15/28 (packages 27/28).

 So the support flight is not chosen per package: a different escort
 consumption changes the *strike* types of the later packages (Bodo EFA ->
 HARRIER_GR6). The original allocates strike, WW and escort together against
 the base roster; the candidate lists are necessary but not sufficient. That
 is the survivor/roster item frozen in note 23 (A220/A221). Flags stay off.
