#!/usr/bin/env python3
"""
incident_stats.py — Analyse incidents.log and print shift-handover statistics.

Feature 9: Incident statistics and trend analysis.

Prints:
  - Total incidents grouped by severity and metric
  - Busiest hour (when do most alerts fire?)
  - Repeat offenders (metrics that alert most often)
  - MTTR-style gap analysis (time between consecutive incidents per metric)
  - Last-N incidents for shift handover

Usage:
  python3 incident_stats.py --config ../monitor.conf
  python3 incident_stats.py --config ../monitor.conf --hours 48 --top 5
"""

import argparse
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path


RED    = "\033[0;31m"
YELLOW = "\033[1;33m"
GREEN  = "\033[0;32m"
CYAN   = "\033[0;36m"
BOLD   = "\033[1m"
RESET  = "\033[0m"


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
    out = []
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
                    out.append({
                        "ts":        ts,
                        "timestamp": parts[0], "host":      parts[1],
                        "metric":    parts[2], "value":     parts[3],
                        "threshold": parts[4], "severity":  parts[5],
                        "message":   parts[6] if len(parts) > 6 else "",
                    })
    except PermissionError:
        print("WARNING: Cannot read incidents log.", file=sys.stderr)
    return sorted(out, key=lambda x: x["ts"])


def sev_col(sev: str) -> str:
    return RED if sev == "CRITICAL" else YELLOW


def print_section(title: str) -> None:
    print(f"\n{BOLD}{CYAN}── {title} {'─' * (54 - len(title))}{RESET}")


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps incident statistics")
    parser.add_argument("--config", default="monitor.conf")
    parser.add_argument("--hours",  type=int, default=24, help="Analysis window in hours")
    parser.add_argument("--top",    type=int, default=5,  help="Show top N metrics")
    parser.add_argument("--tail",   type=int, default=10, help="Show last N incidents for handover")
    args = parser.parse_args()

    config   = load_config(args.config)
    log_path = config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")
    if not Path(log_path).exists():
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        if fallback.exists():
            log_path = str(fallback)

    incidents = load_incidents(log_path, args.hours)

    print(f"\n{BOLD}{'═'*60}")
    print(f"  LinuxOps — Incident Statistics (last {args.hours}h)")
    print(f"{'═'*60}{RESET}")

    if not incidents:
        print(f"\n{GREEN}No incidents in the last {args.hours} hours. All clear.{RESET}\n")
        return

    # ── Summary cards ──────────────────────────────────────────────────────────
    total    = len(incidents)
    crit     = sum(1 for i in incidents if i["severity"] == "CRITICAL")
    warn     = total - crit
    hosts    = set(i["host"] for i in incidents)

    print_section("SUMMARY")
    print(f"  Total incidents : {BOLD}{total}{RESET}")
    print(f"  Critical        : {RED}{crit}{RESET}")
    print(f"  Warning         : {YELLOW}{warn}{RESET}")
    print(f"  Hosts affected  : {', '.join(hosts)}")
    print(f"  Window start    : {incidents[0]['timestamp']}")
    print(f"  Window end      : {incidents[-1]['timestamp']}")

    # ── By severity ───────────────────────────────────────────────────────────
    print_section("BY SEVERITY")
    sev_counts = Counter(i["severity"] for i in incidents)
    for sev, cnt in sev_counts.most_common():
        bar = "█" * min(cnt, 40)
        col = sev_col(sev)
        print(f"  {col}{sev:<12}{RESET} {bar} {cnt}")

    # ── Top metrics ───────────────────────────────────────────────────────────
    print_section(f"TOP {args.top} METRICS BY ALERT COUNT")
    metric_counts = Counter(i["metric"] for i in incidents)
    for metric, cnt in metric_counts.most_common(args.top):
        bar = "█" * min(cnt, 40)
        print(f"  {metric:<22} {bar} {cnt}")

    # ── Busiest hour ──────────────────────────────────────────────────────────
    print_section("ALERTS BY HOUR (busiest periods)")
    hour_counts: Counter = Counter(i["ts"].hour for i in incidents)
    for hour in sorted(hour_counts, key=lambda h: -hour_counts[h])[:5]:
        bar = "█" * min(hour_counts[hour], 40)
        print(f"  {hour:02d}:00–{hour:02d}:59   {bar} {hour_counts[hour]}")

    # ── Average gap between alerts per metric ─────────────────────────────────
    print_section("AVG TIME BETWEEN ALERTS (per metric)")
    by_metric: defaultdict = defaultdict(list)
    for inc in incidents:
        by_metric[inc["metric"]].append(inc["ts"])

    for metric, times in sorted(by_metric.items()):
        if len(times) < 2:
            print(f"  {metric:<22} only 1 alert — no gap to compute")
            continue
        gaps = [(times[i+1] - times[i]).total_seconds() / 60 for i in range(len(times)-1)]
        avg_gap = sum(gaps) / len(gaps)
        print(f"  {metric:<22} avg {avg_gap:.1f} min between alerts ({len(times)} total)")

    # ── Shift handover: last N incidents ──────────────────────────────────────
    print_section(f"LAST {args.tail} INCIDENTS (for shift handover)")
    print(f"  {'TIMESTAMP':<20} {'SEV':<10} {'METRIC':<22} {'VALUE'}")
    print(f"  {'─'*20} {'─'*10} {'─'*22} {'─'*10}")
    for inc in incidents[-args.tail:]:
        col = sev_col(inc["severity"])
        print(f"  {inc['timestamp']:<20} {col}{inc['severity']:<10}{RESET} {inc['metric']:<22} {inc['value']}")

    print(f"\n{'═'*60}\n")


if __name__ == "__main__":
    main()
