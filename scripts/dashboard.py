#!/usr/bin/env python3
"""
dashboard.py — Modern terminal dashboard for LinuxOps Monitor.

Reads incidents.log and (optionally) the snapshot file to render a
compact, colour-coded, htop-style view with progress bars, sparklines,
severity badges, and a live incident feed.

Works on Windows and Linux. No third-party dependencies.

Usage:
  python3 dashboard.py --config monitor.conf
  python3 dashboard.py --config monitor.conf --watch 5   # refresh every 5 s
"""

import argparse
import os
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

# ── Terminal helpers ───────────────────────────────────────────────────────────
W = shutil.get_terminal_size((120, 40)).columns

def _c(*codes: int) -> str:
    return f"\033[{';'.join(map(str,codes))}m"

RESET  = _c(0)
BOLD   = _c(1)
DIM    = _c(2)
RED    = _c(38,5,196)
ORANGE = _c(38,5,208)
YELLOW = _c(38,5,226)
GREEN  = _c(38,5,82)
CYAN   = _c(38,5,51)
BLUE   = _c(38,5,75)
PURPLE = _c(38,5,135)
WHITE  = _c(38,5,255)
BG_RED = _c(48,5,52)
BG_DRK = _c(48,5,234)
BG_HDR = _c(48,5,17)

def clear() -> None:
    os.system("cls" if os.name == "nt" else "clear")


# ── Drawing primitives ─────────────────────────────────────────────────────────
def hline(char: str = "─", width: int = W) -> str:
    return char * width

def box_top(title: str = "", width: int = W) -> str:
    if title:
        pad = width - len(title) - 4
        return f"{CYAN}┌─ {BOLD}{WHITE}{title}{RESET}{CYAN} {'─'*pad}┐{RESET}"
    return f"{CYAN}┌{'─'*(width-2)}┐{RESET}"

def box_bot(width: int = W) -> str:
    return f"{CYAN}└{'─'*(width-2)}┘{RESET}"

def box_sep(label: str = "", width: int = W) -> str:
    if label:
        pad = width - len(label) - 4
        return f"{CYAN}├─ {DIM}{label}{RESET}{CYAN} {'─'*pad}┤{RESET}"
    return f"{CYAN}├{'─'*(width-2)}┤{RESET}"

def box_row(content: str, width: int = W) -> str:
    # Strip ANSI for length calculation
    import re
    visible = re.sub(r'\033\[[0-9;]*m', '', content)
    pad = max(0, width - 2 - len(visible))
    return f"{CYAN}│{RESET} {content}{' '*pad}{CYAN}│{RESET}"

def gauge(value: int, threshold: int, width: int = 20) -> str:
    """Render a colour-coded progress bar."""
    filled = int(value * width / 100)
    pct    = value / 100
    if value > threshold:
        bar_col = RED
        bg_col  = _c(38,5,88)
    elif value > threshold * 0.75:
        bar_col = YELLOW
        bg_col  = _c(38,5,136)
    else:
        bar_col = GREEN
        bg_col  = _c(38,5,22)
    filled_str = f"{bar_col}{'█'*filled}{RESET}"
    empty_str  = f"{bg_col}{'░'*(width-filled)}{RESET}"
    return filled_str + empty_str

def severity_badge(sev: str) -> str:
    badges = {
        "CRITICAL": f"{BOLD}{BG_RED} CRIT {RESET}",
        "WARNING":  f"{BOLD}{YELLOW} WARN {RESET}",
        "INFO":     f"{BOLD}{BLUE} INFO {RESET}",
    }
    return badges.get(sev, f"{DIM} {sev:<4} {RESET}")

def status_dot(ok: bool) -> str:
    return f"{GREEN}●{RESET}" if ok else f"{RED}●{RESET}"

def sparkline(values: list[int], width: int = 10) -> str:
    """Render a Unicode sparkline from a list of 0–100 ints."""
    chars = "▁▂▃▄▅▆▇█"
    if not values:
        return " " * width
    vals = values[-width:]
    hi = max(vals) or 1
    return "".join(chars[int(v/hi * (len(chars)-1))] for v in vals)

def rel_time(ts: datetime) -> str:
    delta = datetime.now() - ts
    s = int(delta.total_seconds())
    if s < 60:    return f"{s}s ago"
    if s < 3600:  return f"{s//60}m ago"
    if s < 86400: return f"{s//3600}h ago"
    return ts.strftime("%m-%d %H:%M")


# ── Data loading ───────────────────────────────────────────────────────────────
def load_config(conf_path: str) -> dict:
    config = {}
    try:
        with open(conf_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    config[k.strip()] = v.strip().strip('"')
    except FileNotFoundError:
        pass
    return config


def load_snapshot(path: str = "/tmp/linuxops_snapshot.env") -> dict:
    snap = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if "=" in line:
                    k, _, v = line.partition("=")
                    k = k.strip(); v = v.strip()
                    if k == "SERVICE_DOWN":
                        snap.setdefault("SERVICE_DOWN", []).append(v)
                    else:
                        snap[k] = v
    except FileNotFoundError:
        pass
    return snap


def load_incidents(log_path: str, hours: int = 24) -> list[dict]:
    path = Path(log_path)
    if not path.exists():
        return []
    cutoff = datetime.now() - timedelta(hours=hours)
    out = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.count("|") < 6:
                    continue
                p = line.split("|")
                try:
                    ts = datetime.strptime(p[0], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                if ts >= cutoff:
                    out.append({"ts": ts, "timestamp": p[0], "host": p[1],
                                "metric": p[2], "value": p[3], "threshold": p[4],
                                "severity": p[5], "message": p[6] if len(p)>6 else ""})
    except PermissionError:
        pass
    return sorted(out, key=lambda x: x["ts"])


# ── Render sections ────────────────────────────────────────────────────────────
def render_header(config: dict) -> None:
    now   = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
    host  = config.get("_hostname", "unknown")
    ver   = "v2.0"
    title = f"LINUXOPS MONITOR {ver}"
    right = f"{now}"
    gap   = W - len(title) - len(right) - 4
    print(box_top(width=W))
    print(box_row(
        f"{BOLD}{CYAN}{title}{RESET}"
        f"{'  '*1}"
        f"{DIM}{right}{RESET}"
        f"{'  '*max(0,gap-10)}"
        f"{DIM}host:{RESET}{WHITE}{host}{RESET}"
    ))
    print(box_sep(width=W))


def render_metrics(snap: dict, config: dict) -> None:
    cpu_t  = int(config.get("CPU_THRESHOLD",    85))
    mem_t  = int(config.get("MEMORY_THRESHOLD", 90))
    disk_t = int(config.get("DISK_THRESHOLD",   85))
    load_t = float(config.get("LOAD_THRESHOLD", 2.0))

    cpu  = int(snap.get("CPU",    0))
    mem  = int(snap.get("MEMORY", 0))
    disk = int(snap.get("DISK",   0))
    load1= snap.get("LOAD1","?")
    load5= snap.get("LOAD5","?")
    load15=snap.get("LOAD15","?")
    net_rx = snap.get("NET_RX_KB","?")
    net_tx = snap.get("NET_TX_KB","?")
    procs  = snap.get("TOTAL_PROCS","?")
    zombies= int(snap.get("ZOMBIES", 0))

    def metric_line(label: str, val: int, thresh: int, unit: str = "%", extra: str = "") -> None:
        bar = gauge(val, thresh, 22)
        pct_col = RED if val > thresh else (YELLOW if val > thresh*0.75 else GREEN)
        status  = f"{RED}▲ ALERT{RESET}" if val > thresh else f"{GREEN}✓ OK   {RESET}"
        s = (f"{BOLD}{WHITE}{label:<8}{RESET}  {bar}  "
             f"{pct_col}{val:>3}{unit}{RESET}  {DIM}/{thresh}{unit}{RESET}  "
             f"{status}  {DIM}{extra}{RESET}")
        print(box_row(s))

    print(box_sep("SYSTEM METRICS"))
    metric_line("CPU",    cpu,  cpu_t,  "%")
    metric_line("MEMORY", mem,  mem_t,  "%")
    metric_line("DISK",   disk, disk_t, "%", f"partition {config.get('DISK_PARTITION','/')}")

    # Load average
    try:
        l1 = float(load1)
        load_col = RED if l1 > load_t else (YELLOW if l1 > load_t*0.75 else GREEN)
        load_status = f"{RED}▲ ALERT{RESET}" if l1 > load_t else f"{GREEN}✓ OK   {RESET}"
    except (ValueError, TypeError):
        load_col = DIM; load_status = f"{DIM}N/A{RESET}"
    print(box_row(
        f"{BOLD}{WHITE}LOAD    {RESET}  "
        f"{load_col}{load1}{RESET}  {DIM}(5m:{load5} 15m:{load15}){RESET}"
        f"           threshold {load_t}    {load_status}"
    ))

    # Network
    print(box_row(
        f"{BOLD}{WHITE}NETWORK {RESET}  "
        f"{CYAN}↓{RESET} {net_rx} KB/s   {CYAN}↑{RESET} {net_tx} KB/s"
        f"   {DIM}iface: {config.get('NET_INTERFACE','eth0')}{RESET}"
    ))

    # Processes / zombies
    z_col = RED if zombies > int(config.get("ZOMBIE_THRESHOLD",5)) else GREEN
    print(box_row(
        f"{BOLD}{WHITE}PROCS   {RESET}  "
        f"{WHITE}{procs}{RESET} total   "
        f"{z_col}⚠ {zombies} zombie{'s' if zombies!=1 else ''}{RESET}"
        if zombies else
        f"{BOLD}{WHITE}PROCS   {RESET}  {WHITE}{procs}{RESET} total   {GREEN}✓ 0 zombies{RESET}"
    ))


def render_services(config: dict, snap: dict) -> None:
    services = config.get("SERVICES", "").split()
    down     = snap.get("SERVICE_DOWN", [])
    if not services:
        return
    print(box_sep("SERVICES"))
    cols = []
    for svc in services:
        is_up = svc not in down
        dot   = status_dot(is_up)
        state = f"{GREEN}active  {RESET}" if is_up else f"{RED}inactive{RESET}"
        cols.append(f"{dot} {BOLD}{WHITE}{svc:<18}{RESET}{state}")
    # Print 3 per row
    for i in range(0, len(cols), 3):
        row = "  ".join(cols[i:i+3])
        print(box_row(row))


def render_incidents(incidents: list[dict], limit: int = 8) -> None:
    print(box_sep("RECENT INCIDENTS"))
    if not incidents:
        print(box_row(f"  {GREEN}✓  No incidents in the last 24 hours{RESET}"))
        return

    recent = incidents[-limit:][::-1]
    header = (f"  {DIM}{'TIME':<10}  {'AGO':<10}  {'SEV':<10}  {'METRIC':<22}  {'VALUE':<12}  MESSAGE{RESET}")
    print(box_row(header))
    print(box_row(f"  {DIM}{'─'*9}  {'─'*9}  {'─'*9}  {'─'*21}  {'─'*11}  {'─'*20}{RESET}"))

    for inc in recent:
        badge = severity_badge(inc["severity"])
        ago   = rel_time(inc["ts"])
        time_ = inc["ts"].strftime("%H:%M:%S")
        metric_col = RED if inc["severity"] == "CRITICAL" else YELLOW
        msg = inc["message"][:32] + ("…" if len(inc["message"]) > 32 else "")
        print(box_row(
            f"  {DIM}{time_}{RESET}  "
            f"{DIM}{ago:<10}{RESET}  "
            f"{badge}  "
            f"{metric_col}{inc['metric']:<22}{RESET}  "
            f"{WHITE}{inc['value']:<12}{RESET}  "
            f"{DIM}{msg}{RESET}"
        ))


def render_sparklines(incidents: list[dict]) -> None:
    """Per-metric spark charts from last 12 incidents each."""
    by_metric: dict = defaultdict(list)
    for inc in incidents:
        by_metric[inc["metric"]].append(inc)

    if not by_metric:
        return

    print(box_sep("ALERT FREQUENCY (sparkline per metric — each block = 1 alert)"))
    for metric, incs in sorted(by_metric.items(), key=lambda x: -len(x[1])):
        counts_by_hour: Counter = Counter(i["ts"].hour for i in incs)
        vals = [counts_by_hour.get(h, 0) for h in range(24)]
        spark = sparkline(vals, width=24)
        bar   = "█" * min(len(incs), 30)
        col   = RED if any(i["severity"]=="CRITICAL" for i in incs) else YELLOW
        print(box_row(
            f"  {col}{metric:<22}{RESET}  {spark}  "
            f"{col}{bar}{RESET}  {DIM}{len(incs)} alert{'s' if len(incs)!=1 else ''}{RESET}"
        ))


def render_summary_bar(incidents: list[dict]) -> None:
    total  = len(incidents)
    crits  = sum(1 for i in incidents if i["severity"]=="CRITICAL")
    warns  = total - crits
    last_t = incidents[-1]["ts"].strftime("%H:%M:%S") if incidents else "—"
    print(box_sep("SUMMARY"))
    print(box_row(
        f"  {DIM}Total:{RESET} {BOLD}{WHITE}{total}{RESET}"
        f"   {DIM}Critical:{RESET} {RED}{BOLD}{crits}{RESET}"
        f"   {DIM}Warning:{RESET} {YELLOW}{BOLD}{warns}{RESET}"
        f"   {DIM}Last alert:{RESET} {WHITE}{last_t}{RESET}"
        f"   {DIM}Window: 24h{RESET}"
    ))


def render_footer() -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    keys = "[q]uit  [r]efresh  [h]elp"
    right = f"generated {ts}"
    gap = W - len(keys) - len(right) - 4
    print(box_bot(width=W))
    print(f" {DIM}{keys}{'':>{gap}}{right}{RESET}")


# ── Main ───────────────────────────────────────────────────────────────────────
def render(config: dict, incidents: list[dict], snap: dict) -> None:
    render_header(config)
    if snap:
        render_metrics(snap, config)
        render_services(config, snap)
    else:
        print(box_sep("METRICS"))
        print(box_row(f"  {DIM}No snapshot found. Run health_check.sh first to populate metrics.{RESET}"))
    render_incidents(incidents)
    render_sparklines(incidents)
    render_summary_bar(incidents)
    render_footer()


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps terminal dashboard")
    parser.add_argument("--config",   default="monitor.conf")
    parser.add_argument("--snapshot", default="/tmp/linuxops_snapshot.env")
    parser.add_argument("--hours",    type=int, default=24)
    parser.add_argument("--watch",    type=int, default=0, help="Auto-refresh interval in seconds (0=once)")
    args = parser.parse_args()

    import socket
    config = load_config(args.config)
    config["_hostname"] = socket.gethostname()

    while True:
        clear()
        snap      = load_snapshot(args.snapshot)

        log_path  = config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")
        if not Path(log_path).exists():
            fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
            if fallback.exists():
                log_path = str(fallback)

        incidents = load_incidents(log_path, args.hours)
        render(config, incidents, snap)

        if args.watch <= 0:
            break
        try:
            time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nExiting.")
            break


if __name__ == "__main__":
    main()
