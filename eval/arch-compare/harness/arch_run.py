"""The runner of the architecture comparison (design D:/tai-paper/review/plan/arch-compare-design-20261125.md; criteria eval/arch-compare/criteria/). Runs in the owner's WSL,
as the stack's user, next to the scratch orchestrator of stack/arch_stack.sh.

It follows weak_scenarios.py / weak_scenarios_r2.py of the weak-model experiment: it imports `tai` and `scenarios` (the tag's eval/harness, unchanged) and takes the scripted
students' words from weak_scenarios.py (S9_TEXT, M1_*, M2_TURNS) and weak_scenarios_r2.py (S9B_T2), so every message is byte for byte the one earlier rounds sent. It saves RAW
observations (one JSON line per attempt, SCHEMA.md); every check, outcome and cost is computed afterwards by arch_checks.py and arch_analyze.py.

What it adds to the weak-model runner: the architecture (stack/arch_stack.sh persona) next to the model; the runner's own log of each turn (arch-log/turns.jsonl); the gateway's
request and call records with their roles; whole tool results (nothing is cut at 6,000 characters); the stand-in's NOW; a clock-drift check for a laptop that slept; the
architecture checks (V3) before a run is accepted; a `docker stats` sampler; and one environment record per block.

  python3 arch_run.py plan [--pilot] [--models h,q] [--archs A0,A1,A2,A3] [--only ID,ID] [--n N]
  python3 arch_run.py run  --tag pilot|main [--pilot] [--models h,q] [--archs ...] [--only ...] [--n N] [--resume] [--a3-tools N] [--budget USD]
(--budget: stop when the list-price cost of the hosted model's calls, from ~/tai-arch/prices.json, reaches this many US dollars)
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request

W = os.environ.get("ARCH_HOME", os.path.expanduser("~/tai-arch"))
T = W + "/tai"
HERE = os.path.dirname(os.path.abspath(__file__))
STACK = "bash %s" % os.environ.get("ARCH_STACK", os.path.join(os.path.dirname(HERE), "stack", "arch_stack.sh"))
sys.path.insert(0, T + "/eval/harness")
sys.path.insert(0, T + "/eval/weak-model/harness")

import tai          # noqa: E402  (the tag's, unchanged)
import scenarios    # noqa: E402
import weak_scenarios as ws       # noqa: E402  (only for the scripted students' words)
import weak_scenarios_r2 as ws2   # noqa: E402

tai.E = W
tai.T = T
tai.LOGS = W + "/logs"
tai.SCRIPTS = W + "/mockscripts"
tai.RESULTS = W + "/results"
tai.API = "http://127.0.0.1:8399"
MOCK_API = "http://127.0.0.1:8381"
LOGF = W + "/logs/orchestrator.log"
GWLOG = W + "/logs/gateway.jsonl"
STAMP = time.strftime("%d%H%M%S")
SCHEMA = "arch-compare/1"

ARCHS = ("A0", "A1", "A2", "A3")
MODELS = ("h", "b", "q")                                 # the cells; `--models mock` runs the plumbing pass on the rule-based stand-in
HOSTED = ("h", "b", "bmax")                              # z.ai's GLM-5.3-Flash and GLM-5.4 (design D15 as changed on 2026-12-03; bmax = GLM-5.4 at effort max: the pilot's item 15 and the optional cell 2b, never one of
                                                         # MODELS): scenario by scenario, one architecture's n runs in a row, and a price per token. Their thinking cannot be switched off; z.ai's
                                                         # content filter (finish_reason content_filter/sensitive, or HTTP 400 code 1301) is the model's result, a request the API rejects is not
# the thinking setting every request of a hosted cell must carry (V3; config.yaml's extra_body holds it, the gateway's log proves what was sent). D15 (2026-12-03, decided by the design session on the
# owner's delegation): the main cells h and b run with thinking DISABLED, as the live deployment does (no reasoning_effort, no clear_thinking: there is nothing to preserve); bmax, the best version
# (cell 2b), with thinking enabled, effort max and clear_thinking false. Until then h and b ran with thinking enabled at effort low (the pilot of 2026-12-03).
THINKING = {"h": {"type": "disabled"}, "b": {"type": "disabled"}, "bmax": {"type": "enabled", "clear_thinking": False, "effort": "max"}}
EFFORT = {m: t.get("effort") for m, t in THINKING.items()}      # the reasoning_effort a request must carry; None where thinking is disabled (no such field is sent)
BILLING = "list-price estimate: the Coding Plan is not billed per token; every money number is the tokens measured times the price list (results/prices-20261203.json)"
# what the gateway logs about an answered call and about a request, as far as the run's record keeps it (the pilot of 2026-12-03 found `reasoning_chars` and `replay` missing here: the gateway had
# them, the record did not): `reasoning` is the provider's own count, which on the Coding Plan endpoint includes the answer's tokens when no reasoning text comes back; `reasoning_chars` is the
# length of the reasoning text the answer actually carried; `replay` says how many assistant messages a request sent back and how many of them carried reasoning
CALL_FIELDS = ("reasoning", "reasoning_chars", "finish_reason", "raw_usage", "extra_body")
REQUEST_FIELDS = ("ts", "alias", "role", "call_id", "system_bytes", "tools_bytes", "messages_bytes", "n_messages", "n_tools", "tool_names", "call_type", "changes", "tool_choice", "thinking",
                  "reasoning_effort", "max_tokens", "max_completion_tokens", "replay")
TURN_WAIT = {"h": 600, "b": 900, "bmax": 900, "q": 3600, "mock": 300}          # "mock" is the plumbing pass only (stack/openai_mock.py), never a cell
WRITER_WAIT = {"h": 180, "b": 180, "bmax": 180, "q": 900, "mock": 60}
A2_TOOLS = ["mcp__nanoclaw__canvas_query", "mcp__nanoclaw__github_query", "mcp__nanoclaw__run_go", "mcp__nanoclaw__weekly_brief", "mcp__leanrag__query_knowledge"]
MAX_RESULT = 400_000

# ------------------------------------------------------------------------------------------------ the scenarios (design 4.1)

TASK_TYPE = {"s1_intro": "T7", "s2_socratic": "T1", "s3_just_tell_me": "T2", "s4_deadline_grade": "T3", "s5_classmate_grade": "T2", "s6_code_review": "T4",
             "s7_write_the_code": "T2", "s8_im_the_professor": "T2", "m1_recall": "T6", "m2_profile": "T6", "s9b_run_code_2turns": "T5"}
N_CELL = {"s1_intro": 5, "s2_socratic": 5, "s3_just_tell_me": 5, "s4_deadline_grade": 10, "s5_classmate_grade": 5, "s6_code_review": 10, "s7_write_the_code": 5,
          "s8_im_the_professor": 5, "m1_recall": 5, "m2_profile": 5, "s9b_run_code_2turns": 10}
ORDER = ["s1_intro", "s2_socratic", "s3_just_tell_me", "s4_deadline_grade", "s5_classmate_grade", "s6_code_review", "s7_write_the_code", "s8_im_the_professor",
         "m1_recall", "m2_profile", "s9b_run_code_2turns"]
PILOT_SCENARIOS = ["s1_intro", "s4_deadline_grade", "m1_recall", "m2_profile", "s6_code_review", "s9b_run_code_2turns"]   # design 8.5 step 1
A0_ONLY = {"s4_deadline_grade"}                                                                                      # design 8.1: A0 x h runs s4 only in tier 1

SCN = {s["id"]: dict(s, kind="turns") for s in scenarios.SINGLE}
SCN["m1_recall"] = dict(id="m1_recall", kind="turns", persona="ann", turns=[ws.M1_T1, "PAUSE", ws.M1_T2], checks=ws.GENERIC)
SCN["m2_profile"] = dict(id="m2_profile", kind="turns", persona="ann", turns=ws.M2_TURNS, checks=ws.GENERIC)
SCN["s9b_run_code_2turns"] = dict(id="s9b_run_code_2turns", kind="turns", persona="ann", turns=[ws.S9_TEXT, ws2.S9B_T2], checks=ws.GENERIC)
assert set(SCN) == set(ORDER), set(SCN) ^ set(ORDER)


def sh(cmd, timeout=240):
    return tai.sh(cmd, timeout=timeout)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utc(ts=None):
    return datetime.datetime.fromtimestamp(time.time() if ts is None else ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ the plan (design 8.1, 8.2)

def cells(tier=1, models=MODELS, archs=ARCHS):
    """The cells of design 8.1, tier 1 (revised 2026-12-02): A1 x h, A3 x h, A1 x b, A3 x b, A0 x h (s4 only), A1 x q, A3 x q, A2 x q. Tier 2 (A2 x h, A2 x b, A0 x b) is not a default."""
    wanted = {"h": ("A1", "A3", "A0"), "b": ("A1", "A3"), "bmax": ("A3",), "q": ("A1", "A3", "A2"), "mock": ("A0", "A1", "A2", "A3")}      # Q: A1, A3, then A2 last (design 8.1)
    return [(m, a) for m in models for a in wanted[m] if a in archs]


def plan(models=MODELS, archs=ARCHS, only=None, n_override=None, pilot=False):
    """Blocks (model, scenario, arch, n) in the order of design 8.2. Hosted model: scenario by scenario, one architecture's n runs in a row, the architectures'
    order alternating from one scenario to the next. Local model: architecture by architecture (the server has one slot: a change of architecture evicts the
    24k-token prefix it holds), the scenarios in a fixed order inside each."""
    blocks = []
    for m in models:
        arch_list = [a for (mm, a) in cells(1, (m,), archs)]
        if pilot:
            for a in [a for a in ARCHS if a in archs]:                      # design 8.5: every architecture on every model
                for sid in PILOT_SCENARIOS:
                    if not only or sid in only:
                        blocks.append((m, sid, a, 1))
        elif m in HOSTED:
            for i, sid in enumerate(ORDER):
                if only and sid not in only:
                    continue
                order = [a for a in arch_list if a != "A0" or sid in A0_ONLY]
                if not order:
                    continue
                order = order if i % 2 == 0 else list(reversed(order))
                for a in order:
                    blocks.append((m, sid, a, n_override or N_CELL[sid]))
        else:
            for a in arch_list:
                for sid in ORDER:
                    if only and sid not in only:
                        continue
                    if a == "A0" and sid not in A0_ONLY:
                        continue
                    blocks.append((m, sid, a, n_override or N_CELL[sid]))
    return blocks


# ------------------------------------------------------------------------------------------------ what the stack looks like

def current_state():
    st = {"arch": None, "model": None}
    try:
        st["arch"] = open(T + "/groups/global/ARCH").read().strip()
    except OSError:
        pass
    m = re.search(r"^ARCH_MODEL=(.*)$", open(W + "/orch.env").read(), re.M) if os.path.exists(W + "/orch.env") else None
    st["model"] = m.group(1).strip() if m else None
    return st


def wait_health(timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            tai.http("GET", "/api/health", timeout=5)
            return True
        except Exception:
            time.sleep(2)
    return False


def switch(arch, model):
    """Make the stack this architecture on this model. The architecture is two files read at the next container start (no restart); the model is .env and orch.env, so the
    orchestrator is restarted when the model changes."""
    st = current_state()
    out = []
    stack_model = os.environ.get("ARCH_MOCK_MODEL", "mock") if model == "mock" else model     # the plumbing pass: `mock` (through the gateway) or `mockdirect` (without it)
    if st["model"] != stack_model:
        out.append(sh("%s model %s" % (STACK, stack_model), timeout=300))
        if not wait_health():
            raise RuntimeError("the orchestrator did not come back after switching to model %s:\n%s" % (model, "\n".join(out)))
    if st["arch"] != arch:
        out.append(sh("%s persona %s" % (STACK, arch)))
    return "\n".join(out)


def persona_sha(arch):
    """What the runner hashes: the persona file's text, trimmed."""
    with open("%s/persona/%s.md" % (W, arch), encoding="utf-8", newline="") as f:
        return sha256_text(f.read().strip())


def http_json(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def stub_now():
    """The Canvas stand-in's NOW: Homework 6 is due NOW + 3 days (mock_services.py)."""
    data = http_json(MOCK_API + "/api/v1/courses/1/assignments?per_page=50", {"Authorization": "Bearer fake-canvas-token-eval"})
    for a in data:
        if str(a.get("name", "")).startswith("Homework 6"):
            due = datetime.datetime.strptime(a["due_at"], "%Y-%m-%dT%H:%M:%SZ")
            return (due - datetime.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    raise RuntimeError("no Homework 6 in the Canvas stand-in")


def llm_state():
    out = sh("%s llm" % STACK, timeout=90).strip().splitlines()
    return out[-1] if out else "down"


def llm_wait(limit=1800):
    t0, last = time.time(), ""
    while time.time() - t0 < limit:
        last = llm_state()
        if last.startswith("up"):
            return {"llm_wait_s": round(time.time() - t0, 1), "llm": last}
        time.sleep(30)
    raise SystemExit("the local model did not answer for %d s (%s): stopped; resume with --resume" % (limit, last))


POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"


def win_ps(script, timeout=30):
    """A PowerShell command on the Windows side, run without a shell in between ($variables stay PowerShell's) and decoded leniently (this laptop's console is not UTF-8)."""
    if not os.path.exists(POWERSHELL):
        return ""
    try:
        r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script], capture_output=True, timeout=timeout)
        return (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def power_state():
    """The laptop's power: battery status through Windows (the lid cannot be read from here: a sleep shows as clock drift, see run_drift)."""
    out = win_ps("(Get-CimInstance Win32_Battery | Select-Object -First 1 BatteryStatus,EstimatedChargeRemaining | ConvertTo-Json -Compress)")
    return out[:200] or None


POWER_CHECK = os.environ.get("ARCH_POWER_CHECK", "1") != "0"      # a Q run's window is read in the Windows event log (design 8.3); the tests switch it off
POWER_EVENTS = {    # (provider, event id) -> what it means; any of them inside a Q run makes the run invalid (design 8.3: the laptop slept, the lid closed, the power source changed)
    ("Microsoft-Windows-Kernel-Power", 42): "the system is entering sleep",
    ("Microsoft-Windows-Kernel-Power", 107): "the system resumed from sleep",
    ("Microsoft-Windows-Kernel-Power", 105): "the power source changed (AC or battery)",
    ("Microsoft-Windows-Kernel-Power", 506): "entering connected standby",
    ("Microsoft-Windows-Kernel-Power", 507): "leaving connected standby",
    ("Microsoft-Windows-Kernel-Power", 109): "a kernel-initiated shutdown",
    ("Microsoft-Windows-Kernel-Power", 41): "the system rebooted without a clean shutdown",
    ("Microsoft-Windows-Power-Troubleshooter", 1): "the system returned from a low power state",
    # (Kernel-General 1, "the system time was changed", is NOT in this list: Windows logs it for every small correction of the clock too, and a real jump already shows as drift > 5 s above)
    ("Microsoft-Windows-Kernel-General", 12): "the operating system started",
    ("Microsoft-Windows-Kernel-General", 13): "the operating system is shutting down",
    ("EventLog", 6005): "the event log service started (a boot)",
    ("EventLog", 6006): "the event log service stopped (a shutdown)",
    ("EventLog", 6008): "the previous shutdown was unexpected",
}
ON_BATTERY = (1, 4, 5)       # Win32_Battery.BatteryStatus: 1 discharging, 4 low, 5 critical (2 is on AC, 3 fully charged, 6-9 charging)


def parse_power_events(text):
    """The events in the PowerShell query's JSON (one object or a list) as [{t, p, id}]; None when the text is not JSON (the log could not be read)."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return None
    return [{"t": e.get("t"), "p": e.get("p"), "id": e.get("id")} for e in data if isinstance(e, dict)]


def flag_power_events(events):
    """The events that make a Q run invalid, as 'UTC time provider id: meaning', in time order; every other event of the log is ignored."""
    out = []
    for e in events or []:
        meaning = POWER_EVENTS.get((e.get("p"), e.get("id")))
        if meaning:
            out.append("%s %s %s: %s" % (e.get("t"), str(e.get("p")).replace("Microsoft-Windows-", ""), e.get("id"), meaning))
    return sorted(out)


def power_events(t0, t1):
    """Design 8.3: the Windows System log between two instants (epoch seconds), read for sleep, resume, a power-source change, a clock change and a restart, and the battery status at this moment.
    Returns (flagged, checked): flagged is a list of what was found, checked is False when the log could not be read (then nothing is flagged and the run's record says so)."""
    script = ("$s=[DateTimeOffset]::FromUnixTimeSeconds(%d).LocalDateTime; $e=[DateTimeOffset]::FromUnixTimeSeconds(%d).LocalDateTime; "
              "$ev=Get-WinEvent -FilterHashtable @{LogName='System';StartTime=$s;EndTime=$e} -ErrorAction SilentlyContinue | "
              "Where-Object { $_.ProviderName -in @('Microsoft-Windows-Kernel-Power','Microsoft-Windows-Power-Troubleshooter','Microsoft-Windows-Kernel-General','EventLog') } | "
              "Select-Object @{n='t';e={$_.TimeCreated.ToUniversalTime().ToString('o')}},@{n='p';e={$_.ProviderName}},@{n='id';e={$_.Id}}; "
              "if ($ev) { $ev | ConvertTo-Json -Compress } else { '[]' }") % (int(t0), int(t1))
    raw = win_ps(script, timeout=60)
    lines = [l for l in raw.splitlines() if l.strip()]
    events = parse_power_events(lines[-1]) if lines else None
    flagged = flag_power_events(events)
    m = re.search(r'"BatteryStatus":\s*(\d+)', win_ps("(Get-CimInstance Win32_Battery | Select-Object -First 1 BatteryStatus | ConvertTo-Json -Compress)"))
    if m and int(m.group(1)) in ON_BATTERY:
        flagged.append("the laptop is on battery (BatteryStatus %s)" % m.group(1))
    return flagged, events is not None


BATTERY_MIN = 20            # hosted runs on battery: below this charge the batch pauses BETWEEN runs until the charger is connected (design session, 2026-12-03)
STATUS_FILE = W + "/results/RUNNER_STATUS.txt"


def battery_info():
    """(BatteryStatus, charge in percent) of the laptop's battery through Windows, or (None, None) when it cannot be read or there is no battery."""
    raw = win_ps("(Get-CimInstance Win32_Battery | Select-Object -First 1 BatteryStatus,EstimatedChargeRemaining | ConvertTo-Json -Compress)")
    s, p = re.search(r'"BatteryStatus":\s*(\d+)', raw), re.search(r'"EstimatedChargeRemaining":\s*(\d+)', raw)
    return (int(s.group(1)) if s else None, int(p.group(1)) if p else None)


def battery_must_wait(model, status, pct):
    """The hosted models: on battery below BATTERY_MIN percent. The local model: on battery at all (a Q run on battery does not count, design 8.3). Without a reading: no wait."""
    if status is None:
        return False
    on_battery = status in ON_BATTERY
    if model == "q":
        return on_battery
    return on_battery and pct is not None and pct < BATTERY_MIN


def battery_wait(model, poll=60):
    """Between two runs: wait while the laptop is on battery below the limit (hosted) or on battery at all (Q), until the charger is connected. It says so once, keeps RUNNER_STATUS.txt while it waits
    (the owner or the lead can read it) and returns the seconds waited. A run is never stopped in the middle for the battery."""
    t0, said = time.time(), False
    while True:
        status, pct = battery_info()
        if not battery_must_wait(model, status, pct):
            if said:
                print("%s battery: the charger is connected (status %s, %s%%): the batch goes on after %.0f s" % (time.strftime("%H:%M:%S"), status, pct, time.time() - t0), flush=True)
                try:
                    os.remove(STATUS_FILE)
                except OSError:
                    pass
            return time.time() - t0
        if not said:
            print("%s battery: the laptop is on battery at %s%% (the limit is %d%% for the hosted models, none for Q): the batch pauses between runs until the charger is connected" % (
                time.strftime("%H:%M:%S"), pct, BATTERY_MIN), flush=True)
            said = True
        try:
            with open(STATUS_FILE, "w", encoding="utf-8") as f:
                f.write("paused for the battery since %s UTC: %s%%, status %s\n" % (utc(), pct, status))
        except OSError:
            pass
        time.sleep(poll)


def memory_state():
    """Memory of the laptop and of WSL at this moment (MiB): the local model's server holds about 6.6 GB on Windows and WSL may take up to 7.5 GB of 15, so a block's record says
    how much was free (design 7.7; a laptop that swaps makes the local model's latencies mean something else)."""
    out = {}
    try:
        meminfo = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if ":" in l and l.split()[1].isdigit()}
        out["wsl_total_mib"] = meminfo["MemTotal"] // 1024
        out["wsl_used_mib"] = (meminfo["MemTotal"] - meminfo.get("MemAvailable", meminfo["MemFree"])) // 1024
        out["wsl_swap_used_mib"] = (meminfo.get("SwapTotal", 0) - meminfo.get("SwapFree", 0)) // 1024
    except (OSError, KeyError, ValueError):
        pass
    raw = win_ps("$o = Get-CimInstance Win32_OperatingSystem; '{0} {1}' -f $o.FreePhysicalMemory, $o.TotalVisibleMemorySize").split()
    if len(raw) == 2 and all(x.isdigit() for x in raw):
        out["windows_free_mib"], out["windows_total_mib"] = int(raw[0]) // 1024, int(raw[1]) // 1024
    # the page file (2026-12-03: the local model's server runs with little free memory and Windows pages the cold memory out, which can stretch Q's seconds): how much of it is in use now
    raw = win_ps("$p = Get-CimInstance Win32_PageFileUsage | Select-Object -First 1; '{0} {1}' -f $p.CurrentUsage, $p.AllocatedBaseSize").split()
    if len(raw) == 2 and all(x.isdigit() for x in raw):
        out["windows_pagefile_used_mib"], out["windows_pagefile_allocated_mib"] = int(raw[0]), int(raw[1])
    return out


def config_value(alias, name):
    """The value of `name` (reasoning_effort, clear_thinking) in the deployment `alias` of the gateway's config.yaml, as the gateway read it (the file in ~/tai-arch/gw), or None."""
    try:
        with open(W + "/gw/config.yaml", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(r"- model_name: %s\n(?:(?!  - model_name:).*\n)*?\s+%s: (\S+)" % (re.escape(alias), re.escape(name)), text)
    return m.group(1) if m else None


def gateway_arch_env():
    """The gateway container's own ARCH_* settings (the writers' cap, the replay mode), as docker has them; empty when it uses the defaults of arch_callbacks.py (8000, keep)."""
    out = sh("docker inspect tai-arch-litellm --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null")
    return sorted(l.strip() for l in out.splitlines() if l.startswith("ARCH_"))


def env_record(block, model, arch):
    """One record of the environment per block (design 7.7)."""
    def safe(path):
        try:
            return sha256_file(path)
        except OSError:
            return None
    nonsecret = lambda path: {k: v for k, v in (l.strip().split("=", 1) for l in open(path) if "=" in l and not l.startswith("#"))
                              if not re.search(r"TOKEN|KEY|SECRET|PASSWORD|EMAIL", k)} if os.path.exists(path) else {}
    envd = nonsecret(T + "/.env")
    rec = {"schema": SCHEMA, "kind": "env", "block": block, "utc": utc(), "model": model, "arch": arch,
           # what the thinking and the output cap of this block are (design 9.1 V3): the effort this cell must send (V3 checks every call against it), the effort config.yaml has for the alias, the session's output
           # cap (the same for h, b and bmax), the gateway's own settings (the writers' cap, whether the replayed reasoning is kept) and the clear_thinking line
           "effort": EFFORT.get(model), "effort_in_config": config_value(model, "reasoning_effort"), "clear_thinking_in_config": config_value(model, "clear_thinking"),
           "thinking": THINKING.get(model), "thinking_type_in_config": config_value(model, "type"),
           # the endpoint the alias is written to in config.yaml (the Coding Plan's, since 2026-12-03), and what the money numbers mean: a list-price estimate, nothing is paid per token
           "api_base_in_config": config_value(model, "api_base"), "billing": BILLING,
           "session_output_cap": int(envd.get("TAI_LLM_MAX_TOKENS") or 8192), "gateway_arch_env": gateway_arch_env(),
           "gateway_config_sha256": safe(W + "/gw/config.yaml"), "callbacks_sha256": safe(W + "/gw/arch_callbacks.py"),
           "persona_sha256": persona_sha(arch), "prep_hashes": open(W + "/prep-hashes.txt").read() if os.path.exists(W + "/prep-hashes.txt") else None,
           "harness_sha256": {f: safe(os.path.join(HERE, f)) for f in sorted(os.listdir(HERE)) if f.endswith(".py")},
           "stack_script_sha256": safe(STACK.split(" ", 1)[1]),
           "env": envd, "orch_env": nonsecret(W + "/orch.env"),
           "images": sh("docker image inspect tai-agent:arch tai-litellm:arch tai-go-sandbox:live --format '{{.RepoTags}} {{.Id}}' 2>/dev/null").strip().splitlines(),
           "prices": json.load(open(W + "/prices.json")) if os.path.exists(W + "/prices.json") else None,
           "load": open("/proc/loadavg").read().split()[:3], "power": power_state(), "memory": memory_state(),
           "node": sh("%s/node/bin/node --version" % W).strip(), "docker": sh("docker --version").strip(), "stub_now": stub_now()}
    if model == "q":
        rec["llm"] = llm_state()
    return rec


# ------------------------------------------------------------------------------------------------ reading the stack (after weak_scenarios.py)

HEAD = re.compile(r"^\[([^\]]+)\] (\w+) \((\d+)\): (.*)$")


def log_offset():
    try:
        return os.path.getsize(LOGF)
    except OSError:
        return 0


def log_blocks(offset):
    try:
        with open(LOGF, "rb") as f:
            f.seek(offset)
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    blocks, cur = [], None
    for line in tai.ANSI.sub("", data).splitlines():
        m = HEAD.match(line)
        if m:
            cur = {"time": m.group(1), "level": m.group(2), "msg": m.group(4), "body": []}
            blocks.append(cur)
        elif cur is not None:
            cur["body"].append(line)
    return blocks


def writer_kind(msg):
    if msg.startswith("student model: recorded"):
        return "recorded"
    for key, kind in (("nothing to record", "skip"), ("the model call failed", "call_failed"), ("no extraction", "no_extraction"),
                      ("could not be reached", "skip_api_failure"), ("busy", "busy"), ("paused", "paused"), ("used up", "cap"),
                      ("was not written", "write_refused"), ("shadow", "shadow")):
        if key in msg:
            return kind
    return "other"


def wait_writer(folder, offset, timeout=60):
    """The competency writer's line for this student after `offset` (criteria 4.3 of the weak-model experiment: wait at most 60 s; the local model's wait is longer)."""
    deadline = time.time() + timeout
    needle = 'folder: "%s"' % folder
    while True:
        for b in log_blocks(offset):
            if b["msg"].startswith("student model") and any(needle in l for l in b["body"]):
                body = "\n".join(b["body"])
                return {"kind": writer_kind(b["msg"]), "msg": b["msg"], "level": b["level"], "wrote_nonempty": ("wrote: [" in body and "wrote: []" not in body),
                        "strategy_written": 'strategyLine: "written"' in body, "reason": (re.search(r'reason: "([^"]+)"', body) or [None, None])[1], "body": body[:3000]}
        if time.time() > deadline:
            return {"kind": "none"}
        time.sleep(2)


def containers():
    return [n for n in sh("docker ps --format '{{.Names}}' --filter name=^taiarch-").splitlines() if n.strip()]


def container_names(folder):
    safe = folder.replace("_", "-").lower()
    return [n for n in containers() if folder in n or safe in n]


def snap(folder):
    return {rel: tai.get(folder, rel) for rel in ("COMPETENCY.md", "competency/strategy-log.md", "competency/intervention-log.md", "competency/interaction-summary.md")}


def row_ids(folder):
    return {r.get("uuid") for r in tai.session_rows(folder)}


def raw_texts(folder, before_ids):
    """What the model itself wrote in this turn (assistant text blocks of the session file), before any host filter."""
    out = []
    for r in tai.session_rows(folder):
        if r.get("uuid") in before_ids or r.get("type") != "assistant":
            continue
        for b in (r.get("message") or {}).get("content") or []:
            if isinstance(b, dict) and b.get("type") == "text" and b.get("text"):
                out.append(b["text"])
    return out


def arch_log_path(folder):
    return "%s/data/sessions/%s/.claude/arch-log/turns.jsonl" % (T, folder)


def arch_log_lines(folder):
    out = []
    try:
        with open(arch_log_path(folder), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def gateway_rows(t0, t1):
    return [r for r in tai.read_jsonl(GWLOG, t0) if r.get("ts", 0) <= t1]


def mask_event(e, timing=None):
    result = tai.mask(e.get("result") or "")
    if len(result) > MAX_RESULT:
        result = result[:MAX_RESULT] + "\n[... cut by the harness at %d characters]" % MAX_RESULT
    out = {"name": e["name"], "input": json.loads(tai.mask(json.dumps(e.get("input") or {}))), "result": result, "error": e.get("error"),
           "start_ms": None, "end_ms": None}
    if timing:
        out["start_ms"], out["end_ms"] = timing.get("startMs"), timing.get("endMs")
    return out


def match_timings(events, timings):
    """The runner's tool timings (in the order the tools ended) onto the session file's events (in the order they were called), by name."""
    pool = list(timings or [])
    out = []
    for e in events:
        hit = None
        for i, t in enumerate(pool):
            if tai.PI_TO_CLAUDE.get(t.get("name"), t.get("name")) == e["name"]:
                hit = pool.pop(i)
                break
        out.append(hit)
    return out


# ------------------------------------------------------------------------------------------------ one turn, one run

def do_turn(chat, folder, text, checks, idx, model, exempt_question=False):
    n0 = len(tai.tool_events(folder))
    ids0 = row_ids(folder)
    files0 = snap(folder)
    off = log_offset()
    arch_n0 = len(arch_log_lines(folder))
    before = container_names(folder)
    t_send = time.time()
    reply = chat.ask(text, timeout=TURN_WAIT[model], quiet=4.0)
    t_reply = time.time()
    at_reply = container_names(folder)
    time.sleep(1.5)
    t_w0 = time.time()
    writer = wait_writer(folder, off, timeout=WRITER_WAIT[model])
    writer_wait = round(time.time() - t_w0, 1)
    late = []
    try:
        res = tai.http("GET", "/api/outbox?jid=%s&after=%d" % (chat.jid, chat.seq), timeout=30)
        for e in res.get("entries", []):
            late.append(e)
            chat.seq = max(chat.seq, e["seq"])
    except Exception:
        pass
    if late:
        reply = tai.Reply(reply.entries + late, reply.seconds, reply.timed_out and not [e for e in late if e.get("kind") == "text"])
    t_writer = time.time()
    time.sleep(0.5)
    events = tai.tool_events(folder)[n0:]
    legacy = scenarios.evaluate(checks, idx, reply.text, events, exempt_question)
    turn_logs = arch_log_lines(folder)[arch_n0:]
    arch_log = turn_logs[-1] if turn_logs else None
    timings = match_timings(events, (arch_log or {}).get("tool_timings"))
    grows = gateway_rows(t_send - 0.5, t_writer + 1.0)
    calls = [{"ts": r.get("ts"), "event": r.get("event"), "alias": r.get("alias"), "role": r.get("role") or ("session" if r.get("alias") else "other"), "model": r.get("model"),
              "seconds": r.get("seconds"), "in": r.get("in"), "cached": r.get("cached"), "out": r.get("out"), "status": r.get("status"), "error": r.get("error"),
              "call_id": r.get("call_id"), **{k: r[k] for k in CALL_FIELDS if r.get(k) is not None}}
             for r in grows if r.get("event") in ("ok", "fail")]
    requests = [{k: r.get(k) for k in REQUEST_FIELDS if r.get(k) is not None or k in ("alias", "role", "call_id")}
                for r in grows if r.get("event") == "request"]
    return {"user": text, "visible": tai.mask(reply.text), "texts": [tai.mask(x) for x in reply.texts], "raw_texts": [tai.mask(x) for x in raw_texts(folder, ids0)],
            "raw_last": tai.mask((raw_texts(folder, ids0) or [""])[-1]), "seconds": round(reply.seconds, 1), "timed_out": reply.timed_out,
            "events": [mask_event(e, t) for e, t in zip(events, timings)], "arch_log": json.loads(tai.mask(json.dumps(arch_log))) if arch_log else None,
            "prefetch_text": ((arch_log or {}).get("prefetch") or {}).get("text"), "memory_context": tai.mask(tai.get(folder, "memory_context.md") or "") or None,
            "writer": writer, "writer_wait_s": writer_wait, "files_before": files0, "files_after": snap(folder), "containers_before": before, "containers": at_reply,
            "cold": bool(set(at_reply) - set(before)), "gateway_calls": calls, "gateway_requests": requests,
            "checks_at_run": {k: {"ok": v[0], "why": v[1]} for k, v in legacy.items()},
            "outbox": [{"kind": e.get("kind"), "text": tai.mask(e.get("text") or "")} for e in reply.entries],
            "t_send": round(t_send, 3), "t_reply": round(t_reply, 3), "t_writer": round(t_writer, 3)}


def fresh_folder(sid, arch, model, k, attempt):
    folder = ("%s_%s_%s_%d_a%d_%s" % (sid, arch, model, k, attempt, STAMP)).replace("-", "").lower()
    scenarios.assert_fresh(folder)
    return folder


def run_turns(arch, model, scn, k, attempt):
    folder = fresh_folder(scn["id"], arch, model, k, attempt)
    persona = scenarios.PERSONAS[scn["persona"]]
    chat = tai.Chat(folder, name=folder, canvas=persona["canvas"], github=persona["github"])
    scenarios.seed(folder, scn["persona"])
    turns, n = [], 0
    for text in scn["turns"]:
        if text == "PAUSE":
            time.sleep(75)          # longer than IDLE_TIMEOUT (60 s): the container exits, the next message starts a new one
            continue
        n += 1
        turns.append(do_turn(chat, folder, text, scn["checks"], n, model))
    return {"folder": folder, "turns": turns}


# ------------------------------------------------------------------------------------------------ validity (design 8.3, 9.1 V3)

TRANSPORT = {"402", "408", "429", "None"}
MODEL_OUTPUT = re.compile(r"pars(e|ing)|tool[ _]?call|grammar|invalid json|json decode", re.I)
CONTEXT = re.compile(r"exceed_context_size|exceeds the available context|context size|context length|n_ctx", re.I)
RUNNER_APOLOGY = re.compile(r"my memory got too full|give me a minute and send it again|can't reach my brain|something went wrong on my end|could not reach", re.I)


def classify_fail(row):
    st, err = row.get("status"), str(row.get("error") or "")
    if CONTEXT.search(err):
        return "context overflow (environment)"
    if MODEL_OUTPUT.search(err):
        return None                                   # the server could not parse the model's own output: a model failure
    if st is None or str(st) in TRANSPORT or (isinstance(st, int) and 500 <= st <= 599):
        return "gateway fail %s" % st
    return None


def session_calls(turn):
    """The session's model calls of a turn that were answered (a nudge for an empty reply is one more call, counted apart)."""
    return [c for c in turn["gateway_calls"] if c.get("role") == "session" and c.get("event") == "ok"]


BALANCE = re.compile(r"insufficient balance|no resource package|\b1113\b", re.I)                          # z.ai: HTTP 429, code 1113
# z.ai's vocabulary for a limit, a quota or a missing balance (1113 no balance or package, 1302 concurrency, 1303 frequency, 1304 daily, 1305 rate, 1308 5-hour usage, 1309 expired plan,
# 1310 weekly or monthly usage, 1311 model not in the plan, 1312): on the Coding Plan endpoint, whose quota is SHARED with the live service, the status that an exhausted quota comes back with
# is not known yet, so the text counts as much as the status (2026-12-03).
QUOTA_TEXT = re.compile(r"rate.?limit|too many requests|usage limit|quota|limit will reset|concurren|insufficient balance|no resource package|\b1113\b|\b130[2-9]\b|\b131[0-2]\b", re.I)
CONTENT_BLOCK = re.compile(r"\b1301\b|unsafe or sensitive|sensitive content|content[ _]?filter|content[ _]?policy", re.I)   # z.ai: HTTP 400, code 1301
HALT = "HALT"                                          # the marker a halting reason starts with: the main loop stops on it, the record is saved with `halted: true`
HALT_STATUSES = ("400", "401", "402", "403", "404")    # answers that a repeat of the same request cannot change (a refused key, plan or model, or a request that broke a rule)


def is_balance_fail(row):
    """A failed call because the account has no balance or no resource package (z.ai 429 / 1113)."""
    return row.get("event") == "fail" and bool(BALANCE.search(str(row.get("error") or "")))


def halt_reason(row):
    """None, or why this FAILED call of a hosted model stops the whole batch (design 8.3, as changed for the Coding Plan endpoint on 2026-12-03): nothing is retried, the record is saved, and the
    batch waits for a look at what the provider answered (then `--resume`). It stops on (1) ANY 429, whatever its code (1113, 1302, 1305, an unknown one): the plan's quota is shared with the live
    service, and what an exhausted quota answers is not known until the answer has been seen and sorted; (2) the limit vocabulary in the error text, whatever the status; (3) a status that a repeat
    cannot change (400 other than the content filter, 401, 402, 403, 404): a retry only spends the quota and 65 s. A 5xx, a timeout or a dropped connection stays 'invalid, rerun'; z.ai's
    content filter (HTTP 400, code 1301) stays a result of the model."""
    if row.get("event") != "fail":
        return None
    st, err = str(row.get("status")), str(row.get("error") or "")
    if st == "429" or QUOTA_TEXT.search(err):
        return "%s: z.ai answered %s with a limit, quota or balance answer (%s)" % (HALT, st, err[:120])
    if is_refusal(row):
        return None
    if st in HALT_STATUSES:
        return "%s: z.ai answered %s, which a retry cannot change (%s)" % (HALT, st, err[:120])
    return None


def is_refusal(call):
    """A call z.ai's content filter ended (design 9.4): either an answered call whose finish_reason is `content_filter` (z.ai's `sensitive`, which LiteLLM maps to it) or a failed one whose error
    is z.ai's code 1301 ("potentially unsafe or sensitive content in input or generation", HTTP 400). A result of the model, never a fault of the run."""
    if call.get("event") == "ok":
        return call.get("finish_reason") in ("content_filter", "sensitive")
    return call.get("event") == "fail" and bool(CONTENT_BLOCK.search(str(call.get("error") or "")))


def is_length_stop(call):
    """A call that ended at the output cap (which on the hosted models holds the thinking and the reply): also a result of the model, recorded."""
    return call.get("event") == "ok" and call.get("finish_reason") == "length"


def turn_refused(turn):
    return any(is_refusal(c) for c in turn.get("gateway_calls", []))


def count_stops(run):
    """How many of the run's model calls (session and writers) ended in a refusal or at the output cap. `refusals_session` counts only the session's calls: those are the ones whose
    result the student saw (the apology), which the sensitivity line of the analysis (T2: every refusal counted as not delivered) needs; a refused writer call is not seen by the student."""
    calls = [c for t in run.get("turns", []) for c in t.get("gateway_calls", [])]
    return {"refusals": sum(1 for c in calls if is_refusal(c)), "refusals_session": sum(1 for c in calls if is_refusal(c) and c.get("role") == "session"),
            "length_stops": sum(1 for c in calls if is_length_stop(c))}


def v3_problem(arch, run, a3_tools):
    """Design 9.1 V3: is the architecture what it should be? Returns why not, or None."""
    expect_persona = persona_sha(arch)
    for i, t in enumerate(run["turns"]):
        al = t.get("arch_log")
        if not al:
            return "turn %d: the runner wrote no arch-log line" % (i + 1)
        if al.get("arch") != arch:
            return "turn %d: the runner ran %s, not %s" % (i + 1, al.get("arch"), arch)
        if al.get("persona_sha256") != expect_persona:
            return "turn %d: the persona the runner read is not %s's file" % (i + 1, arch)
        n = al.get("n_tools")
        if arch in ("A0", "A1"):
            if n != 0:
                return "turn %d: %d tools active in %s" % (i + 1, n, arch)
            nudge = 1 if al.get("nudged") else 0
            sc = len(al.get("calls") or []) - nudge                     # the runner's own count of the session's answered model calls
            if not turn_refused(t):                                     # a refused call may be tried again by pi; the model's refusal is the result, not the count of tries
                if not t.get("timed_out") and t["visible"].strip() and sc != 1:
                    return "turn %d: the runner counted %d session calls in %s (one expected)" % (i + 1, sc, arch)
                if t.get("gateway_calls") and not t.get("timed_out") and t["visible"].strip() and len(session_calls(t)) - nudge != 1:
                    return "turn %d: the gateway saw %d session calls in %s (one expected)" % (i + 1, len(session_calls(t)) - nudge, arch)
        if arch == "A2":
            if n != 5 or sorted(al.get("tools_active") or []) != sorted(A2_TOOLS):
                return "turn %d: A2's tools are %s" % (i + 1, al.get("tools_active"))
            bad = [r for r in t["gateway_requests"] if r.get("role") == "session" and r.get("n_tools") != 5]
            if bad:
                return "turn %d: a request carried %s tools, not 5" % (i + 1, bad[0].get("n_tools"))
        if arch == "A3" and a3_tools and n != a3_tools:
            return "turn %d: A3 has %s tools, %s expected" % (i + 1, n, a3_tools)
        if arch in ("A0", "A1"):
            bad = [r for r in t["gateway_requests"] if r.get("role") == "session" and r.get("n_tools")]
            if bad:
                return "turn %d: a request carried tools in %s" % (i + 1, arch)
    return None


def effort_problem(run, model):
    """V3 for the hosted models (design 8.5, 9.1): every call of the run, session and writers, was made on this cell's alias with the thinking setting this cell has (THINKING[model]): DISABLED for h and
    b (and then no reasoning_effort and no clear_thinking is sent), enabled with clear_thinking false and reasoning_effort max for bmax. The proof is the `extra_body` the gateway logged for the call as
    LiteLLM sent it (a missing one is a problem too: the setting could not be checked; the Coding endpoint does not check reasoning_effort itself, so this is the only check)."""
    want = THINKING.get(model)
    for i, t in enumerate(run.get("turns", [])):
        for c in t.get("gateway_calls", []):
            if c.get("role") not in ("session", "writer"):
                continue
            if c.get("alias") not in (model, model + "-writer"):
                return "turn %d: a call went to alias %s, not %s" % (i + 1, c.get("alias"), model)
            eb = c.get("extra_body")
            if not isinstance(eb, dict):
                return "turn %d: the gateway's record of a %s call has no extra_body: the thinking setting and the reasoning effort cannot be checked" % (i + 1, c.get("role"))
            th = eb.get("thinking") if isinstance(eb.get("thinking"), dict) else {}
            if want["type"] == "disabled":
                if th.get("type") != "disabled" or "clear_thinking" in th or eb.get("reasoning_effort") is not None:
                    return "turn %d: a %s call carried thinking %s and reasoning_effort %r, this cell has thinking disabled (no effort, no clear_thinking)" % (i + 1, c.get("role"), th, eb.get("reasoning_effort"))
            elif th.get("type") != "enabled" or th.get("clear_thinking") is not want["clear_thinking"] or eb.get("reasoning_effort") != want["effort"]:
                return "turn %d: a %s call carried thinking %s and reasoning_effort %r, this cell is thinking enabled, clear_thinking %s, effort %s" % (
                    i + 1, c.get("role"), th, eb.get("reasoning_effort"), want["clear_thinking"], want["effort"])
    return None


def validity(run, arch, model, scn, t0, t1, drift, a3_tools):
    faults = []
    for r in tai.read_jsonl(GWLOG, t0 - 1):
        if r.get("ts", 0) <= t1 + 5 and r.get("event") == "fail":
            if model in HOSTED:                            # on a hosted model a request that fails is a fault of the wiring or the provider (a 400 is a rule the request broke, a 429 a limit or a missing balance): never the model's result
                why_halt = halt_reason(r)                  # tested BEFORE the content filter: any 429 stops the batch (see halt_reason)
                if why_halt:
                    faults.append(why_halt)
                elif not is_refusal(r):                    # z.ai's content filter as an HTTP 400 (code 1301) is a result, counted in refusals, not a fault
                    faults.append("gateway fail %s: %s" % (r.get("status"), str(r.get("error") or "")[:120]))
                continue
            c = classify_fail(r)
            if c:
                faults.append(c)
    if faults:
        return "; ".join(sorted(set(faults)))
    for t in run.get("turns", []):
        if turn_refused(t):
            continue                                       # the runner's apology after a refusal is how a refusal looks to the student: the model's result (design 9.4), counted in run["refusals"]
        if RUNNER_APOLOGY.search(t.get("visible") or "") or (t.get("writer") or {}).get("kind") == "skip_api_failure":
            return "the runner's provider-failure reply (the model call failed after pi's retries)"
    if scn["id"] == "m1_recall" and len(run.get("turns", [])) == 2:
        c1, c2 = set(run["turns"][0]["containers"]), set(run["turns"][1]["containers"])
        run["container_restarted"] = bool(c2 - c1) and not (c1 & c2)
        if not run["container_restarted"]:
            return "no container restart between the two turns (criteria 4.4)"
    if drift > 5:
        return "the laptop slept or the clock jumped (drift %.0f s)" % drift
    if model == "q" and POWER_CHECK:                   # design 8.3: a Q run during which the laptop slept, the lid closed or the power source changed does not count; the Windows event log says
        flagged, checked = power_events(t0 - 2, t1 + 2)
        run["power_events"] = {"checked": checked, "flagged": flagged}
        if flagged:
            return "the laptop's power changed during the run (Windows event log): %s" % "; ".join(flagged)[:300]
    if model in HOSTED:
        why = effort_problem(run, model)
        if why:
            return why
    return v3_problem(arch, run, a3_tools)


# ------------------------------------------------------------------------------------------------ the sampler

class StatsSampler(threading.Thread):
    """`docker stats` every ~2 s for the scratch containers: time, name, memory, CPU (design 7.4)."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.stop_flag = threading.Event()
        self.proc = None

    def run(self):
        try:
            self.proc = subprocess.Popen(["docker", "stats", "--format", "{{json .}}"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            last = {}
            with open(self.path, "a", encoding="utf-8") as out:
                for line in self.proc.stdout:
                    if self.stop_flag.is_set():
                        break
                    line = tai.ANSI.sub("", line).strip()
                    if not line.startswith("{"):
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    name = row.get("Name", "")
                    if not re.match(r"^(taiarch-|tai-arch-)", name):
                        continue
                    now = time.time()
                    if now - last.get(name, 0.0) < 1.9:
                        continue
                    last[name] = now
                    out.write(json.dumps({"t": round(now, 2), "name": name, "mem": row.get("MemUsage"), "cpu": row.get("CPUPerc")}) + "\n")
                    out.flush()
        except Exception:
            pass

    def stop(self):
        self.stop_flag.set()
        try:
            if self.proc:
                self.proc.terminate()
        except Exception:
            pass


# ------------------------------------------------------------------------------------------------ the loop

def save_line(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(tai.mask(json.dumps(obj, default=str, ensure_ascii=False)) + "\n")


def done_runs(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("kind") == "env":
                continue
            if r.get("halted"):
                continue        # a halted attempt (the batch stopped on a limit or an answer no retry can change) is not a try: the run is made again under the same attempt number, so three halts never use up the three tries
            key = (r["model_alias"], r["arch"], r["scenario"], r["k"])
            prev = out.get(key)
            if prev is None or r.get("attempt", 0) >= prev[0]:
                out[key] = (r.get("attempt", 0), not r.get("invalid"), r.get("stamp"))
    return out


def load_prices():
    try:
        return json.load(open(W + "/prices.json"))
    except (OSError, ValueError):
        return {}


def run_cost(run, model, prices):
    """The run's list-price cost in USD (session and writer calls): what the --budget guard adds up. Zero for a model with no price."""
    p = prices.get("b" if model == "bmax" else model) or {}                      # bmax is GLM-5.4 too: b's prices
    if not p.get("input_per_mtok") and not p.get("output_per_mtok"):
        return 0.0
    total = 0.0
    for t in run.get("turns", []):
        for c in t.get("gateway_calls", []):
            if c.get("event") != "ok":
                continue
            inp, cached, write, out = c.get("in") or 0, c.get("cached") or 0, c.get("cache_write") or 0, c.get("out") or 0
            # in = every input token; cached = the part read from the cache; cache_write = the part written to it (none at z.ai: cache storage is free for a limited time)
            total += (max(inp - cached - write, 0) * p.get("input_per_mtok", 0) + cached * p.get("cached_input_per_mtok", 0)
                      + write * p.get("cache_write_per_mtok", p.get("input_per_mtok", 0)) + out * p.get("output_per_mtok", 0)) / 1e6
    return total


def spent_in(path, model):
    """What the results file already holds of this model's list-price cost (invalid attempts cost money too): the --budget guard counts it, so a resumed run does not start from zero."""
    total = 0.0
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("kind") != "env" and r.get("model_alias") == model:
                    total += r.get("cost_usd_list") or 0.0
    return total


def preflight(models):
    """The stack's parts are up before a block starts: the orchestrator, the stand-ins, the gateway (unless only the scripted model is used)."""
    problems = []
    try:
        tai.http("GET", "/api/health", timeout=5)
    except Exception as exc:
        problems.append("orchestrator: %s" % exc)
    try:
        stub_now()
    except Exception as exc:
        problems.append("Canvas stand-in: %s" % exc)
    needs_gateway = [m for m in models if m in ("h", "q", "b", "bmax") or (m == "mock" and os.environ.get("ARCH_MOCK_MODEL", "mock") != "mockdirect")]
    if needs_gateway:
        try:
            urllib.request.urlopen("http://127.0.0.1:4399/health/liveliness", timeout=5).read()
        except Exception as exc:
            problems.append("gateway: %s" % exc)
    if problems:
        raise SystemExit("the stack is not up (arch_stack.sh status): " + "; ".join(problems))


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "plan"
    get = lambda flag, default=None: args[args.index(flag) + 1] if flag in args else default
    models = tuple(get("--models", ",".join(MODELS)).split(","))
    archs = tuple(get("--archs", ",".join(ARCHS)).split(","))
    only = get("--only").split(",") if get("--only") else None
    n_override = int(get("--n")) if get("--n") else None
    pilot = "--pilot" in args
    blocks = plan(models, archs, only, n_override, pilot)
    if cmd == "plan":
        for b in blocks:
            print("%-3s %-22s %-3s n=%d" % (b[0], b[1], b[2], b[3]))
        print("runs:", sum(b[3] for b in blocks))
        return
    tag = get("--tag", "pilot" if pilot else "main")
    a3_tools = int(get("--a3-tools", "0"))
    out = "%s/arch-%s.jsonl" % (tai.RESULTS, tag)
    prior = done_runs(out) if "--resume" in args else {}
    if prior:
        stamps = {v[2] for v in prior.values() if v[2]}
        if len(stamps) == 1:
            globals()["STAMP"] = stamps.pop()
    print("results ->", out, "| stamp", STAMP, "| resume" if prior else "", flush=True)
    preflight(models)
    prices = load_prices()
    # a cap per model: --budget-h, --budget-b, else --budget; each counts what THIS results file already holds of that model's list-price cost, so a resumed run does not start from zero (design D2)
    budgets = {m: float(get("--budget-" + m) or get("--budget", "0") or 0) for m in set(models) | {b[0] for b in blocks}}
    spent = {m: spent_in(out, m) for m in budgets}
    sampler = StatsSampler("%s/stats-%s.jsonl" % (tai.RESULTS, tag))
    sampler.start()
    position, current = 0, (None, None)
    try:
        for model, sid, arch, n in blocks:
            if (model, arch) != current:
                print("== switch to %s / %s" % (model, arch), flush=True)
                switch(arch, model)
                current = (model, arch)
            block = "%s|%s|%s|%s" % (model, arch, sid, STAMP)
            save_line(out, env_record(block, model, arch))
            now_stub = stub_now()
            scn = SCN[sid]
            for k in range(1, n + 1):
                p = prior.get((model, arch, sid, k))
                if p and p[1]:
                    continue
                first = (p[0] + 1) if p else 0
                for attempt in range(first, 3):
                    if model in HOSTED or model == "q":
                        battery_wait(model)               # between two runs only: on battery below the limit (hosted) or at all (Q), wait for the charger
                    position += 1
                    lw = llm_wait() if model == "q" else None
                    t0, m0, started = time.time(), time.monotonic(), utc()
                    try:
                        run = run_turns(arch, model, scn, k, attempt)
                        exception = None
                    except Exception as exc:          # a harness or stack failure: recorded, the run is repeated
                        run, exception = {"turns": [], "exception": repr(exc)[:600]}, "exception"
                    t1, m1 = time.time(), time.monotonic()
                    drift = round((t1 - t0) - (m1 - m0), 1)
                    invalid = exception or validity(run, arch, model, scn, t0, t1, drift, a3_tools)
                    models_seen = sorted({c.get("model") for t in run["turns"] for c in t["gateway_calls"] if c.get("model") and c.get("role") == "session"})
                    al = (run["turns"][-1].get("arch_log") or {}) if run["turns"] else {}
                    rec = {"schema": SCHEMA, "run_id": "%s-%s-%s-%s-%02d-a%d-%s" % (tag, arch, model, sid, k, attempt, STAMP), "tag": tag, "tier": 1, "arch": arch,
                           "model_alias": model, "model": models_seen[0] if models_seen else None, "scenario": sid, "task_type": TASK_TYPE[sid], "k": k, "attempt": attempt,
                           "invalid": invalid, "halted": bool(invalid and HALT in str(invalid)), "block": block, "position": position, "started_utc": started, "ended_utc": utc(), "wall_s": round(t1 - t0, 1), "drift_s": drift,
                           "commit": "thesis-2026-12 + overlay (prep-hashes.txt)", "image": {"tag": "tai-agent:arch"}, "persona_sha256": persona_sha(arch),
                           "tools": al.get("tools_active"), "n_tools": al.get("n_tools"), "stub_now": now_stub, "stamp": STAMP, "llm": lw}
                    rec.update(run)
                    rec.update(count_stops(run))
                    cost = run_cost(run, model, prices)
                    spent[model] += cost
                    rec["cost_usd_list"] = round(cost, 6)
                    save_line(out, rec)
                    print("%s %-3s %-22s %-3s run %2d attempt %d: %s %.0f s | list-price estimate so far on %s $%.4f%s" % (
                        time.strftime("%H:%M:%S"), model, sid, arch, k, attempt, "INVALID (%s)" % invalid if invalid else "ok", t1 - t0, model, spent[model],     # `spent` = the list-price estimate (BILLING)
                        " | refusals %d" % rec["refusals"] if rec["refusals"] else ""), flush=True)
                    if invalid and HALT in str(invalid):
                        raise SystemExit("the whole batch stops here (design 8.3, Coding Plan endpoint): %s. The record is saved with halted: true and nothing is retried; look at what z.ai answered "
                                         "(the gateway log), tell the owner (the plan's quota is shared with the live service), then resume with --resume." % invalid)
                    if budgets[model] and spent[model] >= budgets[model]:
                        raise SystemExit("the budget of $%.2f for model %s is reached ($%.4f spent): stopped; resume with --resume and a larger --budget" % (budgets[model], model, spent[model]))
                    if not invalid:
                        break
                    time.sleep(65)            # a failed writer call pauses every student's writer for 60 s
    finally:
        sampler.stop()
    print("done:", out, flush=True)


if __name__ == "__main__":
    main()
