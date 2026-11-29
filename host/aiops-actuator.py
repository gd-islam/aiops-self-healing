#!/usr/bin/env python3
"""
aiops-actuator  --  runs on the HOST as root (systemd service).

It is the ONLY way an agent can touch the host.
An agent sends:  POST /run     {"action": "df", "arg": null}
                 POST /notify  {"level": "warn", "title": "...", "body": "..."}

Safety layers (in the order a request meets them):
  1. mutual TLS  : the agent must present a client certificate signed by our CA
  2. token       : header X-Token must be the token of the SAME domain as the certificate
  3. allowlist   : the action must exist in ACTIONS[domain]
  4. regex       : the argument (if any) must fully match a strict ASCII regex
  5. extra checks: protected units, public IPs only, admin IPs never banned,
                   SSH interface never touched, no reboot while apt is running
  6. rate limit  : max 3 runs of the same write action per hour (server side)
  7. audit       : every write action and every refusal goes to audit.jsonl

Only the Python standard library is used.
"""
import ipaddress
import json
import os
import re
import ssl
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Every command must print in English (the agents and the triage rules read it), whatever
# the language of the machine (e.g. a French system prints "Uti%" instead of "Use%").
os.environ["LC_ALL"] = "C"
os.environ["LANG"] = "C"

CONF_DIR = "/etc/aiops"
LOG_DIR = "/var/log/aiops"
LISTEN = ("10.10.10.1", 8765)
MAX_PER_HOUR = 3


def SH(script):
    """A few read-only collectors need a pipe (|). We run a FIXED string with sh -c.
    The string never contains anything that comes from the agent or the LLM."""
    return ["sh", "-c", script]


# ---------------------------------------------------------------- regexes (rule R3)
# re.ASCII  -> \w, \d etc. do not match Unicode lookalikes (e.g. Arabic digits)
# fullmatch -> the WHOLE string must match (re.match + "$" would accept a trailing "\n")
UNIT_RX = re.compile(r"[A-Za-z0-9@._-]{1,64}\.service", re.ASCII)
IFACE_RX = re.compile(r"[a-z0-9._-]{1,15}", re.ASCII)
IP_RX = re.compile(r"(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])(\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])){3}", re.ASCII)
DAYS_RX = re.compile(r"[7-9]|[1-9][0-9]", re.ASCII)          # 7 .. 99 days, never less than 7

# Rule R4: units an agent may NEVER restart
PROTECTED_RX = re.compile(r"(snap\.lxd|lxd|aiops|ollama|dbus|systemd-logind|systemd-journald|ssh)", re.ASCII)


# ---------------------------------------------------------------- python collectors
def listening_diff(_arg=None):
    """Compare listening TCP ports with a baseline (G4).
    Only ports reachable from outside count: loopback (127.x, ::1) is ignored, because
    programs such as Ollama open random local ports. UDP is ignored for the same reason.
    The first call saves the baseline. Delete /etc/aiops/ports_baseline.txt to make a new one."""
    out = subprocess.run(["ss", "-H", "-tln"], capture_output=True, text=True).stdout
    now = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            local = parts[3]                              # e.g. "0.0.0.0:22", "[::]:22", "10.10.10.1:8765"
            if local.startswith(("127.", "[::1]", "::1")) or "%lo" in local:
                continue
            now.add("tcp " + local)
    path = f"{CONF_DIR}/ports_baseline.txt"
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write("\n".join(sorted(now)) + "\n")
    base = set(open(path).read().split("\n"))
    new = sorted(p for p in now if p not in base)
    return {"rc": 0, "out": "NEW_PORTS: " + ", ".join(new) if new else "NO_NEW_PORTS (all ports match the baseline)"}


# ---------------------------------------------------------------- the allowlist (rule R1)
# name: (command list, regex for the argument or None, "read"/"write")
# "{}" in the command list is replaced by the validated argument.
ACTIONS = {
    "shutdown": {
        "failed_units": (["systemctl", "--failed", "--no-legend", "--plain"], None, "read"),
        "jobs": (["systemctl", "list-jobs", "--no-pager"], None, "read"),
        "prev_boot_errors": (SH("journalctl -b -1 --no-pager 2>/dev/null | grep -iE 'stop job|timed out|failed' | tail -20"), None, "read"),
        "reboot_required": (SH("cat /run/reboot-required.pkgs 2>/dev/null || echo none"), None, "read"),
        "scheduled_shutdown": (SH("cat /run/systemd/shutdown/scheduled 2>/dev/null || echo none"), None, "read"),
        "restart_unit": (["systemctl", "restart", "{}"], UNIT_RX, "write"),
        "reset_failed": (["systemctl", "reset-failed"], None, "write"),
        "cancel_jobs": (["systemctl", "cancel"], None, "write"),
        "schedule_reboot": (["shutdown", "-r", "+5", "AIOps: scheduled reboot (reboot-required)"], None, "write"),
        "cancel_shutdown": (["shutdown", "-c"], None, "write"),
    },
    "disk": {
        "df": (["df", "-hT", "-x", "tmpfs", "-x", "devtmpfs", "-x", "squashfs", "-x", "overlay", "-x", "efivarfs"], None, "read"),
        "inodes": (["df", "-i", "-x", "tmpfs", "-x", "devtmpfs", "-x", "squashfs", "-x", "overlay", "-x", "efivarfs"], None, "read"),
        "du_top": (SH("du -xh --max-depth=2 /var /home /tmp 2>/dev/null | sort -rh | head -12"), None, "read"),
        "journal_vacuum": (["journalctl", "--vacuum-size=500M"], None, "write"),
        "apt_clean": (["apt-get", "clean"], None, "write"),
        "apt_autoremove": (["apt-get", "-y", "autoremove", "--purge"], None, "write"),
        "rotate_logs": (["logrotate", "-f", "/etc/logrotate.conf"], None, "write"),
        "fstrim": (["fstrim", "-av"], None, "write"),
        # E3: our own new action. Deletes only regular files, only in /tmp, only older than N>=7 days.
        "clean_tmp": (["find", "/tmp", "-xdev", "-mindepth", "1", "-type", "f", "-mtime", "+{}", "-delete", "-print"], DAYS_RX, "write"),
    },
    "network": {
        "ip_brief": (SH("ip -br addr; echo '# link flags'; ip -br link"), None, "read"),
        "ip_route": (["ip", "route"], None, "read"),
        "dns_check": (SH("getent hosts ubuntu.com >/dev/null && echo DNS_OK || echo DNS_FAIL"), None, "read"),
        "ping_check": (SH("ping -c2 -W2 1.1.1.1 >/dev/null && echo PING_OK || echo PING_FAIL"), None, "read"),
        "flush_dns": (["resolvectl", "flush-caches"], None, "write"),
        "restart_resolved": (["systemctl", "restart", "systemd-resolved"], None, "write"),
        "restart_networkd": (["systemctl", "restart", "systemd-networkd"], None, "write"),
        "netplan_apply": (["netplan", "apply"], None, "write"),
        "link_up": (["ip", "link", "set", "{}", "up"], IFACE_RX, "write"),
    },
    "security": {
        "auth_log": (SH("journalctl -t sshd -t sshd-session -S -15min --no-pager -n 300 -o short-iso | grep -iE 'failed|invalid' | tail -40"), None, "read"),
        "ufw_status": (["ufw", "status"], None, "read"),
        "f2b_status": (SH("fail2ban-client status sshd 2>&1"), None, "read"),
        "listening": (listening_diff, None, "read"),
        "sec_updates": (SH("apt list --upgradable 2>/dev/null | grep -i security | head -20; echo end"), None, "read"),
        "ban_ip": (["fail2ban-client", "set", "sshd", "banip", "{}"], IP_RX, "write"),
        "ufw_deny_ip": (["ufw", "insert", "1", "deny", "from", "{}"], IP_RX, "write"),
        "apply_sec_updates": (["unattended-upgrade", "-v"], None, "write"),
    },
}

# ---------------------------------------------------------------- helpers
log_lock = threading.Lock()      # two threads must not write the same log line at once
write_lock = threading.Lock()    # only ONE write action at a time on the whole host (G5)
history = {}                     # (domain, action, arg) -> [timestamps]  (rule R5)


def log(name, obj):
    """Append one JSON object per line (JSON-lines). Files are chattr +a (append only)."""
    line = json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **obj}, ensure_ascii=True)
    with log_lock, open(f"{LOG_DIR}/{name}.jsonl", "a") as f:
        f.write(line + "\n")


def ssh_peers_and_ifaces():
    """Who is connected with SSH right now, and on which local interface?"""
    out = subprocess.run(["ss", "-H", "-tn", "state", "established", "( sport = :22 )"],
                         capture_output=True, text=True).stdout
    local_ips, peers = set(), set()
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 4:
            local_ips.add(p[2].rsplit(":", 1)[0].strip("[]"))
            peers.add(p[3].rsplit(":", 1)[0].strip("[]").replace("::ffff:", ""))
    ifaces = set()
    addr = subprocess.run(["ip", "-o", "addr"], capture_output=True, text=True).stdout
    for line in addr.splitlines():               # "2: eth0    inet 192.168.1.5/24 ..."
        p = line.split()
        if len(p) >= 4 and p[3].split("/")[0] in local_ips:
            ifaces.add(p[1])
    return peers, ifaces


def admin_ips():
    try:
        return {l.split("#")[0].strip() for l in open(f"{CONF_DIR}/admin_ips") if l.split("#")[0].strip()}
    except OSError:              # missing, or not readable (tests run as a normal user)
        return set()


def check_arg(rx, arg):
    """Return None if the argument is fine, otherwise the reason it is refused."""
    if not isinstance(arg, str) or not rx.fullmatch(arg):
        return "bad arg (regex)"
    if rx is UNIT_RX and PROTECTED_RX.match(arg):
        return "protected unit"
    if rx is IP_RX:
        if not ipaddress.ip_address(arg).is_global:
            return "non-public IP refused"
        if arg in admin_ips():
            return "admin IP is never banned"
    return None


def extra_checks(domain, name, arg):
    """Checks that need to look at the live system."""
    if name in ("link_up", "restart_networkd", "netplan_apply") or (name in ("ban_ip", "ufw_deny_ip")):
        peers, ifaces = ssh_peers_and_ifaces()
        if name == "link_up":
            known = subprocess.run(["ip", "-o", "link"], capture_output=True, text=True).stdout
            if f": {arg}:" not in known and f": {arg}@" not in known:
                return "unknown interface"
            if arg in ifaces or arg == "lo" or arg.startswith(("lxdbr", "veth")):
                return "interface protected (admin SSH / LXD bridge)"
        if name in ("restart_networkd", "netplan_apply") and peers:
            return "refused: an admin SSH session is open, this could cut it"
        if name in ("ban_ip", "ufw_deny_ip") and arg in peers:
            return "refused: this IP has an open SSH session (admin?)"
    if name == "schedule_reboot":
        busy = subprocess.run(["pgrep", "-x", "apt|apt-get|dpkg|unattended-upgr"], capture_output=True).returncode == 0
        if busy:
            return "refused: package manager is running, retry later"
        users = subprocess.run(["who"], capture_output=True, text=True).stdout.strip()
        if users:
            return "refused: users are logged in (" + ", ".join(sorted({l.split()[0] for l in users.splitlines()})) + "), reboot needs a human"
    return None


def rate_limited(domain, name, arg):
    key = (domain, name, arg)
    now = time.time()
    history[key] = [t for t in history.get(key, []) if now - t < 3600]
    if len(history[key]) >= MAX_PER_HOUR:
        return True
    history[key].append(now)
    return False


def run(domain, name, arg):
    table = ACTIONS.get(domain, {})
    if name not in table:
        log("audit", {"domain": domain, "action": str(name)[:60], "arg": str(arg)[:60], "rc": -1, "result": "action not allowed"})
        return {"rc": -1, "out": "action not allowed"}
    cmd, rx, kind = table[name]
    if kind == "read":
        if callable(cmd):
            return cmd()
        arg = None
    elif rx is None:
        arg = None                      # actions without argument ignore whatever was sent

    if kind == "write":
        reason = (check_arg(rx, arg) if rx else None) or extra_checks(domain, name, arg)
        if not reason and rate_limited(domain, name, arg):
            reason = f"rate limit: max {MAX_PER_HOUR} per hour"
        if reason:
            log("audit", {"domain": domain, "action": name, "arg": str(arg)[:60], "rc": -1, "result": reason})
            return {"rc": -1, "out": reason}
        cmd = [x.replace("{}", arg) if arg else x for x in cmd]

    try:
        if kind == "write":
            with write_lock:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        else:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        r = {"rc": p.returncode, "out": (p.stdout + p.stderr)[-4000:]}
    except Exception as e:
        r = {"rc": -1, "out": f"error: {e}"}
    if kind == "write":
        log("audit", {"domain": domain, "action": name, "arg": arg, "rc": r["rc"], "result": "executed"})
    return r


def notify(domain, d):
    level = d.get("level", "info") if d.get("level") in ("info", "warn", "crit") else "info"
    title, body = str(d.get("title", ""))[:200], str(d.get("body", ""))[:1500]
    log("events", {"domain": domain, "level": level, "title": title, "body": body})
    msg = f"[AIOps/{domain}] {level.upper()}: {title}\n{body[:400]}"
    # channel 1: journald  (journalctl -t aiops)
    subprocess.run(["logger", "-t", "aiops", "-p", "user.crit" if level == "crit" else "user.warning" if level == "warn" else "user.info",
                    msg.replace("\n", " | ")])
    if level in ("warn", "crit"):
        # channel 2: wall  (message on every open terminal)
        subprocess.run(["wall", msg])
        # channel 3: optional push notification to a phone (ntfy.sh topic URL in /etc/aiops/ntfy_url)
        try:
            url = open(f"{CONF_DIR}/ntfy_url").read().strip()
            if url:
                urllib.request.urlopen(urllib.request.Request(url, msg.encode(), {"Title": f"AIOps {level}"}), timeout=5)
        except Exception:
            pass
    return {"ok": 1}


# ---------------------------------------------------------------- HTTP server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        # Domain from the TLS client certificate (CN=aiops-disk ...)
        cert = self.connection.getpeercert() or {}
        cn = dict(x[0] for x in cert.get("subject", ())).get("commonName", "")
        cert_domain = cn.replace("aiops-", "", 1)
        tok_domain = TOKENS.get(self.headers.get("X-Token", ""))
        if not tok_domain or tok_domain != cert_domain:
            return self.reply(403, {"err": "auth"})
        try:
            n = min(int(self.headers.get("Content-Length", 0)), 20000)
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise ValueError
        except Exception:
            return self.reply(400, {"err": "bad json"})
        if self.path == "/notify":
            return self.reply(200, notify(tok_domain, d))
        if self.path == "/run":
            return self.reply(200, run(tok_domain, d.get("action"), d.get("arg")))
        self.reply(404, {"err": "not found"})


TOKENS = {}

if __name__ == "__main__":
    TOKENS = json.load(open(f"{CONF_DIR}/tokens.json"))
    os.makedirs(LOG_DIR, exist_ok=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(f"{CONF_DIR}/pki/server.crt", f"{CONF_DIR}/pki/server.key")
    ctx.load_verify_locations(f"{CONF_DIR}/pki/ca.crt")
    ctx.verify_mode = ssl.CERT_REQUIRED          # no client certificate -> no connection
    srv = ThreadingHTTPServer(LISTEN, Handler)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print(f"aiops-actuator listening on https://{LISTEN[0]}:{LISTEN[1]}", flush=True)
    srv.serve_forever()
