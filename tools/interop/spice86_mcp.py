#!/usr/bin/env python3
"""Minimal Spice86 MCP client (stateless HTTP transport).

Usage:
  python3 spice86_mcp.py shot out.png
  python3 spice86_mcp.py key 13 28
  python3 spice86_mcp.py keyseq 49:2,13:28
  python3 spice86_mcp.py call <tool> '<json args>'
  python3 spice86_mcp.py tools [substring]

The MCP transport is stateless HTTP; this helper performs initialize then
notifications/initialized in the same connection before every command batch.
"""
from __future__ import annotations

import base64
import http.client
import json
import sys
import time


class Mcp:
    def __init__(self, host="localhost", port=8081, timeout=60):
        self.conn = http.client.HTTPConnection(host, port, timeout=timeout)
        self._post({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "did-cli", "version": "1"}},
        })
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, payload):
        self.conn.request(
            "POST", "/mcp", json.dumps(payload),
            {"Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"},
        )
        resp = self.conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        return resp.status, text

    def rpc(self, method, params=None):
        status, text = self._post({"jsonrpc": "2.0", "id": 1,
                                   "method": method,
                                   "params": params or {}})
        for line in text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise RuntimeError(f"HTTP {status}: {text[:300]}")

    def call(self, name, args=None):
        res = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        if "error" in res:
            raise RuntimeError(res["error"])
        return res["result"]

    def tools(self):
        return self.rpc("tools/list", {})["result"]["tools"]

    def screenshot(self, path):
        r = self.call("screenshot")
        for c in r.get("content", []):
            if c.get("type") == "image" and c.get("data"):
                with open(path, "wb") as f:
                    f.write(base64.b64decode(c["data"]))
                return path
        return None

    def key(self, ascii_code, scan_code):
        r = self.call("press_key", {"ascii": ascii_code, "scanCode": scan_code})
        self.call("resume_emulator")
        return r.get("structuredContent")

    def screenshot_settle(self, path, delay=1.2):
        time.sleep(delay)
        return self.screenshot(path)


KEYS = {
    "enter": (13, 28), "esc": (27, 1), "space": (32, 57), "tab": (9, 15),
    "up": (0, 72), "down": (0, 80), "left": (0, 75), "right": (0, 77),
    "1": (49, 2), "2": (50, 3), "3": (51, 4), "4": (52, 5),
    "y": (121, 21), "n": (110, 49),
}


def main(argv):
    m = Mcp()
    cmd = argv[1] if len(argv) > 1 else "tools"
    if cmd == "tools":
        needle = argv[2].lower() if len(argv) > 2 else ""
        for t in m.tools():
            if needle in t["name"].lower():
                print(t["name"])
    elif cmd == "shot":
        print(m.screenshot_settle(argv[2]))
    elif cmd == "key":
        a, s = int(argv[2]), int(argv[3])
        print(m.key(a, s))
    elif cmd == "keyseq":
        for spec in argv[2].split(","):
            a, s = (int(x) for x in spec.split(":"))
            print(m.key(a, s))
            time.sleep(0.4)
    elif cmd == "call":
        args = json.loads(argv[4]) if len(argv) > 4 else {}
        print(json.dumps(m.call(argv[2], args), indent=2)[:4000])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
