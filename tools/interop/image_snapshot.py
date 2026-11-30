#!/usr/bin/env python3
"""Locate the code's linear base and dump the loaded image.

The agent reads code through CS (segment offsets), but Unicorn needs linear
addresses. The code's segment base is not zero (a linear read of a CS offset
returns unrelated bytes), so the base is found by scanning linear memory for a
signature read through CS.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_client import Agent

BIN = os.environ.get("DOSBOX_X_BIN", "")
CONF = os.environ.get("DOSBOX_CONF", "/tmp/opencode/agent.conf")
ENV = os.environ.get("AGENT_CONFIG", "/tmp/opencode/agent.env")
GAME = os.environ.get("EF2000_GAME_DIR", "")
OUT = os.environ.get("SNAPSHOT_OUT", "/tmp/opencode/snapshot")
SIGNATURE_AT = 0x34E00          # known-good code, read through CS
IMAGE_BASE = 0x10000000         # dos4gnz: the whole image sits at 0x10000000
CODE_SPAN = 0x400000
DATA_LO, DATA_HI = 0x10000000, 0x10400000

os.makedirs(OUT, exist_ok=True)
subprocess.run(["pkill", "-9", "-x", "dosbox-x"], check=False)
time.sleep(1.5)
try:
    os.unlink("/tmp/opencode/dosbox-agent.sock")
except OSError:
    pass

env = dict(os.environ)
env["DISPLAY"] = ":100"
env["SDL_AUDIODRIVER"] = "dummy"
log = open("/tmp/opencode/snap-emu.log", "wb")
subprocess.Popen([BIN, "-conf", CONF, "-mcp", "127.0.0.1:5600",
                  "-agent-config", ENV, "-nolog"],
                 cwd="/tmp/opencode", env=env, stdout=log, stderr=log,
                 start_new_session=True)
for _ in range(60):
    if os.path.exists("/tmp/opencode/dosbox-agent.sock"):
        break
    time.sleep(0.5)

a = Agent("/tmp/opencode/dosbox-agent.sock", timeout=120)
print("start:", json.dumps(a.start("EF2000.EXE", ("gui",), mount_path=GAME,
                                  break_at="none"))[:50], flush=True)
time.sleep(35)
a.call("execution.pause", {"session_id": "ses-1"})
time.sleep(1)

regs = a.registers("ses-1")
cs = int(regs["segments"]["cs"], 16)
signature = a.read_segmented("ses-1", cs, SIGNATURE_AT, 16)
print("cs:", hex(cs), "signature:", signature.hex(" "), flush=True)

base = None
address = IMAGE_BASE
while address < IMAGE_BASE + 0x02000000:
    size = min(0x8000, IMAGE_BASE + 0x02000000 - address)
    try:
        data = a.read_linear("ses-1", address, size)
    except Exception:                               # noqa: BLE001
        address += size
        continue
    index = data.find(signature)
    if index >= 0:
        base = address + index - SIGNATURE_AT
        print("code found at linear", hex(address + index),
              "-> base", hex(base), flush=True)
        break
    address += size

if base is None:
    print("signature not found; cannot place the image", flush=True)
    subprocess.run(["pkill", "-9", "-x", "dosbox-x"], check=False)
    raise SystemExit(1)

# dump the code span, recording which chunks were unmapped
code = bytearray()
mapped = []
cursor = base
while cursor < base + CODE_SPAN:
    size = min(0x8000, base + CODE_SPAN - cursor)
    try:
        chunk = a.read_linear("ses-1", cursor, size)
        code += chunk
        mapped.append([cursor, len(chunk)])
    except Exception:                               # noqa: BLE001
        code += b"\x00" * size
    cursor += size
open(f"{OUT}/code.bin", "wb").write(code)

data = bytearray()
cursor = DATA_LO
while cursor < DATA_HI:
    size = min(0x8000, DATA_HI - cursor)
    try:
        data += a.read_linear("ses-1", cursor, size)
    except Exception:                               # noqa: BLE001
        data += b"\x00" * size
    cursor += size
open(f"{OUT}/data.bin", "wb").write(data)

json.dump({"code_base": base, "code_size": len(code),
           "data_base": DATA_LO, "data_size": len(data),
           "cs": cs, "eip": regs["instruction_pointer"],
           "mapped_chunks": len(mapped)}, open(f"{OUT}/meta.json", "w"), indent=1)
print("dumped code", len(code), "data", len(data), flush=True)
subprocess.run(["pkill", "-9", "-x", "dosbox-x"], check=False)
