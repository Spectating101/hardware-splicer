"""Minimal stdio MCP client for fieldcraft-cli mcp: send commands, print replies."""
import json, subprocess, sys
import os
CLI = os.environ.get("HARDWARE_SPLICER_FIELDCRAFT_CLI") or os.path.expanduser("~/.local/share/hardware-splicer/tools/fieldcraft/fieldcraft-0.9.1-linux-x86_64/bin/fieldcraft-cli")
class FC:
    def __init__(self, root):
        self.p = subprocess.Popen([CLI, "mcp", "--headless", "--automation-read-root", root, "--automation-write-root", root],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.i = 0
        self.req("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "hs", "version": "0"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    def req(self, method, params):
        self.i += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.i, "method": method, "params": params}) + "\n")
        while True:
            line = self.p.stdout.readline()
            if not line: raise RuntimeError("fieldcraft closed")
            m = json.loads(line)
            if m.get("id") == self.i: return m
    def tools(self): return self.req("tools/list", {})["result"]["tools"]
    def call(self, name, args):
        r = self.req("tools/call", {"name": name, "arguments": args})
        if "error" in r: return {"error": r["error"]}
        res = r["result"]; txt = "".join(c.get("text", "") for c in res.get("content", []))
        try: out = json.loads(txt)
        except Exception: out = txt
        return {"isError": res.get("isError", False), "out": out}
if __name__ == "__main__":
    fc = FC(sys.argv[1])
    ts = fc.tools(); print(len(ts), "tools:", [t["name"] for t in ts][:40])
