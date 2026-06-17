#!/usr/bin/env python3
"""
rotate_logs.py — Rotate incidents.log when it exceeds the configured size.

Feature 10: Automatic log rotation.

Rotation strategy:
  incidents.log      → current (always)
  incidents.log.1    → previous
  incidents.log.2    → one before that
  …up to LOG_ROTATE_KEEP copies, then oldest is deleted.

Usage:
  python3 rotate_logs.py --config ../monitor.conf
  python3 rotate_logs.py --config ../monitor.conf --dry-run
"""

import argparse
import gzip
import shutil
import sys
from datetime import datetime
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


def human_size(size_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


def rotate(log_path: Path, keep: int, dry_run: bool) -> None:
    """
    Rotate log_path: shift .N → .N+1, compress old copies, drop beyond `keep`.
    """
    print(f"Rotating: {log_path}  (size: {human_size(log_path.stat().st_size)})")

    # Shift existing rotated files upward: .4→delete, .3→.4, .2→.3, .1→.2
    for n in range(keep - 1, 0, -1):
        src_gz  = log_path.with_suffix(f".log.{n}.gz")
        src_raw = log_path.with_name(log_path.name + f".{n}")
        dst_n   = n + 1

        # Prefer .gz version
        src = src_gz if src_gz.exists() else (src_raw if src_raw.exists() else None)
        if src is None:
            continue

        if dst_n > keep:
            print(f"  DELETE {src.name}")
            if not dry_run:
                src.unlink()
        else:
            dst = log_path.with_suffix(f".log.{dst_n}.gz") if src.suffix == ".gz" \
                  else log_path.with_name(log_path.name + f".{dst_n}")
            print(f"  RENAME {src.name} → {dst.name}")
            if not dry_run:
                src.rename(dst)

    # Compress and move current log to .1.gz
    dest_gz = log_path.with_suffix(".log.1.gz")
    print(f"  COMPRESS {log_path.name} → {dest_gz.name}")
    if not dry_run:
        with open(log_path, "rb") as f_in, gzip.open(dest_gz, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        # Truncate (don't delete) the live log so open file handles survive
        log_path.write_text(
            f"# Log rotated at {datetime.now():%Y-%m-%d %H:%M:%S} — "
            f"previous entries in {dest_gz.name}\n"
        )
    print("  Done.")


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxOps log rotator")
    parser.add_argument("--config",  default="monitor.conf")
    parser.add_argument("--dry-run", action="store_true", help="Show what would happen, but don't change files")
    args = parser.parse_args()

    config = load_config(args.config)

    log_path_str = config.get("INCIDENT_LOG", "/var/log/linuxops/incidents.log")
    log_path     = Path(log_path_str)

    # Fallback to local logs/ directory
    if not log_path.exists():
        fallback = Path(__file__).parent.parent / "logs" / "incidents.log"
        if fallback.exists():
            log_path = fallback
        else:
            print("No incident log found — nothing to rotate.")
            return

    max_mb   = float(config.get("LOG_ROTATE_MB", 10))
    keep     = int(config.get("LOG_ROTATE_KEEP", 5))
    size_mb  = log_path.stat().st_size / (1024 * 1024)

    print(f"Log: {log_path}")
    print(f"Size: {size_mb:.2f} MB  |  Threshold: {max_mb} MB  |  Keep: {keep} copies")

    if args.dry_run:
        print("(dry-run mode — no files will be changed)")

    if size_mb < max_mb:
        print(f"Below threshold ({size_mb:.2f} MB < {max_mb} MB). No rotation needed.")
        return

    rotate(log_path, keep, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
