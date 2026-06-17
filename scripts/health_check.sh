#!/usr/bin/env bash
# health_check.sh — Collect system metrics and print a status table.
# Features: CPU, memory, disk, services, load average, network I/O,
#           top processes, zombie detection, system info panel.
# Usage: bash health_check.sh [path/to/monitor.conf]

set -euo pipefail

CONF="${1:-$(dirname "$0")/../monitor.conf}"
if [[ ! -f "$CONF" ]]; then
  echo "ERROR: Config file not found: $CONF" >&2
  exit 1
fi
# shellcheck source=/dev/null
source "$CONF"

HOSTNAME=$(hostname)
NOW=$(date '+%Y-%m-%d %H:%M:%S')
BOLD='\033[1m'
RESET='\033[0m'
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'

color_val() {
  # $1=value $2=threshold — echoes a colour prefix only
  if (( $1 > $2 )); then echo -e "${RED}"; elif (( $1 > $2 * 75 / 100 )); then echo -e "${YELLOW}"; else echo -e "${GREEN}"; fi
}

status_word() {
  (( $1 > $2 )) && echo "ALERT" || echo "OK"
}

# ── CPU (1-second /proc/stat sample) ──────────────────────────────────────────
get_cpu() {
  local u1 n1 s1 id1 w1 i1 si1 u2 n2 s2 id2 w2 i2 si2 t1 t2 used
  read -r _ u1 n1 s1 id1 w1 i1 si1 _ < /proc/stat
  sleep 1
  read -r _ u2 n2 s2 id2 w2 i2 si2 _ < /proc/stat
  t1=$(( u1+n1+s1+id1+w1+i1+si1 )); t2=$(( u2+n2+s2+id2+w2+i2+si2 ))
  used=$(( (t2-t1)-(id2-id1) ))
  echo $(( used*100/(t2-t1) ))
}

# ── Memory (/proc/meminfo) ─────────────────────────────────────────────────────
get_memory() {
  local total avail
  total=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)
  avail=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
  echo $(( (total-avail)*100/total ))
}

get_memory_detail() {
  local total avail used_kb
  total=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)
  avail=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
  used_kb=$(( total - avail ))
  printf "%dMB / %dMB" $(( used_kb/1024 )) $(( total/1024 ))
}

# ── Disk ───────────────────────────────────────────────────────────────────────
get_disk() {
  df "$DISK_PARTITION" --output=pcent | tail -1 | tr -d ' %'
}

# ── Feature 1: Load average (/proc/loadavg) ────────────────────────────────────
get_load() {
  awk '{print $1, $2, $3}' /proc/loadavg
}

load_alert() {
  local load1
  load1=$(awk '{print $1}' /proc/loadavg)
  # Use awk for float comparison
  awk -v l="$load1" -v t="${LOAD_THRESHOLD:-2.0}" 'BEGIN{exit !(l+0 > t+0)}'
}

# ── Feature 2: Network I/O (bytes delta over 1 second) ────────────────────────
NET_IF="${NET_INTERFACE:-eth0}"
get_net_stats() {
  local rx_file="/sys/class/net/${NET_IF}/statistics/rx_bytes"
  local tx_file="/sys/class/net/${NET_IF}/statistics/tx_bytes"
  if [[ ! -f "$rx_file" ]]; then
    echo "N/A N/A"
    return
  fi
  local rx1 tx1 rx2 tx2
  rx1=$(cat "$rx_file"); tx1=$(cat "$tx_file")
  sleep 1
  rx2=$(cat "$rx_file"); tx2=$(cat "$tx_file")
  # KB/s
  echo $(( (rx2-rx1)/1024 )) $(( (tx2-tx1)/1024 ))
}

# ── Feature 3: Top 5 processes by CPU ─────────────────────────────────────────
get_top_processes() {
  ps aux --sort=-%cpu 2>/dev/null | awk 'NR==1{next} NR<=6{printf "%-20s %5s%%  %5s%%\n", $11, $3, $4}'
}

# ── Feature 4: Zombie process count ───────────────────────────────────────────
get_zombies() {
  ps aux 2>/dev/null | awk '$8=="Z"' | wc -l
}

# ── Feature 5: System info ─────────────────────────────────────────────────────
get_uptime() {
  uptime -p 2>/dev/null || uptime
}

get_kernel() {
  uname -r
}

get_cpu_model() {
  awk -F': ' '/^model name/{print $2; exit}' /proc/cpuinfo 2>/dev/null || echo "unknown"
}

get_cpu_count() {
  nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo
}

# ── Gather all metrics (CPU and net each sleep 1s — run sequentially) ──────────
CPU=$(get_cpu)
MEM=$(get_memory)
MEM_DETAIL=$(get_memory_detail)
DISK=$(get_disk)
read -r LOAD1 LOAD5 LOAD15 <<< "$(get_load)"
read -r NET_RX NET_TX <<< "$(get_net_stats)"
ZOMBIES=$(get_zombies)
UPTIME_STR=$(get_uptime)
KERNEL=$(get_kernel)
CPU_MODEL=$(get_cpu_model)
CPU_COUNT=$(get_cpu_count)
TOTAL_PROCS=$(ps aux --no-headers 2>/dev/null | wc -l)

# ── Feature 5: System info panel ──────────────────────────────────────────────
echo ""
echo -e "${BOLD}╔══════════════════════════════════════════════════════════════╗${RESET}"
echo -e "${BOLD}║            LinuxOps Monitor — System Info                    ║${RESET}"
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"
printf  "║  Host    : %-51s║\n" "$HOSTNAME"
printf  "║  Time    : %-51s║\n" "$NOW"
printf  "║  Uptime  : %-51s║\n" "$UPTIME_STR"
printf  "║  Kernel  : %-51s║\n" "$KERNEL"
printf  "║  CPU     : %-51s║\n" "${CPU_COUNT}x ${CPU_MODEL:0:46}"
echo -e "${BOLD}╚══════════════════════════════════════════════════════════════╝${RESET}"

# ── Main metrics table ─────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}╔══════════════════════════════════════════════════════════════╗${RESET}"
echo -e "${BOLD}║  METRIC              VALUE           THRESHOLD   STATUS      ║${RESET}"
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"

# CPU
C=$(color_val "$CPU" "$CPU_THRESHOLD"); S=$(status_word "$CPU" "$CPU_THRESHOLD")
printf "║  CPU Usage           %-15s > %-8s  " "${CPU}%" "${CPU_THRESHOLD}%"
echo -e "${C}${S}${RESET}      ║"

# Memory
C=$(color_val "$MEM" "$MEMORY_THRESHOLD"); S=$(status_word "$MEM" "$MEMORY_THRESHOLD")
printf "║  Memory              %-15s > %-8s  " "${MEM}% (${MEM_DETAIL})" "${MEMORY_THRESHOLD}%"
echo -e "${C}${S}${RESET}      ║"

# Disk
C=$(color_val "$DISK" "$DISK_THRESHOLD"); S=$(status_word "$DISK" "$DISK_THRESHOLD")
printf "║  Disk (%s)        %-15s > %-8s  " "$DISK_PARTITION" "${DISK}%" "${DISK_THRESHOLD}%"
echo -e "${C}${S}${RESET}      ║"

# Feature 1: Load average
LOAD_THRESH="${LOAD_THRESHOLD:-2.0}"
LOAD_OVER=$(awk -v l="$LOAD1" -v t="$LOAD_THRESH" 'BEGIN{print (l+0 > t+0) ? 1 : 0}')
C=$( [[ "$LOAD_OVER" == "1" ]] && echo -e "${RED}" || echo -e "${GREEN}" )
S=$( [[ "$LOAD_OVER" == "1" ]] && echo "ALERT" || echo "OK" )
printf "║  Load Avg (1/5/15)   %-15s > %-8s  " "${LOAD1} ${LOAD5} ${LOAD15}" "${LOAD_THRESH}"
echo -e "${C}${S}${RESET}      ║"

# Feature 2: Network
NET_THRESH="${NET_MBPS_THRESHOLD:-100}"
NET_MBPS_RX=$(( NET_RX == 0 ? 0 : NET_RX/1024 )) 2>/dev/null || NET_MBPS_RX=0
if [[ "$NET_RX" == "N/A" ]]; then
  printf "║  Network (${NET_IF})    %-15s > %-8s  " "interface N/A" "${NET_THRESH}MB/s"
  echo -e "${YELLOW}SKIP${RESET}      ║"
else
  NET_DISP="RX:${NET_RX}KB TX:${NET_TX}KB"
  printf "║  Network (${NET_IF})    %-15s > %-8s  " "$NET_DISP" "${NET_THRESH}MB/s"
  echo -e "${GREEN}OK${RESET}        ║"
fi

# Feature 4: Processes & zombies
PROC_THRESH="${PROCESS_COUNT_THRESHOLD:-300}"
ZOM_THRESH="${ZOMBIE_THRESHOLD:-5}"
C_P=$(color_val "$TOTAL_PROCS" "$PROC_THRESH"); S_P=$(status_word "$TOTAL_PROCS" "$PROC_THRESH")
printf "║  Process Count       %-15s > %-8s  " "$TOTAL_PROCS" "$PROC_THRESH"
echo -e "${C_P}${S_P}${RESET}      ║"

C_Z=$(color_val "$ZOMBIES" "$ZOM_THRESH"); S_Z=$(status_word "$ZOMBIES" "$ZOM_THRESH")
printf "║  Zombie Processes    %-15s > %-8s  " "$ZOMBIES" "$ZOM_THRESH"
echo -e "${C_Z}${S_Z}${RESET}      ║"

# ── Services ───────────────────────────────────────────────────────────────────
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"
echo -e "${BOLD}║  SERVICES                                                    ║${RESET}"
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"

SERVICE_SNAPSHOT=""
for svc in $SERVICES; do
  state=$(systemctl is-active "$svc" 2>/dev/null || echo "unknown")
  if [[ "$state" == "active" ]]; then
    col="${GREEN}"; sym="✔"
  else
    col="${RED}"; sym="✘"
    SERVICE_SNAPSHOT+="SERVICE_DOWN=${svc}\n"
  fi
  printf "║  %-25s " "$svc"
  echo -e "${col}${sym} ${state}${RESET}$(printf '%*s' $((28 - ${#state})) '')║"
done

# ── Feature 3: Top 5 processes by CPU ─────────────────────────────────────────
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"
echo -e "${BOLD}║  TOP 5 PROCESSES (by CPU%)                                   ║${RESET}"
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"
printf  "║  %-20s %6s  %6s                        ║\n" "COMMAND" "CPU%" "MEM%"
echo -e "${BOLD}╠══════════════════════════════════════════════════════════════╣${RESET}"
while IFS= read -r line; do
  printf "║  %-55s║\n" "$line"
done < <(get_top_processes)

echo -e "${BOLD}╚══════════════════════════════════════════════════════════════╝${RESET}"
echo ""

# ── Write snapshot for alerter.py ─────────────────────────────────────────────
SNAPSHOT_FILE="/tmp/linuxops_snapshot.env"
{
  echo "CPU=${CPU}"
  echo "MEMORY=${MEM}"
  echo "DISK=${DISK}"
  echo "LOAD1=${LOAD1}"
  echo "LOAD5=${LOAD5}"
  echo "LOAD15=${LOAD15}"
  echo "NET_RX_KB=${NET_RX}"
  echo "NET_TX_KB=${NET_TX}"
  echo "ZOMBIES=${ZOMBIES}"
  echo "TOTAL_PROCS=${TOTAL_PROCS}"
  echo -e "$SERVICE_SNAPSHOT"
} > "$SNAPSHOT_FILE"

echo "Snapshot written to $SNAPSHOT_FILE"
