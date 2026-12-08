# Toolchain and recovery guide

What the project uses, where it lives, and how to run it. Written so a fresh
session (or a context loss) can pick up without rediscovering the setup.

The **private research workspace** (game install, reconstructed image,
captures, emulator testbench) is separate from this repository. Its own
`AGENTS.md` carries the private paths. This file covers the public toolchain
and the shared workflow.

## Read first after a blackout

1. `AGENTS.md` — repository rules and the clean-room boundary.
2. `docs/ROADMAP.md` — the product arc (faithful engine, then the fictional
   game).
3. `docs/TASKING-PLAN.md` — the active generator checklist and acceptance
   criteria.
4. `docs/WORKPLAN.md` — the short current-task list.
5. This file — public tools, commands and recovery checks.

## Environment

| Tool | Role |
|---|---|
| Ghidra 12.2 + OpenJDK 25 | Static analysis behind REA |
| REA 6.10.1 (MCP `rea`) | Decompilation, xrefs, strings, checkpoints |
| retrokit 0.2.1 (via `uv tool`) + Ghidra 12.2 LE loader | Batch LE analysis: register-correct decompilation, table/fixup inventory (aux builds) |
| Python 3.14 | Analysis scripts |
| Unicorn 2.1.4 + pyelftools 0.33 | Emulator testbench (private workspace) |
| CMake + GCC | Engine build |

REA's Ghidra provider is healthy; `rea doctor` may report `healthy:false` only
because optional providers are unconfigured. That is expected.

## Static analysis with REA + Ghidra

Open the reconstructed image from the private workspace at the start of every
session:

```python
tools.rea.open_binary({path: "<image>", provider_id: "ghidra"})
tools.rea.procedure_pseudo_code({procedure: "0xc3bd4"})
tools.rea.procedure_references({procedure: "0xc2474", direction: "incoming"})
tools.rea.xrefs({address: "0x16faa0"})
tools.rea.search_strings({pattern: "unable to alloc"})
```

Notes:

- The decompiler is lossy for this 1996 register/stack hybrid ABI. It invents
  misaligned reads such as `[esp+0x22]`. For exact behaviour use
  `procedure_assembly`/`objdump` on the image.
- The reconstructed ELF is authoritative for addresses; an objdump listing of
  the same image can be desynchronised around jump tables.
- `investigate_feature` can fail by sending empty optional arguments
  (upstream #52446). Use the REA tools directly, or pass every argument.
- Function addresses in `docs/` are virtual addresses from that image.

## Runtime capture

Captures come from DOSBox-X running the original with the fixed-clock TSR so
the generator seed is reproducible. Capture material stays in the private
workspace and is never committed.

- TSR source: `tools/fixedclock/fixedclock.asm`.
- The reference run uses seed `829929601`, `DIFFICULTY 6`, and
  `WORLD_STATUS 0 0 0 2 16 336`.
- GUI comparisons: `scripts/gui-compare.sh` against DOSBox-X screenshots.

## Driving the original under the agent

The fork in the private workspace carries a JSON-RPC agent over a unix socket,
and that is the only instrument that can read the guest's **protected-mode
registers** and set watchpoints on the original's own code path. Two facts make
it usable in practice; both were measured, not assumed.

- A DOS program launched by the shell does not return control until it exits, so
  `session.start` cannot wait for the launch call to come back. Start the target
  with no entry breakpoint: the session is declared `running` first and the
  blocking shell call is made afterwards. The entry breakpoint mode only works
  for a conventional executable; a DOS-extender stub never reports one.
- While the target runs, the agent's command queue, the MCP channel and the
  debugger control channel all keep working. Pause, register reads, memory
  reads and watchpoints therefore work *while the game is on screen*, without a
  curses pane and without stopping the emulator.

A watchpoint on a *linear* address is the tool for "who writes this field":
pause, create the watchpoint, continue, and the session stops with the new
value in one register and the destination address in another. Remember that the
check runs at instruction boundaries, so the store that changed the byte is the
instruction *before* the reported `EIP`.

Four details cost real time and are worth keeping:

- The debugger refuses to engage at all when the process has no terminal
  (`isatty` on all three streams). Launching with output redirected to a file
  therefore produced a frozen screen and no stop. The fork now enters a
  headless stop instead: no ncurses setup, and the agent is notified.
- A linear watchpoint only makes sense while paging is on. In real mode the same
  number aliases physical memory, and ordinary BIOS/DOS service calls write
  there, so the watch fires on unrelated data. The check now skips while paging
  is off.
- A watchpoint created without a readable value (page not mapped yet, or created
  by a plain debugger command) adopts the first value it reads as its baseline
  instead of assuming zero.
- Breakpoints come back *inactive* from the debugger's own constructor, and
  `RUN` does not activate them. The agent's creator now activates the list.

Live addresses are read through the code selector (`space: segmented`,
`segment: 0x002b`), not as linear addresses: the game's code does not sit where
a linear read of `EIP` expects it.

Execution breakpoints created through the agent used to be silently inactive:
the debugger's own constructor hands them back unactivated and its `RUN` does
not activate the list, so a breakpoint could be created, listed and never
compared against the instruction pointer. They are now activated on creation,
and verified by breaking on a busy interrupt handler (hit in half a second).
The same fault was fixed for memory watchpoints earlier.

A pause can land in real mode: check the code selector before creating a
breakpoint, because a breakpoint is tied to the segment it was created on. A
loop of pause/continue until the protected-mode selector appears is the
practical way to place one.

The program is **non-zero-based**: the image lives at linear `0x10000000`
(`dos4gnz`), so a segment offset plus that base is a linear address.

To call a routine without the emulator, snapshot the image and run it in
Unicorn at its real base: pause the game, dump `0x10000000` for a few megabytes,
map that plus a scratch and a stack page, push a sentinel return address, set
the registers the routine expects, and run until the sentinel. Absolute
references inside the routine resolve correctly because the image sits where it
was loaded; pointers passed in must be linear. Routines that open files,
allocate or wait need stubs - keep them minimal and log every call.

Data pointers seen in registers are **segment offsets**, not linear addresses.
The data selector is based at `0x10000000`, so a heap pointer such as
`0x01A36190` is linear `0x11A36190`; reading the offset directly reports
`page_not_present`. The base can be confirmed from any watched global whose
offset and linear address are both known.

This closes the loop that the curses debugger could not: no terminal pane, no
screen scraping, and no ambiguity about which instruction fired.

## Emulator testbench

The private workspace carries a Unicorn harness that runs single functions
from the reconstructed image with crafted records. This is how we stop
guessing at a routine's behaviour. See the private `AGENTS.md` for the exact
path and the disposable Python environment.

It has already confirmed:

| Function | Purpose | Confirmed output |
|---|---|---|
| `0xd9bd0` | element strength by type char | many container/town types are 0; `'6','2','4','3','7','5','K','M'` are live |
| `0xcc624` | element liveness | `value > 50 && strength != 0 && counter < 4 && type != 0xFF/0xFE` |
| `0xcc650` | live-element count for a site | calls `cc624` per element |
| `0xca2e0` | target veto (1 = reject) | generic: reject if no live or >40% low; `'1'`: reject if no live `'7'/'5'` and >=65% low; `'I'`: reject if no live `'K'/'M'` and >=50% low |

How it works, for anyone extending it:

- Every `PT_LOAD` segment is mapped at its link address; the data segment is
  large, so stack/scratch live above it.
- A call pushes a sentinel return address, sets the register arguments, and
  runs until EIP reaches the sentinel. Unicorn's `until` stops *before*
  executing it; success is `EIP == sentinel`.
- x87 works, so the `double` threshold comparisons are exact.
- No 32-bit libc is needed; these routines are self-contained.
- Next targets: the site/template builders (`0x4b970`, `0xf8340`, `0xaf9d0`)
  and the value/strength initialiser (`0xd88b4`).

## Generator and parity tools

Build and test:

```sh
cmake --build build -j8
./build/openef2000 --data "$EF2000_DATA" --campaign-selftest
./build/openef2000 --gui-selftest
./scripts/check-public-tree.sh
```

Regenerate a reference run:

```sh
# Point EF2000_DATA at the install that produced the captures: it carries all
# 40 target models, and its CAMPAIGN.CG is byte-identical to the fresh capture.
# Replay that state: the game regenerated *from* it, so the previous campaign
# must be loaded and the turn must be the one the capture records.
./build/openef2000 --data "$EF2000_DATA" \
  --campaign-generate "$EF2000_DATA/CONFLICT.CG" \
  --campaign-seed 1795287667 --campaign-difficulty 6 --campaign-turn 0 \
  --campaign-state "$EF2000_DATA/CAMPAIGN.CG" --campaign-out /tmp/out
```

Useful flags: `--campaign-difficulty N`, `--campaign-advance N`,
`--conflict FILE`, `--targets`, `--did-scan`, `--did-write`, `--ssd-labels`.

Replay caveat: whether a run counts as a **regeneration** decides the random
stream. `generate_campaign` treats it as one when a previous state is loaded or
`WORLD_STATUS`'s turn byte is non-zero, and a regeneration consumes three clock
draws before the ground stream. A first-campaign run skips them and diverges
from every later draw.

The fresh capture is a regeneration from the install's own `CAMPAIGN.CG`, so the
matching invocation loads that state and passes `--campaign-turn 0`. Generating
without a state (or leaving the default turn of 2) still produces output, but it
is a *different* campaign: the ground roster misses on ~471 areas instead of 0
and the mission total is 730 instead of 734.

The replay carries the area values in, because the generator does not compute
them (see the value note below); only the roster, missions and timetable are
regenerated.

## Batch Ghidra export

Decompiling one address at a time does not scale. The image is a flat memory
dump with no symbols, so seed Ghidra from a one-segment ELF wrapper and let it
analyse once, then export every function as inventory plus pseudo-C.

```sh
# 1. wrap the dump as a single PT_LOAD at its real load address
python3 re/tools/rawelf.py image.bin 0x0 image.elf

# 2. headless import + auto-analysis + export (long: tens of minutes on 8 MB)
# Always use the latest Ghidra release. A project database is version-locked:
# a project written by a newer release will not open in an older one, so pin
# the tool and keep it current (12.2 at the time of writing).
export GHIDRA="$GHIDRA_INSTALL_DIR"  # latest Ghidra install (12.2+)
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64   # Ghidra 12 needs 21+
export EF_EXPORT_DIR=/tmp/ghidra-export
mkdir -p "$EF_EXPORT_DIR" proj
$GHIDRA/support/analyzeHeadless ./proj RefImage \
  -import image.elf \
  -scriptPath re/tools/ghidra \
  -postScript EfExport.java \
  -analysisTimeoutPerFile 5400
```

`EfExport.java` writes `functions.tsv` (`address`, `size`, `name`, `c_bytes`)
and one `.c` file per decompiled function. Ghidra's image base and the load
address must agree with the image's own absolute references, or every global
access appears unresolved — for the memory dump that means base 0, not the
address a disassembler shows.

## Batch LE analysis with retrokit (aux builds)

For Watcom LE executables (auxiliary builds — never the reference image),
retrokit runs the whole Ghidra pass headlessly with the right compiler spec
and exports a grep-able corpus plus a fixup/table inventory:

```sh
export GHIDRA_INSTALL_DIR=<ghidra-12.2-with-retrokit-loader>
retrokit doctor
retrokit info <game-le>
retrokit analyze <game-le> -o <workspace>
retrokit tables <workspace>
retrokit show <workspace> <function>...
retrokit libs <game-le>
```

Notes:

- `info` picks the loader and cspec itself (CauseWay/Watcom/`watcomreg`
  on the aux build) and refuses 16-bit real-mode inputs — those stay on
  the REA + real-mode Ghidra path above.
- `analyze` writes decompiled C, `calls.txt`, `fixups.txt` and
  `functions.tsv`-style metadata; `tables` derives the contiguous
  function-pointer and string-pointer tables from the fixups, which is how
  whole switch families (selectors, dispatchers) surface as real
  procedures with callers.
- Decompiled output and workspaces stay in the private workspace and are
  never committed here; only re-expressed facts cross the boundary.

Parity scripts (arguments are paths in the private workspace):

```sh
scripts/ground-compare.py CAPTURE/CAMPAIGN.CG GEN/CAMPAIGN.CG [-v]
scripts/corridor-compare.py CAPTURE/MISSION.CFG GEN/MISSION.CFG --data DIR
```

Dump switches:

- `OPENEF2000_DUMP_GROUND=1` — RNG state before/between/after the two ground
  rosters.
- `OPENEF2000_DUMP_GROUND_DETAIL=1` — per-area units/pick/parity draws.
- `OPENEF2000_DUMP_AREAS=1` — ground elements per area, total and real
  (non-filler) counts, as `AREA name side type x y total real`.
- `OPENEF2000_DUMP_TAKE=1` — every flight's airframe commitment (`commit` or
  `reuse`), which shows which roles drain a base's stock ledger.
- `OPENEF2000_DUMP_DRAWS=1` — value-pass draws.
- `OPENEF2000_DUMP_QUOTA=1` — allegiance quota rows and per-base strike quota.

## Evidence hygiene

- The public tree contains no game data, captures, screenshots or decompiled
  code; `scripts/check-public-tree.sh` enforces it.
- Keep capture material in the private workspace.
- Function addresses and format facts belong in `docs/`, not in source
  comments copied from the binary.

## Blackout checklist

1. `git log --oneline -5` and `git status`; the last commit should match the
   latest item in `docs/TASKING-PLAN.md`.
2. `cmake --build build -j8` and run both selftests.
3. Regenerate the reference run and compare: `scripts/ground-compare.py`
   should print `mismatch 0`, and CAP takeoffs should be 162/162.
4. Read the active A-item in `docs/TASKING-PLAN.md`; its acceptance criterion
   is the current target.
5. If REA cannot open the image, call `open_binary` again. If the testbench
   environment is missing, recreate it from the private `AGENTS.md`.

## Day-one checklist for a binary reconstruction

The expensive failures in this project were not in reading code; they were in
the harness. Before decoding behaviour, spend the time on these:

1. **Pin the toolchain.** One stable path and a recorded version. Ghidra
   projects are version-locked, so an older install cannot open a newer project.
2. **Verify the disassembler.** Print the program's language and compiler spec,
   then spot-check a few known functions against an independent disassembler:
   instruction bytes, switch tables, and epilogues (`ret` vs `ret n` gives the
   calling convention and who cleans stack arguments).
3. **Prove the oracle.** Decide how the target will reproduce a known artefact
   and diff it. If it cannot, that is the project's critical path, not the
   decompiler.
4. **Build the comparator before the decoder.** A read-only, deterministic diff
   of your output against the capture (field by field, then composition) pays
   back more than any single probe.
5. **Evidence rules.** Every claim carries an address or a measurement;
   decompiled C is a hypothesis; statistics only validate a rule, never find
   it; a prototype is a claim (a wrong prototype is worse than none).
6. **Probe hygiene.** Every probe asserts its own effect (did the artefact
   change?), breakpoints must be selector/symbol robust, and a fresh run is not
   a replay - confirm which one you are comparing.
7. **Timebox tooling.** Stop when the loop works. A correct compiler spec,
   prototypes and a batch export are enough to make an image greppable.
8. **Working loop.** decode -> instrument -> measure -> document -> gate. Keep
   new behaviour behind a flag whose default reproduces the known baseline, and
   put the measured numbers in the commit message.
