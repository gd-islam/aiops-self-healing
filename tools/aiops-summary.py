#!/usr/bin/env python3
"""H3: summary of the last 24 hours.
   - number of events per domain and level
   - the last five fixes (executed write actions)
   - every CRITICAL event not followed by a 'resolved' event of the same domain
Usage: sudo aiops-summary [hours]"""
import json, sys, time
from collections import Counter

LOG = "/var/log/aiops"
hours = float(sys.argv[1]) if len(sys.argv) > 1 else 24
since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - hours * 3600))

def load(name):
    rows = []
    try:
        for line in open(f"{LOG}/{name}.jsonl"):
            try:
                r = json.loads(line)
                if r.get("ts", "") >= since:
                    rows.append(r)
            except ValueError:
                pass
    except FileNotFoundError:
        pass
    return rows

events, audit = load("events"), load("audit")
print(f"=== AIOps summary, last {hours:g} h (since {since}) ===\n")
print("Events per domain and level:")
c = Counter((e.get("domain"), e.get("level")) for e in events)
print(f"  {'domain':10} {'info':>5} {'warn':>5} {'crit':>5}")
for d in ["shutdown", "disk", "network", "security"]:
    print(f"  {d:10} {c[(d,'info')]:5} {c[(d,'warn')]:5} {c[(d,'crit')]:5}")

print("\nLast five fixes:")
fixes = [a for a in audit if a.get("result") == "executed"][-5:]
for a in fixes:
    print(f"  {a['ts']}  {a['domain']}: {a['action']} {a.get('arg') or ''} rc={a['rc']}")
if not fixes:
    print("  none")

print("\nUnresolved CRITICAL events:")
open_crit = {}
for e in events:
    if e.get("level") == "crit":
        open_crit.setdefault(e["domain"], []).append(e)
    elif "resolved" in e.get("title", ""):
        open_crit.pop(e.get("domain"), None)
n = 0
for d, lst in open_crit.items():
    for e in lst:
        n += 1
        print(f"  {e['ts']}  {e['title']}\n      {e['body'].splitlines()[0] if e['body'] else ''}")
if n == 0:
    print("  none")
