#!/usr/bin/env python3
"""
notify_slack.py — Post incident alerts to a Slack channel via Incoming Webhook.

Feature 6: Slack webhook alerting.

Usage:
  Called automatically by run_monitor.sh when ENABLE_SLACK=true in monitor.conf.
  Can also be called manually:
    python3 notify_slack.py --config ../monitor.conf --incidents /var/log/linuxops/incidents.log

Setup:
  1. In Slack: Apps → Incoming Webhooks → Add New Webhook → copy the URL.
  2. In monitor.conf: set ENABLE_SLACK=true and SLACK_WEBHOOK_URL=<your-url>
"""

import argparse
import json
import sys
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path


def load_config(conf_path: str) -> dict:
    config = {}
    try:
        with open(conf_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    config[key.strip()] = val.strip().strip('"')
    except FileNotFoundError:
        print(f"ERROR: Config not found: {conf_path}", file=sys.stderr)
        sys.exit(1)
    return config


def get_recent_incidents(log_path: str, minutes: int = 6) -> list[dict]:
    """Return incidents written in the last `minutes` minutes."""
    path = Path(log_path)
    if not path.exists():
        return []

    cutoff = datetime.now() - timedelta(minutes=minutes)
    recent = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.count("|") < 6:
                    continue
                parts = line.split("|")
                try:
                    ts = datetime.strptime(parts[0], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                if ts >= cutoff:
                    recent.append({
                        "timestamp": parts[0],
                        "host":      parts[1],
                        "metric":    parts[2],
                        "value":     parts[3],
                        "threshold": parts[4],
                        "severity":  parts[5],
                        "message":   parts[6],
                    })
    except PermissionError:
        pass
    return recent


def build_slack_payload(incidents: list[dict]) -> dict:
    """Build a Slack Block Kit message from a list of incidents."""
    if not incidents:
        return {}

    crit_count = sum(1 for i in incidents if i["severity"] == "CRITICAL")
    warn_count = len(incidents) - crit_count
    emoji = ":rotating_light:" if crit_count else ":warning:"
    host = incidents[0]["host"]

    header = f"{emoji} *LinuxOps Alert — {host}* | {datetime.now():%Y-%m-%d %H:%M:%S}"
    summary = f"*{len(incidents)} incident(s)* — {crit_count} CRITICAL, {warn_count} WARNING"

    fields = []
    for inc in incidents[:10]:  # Slack has block limits
        sev_emoji = ":red_circle:" if inc["severity"] == "CRITICAL" else ":yellow_circle:"
        fields.append({
            "type": "mrkdwn",
            "text": f"{sev_emoji} *{inc['metric']}* → {inc['value']} (threshold {inc['threshold']})\n_{inc['message']}_"
        })

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"LinuxOps Alert — {host}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": header}},
        {"type": "section", "text": {"type": "mrkdwn", "text": summary}},
        {"type": "divider"},
    ]

    # Add fields in pairs (Slack displays 2 per row)
    for i in range(0, len(fields), 2):
        block_fields = fields[i:i+2]
        blocks.append({"type": "section", "fields": block_fields})

    blocks.append({"type": "divider"})
    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": f"Sent by LinuxOps Monitor at {datetime.now():%H:%M:%S}"}]
    })

    return {"blocks": blocks}


def send_to_slack(webhook_url: str, payload: dict) -> bool:
    """POST the payload to the Slack webhook. Returns True on success."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode()
            if body == "ok":
                print("Slack notification sent successfully.")
                return True
            print(f"Slack responded: {body}", file=sys.stderr)
            return False
    except urllib.error.HTTPError as e:
        print(f"Slack HTTP error {e.code}: {e.read().decode()}", file=sys.stderr)
        return False
    except urllib.error.URLError as e:
        print(f"Slack connection error: {e.reason}", file=sys.stderr)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps Slack notifier")
    parser.add_argument("--config",    default="monitor.conf")
    parser.add_argument("--incidents", default=None, help="Override incident log path")
    parser.add_argument("--minutes",   type=int, default=6, help="Look back N minutes")
    args = parser.parse_args()

    config = load_config(args.config)

    if config.get("ENABLE_SLACK", "false").lower() != "true":
        print("Slack notifications disabled (ENABLE_SLACK=false). Skipping.")
        return

    webhook_url = config.get("SLACK_WEBHOOK_URL", "")
    if not webhook_url or "hooks.slack.com" not in webhook_url:
        print("ERROR: SLACK_WEBHOOK_URL not set or invalid in monitor.conf", file=sys.stderr)
        sys.exit(1)

    log_path = args.incidents or config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")
    # Use fallback local log if the system path doesn't exist
    if not Path(log_path).exists():
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        if fallback.exists():
            log_path = str(fallback)

    incidents = get_recent_incidents(log_path, minutes=args.minutes)

    if not incidents:
        print(f"No new incidents in the last {args.minutes} minutes. Nothing sent to Slack.")
        return

    payload = build_slack_payload(incidents)
    send_to_slack(webhook_url, payload)


if __name__ == "__main__":
    main()
