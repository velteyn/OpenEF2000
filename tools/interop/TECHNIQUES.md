# Reconstruction pipeline: locate, expand, map, build

The repeatable method for turning an observed behavior of a DOS program
into an exact, gated reimplementation. Each phase has an exit criterion;
do not proceed without meeting it.

## Phase 0 - Frame the unknown

Write the unknown as ONE question plus a numeric acceptance bar, e.g.
"what decides escort vs weasel per package; bar: composition >19/28
AND members >25/28 on the reference capture, then score the holdouts".
Record every refuted hypothesis with its evidence. A wrong documented
rule is the worst failure mode; a refuted hypothesis is progress.

## Phase 1 - LOCATE (hackme technique)

Treat the binary like a hackme: pick a KNOWN string or value (the
"password": a target name, an aircraft type, a role byte), find it in
memory, and follow who touches it.

1. Static search first: `grep -abo` the string in the image snapshot and
   in a live arena dump. If it is not findable statically, it is built
   at runtime - that alone is information (heap copies vs static data).
2. If the harness has write watchpoints but no read breakpoints, adapt:
   watch the WRITE of the decision instead of the read of the key. For a
   per-flight decision that means the role/size bytes of the flight
   record. (A read-watchpoint hook in the emulator fork removes this
   limitation; see Instruments.)
3. Mechanical sweep that finds the writer without guessing: for every
   `imul reg,N` site in the image (N = the record stride), check the
   following ~90 bytes for a store to the decision bytes. One hit in the
   whole image is typical.
4. Disassemble around the hit. Expect indirection: the writer usually
   copies from precomputed global tables. The decision is then upstream,
   in the table fillers - scan for stores to those table addresses next
   (cover every addressing form: absolute `A2/A3` AND indexed modrm
   forms; missing one form misses the writer).

Exit: one validated code address and the decision-shaped code around it.

## Phase 2 - EXPAND (graph the neighborhood)

From the located point, map callers and callees instead of guessing the
next address (r2 `pdf`/`agf` or objdump plus scripts):

1. Opcode scan for `E8` (rel32 call) over the code range gives a
   caller list per target. Zero callers means fall-through/inline code:
   go one level UP to the enclosing function entry (prologue scan); do
   not breakpoint a label and expect a call frame that is not there.
2. Cluster the callers: N structurally identical call sites often means
   N parallel handlers (e.g. one per category value).
3. Follow data pointers found beside code pointers: alternating
   (code, data) dwords are a handler table with computed dispatch. Read
   the DATA side - it names the context.
4. Note sharing: helpers called from distant regions have ramifications
   outward, often into other features.

Exit: neighborhood map - who calls, who is called, what is shared, what
the inputs look like.

## Phase 3 - MAP (schematics before code)

Write ASCII schematics BEFORE implementing anything:

* `map-overview.txt` - whole subsystem, inputs at top, decision in the
  middle, outputs at bottom. End with OPEN QUESTIONS (numbered) and
  REFUTED paths (so nobody rebuilds a dead end).
* `map-composition.txt` - stage-by-stage expansion with exact addresses,
  table addresses, and observed values.
* `map-ramifications.txt` - caller/callee tables, sibling subsystems,
  and the build checklist in dependency order.

Re-verify EVERY anchor against the image before drawing (dword tables,
jump tables, call opcodes, table strings). Mark each node VERIFIED /
OPEN / REFUTED. The map is the build spec.

## Phase 4 - BUILD (from the map, gated)

Implement in checklist dependency order. Gate every change on the
numeric acceptance bar; revert on failure (several reverted variants is
normal - fitting is not decoding). Document the rule only after the
holdout agrees. Never ship a fitted substitute for an undecoded input.

## Instruments (what each one is for)

* Agent breakpoints: `break_exec` for cold sites; `once=false` for hot
  sites (a re-arming `once=true` breakpoint caps the sample at a handful
  of stops). Verify generation actually started (arm a known builder
  entry, wait for the hit) before trusting ANY negative.
* Batch trace (`trace.start` + `trace.read` pages, large event budget):
  start it INSIDE the generation (break, delete the breakpoint, then
  trace) or the window misses the phase.
* Guest-side logger (env-driven, in the emulator fork): one logged site
  per run; auto-continues so there are no round trips. Log proves the
  run happened. With full register and memory context per hit, one site
  is often worth more than many stopped reads.
* Read watchpoints (env-driven hook in the emulator fork, e.g.
  `OPENEF2000_RD_WATCH=lo-hi`): log every guest read of a table range
  with EIP, or break on the reader. Distinguish fetches (EIP equals the
  watched address) from data reads. Values need a mapped TLB page.
* Arena dump + offline scan: pause (verify stopped state!), dump, scan
  for record headers (kind/count/array fields). Fixes addresses that
  move between runs.
* Previous-allocation trick: read the block from a site's PREVIOUS hit -
  calloc is empty at call+5, finished one hit later. No return addresses
  needed.
* Allocator size table: log (size, caller) at the allocator during a
  verified run; sizes name the record kinds and the builders.
* Per-base, per-mission pairing from save/campaign fields: ground truth
  for presence/type rules.
* RNG/state diagnostics: stream dumps and targeted watch env vars.
* Parity script against the reference capture, then holdouts.

## Pitfalls (each paid for at least once)

* Blind key sequences without a start check -> "never runs" verdicts on
  code that was never reached. Always arm-then-wait on a known entry.
* Sampling calloc'd memory at call+5 -> all zeros. Sample the previous hit.
* Assuming linear == a data segment base (SS differs; use segment bases/CR3).
* Mistaking roster/file order for allocation/takeoff order (verify with ids).
* Static work on the wrong build explaining the reference behavior
  (alignment gate: regenerate a known capture from its own seed first).
* Predicting an OUTPUT (pattern follows role) as if it were an input.
* Round-trip blindness: hot sites need batch/log instruments, not stopped reads.
* Raw-byte regex is unreliable in some languages (`\x24`-style escapes
  silently match nothing); prefer manual byte comparisons for patterns.

## Stop rules

* No parity movement after a full locate-expand-map cycle -> re-scope to
  a named sub-task with its own budget instead of more single steps.
* Never implement from a half-decoded pipeline; never fit what must be
  decoded.

## Controlled experiments: seed override + fault injection (validated)

Correlations across runs cannot prove a decision rule (draws and pools
covary). The controlled alternative, validated end to end:

1. **Fix the seed.** Break at the generator's seed setter (the single
   write of the RNG state at generation start), read back the clock
   value, and overwrite the state word with a chosen seed via
   `memory.write` (CAS with `expected_sha256` where the tool supports
   it). Generation has no other seed source, so the run is fully
   determined by the override.
2. **Verify determinism.** The first observed RNG state must lie on the
   forward chain from the override seed, and a repeated run must
   reproduce the output files byte for byte (it does).
3. **Intervene once.** Baseline run and treatment run share the seed.
   In the treatment run, stop at the decision point, record the full
   input state (pools, gate globals, template, draw), change exactly
   one variable with `memory.write`, and continue. The write itself
   advances no draws, so any outcome difference with identical
   template/draw/context is causal, not correlational.
4. **Expect cascades.** Changing a pool changes later scan lengths,
   which realigns all downstream draws. The first diverging package is
   the clean causal sample (same template, same draw, different
   outcome); everything after it is cascade, which is normal and still
   attributable to the intervention.

Proven use: depleting one airframe pool (22->35 of 38 used) at the first
base package flipped exactly that package from the full variant to the
reduced variant under identical template, draw and pool total - the
remaining-gated variant rule, causally confirmed - with downstream
cascade as predicted.

Validated at scale with read-watch logging (no per-draw stops): one
run produced 23,394 consecutive RNG reads (11,697 draws) whose
pre-states chain exactly from the boot reset value through the menu
phase (1,682 draws), break at the generation seed write, and continue
unbroken to the end of generation. The post-break seed was recovered
by brute-forcing the two unseen state bytes against the logged low-byte
chain (full 10,015-draw continuation, unique) - absolute proof the
harness observes every draw with no loss, and a template for turning
any partial-state trace into a verified full stream.

Practical notes: pinning the guest clock also fixes the seed, but menu
navigation jitter moves the seed by seconds; overriding the state word
removes all timing sensitivity. Always read back a write. Always harvest
both runs' outputs before restoring the install.

Completion detection for logging runs: a flat log does not mean a stuck
run (generation finishes fast without polling breakpoints in the loop);
gate completion on the game reaching its post-generation screen via
screenshot, not on log growth alone. Menu-idle phases draw nothing,
so a flat log after boot only proves the menu is static.
