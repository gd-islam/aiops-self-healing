#!/usr/bin/env bash
# Collect the REPORT.md proofs that need root. Output: tests/evidence/06-proofs.txt
#   sudo ./tools/collect-proofs.sh                 # all sections except H1 (~4 min)
#   sudo ./tools/collect-proofs.sh after-reboot    # H1: run after 'sudo reboot'
# Notes: E3 runs the real clean_tmp 7 (deletes regular files in /tmp older than 7 days).
#        H2 stops the actuator for 2 minutes. F3 is only tested if an SSH session is open.
set -u
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")/.."
OUT=tests/evidence/06-proofs.txt
[ "${1:-}" = after-reboot ] && OUT=tests/evidence/07-after-reboot.txt
exec > >(tee "$OUT") 2>&1

sec() { echo; echo "===== $* ====="; }
# call DOMAIN JSON [TOKEN_DOMAIN]  -> manual actuator call with DOMAIN's cert
call() {
  local d=$1 body=$2 t=${3:-$1}
  (cd /etc/aiops && curl -s -m 60 --cacert pki/ca.crt --cert "pki/$d.crt" --key "pki/$d.key" \
     -H "X-Token: $(cat "tokens/$t")" https://10.10.10.1:8765/run -d "$body")
  echo
}
gen() {  # one LLM call so the model is loaded / busy
  curl -s -m 120 http://10.10.10.1:11434/api/generate \
    -d '{"model":"qwen2.5:3b","prompt":"Explain systemd in 200 words.","stream":false}' >/dev/null
}

if [ "${1:-}" = after-reboot ]; then
  sec "H1 boot: uptime, containers, start order"
  uptime -s; lxc list -c ns4
  journalctl -b -o short-precise -u snap.lxd.daemon -u ollama -u aiops-actuator \
    | grep -E 'Started|Starting|Listening|listening' | head -20
  for c in aiops-shutdown aiops-disk aiops-network aiops-security; do
    echo "--- $c"; lxc exec $c -- journalctl -b -u aiops-agent -o short-precise --no-pager | head -4
  done
  exit 0
fi

echo "collected $(date '+%F %T') on $(hostname)"

sec "B2 listening sockets (11434 / 8765)"
ss -tulpn | grep -E '11434|8765'

sec "C2 disk cert + network token (expect err auth)"
call disk '{"action":"df"}' network

sec "C5 append-only audit log"
lsattr /var/log/aiops/
sh -c 'echo x > /var/log/aiops/audit.jsonl' 2>&1 || true
ls -ld /var/log/aiops; ls -l /var/log/aiops

sec "D2 previous boot: stop jobs / timeouts"
journalctl -b -1 --no-pager 2>&1 | grep -iE 'stop job|timed out' | tail -10 || echo "(none found)"

sec "E3 clean_tmp 7"
touch -d '10 days ago' /tmp/aiops-old-test.txt; touch /tmp/aiops-new-test.txt
call disk '{"action":"clean_tmp","arg":"7"}'
ls /tmp/aiops-*-test.txt 2>&1; rm -f /tmp/aiops-new-test.txt

sec "F3 netplan_apply while an SSH session is open"
if ss -Htn state established '( sport = :22 )' | grep -q .; then
  call network '{"action":"netplan_apply"}'
else
  echo "SKIPPED: no SSH session open. Re-run from 'ssh localhost' to test this."
fi

sec "G5 schedule_reboot while unattended-upgrade runs (expect refused)"
unattended-upgrade --dry-run -v >/dev/null 2>&1 & UU=$!
sleep 3; pgrep -a -x 'apt|apt-get|dpkg|unattended-upgr' || echo "(no package process seen)"
call shutdown '{"action":"schedule_reboot"}'
shutdown -c 2>/dev/null; wait $UU 2>/dev/null
echo "who: $(who | awk '{print $1}' | sort -u | tr '\n' ' ')"

sec "H3 aiops-summary"
aiops-summary 2>&1 || python3 tools/aiops-summary.py 2>&1

sec "H4 resources at idle"
./tools/measure.sh
sec "A6 + H4 during an LLM call"
gen & G=$!; sleep 6
OLLAMA_HOST=10.10.10.1:11434 ollama ps
./tools/measure.sh
top -b -n1 -o %CPU | head -15
wait $G

sec "H2 actuator down for 120 s, agent backoff"
systemctl stop aiops-actuator; echo "stopped $(date +%T)"; sleep 120
systemctl start aiops-actuator; echo "started $(date +%T)"; sleep 30
lxc exec aiops-network -- journalctl -u aiops-agent --since "-4min" --no-pager | tail -15

echo; echo "done -> $OUT"
