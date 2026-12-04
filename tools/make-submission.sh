#!/usr/bin/env bash
# Build the submission archive GOUMIDI_BELMOUHOUB_aiops.zip (next to the repository folder).
# Usage:  ./tools/make-submission.sh
# Run it as your normal user (not with sudo): it asks for sudo only to copy the root-only
# logs /var/log/aiops/*.jsonl. Re-run it after every change; it rebuilds everything.
#
#   GOUMIDI_BELMOUHOUB_aiops/
#     README.txt                     what is where
#     D1_report.pdf                  docs/REPORT.md exported
#     D2_repository/                 git archive of HEAD (clean source tree)
#     D2_repository.bundle           full git history (git clone D2_repository.bundle)
#     D3_evidence/                   tests/evidence/* + events.jsonl + audit.jsonl
#     D5_individual_contributions.pdf
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
NAME="GOUMIDI_BELMOUHOUB_aiops"
OUT="$(dirname "$REPO")/$NAME"
cd "$REPO"

[ "$(id -u)" = 0 ] && { echo "run as your normal user, not root (it calls sudo itself)"; exit 1; }
if [ -n "$(git status --porcelain)" ]; then
    echo "WARNING: uncommitted changes, they are NOT in D2_repository (commit first):"
    git status --short | sed 's/^/  /'
fi

rm -rf "$OUT" "$OUT.zip"
mkdir -p "$OUT/D3_evidence"

echo "== D1 + D5: PDFs"
python3 tools/export-report.py REPORT
python3 tools/export-report.py CONTRIBUTIONS
cp docs/REPORT.pdf "$OUT/D1_report.pdf"
cp docs/CONTRIBUTIONS.pdf "$OUT/D5_individual_contributions.pdf"

echo "== D2: repository"
mkdir "$OUT/D2_repository"
git archive HEAD | tar -x -C "$OUT/D2_repository"
git bundle create "$OUT/D2_repository.bundle" --all 2>/dev/null

echo "== D3: evidence"
cp -r tests/evidence/. "$OUT/D3_evidence/"
if sudo cp /var/log/aiops/events.jsonl /var/log/aiops/audit.jsonl "$OUT/D3_evidence/"; then
    sudo chown "$(id -u):$(id -g)" "$OUT/D3_evidence/"*.jsonl
    chmod 644 "$OUT/D3_evidence/"*.jsonl
else
    echo "WARNING: could not copy /var/log/aiops/*.jsonl (sudo refused); D3 is missing them"
fi
[ -d docs/screenshots ] && cp -r docs/screenshots "$OUT/D3_evidence/screenshots"

cat > "$OUT/README.txt" <<EOF
AIOps - self-healing Linux server with LXC agents
GOUMIDI Mohamed Islam, BELMOUHOUB Nadjib Abderrahim
Zip made on $(date '+%Y-%m-%d'), commit $(git rev-parse --short HEAD).
Code also on GitHub: https://github.com/gd-islam/aiops-self-healing


What's in here
--------------
D1_report.pdf                     the report
D2_repository/                    the code
D2_repository.bundle              the same code with the git history
                                  (git clone D2_repository.bundle aiops-self-healing)
D3_evidence/                      test logs, results and command outputs used in the report
D5_individual_contributions.pdf   who did what
The demo (D4) is done live.


Running it
----------
Use a VM or a spare machine with Ubuntu 26.04, not your main PC: the tests
break DNS, fill the disk and stop services on purpose (they put everything
back after). It needs 4 CPUs, 8 GB of RAM and about 15 GB of free disk.

    cd D2_repository
    sudo MODEL=qwen2.5:3b ./install.sh

It takes 10 to 30 minutes, most of it downloading the model. It is safe to
run again if it stops halfway. At the end you should see 4 containers
RUNNING (aiops-disk, aiops-network, aiops-security, aiops-shutdown):

    lxc list aiops-

Check that everything is up:

    sudo ./tests/inject.sh demo check

The last line should say READY.


Trying it
---------
In a second terminal, watch what the agents do:

    aiops-feed

Then run a scenario. Each one breaks something, waits for the agent to fix
it, and puts things back:

    sudo ./tests/inject.sh T07    # DNS stopped, agent restarts it
    sudo ./tests/inject.sh T01    # broken service, agent tries once then raises an alert
    sudo ./tests/inject.sh T05    # disk full of apt cache, agent cleans it
    sudo ./tests/inject.sh T10    # SSH brute force, agent bans the IP

"sudo ./tests/inject.sh list" shows all 13. Run one at a time, and wait 16
minutes between two T10 runs.

To remove everything at the end:

    sudo ./uninstall.sh

More details in D2_repository/README.md and D2_repository/docs/GUIDE.md.
EOF

(cd "$(dirname "$OUT")" && zip -qr "$NAME.zip" "$NAME")
rm -rf "$OUT"
echo
echo "built $OUT.zip ($(du -h "$OUT.zip" | cut -f1))"
LEFT=$(grep -c '\[EDIT:' docs/REPORT.md docs/CONTRIBUTIONS.md | awk -F: '{s+=$2} END{print s}')
[ "$LEFT" -gt 0 ] && echo "NOT READY TO SUBMIT: $LEFT [EDIT: ...] spot(s) left in docs/REPORT.md / docs/CONTRIBUTIONS.md"
exit 0
