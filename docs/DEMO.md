# 15-minute demonstration — run sheet (D4)

Required by the assignment: **boot the VM, show the four containers autostarting, run 4 fault
scenarios, show notifications.** Everything below is copy-paste. Print this page.

## Before you go in (the day before + 10 min before)

1. **Rehearse once, end to end, with a stopwatch.** Same order as below.
2. 10 min before: `cd ~/Documents/lsa_project/aiops-self-healing` and
   `sudo ./tests/inject.sh demo check` → must end with `READY`. It also rolls back any leftover
   test and loads the model into RAM for 30 min (otherwise the first answer takes ~20 s more).
3. Terminal font big enough for a projector (Ctrl + several times). Phone with ntfy open if you
   set up `/etc/aiops/ntfy_url`.
4. **Don't rehearse T10 in the 16 minutes before the demo.** The security agent reads the last
   15 min of SSH logs, so it would ban the rehearsal's attacker IP instead of the new one.
   `demo check` and `demo T10` refuse and tell you the time when it is safe again.
5. Have `docs/REPORT.pdf` open in a second window (architecture, results tables) as backup.

**Why the demo is fast:** `inject.sh demo Txx` injects the fault and then **restarts that
domain's agent**, which runs a cycle immediately. Normally detection waits for the polling interval
(network 30 s, shutdown 60 s, security 120 s, disk 300 s). Say this out loud, once: the measured
MTTD/MTTR with real intervals are in the report, Part I (39 runs, all passed).

## Terminal layout

| Terminal A (left, keep open) | Terminal B (right, you type here) |
|---|---|
| `aiops-feed` (live notifications from all 4 agents) | the commands below |

## Timeline

| Time | What you do | What you say (short) |
|---|---|---|
| **0:00–2:00** | `sudo reboot`. While it boots: explain the architecture (draw or show the diagram in the report intro). | Host = Ollama + actuator. 4 unprivileged LXC containers, 1 agent each. The LLM never gets a shell: the agent sends an action **name**, the root actuator checks it against an allowlist + regex and runs it. mTLS + 1 token per domain. |
| **2:00–3:30** | Log in, open both terminals. B: `sudo ./tests/inject.sh demo check` then `sudo ./tests/inject.sh demo boot`. A: `aiops-feed` | All 4 RUNNING with no manual step. Start order: LXD → actuator + Ollama → containers by priority 40/30/20/10, 5 s apart. Point at `Errno 99`: actuator/Ollama started before the bridge had 10.10.10.1, failed, and `Restart=` brought them back 5 s later. That race is real and it's handled. |
| **3:30–5:30** | **Scenario 1 — network:** `sudo ./tests/inject.sh demo T07` (stops systemd-resolved) | Triage sees DNS fail → LLM picks `restart_resolved` → actuator runs it → audit line rc=0 → WARN in the feed. Next cycle checks it's fixed → INFO "resolved". Press Enter to roll back. |
| **5:30–8:00** | **Scenario 2 — shutdown/systemd, escalation:** `sudo ./tests/inject.sh demo T01` (a unit whose ExecStart is /bin/false) | Agent restarts the unit **once**. Next cycle it's still failed → CRIT "was applied and the problem is still there". **No restart loop** (verify step + max 3/h in agent and actuator). |
| **8:00–10:00** | **Scenario 3 — disk:** `sudo ./tests/inject.sh demo T05` (fills apt cache to 90 %) | `df` > 85 % → `apt_clean` is safe (cache only, re-downloadable). Note: in T04 (a file we didn't create) the agent never deletes it, it escalates with the largest directories. |
| **10:00–12:00** | **Scenario 4 — security:** `sudo ./tests/inject.sh demo T10` (25 failed SSH logins from 1.2.3.x). Script prints the fail2ban ban at the end. | Ban only if public IP, never admin IP, ≥ 5 real failures in the log (post-validation), 1 h bantime, reversible. In tests the model once tried to ban a private IP: the actuator refused it. |
| **12:00–13:30** | **Safety live (pick 1–2):** (a) append-only log: `sudo sh -c 'echo x > /var/log/aiops/audit.jsonl'` → *Operation not permitted*. (b) Injection attempt on the actuator (command below) → `bad arg`. | Even root can't rewrite the audit trail (`chattr +a`). The actuator never uses a shell: `x.service; reboot` fails the regex. |
| **13:30–14:30** | `sudo aiops-summary` | Notifications: this feed (jsonl), journald (`logger -t aiops`), `wall` for WARN/CRIT, ntfy on the phone. Summary = per-domain counts, last fixes, unresolved CRITs. |
| **14:30–15:00** | Stop. "Questions?" | |

Command for (b) (shutdown certificate + token, malicious argument):
```bash
sudo bash -c 'cd /etc/aiops && curl -s --cacert pki/ca.crt --cert pki/shutdown.crt --key pki/shutdown.key \
  -H "X-Token: $(cat tokens/shutdown)" https://10.10.10.1:8765/run \
  -d "{\"action\":\"restart_unit\",\"arg\":\"x.service; reboot\"}"'
```

## If something goes wrong

| Problem | Do this |
|---|---|
| `RESULT: not yet` after 4 min | Keep talking. The fix often lands a few seconds later in the feed (terminal A). Then Enter to roll back. |
| The model is slow (first call ~20 s) | You forgot `demo check`. Say "the model is loading into RAM; this is the cost of a local LLM on CPU (report H4)". |
| A scenario fails for real | Don't hide it. Roll back, show the same scenario's 3/3 result in the report (Part I table) and explain the mechanism. Teachers grade understanding. |
| Laptop doesn't come back from reboot fast | Talk through the architecture longer; skip the safety-live step. |
| Leftover state after a crash | `sudo ./tests/inject.sh rollback T07` (or the ID you ran). |

## Questions to expect (short answers)

More in `docs/GUIDE.md` §11. You will be asked to **explain any line**: reread
`agent/agent.py` `main()` (the verify step) and `host/aiops-actuator.py` (allowlist, regex,
`subprocess` with a list, never `shell=True`).

- **Why 3B and not 7B?** Measured (I4): same system score (12/14) but 3B is ~2× faster (7 s vs 12 s)
  and uses 2.2 GB instead of 5 GB. Safety doesn't depend on the model; the actuator decides.
- **Why the few-shot examples?** D4: without them the 3B model refuses to fix real disk faults
  (system 11/14 vs 12/14). With them it acts more eagerly, and the safety layers absorb that.
- **Why not just rules (monit, fail2ban)?** We use rules for *whether* something is wrong
  (triage) and the LLM for *which* allowlisted fix and a readable explanation. Without triage the
  model hallucinated a disabled firewall from French ufw output (report G4).
- **What if the LLM container is compromised?** It has one token + one certificate for one domain.
  It can only ask for that domain's allowlisted actions with valid arguments, max 3/h, all audited.
- **What happens at a bad reboot moment?** `schedule_reboot` waits 5 min, warns with `wall`, and is
  refused while apt/dpkg runs or someone is logged in (measured G5).
- **Why does MTTD differ by domain?** Polling interval: network 30 s → ~47 s mean, disk 300 s →
  ~312 s. Act and detect happen in the same cycle, so MTTR ≈ MTTD.
