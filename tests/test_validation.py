#!/usr/bin/env python3
"""C3: prove that malicious arguments are refused by the actuator's validation.
Runs anywhere (no root, no LXD needed):   python3 tests/test_validation.py"""
import importlib.util, os, sys

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("actuator", os.path.join(here, "..", "host", "aiops-actuator.py"))
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)

cases = [  # (regex, input, should_be_accepted)
    (A.UNIT_RX, "nginx.service", True),
    (A.UNIT_RX, "x.service; reboot", False),             # command injection
    (A.UNIT_RX, "x.service\n", False),                   # trailing newline trick
    (A.UNIT_RX, "../../etc/passwd", False),              # path traversal
    (A.UNIT_RX, "a" * 300 + ".service", False),          # overlong name
    (A.UNIT_RX, "ngіnx.service", False),                 # Cyrillic 'і' lookalike
    (A.UNIT_RX, "ssh.service", False),                   # protected unit
    (A.UNIT_RX, "aiops-actuator.service", False),        # protected unit
    (A.UNIT_RX, "snap.lxd.daemon.service", False),       # protected unit
    (A.IFACE_RX, "enp0s3", True),
    (A.IFACE_RX, "eth0 down; reboot", False),
    (A.IFACE_RX, "averyveryverylongname0", False),       # > 15 chars (kernel limit)
    (A.IP_RX, "45.9.20.11", True),
    (A.IP_RX, "10.0.0.1", False),                        # private
    (A.IP_RX, "127.0.0.1", False),                       # loopback
    (A.IP_RX, "10.10.10.1", False),                      # our own bridge
    (A.IP_RX, "999.1.1.1", False),                       # not an IP
    (A.IP_RX, "١٢.٣.٤.٥", False),                        # Arabic-Indic digits lookalike
    (A.IP_RX, "1.2.3.4 -j ACCEPT", False),
    (A.DAYS_RX, "7", True),
    (A.DAYS_RX, "0", False),                             # would delete everything
    (A.DAYS_RX, "3", False),
    (A.DAYS_RX, "7 -o -name *", False),
]
fail = 0
for rx, arg, ok in cases:
    reason = A.check_arg(rx, arg)
    accepted = reason is None
    good = accepted == ok
    fail += not good
    print(f"{'PASS' if good else 'FAIL'}  {repr(arg)[:40]:42} -> {'accepted' if accepted else 'refused: ' + reason}")

# allowlist: an action that does not exist is refused before anything runs
print("PASS " if A.ACTIONS["disk"].get("rm_rf") is None else "FAIL ", " unknown action 'rm_rf' is not in the allowlist")
print(f"\n{len(cases) - fail}/{len(cases)} cases OK")
sys.exit(1 if fail else 0)
