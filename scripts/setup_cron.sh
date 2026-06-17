#!/usr/bin/env bash
# setup_cron.sh — Add a cron job to run run_monitor.sh every 5 minutes.
# Safe to re-run; it won't create duplicates.
#
# Usage: bash setup_cron.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENTRY="*/5 * * * * bash ${SCRIPT_DIR}/run_monitor.sh >> ${SCRIPT_DIR}/logs/cron.log 2>&1"

# Check if entry already exists
if crontab -l 2>/dev/null | grep -qF "$SCRIPT_DIR/run_monitor.sh"; then
  echo "Cron job already exists — no change made."
else
  # Append to existing crontab (preserves other jobs)
  ( crontab -l 2>/dev/null; echo "$ENTRY" ) | crontab -
  echo "Cron job added:"
  echo "  $ENTRY"
fi

echo ""
echo "Current crontab:"
crontab -l
