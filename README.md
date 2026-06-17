# LinuxOps Monitor

**System Health Monitoring & Alerting Tool**  
A beginner-to-intermediate DevOps project built in Python and Bash.  
Designed to run on a Linux server (Ubuntu 22.04 / 24.04 recommended).

---

## What it does

| Feature | Script | How |
|---------|--------|-----|
| Collect CPU, memory, disk metrics | `scripts/health_check.sh` | Reads `/proc/stat`, `/proc/meminfo`, `df` |
| Monitor systemd service status | `scripts/health_check.sh` | `systemctl is-active` |
| Scan logs for errors & auth failures | `scripts/log_analyzer.py` | Regex patterns on `/var/log/syslog` + `auth.log` |
| Fire threshold-based alerts | `scripts/alerter.py` | Compares snapshot values against `monitor.conf` |
| Append structured incidents | `scripts/alerter.py` | Pipe-delimited lines → `incidents.log` |
| Schedule automatic checks | `scripts/setup_cron.sh` | `cron` every 5 minutes |

---

## Project structure

```
linuxops-monitor/
├── monitor.conf              # All thresholds and service names live here
├── run_monitor.sh            # Single entry point — runs all 3 steps in order
├── RUNBOOK.md                # On-call response guide
├── README.md                 # This file
├── scripts/
│   ├── health_check.sh       # Step 1: Bash metrics + status table
│   ├── log_analyzer.py       # Step 2: Python log scanner
│   ├── alerter.py            # Step 3: Python threshold checker & incident writer
│   └── setup_cron.sh         # Helper: installs the cron job
├── logs/
│   └── incidents.log         # Auto-created; fallback when /var/log/linuxops/ unwritable
└── tests/
    └── test_alerter.py       # Unit tests for alerter logic (stdlib only)
```

---

## Prerequisites

- Ubuntu 22.04+ (VM, WSL2, or bare metal)
- Python 3.10+
- Bash 5+
- No extra packages needed (uses only standard Linux tools and Python stdlib)

---

## Setup — step by step

### 1. Get the code onto your Linux machine

```bash
# Option A — clone from GitHub (after you push it)
git clone https://github.com/YOUR_USERNAME/linuxops-monitor.git
cd linuxops-monitor

# Option B — copy the folder from Windows to WSL
# In WSL terminal:
cp -r /mnt/d/JMK/linuc\ project/linuxops-monitor ~/linuxops-monitor
cd ~/linuxops-monitor
```

### 2. Make the shell scripts executable

```bash
chmod +x run_monitor.sh scripts/health_check.sh scripts/setup_cron.sh
```

### 3. Edit the config file

```bash
nano monitor.conf
```

Change `SERVICES` to services that actually run on your machine.  
To see what's running: `systemctl list-units --type=service --state=active`

Common safe values for a fresh Ubuntu VM:
```
SERVICES="ssh cron rsyslog"
```

### 4. Create the incident log directory (optional — needs sudo)

```bash
sudo mkdir -p /var/log/linuxops
sudo chown "$USER":"$USER" /var/log/linuxops
```

If you skip this, incidents are written to `logs/incidents.log` instead.

### 5. Run a manual check

```bash
bash run_monitor.sh
```

### 6. Set up automatic checks every 5 minutes

```bash
bash scripts/setup_cron.sh
```

Verify it was added:
```bash
crontab -l
```

---

## Sample output

```
============================================================
 LinuxOps Monitor — 2026-06-17 14:05:00
============================================================

▶ Step 1/3 — Collecting system metrics...

╔══════════════════════════════════════════════════════╗
║       LinuxOps Monitor — System Health Check         ║
╠══════════════════════════════════════════════════════╣
║  Host    : ubuntu-vm                                 ║
║  Time    : 2026-06-17 14:05:01                       ║
╠══════════════════════════════════════════════════════╣
║  METRIC          VALUE      THRESHOLD   STATUS       ║
╠══════════════════════════════════════════════════════╣
║  CPU Usage       12%        > 85%       OK           ║
║  Memory Usage    43%        > 90%       OK           ║
║  Disk (/)        34%        > 85%       OK           ║
╠══════════════════════════════════════════════════════╣
║  SERVICES                                            ║
╠══════════════════════════════════════════════════════╣
║  ssh                 active                          ║
║  cron                active                          ║
║  rsyslog             active                          ║
╚══════════════════════════════════════════════════════╝

▶ Step 2/3 — Analysing system logs...

┌─────────────────────────────────────────────────────┐
│         Log Analyzer — Severity Summary             │
├──────────────┬──────────┬───────────────────────────┤
│  SEVERITY    │  COUNT   │  NOTE                     │
├──────────────┼──────────┼───────────────────────────┤
│  CRITICAL    │  0       │                           │
│  AUTH_FAIL   │  3       │  — needs immediate action │
│  ERROR       │  7       │                           │
│  WARNING     │  12      │                           │
└─────────────────────────────────────────────────────┘

▶ Step 3/3 — Evaluating thresholds and writing incidents...

✔  All metrics within thresholds — no incidents.
```

---

## Sample incident log entry

```
2026-06-17 14:10:01|ubuntu-vm|CPU|92%|85%|WARNING|CPU usage 92% exceeds threshold 85%
2026-06-17 14:10:01|ubuntu-vm|SERVICE:nginx|DOWN|active|CRITICAL|Service 'nginx' is not active
```

---

## Running the unit tests

```bash
python3 tests/test_alerter.py
```

Expected output:
```
test_all_ok ... ok
test_cpu_critical ... ok
test_cpu_warning ... ok
...
Ran 8 tests in 0.001s
OK
```

---

## Testing safely (without root risk)

| Concern | Safe approach |
|---------|---------------|
| Don't want to break a real server | Use WSL2 or VirtualBox with an Ubuntu snapshot |
| Can't write to `/var/log/` | The tool auto-falls back to `logs/incidents.log` |
| Want to test alerts without real high CPU | Edit `monitor.conf` to set `CPU_THRESHOLD=5` temporarily |
| Want to test a DOWN service alert | Set `SERVICES="fake-service"` — it will always report inactive |
| Want to test log analysis without real logs | Point `SYSLOG` at any text file containing the word "error" |

---

## How to simulate an alert (WSL/VM safe)

```bash
# Lower the threshold so your current CPU triggers an alert
sed -i 's/CPU_THRESHOLD=85/CPU_THRESHOLD=5/' monitor.conf

# Run a check — should now show a WARNING incident
bash run_monitor.sh

# Restore the real threshold
sed -i 's/CPU_THRESHOLD=5/CPU_THRESHOLD=85/' monitor.conf
```

---

## Stretch goals (next steps)

- [ ] Add email alerts via `sendmail` or Python `smtplib`
- [ ] Add a Slack webhook alert (POST to incoming webhook URL)
- [ ] Build a simple HTML dashboard from `incidents.log`
- [ ] Add a `--dry-run` flag to alerter.py (print but don't write incidents)
- [ ] Containerise with Docker so it runs identically everywhere

---

## Tech used

- **Bash** — metrics collection, cron scheduling
- **Python 3** — log analysis, alerting, incident logging
- **systemd** — service status checks
- **cron** — scheduling
- **Linux /proc filesystem** — CPU and memory without external tools

---

## Author

Built as a DevOps L1 portfolio project. See `RUNBOOK.md` for the on-call
response guide that demonstrates operational thinking beyond just the code.
