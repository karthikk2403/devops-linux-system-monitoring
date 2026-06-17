#!/usr/bin/env bash
# run_monitor.sh — Orchestrator: runs all LinuxOps Monitor steps in order.
# Usage:
#   bash run_monitor.sh               # uses monitor.conf in same directory
#   bash run_monitor.sh /path/to/monitor.conf

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF="${1:-${SCRIPT_DIR}/monitor.conf}"
SCRIPTS="${SCRIPT_DIR}/scripts"

echo "============================================================"
echo " LinuxOps Monitor — $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"
echo " Config : $CONF"
echo ""

# ── Step 1: System metrics (Bash) ─────────────────────────────────────────────
# Collects CPU, memory, disk, load average, network I/O, top processes,
# zombie count, and service status. Writes /tmp/linuxops_snapshot.env.
echo "▶ Step 1/6 — Collecting system metrics..."
bash "${SCRIPTS}/health_check.sh" "$CONF"

# ── Step 2: Log analysis (Python) ─────────────────────────────────────────────
# Scans syslog and auth.log for errors, warnings, and auth failures.
echo "▶ Step 2/6 — Analysing system logs..."
python3 "${SCRIPTS}/log_analyzer.py" --config "$CONF" --detail

# ── Step 3: Threshold alerting + incident logging (Python) ────────────────────
# Reads snapshot, compares thresholds, appends to incidents.log.
echo "▶ Step 3/6 — Evaluating thresholds and writing incidents..."
python3 "${SCRIPTS}/alerter.py" --config "$CONF"

# ── Step 4: Slack notification (Python) ───────────────────────────────────────
# Posts new incidents to Slack if ENABLE_SLACK=true in monitor.conf.
echo "▶ Step 4/6 — Slack notification..."
python3 "${SCRIPTS}/notify_slack.py" --config "$CONF"

# ── Step 5: Email notification (Python) ───────────────────────────────────────
# Emails new incidents if ENABLE_EMAIL=true in monitor.conf.
echo "▶ Step 5/6 — Email notification..."
python3 "${SCRIPTS}/notify_email.py" --config "$CONF"

# ── Step 6: Log rotation check (Python) ───────────────────────────────────────
# Rotates incidents.log if it exceeds LOG_ROTATE_MB in monitor.conf.
echo "▶ Step 6/6 — Checking log rotation..."
python3 "${SCRIPTS}/rotate_logs.py" --config "$CONF"

echo ""
echo "============================================================"
echo " Done. $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"
echo ""
echo " Extras (run manually):"
echo "   Incident stats  : python3 scripts/incident_stats.py --config monitor.conf"
echo "   HTML report     : python3 scripts/generate_report.py --config monitor.conf"
echo "============================================================"
