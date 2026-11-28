#!/usr/bin/env bash
# H4: RAM and CPU of Ollama, the actuator and the four containers. Run at idle and during a fault.
echo "=== $(date '+%F %T') ==="
printf "%-24s %10s %8s\n" component RAM_MB CPU_%
for name in ollama aiops-actuator; do
  pids=$(pgrep -f "$name" | tr '\n' ',' | sed 's/,$//')
  [ -n "$pids" ] && ps -o rss=,pcpu= -p "$pids" | awk -v n="$name" '{r+=$1;c+=$2} END{printf "%-24s %10.0f %8.1f\n", n, r/1024, c}'
done
total=0
for c in aiops-shutdown aiops-disk aiops-network aiops-security; do
  mem=$(lxc query /1.0/instances/$c/state 2>/dev/null | jq '.memory.usage/1048576|floor')
  total=$((total + ${mem:-0}))
done
printf "%-24s %10s %8s\n" "4 containers (cgroup)" "$total" "see top"
echo "Tip: 'sudo top -b -n1 | head -20' or 'lxc info aiops-disk' for details."
