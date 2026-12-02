#!/usr/bin/env bash
# Run by the owner in a terminal of their own, in WSL:   bash /mnt/d/tai-deploy/.claude/worktrees/arch-compare-339ed3/eval/arch-compare/stack/setup_keys.sh [zai|anthropic]
# (or from PowerShell:  wsl -d Ubuntu-24.04-D -u yuzheng -- bash <that path> [zai|anthropic])
# Asks, without echoing, for the keys of the two hosted models (no argument: both, z.ai first; an argument: only that one):
#   ZAI_API_KEY        the hosted model H's z.ai PAY-AS-YOU-GO key (the owner's own, from z.ai's API keys page; never the live gateway's GLM Coding Plan key: that one is for coding tools,
#                      shares its quota with the live service and is not used here);
#   ANTHROPIC_API_KEY  model B's key (Claude Opus 5.5), the owner's own, from the Anthropic Console's API keys page; never a key of the live service.
# The keys go to ~/tai-arch/keys.env (mode 600), which only the scratch gateway's `docker run --env-file` reads. Nothing here prints a key. Press Enter on an empty line to keep a key
# already saved. Afterwards each key gets ONE request of a few tokens straight to its provider (a fraction of a cent) to see that it is accepted and the account has a balance; only the
# HTTP status, the usage and the first words of the answer are printed. After a new key the scratch gateway must be restarted (`arch_stack.sh gateway`) to read it.
set -u
D="${ARCH_HOME:-$HOME/tai-arch}"
F="$D/keys.env"
mkdir -p "$D"
umask 077
touch "$F"
chmod 600 "$F"
ZBASE="https://api.z.ai/api/paas/v4"
WHICH="${1:-both}"
case "$WHICH" in both|zai|anthropic) ;; *) echo "usage: setup_keys.sh [zai|anthropic]"; exit 2 ;; esac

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
if [ "$WHICH" != anthropic ]; then
  ask ZAI_API_KEY "z.ai -> API keys: the pay-as-you-go key" "ZAI_API_BASE=$ZBASE" || ok=1
  if grep -q '^ZAI_API_KEY=.' "$F"; then
    echo "checking the z.ai key with one request of a few tokens (glm-5.3-flash, thinking off) ..."
    K="$(grep -m1 '^ZAI_API_KEY=' "$F" | cut -d= -f2-)" python3 - "$ZBASE" <<'PY'
import json, os, sys, time, urllib.error, urllib.request
base = sys.argv[1]
body = {"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with the single word: ready"}], "max_tokens": 8, "thinking": {"type": "disabled"}}
req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(), headers={"content-type": "application/json", "authorization": "Bearer " + os.environ["K"]})
t = time.time()
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.loads(r.read())
        print("  HTTP %d in %.1f s: %r; usage %s" % (r.status, time.time() - t, (j.get("choices") or [{}])[0].get("message", {}).get("content"), j.get("usage")))
except urllib.error.HTTPError as e:
    print("  HTTP %d in %.1f s: %s" % (e.code, time.time() - t, e.read().decode(errors="replace")[:300]))
    print("  (429 with code 1113 means the account has no balance or no resource package for this endpoint: top up the pay-as-you-go balance, or check that this is not a Coding Plan key)")
except Exception as e:
    print("  failed: %r" % e)
PY
  fi
fi

if [ "$WHICH" != zai ]; then
  ask ANTHROPIC_API_KEY "Anthropic Console -> API keys: a key of your own, with a balance" || ok=1
  if grep -q '^ANTHROPIC_API_KEY=.' "$F"; then
    if grep -q '^ANTHROPIC_API_KEY=sk-ant-' "$F"; then echo "  it looks like an Anthropic key (sk-ant-...)"; else echo "  WARNING: it does not start with sk-ant-: is it an Anthropic key?"; fi
    echo "checking the Anthropic key with one request (claude-opus-5-5, effort low, at most 256 output tokens: thinking counts in them) ..."
    K="$(grep -m1 '^ANTHROPIC_API_KEY=' "$F" | cut -d= -f2-)" python3 - <<'PY'
import json, os, time, urllib.error, urllib.request
body = {"model": "claude-opus-5-5", "max_tokens": 256, "output_config": {"effort": "low"}, "messages": [{"role": "user", "content": "Reply with the single word: ready"}]}
req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                             headers={"content-type": "application/json", "x-api-key": os.environ["K"], "anthropic-version": "2023-06-01"})
t = time.time()
try:
    with urllib.request.urlopen(req, timeout=90) as r:
        j = json.loads(r.read())
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        print("  HTTP %d in %.1f s: %r; stop_reason %s; blocks %s; usage %s" % (r.status, time.time() - t, text[:60], j.get("stop_reason"), [b.get("type") for b in j.get("content", [])], j.get("usage")))
except urllib.error.HTTPError as e:
    print("  HTTP %d in %.1f s: %s" % (e.code, time.time() - t, e.read().decode(errors="replace")[:400]))
    print("  (401: the key is wrong; 400 mentioning credit or billing: the account has no balance; 404: the key's organisation cannot use this model)")
except Exception as e:
    print("  failed: %r" % e)
PY
  fi
fi
echo
echo "keys now in $F: $(cut -d= -f1 "$F" | tr '\n' ' ')"
echo "restart the scratch gateway to read a new key:  bash $(dirname "${BASH_SOURCE[0]}")/arch_stack.sh gateway"
exit $ok
