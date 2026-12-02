#!/usr/bin/env bash
# Run by the owner in a terminal of their own, in WSL:   bash /mnt/d/tai-deploy/.claude/worktrees/arch-compare-339ed3/eval/arch-compare/stack/setup_keys.sh
# (or from PowerShell:  wsl -d Ubuntu-24.04-D -u yuzheng -- bash <that path>)
# Asks, without echoing, for the key of the two hosted models, which are both z.ai's (H: GLM-5.3-Flash, B: GLM-5.4; the owner has no Anthropic API, so the Claude Opus 5.5 of the first design
# was dropped on 2026-12-03):
#   ZAI_API_KEY   the z.ai PAY-AS-YOU-GO key (the owner's own, from z.ai's API keys page, with a balance; never the live gateway's GLM Coding Plan key: that one is for coding tools,
#                 shares its quota with the live service and is not used here).
# The key goes to ~/tai-arch/keys.env (mode 600), which only the scratch gateway's `docker run --env-file` reads. Nothing here prints a key. Press Enter on an empty line to keep the key
# already saved (and just run the check again, for example after a top-up). The check: ONE request of a few tokens to each of the two models straight to z.ai (a fraction of a cent), with
# the settings the experiment uses (thinking enabled, reasoning_effort low: both models always think); only the HTTP status, the usage and the first words of the answer are printed.
# After a new key the scratch gateway must be restarted (`arch_stack.sh gateway`) to read it.
set -u
D="${ARCH_HOME:-$HOME/tai-arch}"
F="$D/keys.env"
mkdir -p "$D"
umask 077
touch "$F"
chmod 600 "$F"
ZBASE="https://api.z.ai/api/paas/v4"

ask() {   # ask NAME PROMPT [EXTRA LINE TO WRITE WITH IT]
  local name="$1" prompt="$2" extra="${3:-}" k have=""
  grep -q "^$name=." "$F" 2>/dev/null && have=" (Enter keeps the saved one)"
  printf '\n%s  [%s]%s\nPaste it, then press Enter (nothing is shown): ' "$name" "$prompt" "$have"
  IFS= read -rs k
  echo
  k="${k//[$'\r\n\t ']/}"
  if [ -n "$k" ]; then
    grep -v "^$name=" "$F" > "$F.new" 2>/dev/null || true
    if [ -n "$extra" ]; then grep -v "^${extra%%=*}=" "$F.new" > "$F.new2" 2>/dev/null || true; mv "$F.new2" "$F.new"; fi
    printf '%s=%s\n' "$name" "$k" >> "$F.new"
    if [ -n "$extra" ]; then printf '%s\n' "$extra" >> "$F.new"; fi
    mv "$F.new" "$F" && chmod 600 "$F"
    echo "  saved $name (${#k} characters)"
    return 0
  elif [ -n "$have" ]; then
    [ -n "$extra" ] && { grep -q "^${extra%%=*}=" "$F" || printf '%s\n' "$extra" >> "$F"; }
    echo "  kept the saved $name"
    return 0
  fi
  echo "  nothing typed: $name not saved"
  return 1
}

ok=0
ask ZAI_API_KEY "z.ai -> API keys: the pay-as-you-go key" "ZAI_API_BASE=$ZBASE" || ok=1
if grep -q '^ZAI_API_KEY=.' "$F"; then
  echo "checking the z.ai key: one tiny request each to glm-5.3-flash and glm-5.4 (thinking enabled, effort low) ..."
  K="$(grep -m1 '^ZAI_API_KEY=' "$F" | cut -d= -f2-)" python3 - "$ZBASE" <<'PY'
import json, os, sys, time, urllib.error, urllib.request
base = sys.argv[1]
for model in ("glm-5.3-flash", "glm-5.4"):
    body = {"model": model, "messages": [{"role": "user", "content": "Reply with the single word: ready"}], "max_tokens": 600, "thinking": {"type": "enabled"}, "reasoning_effort": "low"}
    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(), headers={"content-type": "application/json", "authorization": "Bearer " + os.environ["K"]})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            j = json.loads(r.read())
            print("  %-14s HTTP %d in %.1f s: %r; usage %s" % (model, r.status, time.time() - t, (j.get("choices") or [{}])[0].get("message", {}).get("content"), j.get("usage")))
    except urllib.error.HTTPError as e:
        print("  %-14s HTTP %d in %.1f s: %s" % (model, e.code, time.time() - t, e.read().decode(errors="replace")[:300]))
        if e.code == 429:
            print("  (429 with code 1113: the account has no balance or no resource package for this endpoint: top up the pay-as-you-go balance, or this is a Coding Plan key)")
    except Exception as e:
        print("  %-14s failed: %r" % (model, e))
PY
fi
echo
echo "keys now in $F: $(cut -d= -f1 "$F" | tr '\n' ' ')"
echo "restart the scratch gateway to read a new key:  bash $(dirname "${BASH_SOURCE[0]}")/arch_stack.sh gateway"
exit $ok
