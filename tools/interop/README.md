# Interop tooling (export candidate — unreviewed, do not commit as-is)

Original tooling for observing a DOS program's behaviour through an
emulator harness, plus reference parsers for its data files. Everything
here is our own code. Nothing here contains the game, its assets, its
binaries, captures, screenshots, disassembly, or decompiler output.

Helpers: read this file, then the public repo's `AGENTS.md` and
`CONTRIBUTING.md` (especially "what you may/must not contribute" and
"ask first"). The section at the bottom says what is deliberately
*not* in this set.

## What is here

| File(s) | Role |
|---|---|
| `tools/agent_client.py` | JSON-RPC client for the emulator agent (unix socket): sessions, breakpoints, registers, memory read/write, tracing |
| `tools/dosbox_mcp{,_serve,_jsonrpc}.py`, `tools/spice86_mcp.py` | MCP bridge (launch/monitor the emulator) and MCP clients (keys, screenshots, memory) for DOSBox-X / Spice86 |
| `tools/emulator_hygiene.py` | End-of-run hygiene: kill emulators, harvest changed files, restore the install from backup, verify hashes |
| `tools/image_snapshot.py`, `tools/image_oracle.py` | Dump the running image; call single routines from it under Unicorn (needs your own reconstructed image, never shipped) |
| `tools/emu_testbench.py` | Unicorn harness for exercising single functions with crafted records (addresses target the user's own image) |
| `tools/campaign.py` | Reference parser for the campaign/mission text layer (keyword stream, quoted strings, typed numerics) |
| `tools/did*.py`, `tools/ilbm.py`, `tools/texture.py`, `tools/three_d.py`, `tools/ef2000_models.py`, `tools/tactcom_dir.py`, `tools/map_models.py`, `tools/gallery.py`, `tools/render_obj.py` | Archive directory, ILBM bitmaps, textures, 3D shapes — parsers/exporters you run against your own files |
| `tools/le.py`, `tools/ra.py`, `tools/rawelf.py` | LE/LX executable parsing, resource helpers, ELF utilities |
| `tools/gui.py` | GUI description DSL parser (declarative text format) |
| `tools/live_areas.py`, `tools/savestate_extract.py`, `tools/inventory.py`, `tools/trace_window.py` | Save-state/memory-area helpers, inventory and trace-window utilities |
| `tools/dbgsession.py`, `tools/dbg_*.py` | Legacy pexpect/curses debugger session helpers (breakpoints, locate, logfind, memfind, selector, watch) |
| `dosbox-example.conf` | Example DOSBox-X config with placeholder game path; documents the optional deterministic-clock trick |
| `docs/TECHNIQUES.md` | The locate → expand → map → build method (methods only, no game specifics) |

## Prerequisites (all yours, none shipped)

* Your own copy of the game (the `C:` mount; the tools never include it).
* The DOSBox-X fork with the agent harness
  (`velteyn/dosbox-x`, `research/ef2000-agent-harness` branch or later).
* Python 3.10+; `unicorn` + `pyelftools` only for the two Unicorn harnesses.
* A display (`Xvfb :100` works headless) and `SDL_AUDIODRIVER=dummy`.

## Configuration (environment, no hardcoded paths)

| Variable | Meaning |
|---|---|
| `DOSBOX_X_BIN` | emulator binary |
| `DOSBOX_CONF` | dosbox config (see `dosbox-example.conf`) |
| `AGENT_CONFIG` | agent key=value config (`transport`, `endpoint`, …) |
| `EF2000_GAME_DIR` | the game install under test |
| `EF2000_BACKUP_DIR`, `EF2000_EVIDENCE_DIR` | hygiene backup and harvest dirs |
| `EF2000_TRACKED_FILES`, `EF2000_EXPECTED_HASHES` | files hygiene watches; optional expected hashes (JSON) |
| `EF2000_ELF` | reconstructed image for `emu_testbench.py` |
| `EF2000_SUMMARY_BRF`, `EF2000_CAMPAIGN_CG` | inputs for the legacy selector/watch helpers |
| `SNAPSHOT_OUT` | image-snapshot output dir |

`/tmp/opencode/...` paths remain as scratch defaults; override as needed.

## Quickstart

```sh
# 1. agent round-trip (emulator must already run with -agent-config)
python3 tools/agent_client.py --socket /tmp/opencode/dosbox-agent.sock \
    --call agent.capabilities
# 2. parse shipped-format text (your own files)
python3 tools/campaign.py validate CAMPAIGN.CG
# 3. after a run, restore the install
EF2000_GAME_DIR=<game> EF2000_BACKUP_DIR=<backup> \
EF2000_EVIDENCE_DIR=<evidence> python3 tools/emulator_hygiene.py --check
```

## Deliberately NOT in this set

* The game, its installs, patches, or any file from them; reconstructed
  images (`.elf`), snapshots (`code.bin`), harvest runs, screenshots.
* Notes, maps, graphs, or probe scripts from the private workspace (they
  cite binary addresses and capture data); findings cross over only as
  specifications through the public repo's documented process.
* One-off probes, legacy capture helpers, and anything tied to a dated
  evidence folder — see `TO_REVIEW.md` for the full per-file audit.
* Third-party research tools (other projects' code): never vendored;
  consult upstream directly.

`TO_REVIEW.md` (the audit log) also stays private: it names the forbidden
patterns, so it trips the public-tree check by design.

## Status

UNREVIEWED STAGING. Nothing here has passed the public repo's
`check-public-tree.sh` in-tree or human review. Do not copy this
directory into the repository; promote files individually after review
(see `TO_REVIEW.md`), and never push without maintainer sign-off.
