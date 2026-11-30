#!/usr/bin/env python3
"""Minimal Linux client for DOSBox-X's agent (JSON-RPC over a unix socket).

The shipped Python client only speaks Windows named pipes and refuses every
other transport, and the unix-socket transport in the emulator was a stub until
it was implemented here. This is the client side: one JSON object per line, the
same envelope (`{"jsonrpc":"2.0","id":...,"method":...,"params":...}`) the
Windows client sends.

Usage:
    agent_client.py --socket /tmp/opencode/dosbox-agent.sock --call agent.capabilities
"""
from __future__ import annotations

import argparse
import base64
import itertools
import json
import os
import socket
import sys
import time


class Agent:
    def __init__(self, path: str, timeout: float = 30.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.buffer = b""
        self.ids = itertools.count(1)

    def call(self, method: str, params: dict | None = None) -> dict:
        ident = f"c{next(self.ids)}"
        request = {"jsonrpc": "2.0", "id": ident, "method": method}
        if params is not None:
            request["params"] = params
        self.sock.sendall((json.dumps(request) + "\n").encode())
        while True:
            while b"\n" not in self.buffer:
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError("agent closed the connection")
                self.buffer += chunk
            line, self.buffer = self.buffer.split(b"\n", 1)
            if not line.strip():
                continue
            message = json.loads(line)
            if message.get("id") != ident:
                continue
            if "error" in message:
                raise RuntimeError(message["error"])
            return message.get("result", {})

    # -- convenience -----------------------------------------------------
    def capabilities(self):
        return self.call("agent.capabilities")

    def start(self, command: str, arguments=(), mount_path: str | None = None,
              break_at: str = "entry"):
        params = {"target": {"command": command,
                             "arguments": list(arguments)},
                  "break_at": break_at}
        if mount_path:
            params["mounts"] = [{"drive": "C", "host_path": mount_path}]
        return self.call("session.start", params)

    def continue_(self, session: str):
        return self.call("execution.continue", {"session_id": session})

    def wait(self, session: str, operation: str, timeout_ms: int):
        return self.call("execution.wait",
                         {"session_id": session, "operation_id": operation,
                          "timeout_ms": timeout_ms})

    def registers(self, session: str):
        return self.call("state.get_registers", {"session_id": session})

    def read_linear(self, session: str, offset: int, length: int) -> bytes:
        result = self.call("memory.read", {
            "session_id": session,
            "address": {"space": "linear", "offset": f"0x{offset:08x}"},
            "length": length})
        return base64.b64decode(result["data_base64"])

    def read_segmented(self, session: str, segment: int, offset: int,
                       length: int) -> bytes:
        result = self.call("memory.read", {
            "session_id": session,
            "address": {"space": "segmented", "segment": f"0x{segment:04x}",
                        "offset": f"0x{offset:08x}"},
            "length": length})
        return base64.b64decode(result["data_base64"])

    def read_physical(self, session: str, offset: int, length: int) -> bytes:
        result = self.call("memory.read", {
            "session_id": session,
            "address": {"space": "physical", "offset": f"0x{offset:08x}"},
            "length": length})
        return base64.b64decode(result["data_base64"])

    def cr3(self, session: str) -> int:
        value = self.registers(session).get("control", {}).get("cr3", "0x0")
        return int(value, 16)

    def read_linear_phys(self, session: str, linear: int, length: int) -> bytes:
        """Read a linear address by walking the page tables with CR3.

        The agent's linear path goes through DOSBox's TLB and reports
        page_not_present for some guest pages (the stack among them); walking
        the tables and reading physically bypasses it.
        """
        import struct
        directory = self.cr3(session) & 0xFFFFF000
        out = bytearray()
        for index in range(length):
            va = (linear + index) & 0xFFFFFFFF
            pde = struct.unpack("<I", self.read_physical(session, directory + (va >> 22) * 4, 4))[0]
            if not (pde & 1):
                raise RuntimeError(f"page not present at {va:#x} (PDE)")
            if pde & 0x80:
                base = (pde & 0xFFC00000) + (va & 0x3FFFFF)
            else:
                table = pde & 0xFFFFF000
                pte = struct.unpack("<I", self.read_physical(session, table + ((va >> 12) & 0x3FF) * 4, 4))[0]
                if not (pte & 1):
                    raise RuntimeError(f"page not present at {va:#x} (PTE)")
                base = (pte & 0xFFFFF000) | (va & 0xFFF)
            out += self.read_physical(session, base, 1)
        return bytes(out)

    def break_exec(self, session: str, segment: int, offset: int, once=False):
        return self.call("breakpoints.create", {
            "session_id": session, "kind": "execution",
            "address": {"space": "segmented", "offset": f"0x{offset:08x}",
                        "segment": f"0x{segment:04x}"},
            "once": once})

    def break_memory(self, session: str, linear: int, once=False):
        return self.call("breakpoints.create", {
            "session_id": session, "kind": "memory_change",
            "address": {"space": "linear", "offset": f"0x{linear:08x}"},
            "once": once})

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--socket", default="/tmp/opencode/dosbox-agent.sock")
    ap.add_argument("--call", default="agent.capabilities")
    ap.add_argument("--params", default="")
    args = ap.parse_args(argv[1:])
    agent = Agent(args.socket)
    try:
        params = json.loads(args.params) if args.params else None
        print(json.dumps(agent.call(args.call, params), indent=1))
    finally:
        agent.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
