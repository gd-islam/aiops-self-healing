# Individual contribution notes (D5)

**Project:** AI-Driven Self-Healing Linux Server with LXC Agents  ·  **Date:** 5 December 2026

## Mohamed Islam GOUMIDI — student 1

**Designed:** the overall architecture: one unprivileged LXC container per domain (shutdown, disk,
network, security), a local LLM on the host (Ollama), and a root actuator that is the only thing
allowed to change the host. The LLM never gets a shell: it returns the *name* of an allowlisted
action, and the actuator checks it. He also designed the actuator allowlist and argument regexes,
the mTLS + one-token-per-domain scheme, the triage rules that decide when the LLM is called, and
the test plan T01–T13.

**Coded:** `host/aiops-actuator.py`, `host/make-pki.sh`, the systemd units and LXD profile in
`host/`, `install.sh` / `uninstall.sh`, `agent/agent.py`, `config/*.json`, `tests/inject.sh`,
`tests/test_validation.py`, and the tools in `tools/` (feed, summary, metrics, model comparison,
proof collection, report export, submission zip).

**Tested:** the two full test campaigns (13 scenarios, 3 runs each), the 23 malicious-argument
validation tests, the reboot/autostart check, the 3B vs 7B model comparison with and without
few-shot examples, and the root-only proofs quoted in the report (append-only audit log, SSH
lockout protection for `netplan_apply`).

**Hardest problem I solved:** on the first run, before any triage rules, the 3B model said the
firewall was off because the `ufw` output was in French, and the disk agent cleaned the apt cache
at 53 % for no reason. The fix was to let exact rules decide *whether* something is wrong and use
the LLM only to pick an allowlisted fix and explain it.

<div class="pagebreak"></div>

## Nadjib Abderrahim BELMOUHOUB — student 2

**Designed:** the reproducibility check of the project: installing it from the README on a second,
independent Ubuntu 26.04 machine (a laptop that also runs Docker), to prove the install works
outside the machine it was developed on.

**Coded:** the final versions of the submission documents: this contribution page and the report
cover page.

**Tested:** a clean install on the second machine with `MODEL=qwen2.5:3b ./install.sh`, the
`demo check` readiness test, and the four demonstration scenarios on that machine: T07 (network,
DNS stopped), T01 (shutdown, broken unit, escalation without a restart loop), T05 (disk, apt cache
full) and T10 (security, SSH brute force banned). Results on that machine: `demo check` READY,
T01 escalated (one restart, then CRIT, no loop), T05 fixed with `apt_clean`, T10 fixed (attacker
IP banned), and T07 fixed with `restart_resolved` after the test-script fix below.

**Hardest problem I solved:** on my machine T07 failed (`wrong_action`) although it passed 3/3 on
Islam's. The test stopped `systemd-resolved`, but on this Ubuntu install the service is also
started by two socket units (`systemd-resolved-varlink.socket`, `systemd-resolved-monitor.socket`),
so systemd brought DNS back by itself within seconds. The agent saw a half-broken state for minutes
and finally chose `restart_networkd` instead of `restart_resolved`. I changed `tests/inject.sh` to
stop the two sockets with the service (and start them again in the rollback). After that T07
passed: DNS failure detected in 12 s and fixed with `restart_resolved`. The lesson for us: a fault
injection must really hold the fault, or the test measures systemd instead of the agent.
