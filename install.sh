#!/usr/bin/env bash
# =====================================================================
#  AIOps self-healing server -- ONE command installer
#  Usage:   sudo ./install.sh                 (default model qwen2.5:7b)
#           sudo MODEL=qwen2.5:3b ./install.sh (smaller / faster model)
#  Safe to run again: every step checks what already exists.
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"
REPO="$(pwd)"
MODEL="${MODEL:-qwen2.5:7b}"
DOMAINS="shutdown disk network security"
BRIDGE_IP=10.10.10.1

step() { echo; echo "===== $* ====="; }
# retry N times (internet downloads sometimes get cut)
retry() { for n in $(seq 20); do "$@" && return 0; echo "...failed, retry $n/20 in 10 s"; sleep 10; done; return 1; }

[ "$(id -u)" -eq 0 ] || { echo "Please run with sudo:  sudo ./install.sh"; exit 1; }

# ---------------------------------------------------------------- 1. packages
step "1/8 Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q </dev/null
apt-get install -y -q fail2ban ufw unattended-upgrades jq python3 python3-systemd \
    openssh-server curl openssl e2fsprogs iproute2 zstd </dev/null

# fail2ban reads sshd failures from journald (Ubuntu 26.04 may have no /var/log/auth.log)
install -m644 host/fail2ban-aiops.conf /etc/fail2ban/jail.d/aiops.conf
systemctl enable --now ssh fail2ban >/dev/null 2>&1 || true
systemctl restart fail2ban

# ---------------------------------------------------------------- 2. LXD + bridge
step "2/8 LXD and bridge lxdbr0 = $BRIDGE_IP/24"
command -v lxc >/dev/null || snap install lxd
lxd waitready --timeout=120
if [ -z "$(lxc storage list -f csv 2>/dev/null)" ]; then
    lxd init --auto                      # default storage pool + lxdbr0
fi
if ! lxc network show lxdbr0 >/dev/null 2>&1; then
    lxc network create lxdbr0 ipv4.address=$BRIDGE_IP/24 ipv4.nat=true ipv6.address=none
fi
lxc network set lxdbr0 ipv4.address=$BRIDGE_IP/24 ipv4.nat=true ipv6.address=none
lxc network show lxdbr0 | sed -n '1,8p'

# ---------------------------------------------------------------- 3. firewall
step "3/8 Firewall (ufw)"
ufw allow OpenSSH
ufw allow in on lxdbr0               # containers -> host services (DHCP, DNS, Ollama, actuator)
ufw route allow in on lxdbr0         # containers -> internet (forwarded / NAT traffic)
ufw --force enable
# If Docker is installed, it sets the FORWARD policy to DROP: let lxdbr0 traffic through.
if iptables -L DOCKER-USER -n >/dev/null 2>&1; then
    iptables -C DOCKER-USER -i lxdbr0 -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER -i lxdbr0 -j ACCEPT
    iptables -C DOCKER-USER -o lxdbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || \
        iptables -I DOCKER-USER -o lxdbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
    echo "Docker detected: allowed lxdbr0 traffic in the DOCKER-USER chain"
fi
ufw status verbose | head -20

# ---------------------------------------------------------------- 4. Ollama
step "4/8 Ollama (local LLM), listening ONLY on $BRIDGE_IP"
# Install if the program OR its service is missing (a half-installed Ollama is repaired).
if ! [ -x /usr/local/bin/ollama ] || ! systemctl cat ollama.service >/dev/null 2>&1; then
    # We install Ollama ourselves (same steps as the official script) so that a cut
    # download RESUMES (curl -C -) instead of starting again from zero.
    mkdir -p .cache
    TARBALL=.cache/ollama-linux-amd64.tar.zst
    for n in $(seq 100); do
        curl -fL -C - --connect-timeout 20 --speed-limit 1000 --speed-time 60 -o $TARBALL \
            https://ollama.com/download/ollama-linux-amd64.tar.zst || true
        zstd -tq $TARBALL 2>/dev/null && break       # complete and not corrupted -> done
        echo "...download cut, resuming ($n)"; sleep 5
    done
    tar --zstd -xf $TARBALL -C /usr/local          # -> /usr/local/bin/ollama + /usr/local/lib/ollama
    id ollama >/dev/null 2>&1 || useradd -r -s /bin/false -U -m -d /usr/share/ollama ollama
    getent group render >/dev/null && usermod -aG render ollama   # GPU access (if any)
    getent group video  >/dev/null && usermod -aG video ollama
    install -m644 host/ollama.service /etc/systemd/system/ollama.service
fi
mkdir -p /etc/systemd/system/ollama.service.d
install -m644 host/ollama-aiops.conf /etc/systemd/system/ollama.service.d/aiops.conf
systemctl daemon-reload
systemctl enable ollama
systemctl restart ollama
for i in $(seq 60); do curl -sf http://$BRIDGE_IP:11434/api/tags >/dev/null && break; sleep 2; done
echo "Pulling model $MODEL (several GB, can take a while)..."
retry env OLLAMA_HOST=$BRIDGE_IP:11434 ollama pull "$MODEL"   # a cut download resumes

# ---------------------------------------------------------------- 5. tokens + certificates
step "5/8 Tokens and TLS certificates"
bash host/make-pki.sh /etc/aiops $BRIDGE_IP
mkdir -p /var/log/aiops && chmod 700 /var/log/aiops
[ -f /etc/aiops/admin_ips ] || install -m600 host/admin_ips /etc/aiops/admin_ips

# ---------------------------------------------------------------- 6. actuator
step "6/8 Actuator service (host, root)"
install -m750 host/aiops-actuator.py /usr/local/bin/aiops-actuator
install -m644 host/aiops-actuator.service /etc/systemd/system/aiops-actuator.service
for f in audit events; do
    # only the first time: once a log is append-only (chattr +a) even root cannot chmod it
    if [ ! -f /var/log/aiops/$f.jsonl ]; then
        touch /var/log/aiops/$f.jsonl
        chmod 600 /var/log/aiops/$f.jsonl
        chattr +a /var/log/aiops/$f.jsonl 2>/dev/null || echo "(chattr +a not supported on this filesystem)"
    fi
done
systemctl daemon-reload
systemctl enable aiops-actuator >/dev/null 2>&1
systemctl restart aiops-actuator
sleep 2
systemctl --no-pager --lines=3 status aiops-actuator | head -5

# admin tools
install -m755 tools/aiops-feed.sh  /usr/local/bin/aiops-feed
install -m755 tools/aiops-summary.py /usr/local/bin/aiops-summary
install -m755 tools/aiops-metrics.py /usr/local/bin/aiops-metrics

# ---------------------------------------------------------------- 7. containers
step "7/8 Four unprivileged LXC containers"
POOL="$(lxc profile device get default root pool 2>/dev/null || lxc storage list -f csv | head -1 | cut -d, -f1)"
lxc profile show aiops >/dev/null 2>&1 || lxc profile create aiops
sed "s/__POOL__/$POOL/" host/lxd-profile-aiops.yaml | lxc profile edit aiops

prio=40
for d in $DOMAINS; do
    c=aiops-$d
    if ! lxc info $c >/dev/null 2>&1; then
        lxc launch ubuntu:26.04 $c -p aiops || lxc launch ubuntu:24.04 $c -p aiops
    fi
    lxc config set $c boot.autostart.priority $prio     # higher number starts first
    prio=$((prio-10))
    lxc start $c 2>/dev/null || true
done

for d in $DOMAINS; do
    c=aiops-$d
    echo "--- deploying agent in $c"
    for i in $(seq 60); do lxc exec $c -- test -x /usr/bin/python3 2>/dev/null && break; sleep 2; done
    lxc exec $c -- mkdir -p /opt/agent /etc/agent
    lxc exec $c -- chmod 700 /etc/agent
    lxc file push agent/agent.py $c/opt/agent/agent.py --mode 0755
    jq --arg m "$MODEL" '.model=$m' config/$d.json > /tmp/aiops-$d.json
    lxc file push /tmp/aiops-$d.json $c/etc/agent/domain.json --mode 0644; rm -f /tmp/aiops-$d.json
    lxc file push /etc/aiops/tokens/$d    $c/etc/agent/token      --mode 0600
    lxc file push /etc/aiops/pki/ca.crt   $c/etc/agent/ca.crt     --mode 0644
    lxc file push /etc/aiops/pki/$d.crt   $c/etc/agent/client.crt --mode 0644
    lxc file push /etc/aiops/pki/$d.key   $c/etc/agent/client.key --mode 0600
    lxc file push agent/aiops-agent.service $c/etc/systemd/system/aiops-agent.service --mode 0644
    lxc exec $c -- systemctl daemon-reload
    lxc exec $c -- systemctl enable aiops-agent >/dev/null 2>&1
    lxc exec $c -- systemctl restart aiops-agent
done

# ---------------------------------------------------------------- 8. baseline + summary
step "8/8 Final checks"
sleep 5
# the security agent's first cycle saves the listening-port baseline (/etc/aiops/ports_baseline.txt)
lxc list aiops-
echo
echo "DONE. Useful commands:"
echo "  aiops-feed                 # live notifications (Ctrl+C to quit)"
echo "  sudo aiops-summary         # last 24h summary"
echo "  sudo tail -f /var/log/aiops/audit.jsonl"
echo "  lxc exec aiops-disk -- journalctl -u aiops-agent -f    # what one agent is thinking"
echo "  sudo ./tests/inject.sh list                             # fault-injection tests"
