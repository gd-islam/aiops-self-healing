#!/usr/bin/env bash
# Removes what install.sh created. Keeps: packages, LXD itself, Ollama + models, ufw rules,
# and the logs in /var/log/aiops (evidence!). Add --purge-logs to delete the logs too.
set -u
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
for d in shutdown disk network security; do lxc delete -f aiops-$d 2>/dev/null && echo "deleted aiops-$d"; done
lxc profile delete aiops 2>/dev/null
systemctl disable --now aiops-actuator 2>/dev/null
rm -f /etc/systemd/system/aiops-actuator.service /usr/local/bin/aiops-actuator \
      /usr/local/bin/aiops-feed /usr/local/bin/aiops-summary /usr/local/bin/aiops-metrics \
      /etc/systemd/system/ollama.service.d/aiops.conf /etc/fail2ban/jail.d/aiops.conf
systemctl daemon-reload; systemctl restart ollama fail2ban 2>/dev/null
rm -rf /etc/aiops
if [ "${1:-}" = "--purge-logs" ]; then
  chattr -a /var/log/aiops/*.jsonl 2>/dev/null; rm -rf /var/log/aiops; echo "logs deleted"
fi
echo "uninstalled"
