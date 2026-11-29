#!/bin/sh
# collect.sh - runs ON the NAS (BusyBox ash). Fed over SSH by the integration:
#   sh -s < collect.sh
# Prints ONE line of JSON: every md RAID array from /proc/mdstat plus SMART data
# for every SATA drive. Read-only: it changes nothing on the NAS.
# (NAS_MDSTAT / NAS_SMARTCTL / NAS_DEVS are only used by the test suite.)

PATH="$PATH:/usr/sbin:/sbin:/usr/local/sbin:/usr/local/bin"
MDSTAT="${NAS_MDSTAT:-/proc/mdstat}"
SMARTCTL="${NAS_SMARTCTL:-smartctl}"
DEVS="${NAS_DEVS:-/dev/sd?}"

esc() { sed 's/["\\]/ /g'; }
num() { case "$1" in ''|*[!0-9]*) echo null ;; *) echo "$1" ;; esac; }

arrays=$(awk '
function emit() {
  if (name == "") return
  printf "%s\"%s\":{\"level\":\"%s\",\"members\":\"%s\",\"map\":\"%s\",\"failed\":%d,\"sync\":\"%s\",\"pct\":%s}", sep, name, level, members, map, failed, sync, (pct == "" ? "null" : pct)
  sep = ","
}
/^md[0-9]+ :/ {
  emit()
  name = $1; level = $4; members = ""; map = ""; sync = "none"; pct = ""; failed = 0
  for (i = 1; i <= NF; i++) if ($i ~ /\(F\)/) failed++
  next
}
name != "" && match($0, /\[[0-9]+\/[0-9]+\] \[[U_]+\]/) {
  split(substr($0, RSTART, RLENGTH), a, " ")
  members = a[1]; map = a[2]
}
name != "" && /(recovery|resync|reshape|check) *=/ {
  if ($0 ~ /recovery/) sync = "recovery"
  else if ($0 ~ /resync/) sync = "resync"
  else if ($0 ~ /reshape/) sync = "reshape"
  else sync = "check"
  if (match($0, /[0-9.]+%/)) pct = substr($0, RSTART, RLENGTH - 1)
}
END { emit() }
' "$MDSTAT" 2>/dev/null)

attr() { printf '%s\n' "$info" | awk -v id="$1" '$1 == id { print $10; exit }'; }

drives=""
sep=""
for d in $DEVS; do
  [ -b "$d" ] || [ -n "$NAS_DEVS" ] || continue
  [ -e "$d" ] || continue
  dev=${d##*/}
  info=$($SMARTCTL -n standby -i -H -A "$d" 2>/dev/null)
  if printf '%s\n' "$info" | grep -qi 'standby'; then
    drives="$drives$sep{\"dev\":\"$dev\",\"state\":\"standby\"}"
    sep=","
    continue
  fi
  serial=$(printf '%s\n' "$info" | sed -n 's/^Serial Number: *//p' | esc)
  [ -n "$serial" ] || continue
  model=$(printf '%s\n' "$info" | sed -n 's/^Device Model: *//p' | esc)
  health=$(printf '%s\n' "$info" | sed -n 's/.*overall-health self-assessment test result: *//p' | esc)
  errs=$($SMARTCTL -n standby -l error "$d" 2>/dev/null | sed -n 's/^ATA Error Count: *\([0-9][0-9]*\).*/\1/p')
  [ -n "$errs" ] || errs=0
  drives="$drives$sep$(printf '{"dev":"%s","serial":"%s","model":"%s","health":"%s","poh":%s,"realloc":%s,"pending":%s,"uncorrectable":%s,"crc":%s,"ata_errors":%s,"temp":%s}' \
    "$dev" "$serial" "$model" "$health" \
    "$(num "$(attr 9)")" "$(num "$(attr 5)")" "$(num "$(attr 197)")" \
    "$(num "$(attr 198)")" "$(num "$(attr 199)")" "$(num "$errs")" "$(num "$(attr 194)")")"
  sep=","
done

printf '{"arrays":{%s},"drives":[%s]}\n' "$arrays" "$drives"
