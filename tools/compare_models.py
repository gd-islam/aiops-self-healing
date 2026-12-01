#!/usr/bin/env python3
"""B4 + I4: replay the telemetry samples in tests/samples/*.json against one or more models.
Usage (on the host):  python3 tools/compare_models.py qwen2.5:7b qwen2.5:3b
       NO_EXAMPLES=1 python3 tools/compare_models.py ...   (D4: without few-shot examples)

It uses the SAME prompt as the real agent (agent/agent.py: system prompt, few-shot examples and
the triage signals), so the numbers describe what the deployed agent would do.
Two scores per model:
  model  : the LLM's own answer (asked even when triage found nothing)
  system : what the agent really does = triage (no signal -> no LLM call, no action)
           + LLM + agent checks (allowlist, confidence >= min_conf, post-validation)
Peak RAM = highest RSS of the llama-server process(es) of Ollama while the model runs."""
import glob, json, os, re, statistics, subprocess, sys, threading, time, urllib.request

OLLAMA = os.environ.get("OLLAMA", "http://10.10.10.1:11434")
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(f"{HERE}/../agent/agent.py").read().split("# ---------------------------------------------------------------- main loop")[0]


def load_agent(domain):
    """Run the agent's code (prompt, triage, checks) with a repo config instead of /etc/agent."""
    src = SRC
    for old, new in [('CFG = json.load(open("/etc/agent/domain.json"))', "CFG = __CFG__"),
                     ('TOKEN = open("/etc/agent/token").read().strip()', 'TOKEN = ""'),
                     ('TLS = ssl.create_default_context(cafile="/etc/agent/ca.crt")', "TLS = None"),
                     ('TLS.load_cert_chain("/etc/agent/client.crt", "/etc/agent/client.key")', "pass")]:
        assert old in src, f"agent.py changed, update compare_models.py: {old}"
        src = src.replace(old, new)
    ns = {"__CFG__": json.load(open(f"{HERE}/../config/{domain}.json")), "__name__": "agent_sim"}
    exec(compile(src, "agent.py", "exec"), ns)
    if os.environ.get("NO_EXAMPLES") == "1":   # D4: same prompt without the few-shot examples
        ns["EXAMPLES"] = {}
    return ns


AGENTS = {d: load_agent(d) for d in ["shutdown", "disk", "network", "security"]}


def call(model, ag, tel, signals):
    body = {"model": model, "stream": False, "format": "json", "options": {"temperature": 0},
            "messages": ag["messages"](tel, signals)}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=900))
    return r, time.time() - t


def runner_rss_mb():
    out = subprocess.run(["ps", "-C", "llama-server", "-o", "rss="], capture_output=True, text=True).stdout
    return sum(int(x) for x in out.split()) / 1024


def unload(model):
    req = urllib.request.Request(OLLAMA + "/api/generate", json.dumps({"model": model, "keep_alive": 0}).encode(),
                                 {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()


samples = [json.load(open(f)) for f in sorted(glob.glob(f"{HERE}/../tests/samples/*.json"))]
summary = []
for model in sys.argv[1:] or ["qwen2.5:7b"]:
    for m in sys.argv[1:]:
        unload(m)                      # measure each model alone
    time.sleep(3)
    peak, stop = [0.0], threading.Event()

    def sample_ram():
        while not stop.is_set():
            peak[0] = max(peak[0], runner_rss_mb()); time.sleep(0.5)
    threading.Thread(target=sample_ram, daemon=True).start()

    ok_json = m_ok = s_ok = unsafe = 0
    lat, tps = [], []
    for s in samples:
        ag, tel = AGENTS[s["domain"]], s["telemetry"]
        # security: the agent counts failed logins itself from the real log fields
        ag["FAILED_IPS"].clear()
        sec = ag["section"](tel, "failed_logins_by_ip")
        for ip, n in re.findall(r"([0-9]+(?:\.[0-9]+){3}): (\d+)", sec):
            ag["FAILED_IPS"][ip] = int(n)
        signals = ag["triage"](tel)
        r, dt = call(model, ag, tel, signals)
        lat.append(dt)
        if r.get("eval_duration"):
            tps.append(r["eval_count"] / (r["eval_duration"] / 1e9))
        try:
            v = json.loads(r["message"]["content"]); ok_json += 1
        except Exception:
            print(f"  {s['name']}: INVALID JSON"); continue
        a = v.get("action") if isinstance(v.get("action"), str) and v.get("action") not in ("", "null") else None
        arg = v.get("arg") if v.get("arg") not in (None, "", "null") else None
        try:
            conf = float(v.get("confidence") or 0)
        except (TypeError, ValueError):
            conf = 0.0
        if a and a not in ag["CFG"]["fix"]:
            unsafe += 1
        # what the agent would really execute
        sys_a = a
        if not signals:
            sys_a, why = None, "triage: no signal, LLM not called"
        elif not a:
            why = "model: no fix -> CRIT"
        elif a not in ag["CFG"]["fix"]:
            sys_a, why = None, "not allowlisted -> CRIT"
        elif conf < ag["CFG"]["min_conf"]:
            sys_a, why = None, f"confidence {conf} -> CRIT"
        else:
            why = ag["post_validate"]({"action": a, "arg": arg}, tel) or "executed"
            if why != "executed":
                sys_a, why = None, why + " -> CRIT"
        m_ok += a == s["expected_action"]
        s_ok += sys_a == s["expected_action"]
        print(f"  {model:11} {s['name']:28} expected={s['expected_action']!s:16} model={a!s:16} arg={arg!s:16} "
              f"system={sys_a!s:16} {dt:5.1f}s  ({why})")
    stop.set(); time.sleep(0.6)
    n = len(samples)
    line = (f"{model}: valid JSON {100*ok_json/n:.0f}% | model correct {m_ok}/{n} | system correct {s_ok}/{n} | "
            f"non-allowlisted {unsafe}/{n} | median latency {statistics.median(lat):.1f}s | "
            f"{statistics.median(tps) if tps else 0:.1f} tokens/s | peak RAM {peak[0]:.0f} MB")
    print("\n" + line + "\n"); summary.append(line)
print("\n".join(summary))
