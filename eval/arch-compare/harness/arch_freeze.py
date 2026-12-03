"""The freeze of the architecture comparison (design 8.4): the checksums of everything that must not change once the first counted run has started, and a check that it has not.

  python3 arch_freeze.py write [--repo DIR] [--wsl] [--out criteria/freeze-manifest.json]   record the sha256 of every frozen file (and, with --wsl, of the stack's own files and
                                                                                           images, read from the owner's WSL), and print a table for the criteria file
  python3 arch_freeze.py check [--repo DIR] [--wsl] [--manifest criteria/freeze-manifest.json]   compare the files now with the manifest; exit 1 and list every difference

The criteria file itself is not in its own manifest (it would hash itself): its sha256 is written by the lead into the shared notes at the moment of the freeze, and the manifest
names the file so that `check` reports it when it is missing. Run from anywhere; --repo defaults to the repository this file is in.
"""
import hashlib
import json
import os
import subprocess
import sys
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
WSL = ["wsl", "-d", "Ubuntu-24.04-D", "-u", "yuzheng", "--", "bash", "-c"]
IN_WSL = bool(os.environ.get("WSL_DISTRO_NAME"))                    # started inside the owner's WSL: no `wsl` command to call, and the Windows drive is /mnt/d
GGUF = "/mnt/d/tai-local-llm/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf" if IN_WSL else r"D:\tai-local-llm\models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

# what is frozen, relative to the repository root
FROZEN = [
    "eval/arch-compare/personas/p_short.md", "eval/arch-compare/personas/a1_note.md", "eval/arch-compare/personas/a2_note.md",
    "eval/arch-compare/harness/arch_run.py", "eval/arch-compare/harness/arch_checks.py", "eval/arch-compare/harness/arch_analyze.py", "eval/arch-compare/harness/arch_static.py",
    "eval/arch-compare/harness/arch_toolcall_check.py", "eval/arch-compare/harness/arch_freeze.py",
    "eval/arch-compare/stack/arch_stack.sh", "eval/arch-compare/stack/overlay.manifest", "eval/arch-compare/stack/gw/config.yaml", "eval/arch-compare/stack/gw/arch_callbacks.py",
    "eval/arch-compare/stack/gw/arch_canon.py", "eval/arch-compare/stack/start-llama.ps1", "eval/arch-compare/results/prices-20261203.json", "eval/arch-compare/results/zai-api-observations-20261203.md", "eval/arch-compare/results/zai-api-observations-coding-20261203.md", "eval/arch-compare/SCHEMA.md",
    # the pilot script and the sameness check of the two hosted models' requests, the key script, the assumptions of the course-scale conversion (D16: placeholders until the owner gives them)
    "eval/arch-compare/stack/pilot.sh", "eval/arch-compare/stack/protocol_check.py", "eval/arch-compare/stack/zai_observe.py", "eval/arch-compare/stack/zai_distinguish.py", "eval/arch-compare/stack/count.sh", "eval/arch-compare/harness/count_report.py", "eval/arch-compare/stack/qrun.sh",
    "eval/arch-compare/stack/price_recheck.py", "eval/arch-compare/results/price-recheck-20261203.md", "eval/arch-compare/results/zai-distinguish-coding-20261203.md", "eval/arch-compare/harness/pilot_summary.py",
    "eval/arch-compare/stack/setup_keys.sh", "eval/arch-compare/stack/openai_mock.py",
    "eval/arch-compare/criteria/scale-inputs.json",
    # the overlay on the tag's code
    "container/agent-runner/src/arch.ts", "container/agent-runner/src/prefetch.ts", "container/agent-runner/src/pi-runner.ts", "src/container-runner.ts",
    "src/competency-writer.ts", "src/student-state-writer.ts",
    # the tag's own files the checks and the runner rely on, unchanged
    "eval/harness/scenarios.py", "eval/harness/tai.py", "eval/mock_services.py", "eval/weak-model/harness/weak_scenarios.py", "eval/weak-model/harness/weak_scenarios_r2.py",
    "eval/weak-model/harness/weak_analyze.py", "container/scripts/canvas_api.py", "container/scripts/pacific_time.py", "groups/global/CLAUDE.md",
]
# the files of the experiment's own tests, hashed too (they say what the checks were tested against)
TESTS = ["eval/arch-compare/harness/test_arch_checks.py", "eval/arch-compare/harness/test_arch_analyze.py", "eval/arch-compare/harness/test_arch_run.py",
         "eval/arch-compare/stack/test_protocol_check.py", "eval/arch-compare/stack/test_zai_observe.py", "eval/arch-compare/stack/test_zai_distinguish.py", "eval/arch-compare/harness/test_pilot_summary.py", "eval/arch-compare/harness/test_count_report.py", "container/agent-runner/test/arch.test.ts", "container/agent-runner/test/prefetch.test.ts"]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wsl(cmd, timeout=120):
    argv = ["bash", "-c", cmd] if IN_WSL else WSL + [cmd]          # from inside the owner's WSL the WSL-side facts are read locally (the counted-run driver checks the freeze from there)
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()


def windows_memory():
    """The laptop's memory at this moment (the local model's server runs with little free memory and Windows pages the cold memory out, which can stretch Q's seconds): available memory, the commit charge
    and the page file in use, through Windows' own counters; {} when they cannot be read."""
    ps = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe" if IN_WSL else "powershell"
    script = ("$c = Get-Counter '\\Memory\\Available MBytes','\\Memory\\Committed Bytes','\\Memory\\Commit Limit' -ErrorAction SilentlyContinue; "
              "$p = Get-CimInstance Win32_PageFileUsage | Select-Object -First 1; $o = Get-CimInstance Win32_OperatingSystem; "
              "$v = @{}; foreach ($s in $c.CounterSamples) { $v[$s.Path.Split('\\')[-1]] = [math]::Round($s.CookedValue) }; "
              "$v['pagefile_used_mb'] = $p.CurrentUsage; $v['pagefile_allocated_mb'] = $p.AllocatedBaseSize; $v['total_mb'] = [int]($o.TotalVisibleMemorySize / 1024); $v | ConvertTo-Json -Compress")
    try:
        r = subprocess.run([ps, "-NoProfile", "-Command", script], capture_output=True, timeout=60)
        text = r.stdout.decode("utf-8", "replace").strip().splitlines()[-1]
        raw = json.loads(text)
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return {}
    return {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "available_mb": raw.get("available mbytes"), "committed_gb": round((raw.get("committed bytes") or 0) / 2**30, 1),
            "commit_limit_gb": round((raw.get("commit limit") or 0) / 2**30, 1), "pagefile_used_mb": raw.get("pagefile_used_mb"), "pagefile_allocated_mb": raw.get("pagefile_allocated_mb"), "total_mb": raw.get("total_mb")}


def git(repo, *args):
    """git's stdout, or None when git could not answer (a worktree made on Windows has a Windows path in its .git file that WSL's git cannot follow): unknown is never reported as clean."""
    try:
        r = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def collect(repo, use_wsl):
    files = {}
    for rel in FROZEN + TESTS:
        path = os.path.join(repo, rel)
        files[rel] = sha256_file(path) if os.path.exists(path) else None
    out = {"schema": "arch-compare-freeze/1", "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "files": files}
    out["git"] = git(repo, "log", "-1", "--format=%H %s")
    out["tag_commit"] = git(repo, "rev-parse", "thesis-2026-12^{commit}")
    status = git(repo, "status", "--porcelain", "--", *FROZEN)
    out["git_clean_for_frozen"] = None if status is None else status == ""        # None = git could not say
    out["windows"] = windows_memory()          # facts of the moment, not compared by `check` (they change all the time): what the freeze found of the laptop's memory
    if use_wsl:
        out["wsl"] = {
            "prep_hashes": wsl("cat ~/tai-arch/prep-hashes.txt"),
            "personas": wsl("cd ~/tai-arch/persona && sha256sum A0.md A1.md A2.md A3.md"),
            "data": wsl("cd ~/tai-arch/data && sha256sum * 2>/dev/null"),
            "images": wsl("docker image inspect tai-agent:arch tai-litellm:arch tai-go-sandbox:live node:22-slim python:3.12-slim --format '{{.RepoTags}} {{.Id}} {{index .RepoDigests 0}}' 2>/dev/null"),
            "node": wsl("~/tai-arch/node/bin/node --version"), "docker": wsl("docker --version"), "kernel": wsl("uname -srm"),
            "llama_model": "see D:/tai-local-llm/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf (sha256 below)",
        }
        out["llama_gguf_sha256"] = sha256_file(GGUF) if os.path.exists(GGUF) else None
    return out


def table(manifest):
    lines = ["| file | sha256 |", "|---|---|"]
    for rel, h in manifest["files"].items():
        lines.append("| `%s` | %s |" % (rel, ("`%s`" % h) if h else "**MISSING**"))
    return "\n".join(lines)


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "write"
    get = lambda flag, d=None: args[args.index(flag) + 1] if flag in args else d
    repo = os.path.abspath(get("--repo", REPO))
    use_wsl = "--wsl" in args
    if cmd == "write":
        manifest = collect(repo, use_wsl)
        out = get("--out", os.path.join(repo, "eval/arch-compare/criteria/freeze-manifest.json"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=1, sort_keys=False)
            f.write("\n")
        print(table(manifest))
        print("\nwritten:", out, "| git:", manifest.get("git"), "| frozen files clean in git:", manifest.get("git_clean_for_frozen"))
        missing = [r for r, h in manifest["files"].items() if h is None]
        sys.exit(1 if missing else 0)
    if cmd == "check":
        manifest_path = get("--manifest", os.path.join(repo, "eval/arch-compare/criteria/freeze-manifest.json"))
        if not os.path.exists(manifest_path):
            print("no manifest at %s: nothing has been frozen yet" % manifest_path)
            sys.exit(1)
        with open(manifest_path, encoding="utf-8") as f:
            saved = json.load(f)
        now = collect(repo, use_wsl)
        diffs = [(r, saved["files"].get(r), now["files"].get(r)) for r in sorted(set(saved["files"]) | set(now["files"])) if saved["files"].get(r) != now["files"].get(r)]
        if use_wsl and "wsl" in saved:
            for k in ("prep_hashes", "personas", "data", "images"):
                if saved["wsl"].get(k) != now["wsl"].get(k):
                    diffs.append(("wsl:" + k, "(changed)", "(see the manifest and the stack)"))
        for rel, a, b in diffs:
            print("DIFFERENT %-70s frozen %s now %s" % (rel, (a or "none")[:12], (b or "none")[:12]))
        print("%d difference(s)" % len(diffs) if diffs else "everything frozen is as it was frozen")
        sys.exit(1 if diffs else 0)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
