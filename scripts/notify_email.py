#!/usr/bin/env python3
"""
notify_email.py — Send an email summary of recent incidents via SMTP.

Feature 7: Email alerting.

Usage:
  Called automatically by run_monitor.sh when ENABLE_EMAIL=true in monitor.conf.
  Can also be called manually:
    python3 notify_email.py --config ../monitor.conf

Setup (Gmail example):
  1. Enable 2-factor auth on your Google account.
  2. Create an App Password: myaccount.google.com → Security → App Passwords.
  3. In monitor.conf:
       ENABLE_EMAIL=true
       SMTP_HOST=smtp.gmail.com
       SMTP_PORT=587
       SMTP_USER=you@gmail.com
       SMTP_PASS=your-16-char-app-password
       ALERT_EMAIL_TO=oncall@yourteam.com
"""

import argparse
import smtplib
import socket
import sys
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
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
                        "timestamp": parts[0], "host": parts[1],
                        "metric": parts[2],    "value": parts[3],
                        "threshold": parts[4], "severity": parts[5],
                        "message": parts[6],
                    })
    except PermissionError:
        pass
    return recent


def build_email_html(incidents: list[dict]) -> str:
    """Return a simple HTML email body."""
    host = incidents[0]["host"] if incidents else socket.gethostname()
    crit = [i for i in incidents if i["severity"] == "CRITICAL"]
    warn = [i for i in incidents if i["severity"] != "CRITICAL"]

    rows = ""
    for inc in incidents:
        bg = "#ffe0e0" if inc["severity"] == "CRITICAL" else "#fff8e0"
        rows += (
            f"<tr style='background:{bg}'>"
            f"<td>{inc['timestamp']}</td>"
            f"<td><b>{inc['severity']}</b></td>"
            f"<td>{inc['metric']}</td>"
            f"<td>{inc['value']}</td>"
            f"<td>{inc['threshold']}</td>"
            f"<td>{inc['message']}</td>"
            f"</tr>"
        )

    return f"""
    <html><body style="font-family:monospace;font-size:13px;">
    <h2 style="color:#c0392b;">&#9888; LinuxOps Alert — {host}</h2>
    <p><b>Time:</b> {datetime.now():%Y-%m-%d %H:%M:%S}<br>
    <b>Total incidents:</b> {len(incidents)}
    ({len(crit)} CRITICAL, {len(warn)} WARNING)</p>
    <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%">
      <tr style="background:#2c3e50;color:white">
        <th>Timestamp</th><th>Severity</th><th>Metric</th>
        <th>Value</th><th>Threshold</th><th>Message</th>
      </tr>
      {rows}
    </table>
    <p style="color:#7f8c8d;font-size:11px;">Sent by LinuxOps Monitor</p>
    </body></html>
    """


def build_email_text(incidents: list[dict]) -> str:
    host = incidents[0]["host"] if incidents else socket.gethostname()
    lines = [f"LinuxOps Alert — {host}", f"Time: {datetime.now():%Y-%m-%d %H:%M:%S}", ""]
    for inc in incidents:
        lines.append(f"[{inc['severity']}] {inc['metric']} = {inc['value']} (threshold {inc['threshold']})")
        lines.append(f"  {inc['message']}")
        lines.append("")
    return "\n".join(lines)


def send_email(config: dict, incidents: list[dict]) -> bool:
    host = incidents[0]["host"] if incidents else socket.gethostname()
    crit_count = sum(1 for i in incidents if i["severity"] == "CRITICAL")
    subject = f"[LinuxOps] {'CRITICAL' if crit_count else 'WARNING'} — {len(incidents)} incident(s) on {host}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = config["SMTP_USER"]
    msg["To"]      = config["ALERT_EMAIL_TO"]

    msg.attach(MIMEText(build_email_text(incidents), "plain"))
    msg.attach(MIMEText(build_email_html(incidents), "html"))

    smtp_host = config.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(config.get("SMTP_PORT", 587))
    smtp_user = config["SMTP_USER"]
    smtp_pass = config["SMTP_PASS"]

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, config["ALERT_EMAIL_TO"], msg.as_string())
        print(f"Email sent to {config['ALERT_EMAIL_TO']}")
        return True
    except smtplib.SMTPAuthenticationError:
        print("ERROR: SMTP authentication failed. Check SMTP_USER / SMTP_PASS.", file=sys.stderr)
    except smtplib.SMTPException as e:
        print(f"ERROR: SMTP error: {e}", file=sys.stderr)
    except OSError as e:
        print(f"ERROR: Network error: {e}", file=sys.stderr)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps email notifier")
    parser.add_argument("--config",    default="monitor.conf")
    parser.add_argument("--incidents", default=None)
    parser.add_argument("--minutes",   type=int, default=6)
    args = parser.parse_args()

    config = load_config(args.config)

    if config.get("ENABLE_EMAIL", "false").lower() != "true":
        print("Email notifications disabled (ENABLE_EMAIL=false). Skipping.")
        return

    for key in ("SMTP_USER", "SMTP_PASS", "ALERT_EMAIL_TO"):
        if not config.get(key):
            print(f"ERROR: {key} not set in monitor.conf", file=sys.stderr)
            sys.exit(1)

    log_path = args.incidents or config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")
    if not Path(log_path).exists():
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        if fallback.exists():
            log_path = str(fallback)

    incidents = get_recent_incidents(log_path, minutes=args.minutes)
    if not incidents:
        print(f"No new incidents in the last {args.minutes} minutes. No email sent.")
        return

    send_email(config, incidents)


if __name__ == "__main__":
    main()
