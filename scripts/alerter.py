#!/usr/bin/env python3
"""
alerter.py — Read the snapshot written by health_check.sh, compare against
thresholds from monitor.conf, and write structured incident lines to incidents.log.

Incident line format (pipe-delimited for easy grep/awk):
  TIMESTAMP|HOST|METRIC|VALUE|THRESHOLD|SEVERITY|MESSAGE

Usage:
  python3 alerter.py [--config /path/to/monitor.conf]
  python3 alerter.py --config ../monitor.conf
"""

import argparse
import socket
import sys
from datetime import datetime
from pathlib import Path


SNAPSHOT_FILE = "/tmp/linuxops_snapshot.env"

# ANSI colours for terminal output
RED    = "\033[0;31m"
YELLOW = "\033[1;33m"
GREEN  = "\033[0;32m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


def load_config(conf_path: str) -> dict:
    """Parse shell-style key=value config file."""
    config = {}
    try:
        with open(conf_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    config[key.strip()] = val.strip().strip('"')
    except FileNotFoundError:
        print(f"ERROR: Config file not found: {conf_path}", file=sys.stderr)
        sys.exit(1)
    return config


def load_snapshot(snapshot_path: str) -> dict:
    """Read the key=value snapshot produced by health_check.sh."""
    snap: dict[str, list] = {}
    try:
        with open(snapshot_path) as f:
            for line in f:
                line = line.strip()
                if "=" in line:
                    key, _, val = line.partition("=")
                    key = key.strip()
                    val = val.strip()
                    # SERVICE_DOWN can appear multiple times
                    if key == "SERVICE_DOWN":
                        snap.setdefault("SERVICE_DOWN", []).append(val)
                    else:
                        snap[key] = val
    except FileNotFoundError:
        print(f"ERROR: Snapshot file not found: {snapshot_path}", file=sys.stderr)
        print("       Run health_check.sh first.", file=sys.stderr)
        sys.exit(1)
    return snap


def make_incident(metric: str, value: str, threshold: str, severity: str, message: str) -> str:
    """Return a pipe-delimited incident line."""
    ts   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    host = socket.gethostname()
    return f"{ts}|{host}|{metric}|{value}|{threshold}|{severity}|{message}"


def ensure_incident_log(path: str) -> None:
    """Create parent directories and the log file if they don't exist."""
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.touch()
    except PermissionError:
        print(f"WARNING: Cannot create {path} — try running with sudo.", file=sys.stderr)
        # Fall back to a local path
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        fallback.parent.mkdir(parents=True, exist_ok=True)
        print(f"         Falling back to: {fallback}", file=sys.stderr)
        return str(fallback)
    return path


def append_incident(log_path: str, line: str) -> None:
    """Append one incident line to the log file (safe fallback if unwritable)."""
    try:
        with open(log_path, "a") as f:
            f.write(line + "\n")
    except PermissionError:
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        with open(fallback, "a") as f:
            f.write(line + "\n")
        print(f"  (written to fallback: {fallback})", file=sys.stderr)


def evaluate(config: dict, snap: dict) -> list[str]:
    """
    Compare snapshot values against thresholds.
    Returns a list of incident strings (may be empty if all clear).
    """
    incidents = []

    cpu_thresh   = int(config.get("CPU_THRESHOLD",          85))
    mem_thresh   = int(config.get("MEMORY_THRESHOLD",       90))
    disk_thresh  = int(config.get("DISK_THRESHOLD",         85))
    load_thresh  = float(config.get("LOAD_THRESHOLD",      2.0))
    net_thresh   = int(config.get("NET_MBPS_THRESHOLD",    100))
    proc_thresh  = int(config.get("PROCESS_COUNT_THRESHOLD", 300))
    zombie_thresh = int(config.get("ZOMBIE_THRESHOLD",       5))
    sev_crit     = config.get("SEV_CRITICAL", "CRITICAL")
    sev_warn     = config.get("SEV_WARNING",  "WARNING")

    # CPU
    cpu_val = int(snap.get("CPU", 0))
    if cpu_val > cpu_thresh:
        sev = sev_crit if cpu_val > 95 else sev_warn
        incidents.append(make_incident(
            "CPU", f"{cpu_val}%", f"{cpu_thresh}%", sev,
            f"CPU usage {cpu_val}% exceeds threshold {cpu_thresh}%"
        ))

    # Memory
    mem_val = int(snap.get("MEMORY", 0))
    if mem_val > mem_thresh:
        sev = sev_crit if mem_val > 97 else sev_warn
        incidents.append(make_incident(
            "MEMORY", f"{mem_val}%", f"{mem_thresh}%", sev,
            f"Memory usage {mem_val}% exceeds threshold {mem_thresh}%"
        ))

    # Disk
    disk_val = int(snap.get("DISK", 0))
    if disk_val > disk_thresh:
        sev = sev_crit if disk_val > 95 else sev_warn
        incidents.append(make_incident(
            "DISK", f"{disk_val}%", f"{disk_thresh}%", sev,
            f"Disk usage {disk_val}% exceeds threshold {disk_thresh}%"
        ))

    # Feature 1: Load average
    try:
        load1 = float(snap.get("LOAD1", 0))
        if load1 > load_thresh:
            sev = sev_crit if load1 > load_thresh * 2 else sev_warn
            incidents.append(make_incident(
                "LOAD_AVG", f"{load1}", f"{load_thresh}", sev,
                f"1-minute load average {load1} exceeds threshold {load_thresh}"
            ))
    except (ValueError, TypeError):
        pass

    # Feature 2: Network (KB/s — alert only if NET_RX or TX > threshold*1024 KB/s)
    try:
        net_rx = int(snap.get("NET_RX_KB", 0))
        net_tx = int(snap.get("NET_TX_KB", 0))
        net_limit_kb = net_thresh * 1024
        if net_rx != 0 and net_rx > net_limit_kb:
            incidents.append(make_incident(
                "NET_RX", f"{net_rx}KB/s", f"{net_thresh}MB/s", sev_warn,
                f"Network receive rate {net_rx}KB/s exceeds threshold"
            ))
        if net_tx != 0 and net_tx > net_limit_kb:
            incidents.append(make_incident(
                "NET_TX", f"{net_tx}KB/s", f"{net_thresh}MB/s", sev_warn,
                f"Network transmit rate {net_tx}KB/s exceeds threshold"
            ))
    except (ValueError, TypeError):
        pass

    # Feature 4: Process count
    try:
        total_procs = int(snap.get("TOTAL_PROCS", 0))
        if total_procs > proc_thresh:
            incidents.append(make_incident(
                "PROCESS_COUNT", str(total_procs), str(proc_thresh), sev_warn,
                f"Total process count {total_procs} exceeds threshold {proc_thresh}"
            ))
    except (ValueError, TypeError):
        pass

    # Feature 4: Zombie processes
    try:
        zombies = int(snap.get("ZOMBIES", 0))
        if zombies > zombie_thresh:
            sev = sev_crit if zombies > zombie_thresh * 3 else sev_warn
            incidents.append(make_incident(
                "ZOMBIES", str(zombies), str(zombie_thresh), sev,
                f"{zombies} zombie processes detected (threshold {zombie_thresh})"
            ))
    except (ValueError, TypeError):
        pass

    # Services
    for svc in snap.get("SERVICE_DOWN", []):
        incidents.append(make_incident(
            f"SERVICE:{svc}", "DOWN", "active", sev_crit,
            f"Service '{svc}' is not active"
        ))

    return incidents


def print_incidents(incidents: list[str]) -> None:
    """Pretty-print incidents to the terminal."""
    if not incidents:
        print(f"\n{GREEN}{BOLD}✔  All metrics within thresholds — no incidents.{RESET}\n")
        return

    print(f"\n{RED}{BOLD}! {len(incidents)} INCIDENT(S) DETECTED{RESET}\n")
    print(f"{'TIMESTAMP':<20} {'METRIC':<20} {'VALUE':<8} {'THRESHOLD':<10} {'SEVERITY':<10}  MESSAGE")
    print("─" * 100)
    for line in incidents:
        parts = line.split("|")
        if len(parts) < 7:
            print(line)
            continue
        ts, host, metric, value, threshold, severity, message = parts
        col = RED if severity in ("CRITICAL",) else YELLOW
        print(f"{ts:<20} {metric:<20} {value:<8} {threshold:<10} {col}{severity:<10}{RESET}  {message}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps threshold alerter")
    parser.add_argument("--config",   default="monitor.conf",   help="Path to monitor.conf")
    parser.add_argument("--snapshot", default=SNAPSHOT_FILE,    help="Snapshot file from health_check.sh")
    args = parser.parse_args()

    config    = load_config(args.config)
    snap      = load_snapshot(args.snapshot)
    incidents = evaluate(config, snap)

    log_path = ensure_incident_log(config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log"))

    for inc in incidents:
        append_incident(log_path, inc)

    print_incidents(incidents)

    if incidents:
        print(f"Incidents appended to: {log_path}")


if __name__ == "__main__":
    main()
