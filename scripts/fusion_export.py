#!/usr/bin/env python3
"""Export STEP files from the active Autodesk Fusion design through Fusion's local MCP server.

    python fusion_export.py OUT_DIR [--url http://127.0.0.1:27182/mcp]

Writes OUT_DIR/<design>_assembly.step (whole design, assembled positions) and one
STEP per component with bodies (local coordinates). Hidden occurrences are switched
on only for the export and restored afterwards (a hidden component exports as an
EMPTY STEP - the classic cause of "the file has no geometry").
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request

SCRIPT = r'''
import adsk.core, adsk.fusion, os, re
OUT = __OUT__
def run(_context: str):
    app = adsk.core.Application.get()
    des = adsk.fusion.Design.cast(app.activeProduct)
    root = des.rootComponent
    em = des.exportManager
    hidden = [o for o in root.allOccurrences if not o.isLightBulbOn]
    for o in hidden:
        o.isLightBulbOn = True
    safe = lambda s: re.sub(r'[^A-Za-z0-9_.-]+', '_', s).strip('_')
    asm = os.path.join(OUT, safe(app.activeDocument.name) + '_assembly.step')
    em.execute(em.createSTEPExportOptions(asm, root))
    print('ASSEMBLY', asm)
    done = set()
    for o in root.allOccurrences:
        c = o.component
        if c.bRepBodies.count == 0 or c.name in done:
            continue
        done.add(c.name)
        p = os.path.join(OUT, safe(c.name) + '.step')
        em.execute(em.createSTEPExportOptions(p, c))
        print('PART', c.name, '->', p)
    for o in hidden:
        o.isLightBulbOn = False
    print('restored hidden occurrences:', len(hidden))
'''


class MCP:
    def __init__(self, url):
        self.url, self.i = url, 0
        self.hdr = {"Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2025-06-18"}

    def call(self, method, params=None):
        self.i += 1
        body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not method.startswith("notifications/"):
            body["id"] = self.i
        req = urllib.request.Request(self.url, json.dumps(body).encode(), self.hdr)
        resp = urllib.request.urlopen(req, timeout=600)
        if resp.headers.get("Mcp-Session-Id"):
            self.hdr["Mcp-Session-Id"] = resp.headers["Mcp-Session-Id"]
        raw = resp.read().decode()
        if raw.startswith(("event:", "data:")):
            raw = [l[5:] for l in raw.splitlines() if l.startswith("data:")][-1]
        return json.loads(raw) if raw.strip() else {}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir")
    ap.add_argument("--url", default="http://127.0.0.1:27182/mcp")
    a = ap.parse_args()
    out = os.path.abspath(os.path.expanduser(a.out_dir))
    os.makedirs(out, exist_ok=True)
    m = MCP(a.url)
    try:
        m.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "technical-drawings", "version": "1"}})
    except urllib.error.URLError as e:
        raise SystemExit(f"Fusion MCP not reachable at {a.url} ({e}). Is Fusion open?")
    m.call("notifications/initialized")
    r = m.call("tools/call", {"name": "fusion_mcp_execute", "arguments": {
        "featureType": "script",
        "object": {"script": SCRIPT.replace("__OUT__", repr(out)), "language": "python"}}})
    if "error" in r:
        raise SystemExit(r["error"])
    print("\n".join(c.get("text", "") for c in r["result"].get("content", [])))


if __name__ == "__main__":
    main()
