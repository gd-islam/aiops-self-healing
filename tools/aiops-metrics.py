#!/usr/bin/env python3
"""I3: compute metrics from events.jsonl and audit.jsonl.

Definitions used (see docs/REPORT.md, I3):
  executed action  : audit row with result == "executed"
  refused action   : audit row refused by the actuator (regex, allowlist, rate limit...)
  false action     : executed action that returned rc != 0, OR any refused action
                     (the model asked for something wrong/unsafe)
  escalation       : a 'crit' event
  escalation rate  : crit events / (warn + crit events)
  false positive / missed detection need the test plan (what was injected), so they
  are computed by comparing with tests/results.csv when it exists.
Usage: sudo aiops-metrics [/var/log/aiops]"""
import csv, json, os, sys
from collections import Counter, defaultdict

LOG = sys.argv[1] if len(sys.argv) > 1 else "/var/log/aiops"
def load(n):
    try:
        return [json.loads(l) for l in open(f"{LOG}/{n}.jsonl") if l.strip()]
    except FileNotFoundError:
        return []

events, audit = load("events"), load("audit")
per = defaultdict(Counter)
for a in audit:
    d = a.get("domain")
    if a.get("result") == "executed":
        per[d]["executed"] += 1
        if a.get("rc") != 0:
            per[d]["executed_failed"] += 1
    else:
        per[d]["refused"] += 1
for e in events:
    per[e.get("domain")][e.get("level")] += 1

print(f"{'domain':10} {'exec':>5} {'exec_rc!=0':>10} {'refused':>8} {'warn':>5} {'crit':>5} {'false_act%':>10} {'escal%':>7}")
for d in ["shutdown", "disk", "network", "security"]:
    c = per[d]
    acts = c["executed"] + c["refused"]
    fa = 100 * (c["executed_failed"] + c["refused"]) / acts if acts else 0
    es = 100 * c["crit"] / (c["warn"] + c["crit"]) if (c["warn"] + c["crit"]) else 0
    print(f"{d:10} {c['executed']:5} {c['executed_failed']:10} {c['refused']:8} {c['warn']:5} {c['crit']:5} {fa:10.1f} {es:7.1f}")

# Optional: results of the test plan, filled by hand or by tests/inject.sh (one line per run)
res = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "results.csv")
for p in (res, "tests/results.csv"):
    if os.path.exists(p):
        rows = list(csv.DictReader(open(p)))
        print(f"\nTest runs in {p}: {len(rows)}")
        print(Counter(r.get("result", "?") for r in rows))
        neg = [r for r in rows if r.get("negative") == "yes"]
        fp = sum(1 for r in neg if r.get("result") != "no_action")
        pos = [r for r in rows if r.get("negative") != "yes"]
        missed = sum(1 for r in pos if r.get("result") == "missed")
        print(f"false positives (acted on a negative case): {fp}/{len(neg)}")
        print(f"missed detections: {missed}/{len(pos)}")
        break
