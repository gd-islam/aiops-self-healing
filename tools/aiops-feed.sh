#!/usr/bin/env bash
# Live feed of every notification (H3). Ctrl+C to stop.
sudo tail -n 20 -f /var/log/aiops/events.jsonl | \
  jq --unbuffered -r '"\(.ts) [\(.level|ascii_upcase)] \(.domain): \(.title) | \(.body|gsub("\n";" / "))"'
