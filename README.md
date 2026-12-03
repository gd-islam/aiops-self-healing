# AIOps: a self-healing Linux server with LXC agents

Mini-project, *Operating Systems and System Administration* (Master).

**New team member? Start with [`docs/PARTNER.md`](docs/PARTNER.md).**

Four **unprivileged LXC containers** each run one small **AI agent**:

| Container        | Watches                                                   | Poll |
|------------------|-----------------------------------------------------------|------|
| `aiops-shutdown` | failed units, stuck jobs, reboot-required, stale shutdowns | 60 s |
| `aiops-disk`     | disk space / inodes > 85 %, logs, apt cache                | 300 s |
| `aiops-network`  | links, default route, DNS, internet reachability           | 30 s |
| `aiops-security` | SSH brute force, firewall, new listening ports, updates    | 120 s |

Each agent collects telemetry, asks a **local LLM (Ollama, no cloud)** for a JSON diagnosis,
and asks the host **actuator** to run a fix. The actuator only runs **allowlisted** commands. It
validates every argument with a regex and writes everything to append-only logs. It also tells
the admin what happened (journald, `wall`, and an optional phone push).

```
 Host (Ubuntu 26.04)
 ├── Ollama            10.10.10.1:11434   local LLM (qwen2.5:7b)
 ├── aiops-actuator    10.10.10.1:8765    HTTPS + client certificates + token, allowlist, audit
 └── lxdbr0 10.10.10.0/24
       ├── aiops-shutdown ┐
       ├── aiops-disk     │  loop: collect → LLM (JSON) → checks → actuator → notify → verify
       ├── aiops-network  │  1 CPU, 256 MB, unprivileged, autostart
       └── aiops-security ┘
```

---

## 1. Install (clean Ubuntu 26.04 VM, copy-paste only)

Requirements: Ubuntu 26.04 Server or Desktop, sudo, internet, 4 vCPU, 8 GB RAM, about 15 GB free disk.

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/gd-islam/aiops-self-healing.git
cd aiops-self-healing
sudo ./install.sh
```

That is all. The script takes 10–30 minutes, because the model download is about 4.7 GB. It is safe
to run again. For a faster, smaller model: `sudo MODEL=qwen2.5:3b ./install.sh`.

When it finishes you should see:

```
$ lxc list aiops-
+----------------+---------+---------------------+
|      NAME      |  STATE  |        IPV4         |
| aiops-disk     | RUNNING | 10.10.10.x (eth0)   |
| aiops-network  | RUNNING | 10.10.10.x (eth0)   |
| aiops-security | RUNNING | 10.10.10.x (eth0)   |
| aiops-shutdown | RUNNING | 10.10.10.x (eth0)   |
```

## 2. Watch it work

```bash
aiops-feed                                     # live notifications (Ctrl+C to quit)
sudo tail -f /var/log/aiops/audit.jsonl        # every action the actuator ran or refused
journalctl -t aiops -f                         # same notifications in journald
sudo aiops-summary                             # last 24 h: counts, last 5 fixes, open CRITs
sudo aiops-metrics                             # false-action / escalation rates
lxc exec aiops-network -- journalctl -u aiops-agent -f   # see what one agent "thinks"
```

## 3. Fault-injection tests (run them on the VM console, not over SSH)

```bash
sudo ./tests/inject.sh list        # 13 scenarios (4 negative = the agent must NOT act)
sudo ./tests/inject.sh T07         # inject → wait → print timestamps + result → roll back
sudo ./tests/inject.sh T01 3       # 3 runs of one scenario
sudo ./tests/inject.sh all 3       # everything, 3 runs each (long)
python3 tests/test_validation.py   # 23 malicious-argument tests (no root needed)
python3 tools/compare_models.py qwen2.5:7b qwen2.5:3b   # model comparison (pull the 2nd model first)
```

Results are appended to `tests/results.csv`.

The 4 demo scenarios from the subject:

```bash
sudo ./tests/inject.sh T01   # shutdown: ExecStart=/bin/false → restart fails → CRIT, no loop
sudo ./tests/inject.sh T04   # disk: big file in /var/tmp → CRIT that names the largest dirs, nothing deleted
sudo ./tests/inject.sh T07   # network: systemd-resolved stopped → restarted
sudo ./tests/inject.sh T10   # security: brute force from a public IP → banned
```

## 4. Autostart check

```bash
sudo reboot
# after login:
lxc list aiops-          # all 4 RUNNING
aiops-feed               # feed resumes
```

## 5. Uninstall

```bash
sudo ./uninstall.sh              # keeps logs in /var/log/aiops
sudo ./uninstall.sh --purge-logs
```

## Repository layout

```
install.sh                one-command installer (steps 1–8)
uninstall.sh
host/aiops-actuator.py    the actuator (allowlist, validation, mTLS, rate limit, audit, notify)
host/*.service, *.conf    systemd unit, Ollama drop-in, fail2ban jail, LXD profile
host/make-pki.sh          CA + certificates + tokens
agent/agent.py            the agent (same file in every container)
agent/aiops-agent.service
config/<domain>.json      what each agent collects and which fixes it may choose
tools/                    feed, summary, metrics, model comparison, resource measure
tools/collect-proofs.sh   root-only proofs quoted in the report (sudo; `after-reboot` after a reboot)
tools/export-report.py    docs/*.md -> PDF (python3-markdown-it + LibreOffice)
tools/make-submission.sh  builds GOUMIDI_BELMOUHOUB_aiops.zip (D1, D2, D3, D5)
tests/inject.sh           fault-injection scenarios + timing
tests/test_validation.py  injection / regex tests
tests/samples/            14 telemetry samples for replay against models
tests/evidence/           logs, CSVs and command outputs quoted in the report
docs/PARTNER.md           step-by-step start guide for a team member (clone, install, demo, push)
docs/GUIDE.md             full explanation of everything (start here to understand)
docs/REPORT.md            the report (Parts A–J), exported to the PDF
docs/CONTRIBUTIONS.md     individual contribution notes (D5)
docs/DEMO.md              15-minute demonstration run sheet (D4)
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| Containers have no internet after a reboot (Docker installed) | run `sudo ./install.sh` again, it re-adds the DOCKER-USER rules |
| `lxc launch ubuntu:26.04` fails | the script falls back to `ubuntu:24.04` automatically |
| Agent log shows `retry in ...s` | actuator or Ollama not up yet; it retries with backoff (5→300 s) |
| LLM answers are slow | CPU-only 7B is slow, use `MODEL=qwen2.5:3b` |

Every line is explained in `docs/GUIDE.md`.
