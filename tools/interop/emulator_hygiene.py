#!/usr/bin/env python3
"""End-of-shift emulator hygiene for the EF2000 workspace.

One command that does what the shift checklist asks, in the right order:

1. kill every running emulator (and the tkinter "Quit DOSBox-X warning" child,
   which inherits the listening socket and keeps a dead port open);
2. harvest anything a run produced (a campaign that differs from the reference
   backup) into a dated evidence directory *before* it is overwritten;
3. put the reference install back and verify its hashes.

`pkill -f` is deliberately not used: the pattern matches the shell that runs
it, and that cost two sessions.

Usage:
    emulator_hygiene.py            # kill, harvest, restore, verify
    emulator_hygiene.py --check    # report only, change nothing
    emulator_hygiene.py --keep     # kill and harvest, leave the install alone
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

GAME = os.environ.get("EF2000_GAME_DIR", "")
BACKUP = os.environ.get("EF2000_BACKUP_DIR", "")
EVIDENCE = os.environ.get("EF2000_EVIDENCE_DIR", "")

# Files a campaign run overwrites. Compared against the backup copies (no
# hashes of anyone's install are stored here). EF2000_EXPECTED_HASHES may
# optionally supply {"NAME": "<sha256>"} for an extra verification pass.
TRACKED = tuple(os.environ.get(
    "EF2000_TRACKED_FILES", "CAMPAIGN.CG,MISSION.CFG,CAMPBRF.BRF").split(","))
EXPECTED = json.loads(os.environ.get("EF2000_EXPECTED_HASHES", "{}"))


def require_dirs() -> None:
    missing = [name for name, val in
               (("EF2000_GAME_DIR", GAME), ("EF2000_BACKUP_DIR", BACKUP),
                ("EF2000_EVIDENCE_DIR", EVIDENCE)) if not val]
    if missing:
        raise SystemExit(f"set {', '.join(missing)} in the environment")


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def process_state(pid: int) -> str:
    """Return the single-letter state from /proc, or '?' if it is gone."""
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as handle:
            fields = handle.read().rsplit(")", 1)[1].split()
        return fields[0]
    except (OSError, IndexError):
        return "?"


def parent_command(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as handle:
            fields = handle.read().rsplit(")", 1)[1].split()
        ppid = int(fields[1])
        with open(f"/proc/{ppid}/cmdline", "rb") as handle:
            return handle.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()[:80]
    except (OSError, IndexError, ValueError):
        return "?"


def emulator_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-x", "dosbox-x"], capture_output=True, text=True)
    return [int(value) for value in out.stdout.split()]


def running_emulators() -> list[int]:
    return [pid for pid in emulator_pids() if process_state(pid) != "Z"]


def zombies() -> list[int]:
    return [pid for pid in emulator_pids() if process_state(pid) == "Z"]


def messagebox_pids() -> list[int]:
    """The warning dialog is a separate process with 'messagebox' in argv."""
    out = subprocess.run(["ps", "-eo", "pid=,cmd="], capture_output=True, text=True)
    pids = []
    for line in out.stdout.splitlines():
        line = line.strip()
        if not line or "messagebox" not in line:
            continue
        head = line.split(None, 1)[0]
        if head.isdigit() and "grep" not in line:
            pids.append(int(head))
    return pids


def kill_all(dry_run: bool) -> tuple[int, int]:
    """SIGKILL, twice: a stopping emulator can still be mid-exit after the first.

    Defunct entries are skipped: a zombie cannot be killed, only reaped by its
    parent, and counting it as a survivor reads as a failure that is not one.
    """
    signalled: set[int] = set()
    for _ in range(2):
        targets = running_emulators() + messagebox_pids()
        targets = [pid for pid in targets if process_state(pid) != "Z"]
        if not targets:
            break
        signalled.update(targets)
        if not dry_run:
            for pid in targets:
                try:
                    os.kill(pid, 9)
                except OSError:
                    pass
        time.sleep(1.0)
    return len(signalled), len(running_emulators()) + len(messagebox_pids())


def reference_hash(name: str) -> str | None:
    """Expected hash for *name*: explicit env map, else the backup copy's."""
    if name in EXPECTED:
        return EXPECTED[name]
    backup = os.path.join(BACKUP, name)
    if os.path.exists(backup):
        return sha256(backup)
    return None


def harvest(dry_run: bool) -> list[str]:
    """Copy whatever differs from the reference into a dated evidence folder."""
    require_dirs()
    changed = {}
    for name in TRACKED:
        path = os.path.join(GAME, name)
        reference = reference_hash(name)
        if os.path.exists(path) and reference is not None and \
                sha256(path) != reference:
            changed[name] = path
    if not changed:
        return []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = os.path.join(EVIDENCE, stamp)
    if not dry_run:
        os.makedirs(target, exist_ok=True)
        for name, path in changed.items():
            shutil.copy2(path, os.path.join(target, name))
    return [f"{target}/{name}" for name in changed]


def restore(dry_run: bool, allow_install_restore: bool) -> list[str]:
    require_dirs()
    problems = []
    for name in TRACKED:
        reference = reference_hash(name)
        backup = os.path.join(BACKUP, name)
        target = os.path.join(GAME, name)
        if not os.path.exists(backup):
            problems.append(f"no backup for {name}")
            continue
        if os.path.exists(target) and reference is not None and \
                sha256(target) == reference:
            continue
        if dry_run or not allow_install_restore:
            problems.append(f"{name} differs from the reference")
            continue
        shutil.copy2(backup, target)
    for name in TRACKED:
        reference = reference_hash(name)
        target = os.path.join(GAME, name)
        if not os.path.exists(target):
            problems.append(f"{name} missing")
        elif reference is not None and sha256(target) != reference:
            problems.append(f"{name} does not match the reference")
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report only")
    ap.add_argument("--keep", action="store_true",
                    help="kill and harvest, do not restore the install")
    args = ap.parse_args(argv[1:])

    killed, _ = kill_all(args.check)
    survivors = running_emulators() + messagebox_pids()
    if args.check:
        print(f"emulators running: {killed}")
    else:
        print(f"emulators killed: {killed}; still running: {len(survivors)}")
    for pid in survivors:
        print(f"  survivor pid {pid}")
    for pid in zombies():
        print(f"  defunct pid {pid} (unreaped child of {parent_command(pid)})")

    harvested = harvest(args.check)
    if harvested:
        print("harvested before restore:")
        for path in harvested:
            print(f"  {path}")
    else:
        print("harvested: nothing (install already matches the reference)")

    if args.keep:
        print("restore skipped (--keep)")
        return 0
    problems = restore(args.check, allow_install_restore=not args.check)
    if problems:
        print("restore problems:")
        for item in problems:
            print(f"  {item}")
        return 1
    print("install: reference hashes verified" if not args.check else "install: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
