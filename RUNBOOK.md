# LinuxOps Monitor — On-Call Runbook

This runbook tells an on-call engineer exactly how to read the tool's output
and what to do when an alert fires.

---

## 1. Where to find the output

| Output | Location |
|--------|----------|
| Live terminal table | stdout when you run `run_monitor.sh` |
| Incident history | `/var/log/linuxops/incidents.log` (or `logs/incidents.log` if no sudo) |
| Cron run log | `logs/cron.log` |
| Snapshot (raw values) | `/tmp/linuxops_snapshot.env` |

---

## 2. Reading the status table

```
╔══════════════════════════════════════════════════════╗
║       LinuxOps Monitor — System Health Check         ║
╠══════════════════════════════════════════════════════╣
║  METRIC          VALUE      THRESHOLD   STATUS       ║
╠══════════════════════════════════════════════════════╣
║  CPU Usage       91%        > 85%       ALERT        ║  ← red = over threshold
║  Memory Usage    72%        > 90%       OK           ║  ← green = fine
║  Disk (/)        88%        > 85%       ALERT        ║  ← red
╠══════════════════════════════════════════════════════╣
║  SERVICES                                            ║
╠══════════════════════════════════════════════════════╣
║  ssh                 active                          ║  ← green
║  nginx               inactive                        ║  ← red = DOWN
╚══════════════════════════════════════════════════════╝
```

- **Green / OK** — metric is below threshold. No action needed.
- **Yellow** — metric is 75–100 % of threshold. Watch it; trend is rising.
- **Red / ALERT** — metric exceeded threshold. Follow the response steps below.

---

## 3. Reading an incident line

Incidents are pipe-delimited so you can grep and awk them easily.

```
2026-06-17 14:05:01|webserver-01|CPU|91%|85%|WARNING|CPU usage 91% exceeds threshold 85%
^timestamp          ^hostname    ^metric ^val ^thresh ^sev    ^human message
```

Quick grep commands:
```bash
# All incidents today
grep "^2026-06-17" /var/log/linuxops/incidents.log

# Only CRITICAL incidents
grep "|CRITICAL|" /var/log/linuxops/incidents.log

# All disk incidents ever
grep "|DISK|" /var/log/linuxops/incidents.log

# Services that went DOWN
grep "|SERVICE:" /var/log/linuxops/incidents.log
```

---

## 4. Response playbook

### CPU > threshold

1. Check what's consuming CPU:
   ```bash
   top -bn1 | head -20
   ps aux --sort=-%cpu | head -10
   ```
2. If a known batch job — confirm it will finish and watch the next cycle.
3. If unknown process — note the PID and escalate to the senior engineer.
4. If CPU > 95 % for 3+ consecutive cycles — restart the offending service
   after confirming with your team lead.

### Memory > threshold

1. Identify top memory consumers:
   ```bash
   ps aux --sort=-%mem | head -10
   free -h
   ```
2. Check for memory leaks (process RSS growing each cycle).
3. If a single service — restart it after confirming with team lead.
4. If system-wide — check for runaway processes or a memory leak in a
   recently deployed app.

### Disk > threshold

1. Find the largest files/directories:
   ```bash
   du -sh /* 2>/dev/null | sort -hr | head -20
   du -sh /var/log/* | sort -hr | head -10
   ```
2. Common culprits: old log files, core dumps, leftover temp files.
3. Safe cleanup targets:
   ```bash
   sudo journalctl --vacuum-size=500M   # trim systemd journal
   sudo find /tmp -mtime +7 -delete     # old tmp files
   ```
4. Never delete files you don't recognise without checking with the team.

### Service DOWN

1. Check why it stopped:
   ```bash
   systemctl status <service>
   journalctl -u <service> -n 50
   ```
2. Attempt restart:
   ```bash
   sudo systemctl restart <service>
   systemctl is-active <service>
   ```
3. If it fails to start — check the logs above for the error and escalate.
4. Log the incident in the shift handover note with the restart time.

### AUTH_FAIL spike in logs

1. Find the source IPs:
   ```bash
   grep "Failed password" /var/log/auth.log | awk '{print $(NF-3)}' | sort | uniq -c | sort -nr | head
   ```
2. If the same IP appears > 10 times — block it temporarily:
   ```bash
   sudo ufw deny from <IP>
   ```
3. Notify the security team and document the IP, count, and time.

---

## 5. Shift handover checklist

Before handing over to the next engineer, confirm:

- [ ] All CRITICAL incidents from `incidents.log` have been acknowledged.
- [ ] Any service restarts are documented (what, when, why).
- [ ] Any disk cleanup actions are documented.
- [ ] Suspicious IPs have been reported to the security team.
- [ ] The next engineer knows about any metrics that are "yellow" and trending up.

---

## 6. Escalation contacts

> Fill in your team's actual contacts here before going on-call.

| Role | Name | Contact |
|------|------|---------|
| Senior engineer (on-call backup) | — | — |
| Security team | — | — |
| Team lead | — | — |
