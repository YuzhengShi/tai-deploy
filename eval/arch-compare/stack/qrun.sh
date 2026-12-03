#!/usr/bin/env bash
# The local model's steps (cell Q: Qwen3-4B-Instruct-2507 Q4_K_M on llama.cpp, Vulkan, on the owner's laptop). Run in WSL.
#
#   qrun.sh status         one look, read-only: the battery, the available memory, the server, the relay, whether a batch is running
#   qrun.sh up             REFUSES unless the charger is connected, Windows' commit headroom is enough ($QRUN_MIN_HEADROOM_MB, default 7000: the commit limit minus what is committed; the server holds about 6-7 GB, the model and a 49,152-token KV cache in
#                          q8_0) and no batch is running (Q and a hosted block never run together: llama.cpp takes the laptop's CPU and GPU); then starts the server on Windows (start-llama.ps1, the weak-model
#                          experiment's round 2 settings, none changed here), the relay in WSL, waits until the server answers with its one slot, and restarts the gateway so that it reads the keys
#   qrun.sh down           stops the server and the relay
#   qrun.sh check          design 8.5 item 9: A2's real request (5 tools, captured from the pilot) sent straight to the local server, without the gateway and the harness, 3 samples
#   qrun.sh pilot          design 8.5 item 1, the Q part: every architecture x s1, s4, m1, m2, s6, s9b once (24 runs, results in arch-pilotq.jsonl; the Windows event log is read for every run)
#
# QRUN_FORCE=1 tries to start although the memory is below the limit (the reason is then in the output, and nothing about the server's parameters is changed). The counted runs of Q are
# `count.sh q` (after the freeze). Never prints a key.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
winps() { "$PS" -NoProfile -Command "$1" 2>/dev/null | tr -d '\r'; }
battery_status() { winps '(Get-CimInstance Win32_Battery | Select-Object -First 1 BatteryStatus,EstimatedChargeRemaining | ConvertTo-Json -Compress)'; }
avail_mb() { winps '[int](Get-Counter "\Memory\Available MBytes").CounterSamples[0].CookedValue'; }
headroom_mb() { winps '$c = Get-Counter "\Memory\Commit Limit","\Memory\Committed Bytes"; [int](($c.CounterSamples[0].CookedValue - $c.CounterSamples[1].CookedValue) / 1MB)'; }
batch_running() { pgrep -f "arch_run.py run" >/dev/null 2>&1; }

case "${1:-status}" in
  status)
    echo "battery: $(battery_status)   (BatteryStatus 2 = on AC, 1 = discharging)"
    echo "available memory: $(avail_mb) MB, commit headroom: $(headroom_mb) MB (the server needs about 6000-7000 of headroom; free memory is not needed, Windows pages the cold memory out)"
    echo "server: $(bash "$HERE/arch_stack.sh" llm 2>&1 | tail -n 1)"
    echo "relay: $(bash "$HERE/arch_stack.sh" relay status 2>&1 | tail -n 1)"
    batch_running && echo "a batch is running" || echo "no batch is running" ;;
  up)
    st="$(battery_status | sed -n 's/.*"BatteryStatus":\([0-9]*\).*/\1/p')"
    case "$st" in 1|4|5) echo "the laptop is on battery (BatteryStatus $st): connect the charger first"; exit 1 ;; esac
    mb="$(headroom_mb)"
    if [ "${mb:-0}" -lt "${QRUN_MIN_HEADROOM_MB:-7000}" ] && [ "${QRUN_FORCE:-0}" != 1 ]; then
      echo "only ${mb:-?} MB of commit headroom (the commit limit minus what is committed), the server needs about 6000-7000: stop what is not needed (QRUN_FORCE=1 tries anyway)"; exit 1
    fi
    batch_running && { echo "a batch is running: Q and a hosted block never run together"; exit 1; }
    "$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/start-llama.ps1")" 2>&1 | tr -d '\r'
    bash "$HERE/arch_stack.sh" relay start
    out=""
    for i in $(seq 1 36); do out="$(bash "$HERE/arch_stack.sh" llm 2>&1 | tail -n 1)"; case "$out" in up*) break ;; esac; sleep 5; done
    echo "server: $out"
    case "$out" in up*) ;; *) echo "the server did not come up within 180 s: look at D:\\tai-local-llm\\arch\\server.err.log (the reason), nothing was changed"; exit 1 ;; esac
    ARCH_CAPTURE="" bash "$HERE/arch_stack.sh" gateway ;;
  down)
    "$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/start-llama.ps1")" -Stop 2>&1 | tr -d '\r'
    bash "$HERE/arch_stack.sh" relay stop ;;
  check)
    f="$(python3 -B - <<'PY'
import glob, json, os
best = None
for p in glob.glob(os.path.expanduser("~/tai-arch/logs/capture/*.json")):
    try:
        b = json.load(open(p, encoding="utf-8"))
    except ValueError:
        continue
    if len(b.get("tools") or []) == 5 and len(b.get("messages") or []) == 2 and b.get("model") in ("h", "b"):
        if best is None or os.path.getmtime(p) > best[0]:
            best = (os.path.getmtime(p), p)
print(best[1] if best else "")
PY
)"
    [ -n "$f" ] || { echo "no captured A2 request (5 tools, one user message) in ~/tai-arch/logs/capture"; exit 1; }
    echo "request: $(basename "$f")"
    ( cd "$HARNESS" && python3 -B arch_toolcall_check.py "$f" --message "what's due this week? and how did I do on HW3?" --samples 3 ) ;;
  pilot)
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilotq --pilot --models q ) 2>&1 | tee "$W/logs/pilot_q.log" ;;
  *) echo "usage: qrun.sh status|up|down|check|pilot"; exit 2 ;;
esac
