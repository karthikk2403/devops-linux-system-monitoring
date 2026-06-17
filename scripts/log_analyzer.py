#!/usr/bin/env python3
"""
log_analyzer.py — Scan syslog and auth.log for errors, warnings, and failures.

Outputs:
  - A severity-grouped summary table (printed to stdout).
  - Returns exit code 0 always (non-zero only on internal error).

Usage:
  python3 log_analyzer.py [--config /path/to/monitor.conf] [--tail N]
"""

import argparse
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


# ── Severity patterns ─────────────────────────────────────────────────────────
# Each tuple: (severity_label, compiled_regex)
# Order matters — patterns are checked top-to-bottom; first match wins.
PATTERNS = [
    ("CRITICAL", re.compile(
        r"(kernel panic|out of memory|oom.kill|segfault|critical)", re.IGNORECASE
    )),
    ("ERROR", re.compile(
        r"\b(error|err\b|failed|failure|cannot|no such file|permission denied|refused)",
        re.IGNORECASE,
    )),
    ("WARNING", re.compile(
        r"\b(warn(ing)?|deprecated|retrying|timeout|slow)", re.IGNORECASE
    )),
    ("AUTH_FAIL", re.compile(
        r"(invalid user|authentication failure|failed password|bad protocol|"
        r"connection closed by|possible break-in attempt)",
        re.IGNORECASE,
    )),
]


def load_config(conf_path: str) -> dict:
    """Parse the shell-style monitor.conf into a dict."""
    config = {}
    try:
        with open(conf_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    config[key.strip()] = val.strip().strip('"')
    except FileNotFoundError:
        pass
    return config


def analyze_file(log_path: str, tail_lines: int) -> list[dict]:
    """Read a log file (last `tail_lines` lines) and classify each line."""
    path = Path(log_path)
    if not path.exists():
        print(f"  [SKIP] {log_path} — file not found (normal on some distros)", file=sys.stderr)
        return []

    try:
        with open(path, errors="replace") as f:
            lines = f.readlines()
    except PermissionError:
        print(f"  [SKIP] {log_path} — permission denied (run with sudo)", file=sys.stderr)
        return []

    lines = lines[-tail_lines:] if tail_lines else lines
    results = []

    for lineno, raw in enumerate(lines, start=max(1, len(lines) - tail_lines + 1)):
        for severity, pattern in PATTERNS:
            if pattern.search(raw):
                results.append({
                    "file": log_path,
                    "lineno": lineno,
                    "severity": severity,
                    "text": raw.rstrip(),
                })
                break  # first match wins

    return results


def print_summary(all_matches: list[dict]) -> None:
    """Print a grouped summary table."""
    counts: dict[str, int] = defaultdict(int)
    for m in all_matches:
        counts[m["severity"]] += 1

    severity_order = ["CRITICAL", "AUTH_FAIL", "ERROR", "WARNING"]
    colors = {
        "CRITICAL": "\033[1;31m",
        "AUTH_FAIL": "\033[0;35m",
        "ERROR":    "\033[0;31m",
        "WARNING":  "\033[1;33m",
    }
    reset = "\033[0m"

    print()
    print("┌─────────────────────────────────────────────────────┐")
    print("│         Log Analyzer — Severity Summary             │")
    print("├─────────────────────────────────────────────────────┤")
    print(f"│  Scanned at : {datetime.now():%Y-%m-%d %H:%M:%S}               │")
    print("├──────────────┬──────────┬───────────────────────────┤")
    print("│  SEVERITY    │  COUNT   │  NOTE                     │")
    print("├──────────────┼──────────┼───────────────────────────┤")

    for sev in severity_order:
        cnt = counts.get(sev, 0)
        note = "— needs immediate action" if sev in ("CRITICAL", "AUTH_FAIL") and cnt > 0 else ""
        col = colors.get(sev, "")
        print(f"│  {col}{sev:<12}{reset}│  {cnt:<8}│  {note:<25} │")

    total = sum(counts.values())
    print("├──────────────┴──────────┴───────────────────────────┤")
    print(f"│  TOTAL MATCHES : {total:<35}│")
    print("└─────────────────────────────────────────────────────┘")
    print()


def print_detail(all_matches: list[dict], limit: int = 10) -> None:
    """Print the most recent flagged lines (up to `limit` per severity)."""
    by_sev: dict[str, list] = defaultdict(list)
    for m in all_matches:
        by_sev[m["severity"]].append(m)

    for sev in ["CRITICAL", "AUTH_FAIL", "ERROR", "WARNING"]:
        items = by_sev.get(sev, [])
        if not items:
            continue
        print(f"── {sev} (showing last {min(limit, len(items))} of {len(items)}) ──")
        for m in items[-limit:]:
            short_file = Path(m["file"]).name
            print(f"  [{short_file}:{m['lineno']}] {m['text'][:120]}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps log analyzer")
    parser.add_argument("--config", default="monitor.conf", help="Path to monitor.conf")
    parser.add_argument("--tail", type=int, default=5000, help="Lines to read from end of each log (0 = all)")
    parser.add_argument("--detail", action="store_true", help="Print flagged lines after summary")
    args = parser.parse_args()

    config = load_config(args.config)
    syslog  = config.get("SYSLOG",   "/var/log/syslog")
    authlog = config.get("AUTH_LOG", "/var/log/auth.log")

    print(f"\nScanning: {syslog}")
    print(f"Scanning: {authlog}")

    all_matches = []
    all_matches += analyze_file(syslog,  args.tail)
    all_matches += analyze_file(authlog, args.tail)

    print_summary(all_matches)

    if args.detail or any(m["severity"] in ("CRITICAL", "AUTH_FAIL") for m in all_matches):
        print_detail(all_matches)


if __name__ == "__main__":
    main()
