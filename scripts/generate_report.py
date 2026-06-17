#!/usr/bin/env python3
"""
generate_report.py — Build a self-contained HTML dashboard from incidents.log.

Feature 8: HTML report generator.

Outputs a single HTML file with:
  - Colour-coded incident table (sortable by severity/time)
  - Metric summary cards (total, critical, warning, last 24h)
  - Per-metric breakdown bar chart (pure CSS, no JS libraries)

Usage:
  python3 generate_report.py --config ../monitor.conf
  python3 generate_report.py --config ../monitor.conf --out /tmp/report.html
  python3 generate_report.py --config ../monitor.conf --hours 48
"""

import argparse
import socket
import sys
from collections import Counter, defaultdict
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


def load_incidents(log_path: str, hours: int) -> list[dict]:
    path = Path(log_path)
    if not path.exists():
        return []
    cutoff = datetime.now() - timedelta(hours=hours)
    incidents = []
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
                    incidents.append({
                        "timestamp": parts[0], "host": parts[1],
                        "metric": parts[2],    "value": parts[3],
                        "threshold": parts[4], "severity": parts[5],
                        "message": parts[6] if len(parts) > 6 else "",
                    })
    except PermissionError:
        return []
    return sorted(incidents, key=lambda x: x["timestamp"], reverse=True)


def bar_chart_css(metric_counts: Counter) -> str:
    """Return pure-CSS horizontal bar chart rows."""
    if not metric_counts:
        return "<p>No incidents in this period.</p>"
    max_count = max(metric_counts.values()) or 1
    rows = ""
    for metric, count in metric_counts.most_common(10):
        pct = int(count * 100 / max_count)
        rows += f"""
        <div class="bar-row">
          <span class="bar-label">{metric}</span>
          <div class="bar-track">
            <div class="bar-fill" style="width:{pct}%">{count}</div>
          </div>
        </div>"""
    return rows


def render_html(incidents: list[dict], hours: int) -> str:
    host = incidents[0]["host"] if incidents else socket.gethostname()
    total     = len(incidents)
    critical  = sum(1 for i in incidents if i["severity"] == "CRITICAL")
    warning   = total - critical
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    metric_counts: Counter = Counter(i["metric"] for i in incidents)

    # Severity colour map
    def sev_badge(sev: str) -> str:
        colour = {"CRITICAL": "#e74c3c", "WARNING": "#f39c12"}.get(sev, "#7f8c8d")
        return f'<span class="badge" style="background:{colour}">{sev}</span>'

    rows = ""
    for inc in incidents:
        row_bg = "#fff5f5" if inc["severity"] == "CRITICAL" else "#fffde7"
        rows += f"""
        <tr style="background:{row_bg}">
          <td>{inc['timestamp']}</td>
          <td>{sev_badge(inc['severity'])}</td>
          <td><code>{inc['metric']}</code></td>
          <td>{inc['value']}</td>
          <td>{inc['threshold']}</td>
          <td>{inc['message']}</td>
        </tr>"""

    chart_html = bar_chart_css(metric_counts)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LinuxOps Monitor — Report</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Segoe UI', monospace; background: #1a1a2e; color: #eee; padding: 20px; }}
  h1 {{ color: #e94560; margin-bottom: 4px; }}
  .subtitle {{ color: #aaa; font-size: 13px; margin-bottom: 20px; }}
  .cards {{ display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 24px; }}
  .card {{ background: #16213e; border-radius: 8px; padding: 16px 24px; min-width: 140px; text-align: center; }}
  .card .num {{ font-size: 36px; font-weight: bold; }}
  .card .lbl {{ font-size: 12px; color: #aaa; margin-top: 4px; }}
  .card.crit .num {{ color: #e74c3c; }}
  .card.warn .num {{ color: #f39c12; }}
  .card.ok   .num {{ color: #2ecc71; }}
  h2 {{ color: #e94560; margin: 20px 0 10px; font-size: 15px; text-transform: uppercase; letter-spacing: 1px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th {{ background: #0f3460; color: #fff; padding: 8px 10px; text-align: left; }}
  td {{ padding: 7px 10px; border-bottom: 1px solid #2a2a4a; }}
  code {{ background: #0f3460; padding: 2px 6px; border-radius: 3px; font-size: 12px; }}
  .badge {{ padding: 2px 8px; border-radius: 10px; color: white; font-size: 11px; font-weight: bold; }}
  .bar-row {{ display: flex; align-items: center; margin-bottom: 8px; }}
  .bar-label {{ width: 180px; font-size: 12px; color: #ccc; flex-shrink: 0; }}
  .bar-track {{ flex: 1; background: #16213e; border-radius: 4px; height: 22px; }}
  .bar-fill  {{ background: #e94560; border-radius: 4px; height: 22px; line-height: 22px;
                padding-left: 8px; font-size: 11px; color: white; min-width: 24px; }}
  .footer {{ margin-top: 30px; color: #555; font-size: 11px; }}
</style>
</head>
<body>
<h1>&#128202; LinuxOps Monitor</h1>
<div class="subtitle">Host: {host} &nbsp;|&nbsp; Report generated: {generated} &nbsp;|&nbsp; Period: last {hours}h</div>

<div class="cards">
  <div class="card"><div class="num">{total}</div><div class="lbl">Total Incidents</div></div>
  <div class="card crit"><div class="num">{critical}</div><div class="lbl">Critical</div></div>
  <div class="card warn"><div class="num">{warning}</div><div class="lbl">Warning</div></div>
  <div class="card ok"><div class="num">{len(set(i['metric'] for i in incidents))}</div><div class="lbl">Metrics Affected</div></div>
</div>

<h2>Incidents by Metric</h2>
{chart_html}

<h2>Incident Log (last {hours}h, newest first)</h2>
<table>
<thead>
  <tr><th>Timestamp</th><th>Severity</th><th>Metric</th><th>Value</th><th>Threshold</th><th>Message</th></tr>
</thead>
<tbody>
{rows if rows else '<tr><td colspan="6" style="text-align:center;color:#aaa;padding:20px">No incidents in this period</td></tr>'}
</tbody>
</table>

<div class="footer">LinuxOps Monitor &mdash; Generated {generated}</div>
</body>
</html>"""


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps HTML report generator")
    parser.add_argument("--config", default="monitor.conf")
    parser.add_argument("--out",    default=None, help="Output HTML file path")
    parser.add_argument("--hours",  type=int, default=24, help="Hours of history to include")
    args = parser.parse_args()

    config   = load_config(args.config)
    log_path = config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")

    if not Path(log_path).exists():
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        if fallback.exists():
            log_path = str(fallback)

    incidents = load_incidents(log_path, args.hours)
    html      = render_html(incidents, args.hours)

    out_path = args.out or str(Path(__file__).parent.parent / "logs" / "report.html")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(html, encoding="utf-8")
    print(f"Report written to: {out_path}")
    print(f"Open it with: xdg-open {out_path}")


if __name__ == "__main__":
    main()
