#!/usr/bin/env python3
"""Client for DOSBox-X's in-process MCP server (JSON-RPC 2.0 over loopback TCP).

Start DOSBox-X with `-mcp <port>` (default 8386) and this talks to it. The
server is real MCP (`initialize`, `tools/list`, `tools/call`, protocol
2025-03-26), so an MCP client such as opencode can use
`contrib/mcp/mcp_bridge.py` to expose it over stdio instead.

Tools (from `src/mcp/mcp_server.cpp`):

    status            emulator / screen / mouse state
    screenshot        {path?}                           renderer frame
    key               {key}                             guest keypress
    type              {text}                            typed text
    mouse_move        {x,y,steps?}
    mouse_click       {x?,y?,button?}
    mouse_down/up     {button}
    wait_stable       {timeout_ms?,interval_ms?}
    mem_read          {address,length}                  hex, max 4096
    mem_write         {address,bytes}
    trace_start       {instructions?}                   needs core=normal
    trace_on_poll     {instructions?}
    trace_read        {count?}

Usage:
    dosbox_mcp_jsonrpc.py --port 8386 --list
    dosbox_mcp_jsonrpc.py --port 8386 --call status
    dosbox_mcp_jsonrpc.py --port 8386 --call mem_read --args '{"address":270336,"length":64}'
"""

from __future__ import annotations

import argparse
import json
import socket
import sys


class McpClient:
    """Minimal MCP client over newline-delimited JSON-RPC on TCP."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8386,
                 timeout: float = 30.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buffer = b""
        self.next_id = 0

    # -- framing ---------------------------------------------------------
    def _readline(self) -> str:
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("DOSBox-X MCP server closed the connection")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def _send(self, message: dict) -> None:
        self.sock.sendall((json.dumps(message) + "\n").encode())

    # -- protocol --------------------------------------------------------
    def initialize(self) -> dict:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26",
                               "capabilities": {},
                               "clientInfo": {"name": "ef2000-archaeology",
                                              "version": "1.0"}}})
        result = self._await(self.next_id)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def _await(self, want_id: int) -> dict:
        while True:
            line = self._readline().strip()
            if not line:
                continue
            message = json.loads(line)
            if message.get("id") == want_id:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})
            # notifications / other ids: ignore

    def request(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method,
                    "params": params or {}})
        return self._await(self.next_id)

    def tools(self) -> list[dict]:
        return self.request("tools/list").get("tools", [])

    def call(self, name: str, arguments: dict | None = None) -> dict:
        return self.request("tools/call",
                            {"name": name, "arguments": arguments or {}})

    # -- convenience -----------------------------------------------------
    def mem_read(self, address: int, length: int) -> bytes:
        result = self.call("mem_read", {"address": address, "length": length})
        return hex_to_bytes(extract_hex(result))

    def read_u32(self, address: int) -> int:
        return int.from_bytes(self.mem_read(address, 4), "little")

    def read_cstr(self, address: int, limit: int = 64) -> str:
        raw = self.mem_read(address, limit)
        return raw.split(b"\0", 1)[0].decode("latin-1", "replace")

    def key(self, name: str) -> dict:
        # The tool takes a chord under "keys" (see the MCP schema), not "key".
        return self.call("key", {"keys": name})

    def close(self) -> None:
        self.sock.close()


def extract_hex(result: dict) -> str:
    """Pull the "hex" field out of a mem_read payload.

    The tool answers with a JSON document in a text content block, e.g.
    {"address":270010148,"hex":"4d4953...","length":16}. Stripping non-hex
    characters from the raw JSON would fold in letters from the field names
    ("address" contributes a,d,d,e), shifting every read by a byte or two.
    """
    for block in result.get("content", []) or []:
        if block.get("type") != "text":
            continue
        try:
            payload = json.loads(block.get("text", "{}"))
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and "hex" in payload:
            return payload["hex"]
    return ""


def payload_text(result: dict) -> str:
    """MCP tool results carry content blocks; join the text ones."""
    parts: list[str] = []
    for block in result.get("content", []) or []:
        if block.get("type") == "text":
            parts.append(block.get("text", ""))
    if not parts and isinstance(result, dict):
        parts.append(json.dumps(result))
    return "".join(parts)


def hex_to_bytes(text: str) -> bytes:
    cleaned = "".join(ch for ch in text if ch in "0123456789abcdefABCDEF")
    if len(cleaned) % 2:
        cleaned = cleaned[:-1]
    return bytes.fromhex(cleaned)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8386)
    ap.add_argument("--list", action="store_true", help="list tools and exit")
    ap.add_argument("--call", metavar="TOOL")
    ap.add_argument("--args", default="{}")
    ap.add_argument("--init", action="store_true", help="print initialize result")
    args = ap.parse_args(argv[1:])

    client = McpClient(args.host, args.port)
    try:
        info = client.initialize()
        if args.init:
            print(json.dumps(info, indent=2))
        if args.list:
            for tool in client.tools():
                print(f"{tool.get('name'):<16} {tool.get('description','')[:70]}")
        if args.call:
            result = client.call(args.call, json.loads(args.args))
            print(payload_text(result))
            if result.get("isError"):
                return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
