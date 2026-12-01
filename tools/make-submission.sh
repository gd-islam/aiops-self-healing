#!/usr/bin/env bash
# Build the submission archive TeamN_aiops.zip (next to the repository folder).
# Usage:  ./tools/make-submission.sh <team-number>      e.g.  ./tools/make-submission.sh 7
# Run it as your normal user (not with sudo): it asks for sudo only to copy the root-only
# logs /var/log/aiops/*.jsonl. Re-run it after every change; it rebuilds everything.
#
#   TeamN_aiops/
#     README.txt                     what is where
#     D1_report.pdf                  docs/REPORT.md exported
#     D2_repository/                 git archive of HEAD (clean source tree)
#     D2_repository.bundle           full git history (git clone D2_repository.bundle)
#     D3_evidence/                   tests/evidence/* + events.jsonl + audit.jsonl
#     D5_individual_contributions.pdf
set -euo pipefail
TEAM="${1:-N}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
NAME="Team${TEAM}_aiops"
OUT="$(dirname "$REPO")/$NAME"
cd "$REPO"

[ "$(id -u)" = 0 ] && { echo "run as your normal user, not root (it calls sudo itself)"; exit 1; }
[ "$TEAM" = N ] && echo "NOTE: no team number given, building ${NAME}.zip (usage: $0 <team-number>)"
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
$NAME — AI-Driven Self-Healing Linux Server with LXC Agents
Built $(date '+%Y-%m-%d %H:%M') from commit $(git rev-parse --short HEAD).

D1  D1_report.pdf                    written report (Parts A-J, conclusion, appendices)
D2  D2_repository/                   source tree; start with D2_repository/README.md
    D2_repository.bundle             same repository with full git history:
                                     git clone D2_repository.bundle aiops-self-healing
D3  D3_evidence/                     test evidence
      events.jsonl, audit.jsonl      the agents' events and the actuator's audit log
      results-final.csv              the 39 runs used in Part I (13 scenarios x 3)
      03-campaign1.log, 04-campaign2.log   terminal captures of every Part I scenario
      01..09-*.txt                   outputs quoted in the report (proofs, reboot, model comparison)
D4  demonstration                    live
D5  D5_individual_contributions.pdf  one page per student
EOF

(cd "$(dirname "$OUT")" && zip -qr "$NAME.zip" "$NAME")
rm -rf "$OUT"
echo
echo "built $OUT.zip ($(du -h "$OUT.zip" | cut -f1))"
LEFT=$(grep -c '\[EDIT:' docs/REPORT.md docs/CONTRIBUTIONS.md | awk -F: '{s+=$2} END{print s}')
[ "$LEFT" -gt 0 ] && echo "NOT READY TO SUBMIT: $LEFT [EDIT: ...] spot(s) left in docs/REPORT.md / docs/CONTRIBUTIONS.md"
exit 0
