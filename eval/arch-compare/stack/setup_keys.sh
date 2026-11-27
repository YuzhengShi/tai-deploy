#!/usr/bin/env bash
# Run by the owner in a terminal of their own, in WSL:   bash /mnt/d/tai-deploy/.claude/worktrees/arch-compare-339ed3/eval/arch-compare/stack/setup_keys.sh
# (or from PowerShell:  wsl -d Ubuntu-24.04-D -u yuzheng -- bash <that path>)
# Asks for ONE key without echoing it: the hosted model's z.ai PAY-AS-YOU-GO key (the owner's own, from z.ai's API keys page; never the live gateway's GLM Coding Plan key: that one
# is for coding tools, shares its quota with the live service and is not used here). The key goes to ~/tai-arch/keys.env (mode 600), which only the scratch gateway's
# `docker run --env-file` reads. Nothing here prints the key. Press Enter on an empty line to keep the key already saved.
# Afterwards it makes ONE request of a few tokens straight to z.ai to see that the key is accepted and the account has a balance (costs a fraction of a cent), and prints only the
# HTTP status and the first words of the answer.
set -u
D="${ARCH_HOME:-$HOME/tai-arch}"
F="$D/keys.env"
mkdir -p "$D"
umask 077
touch "$F"
chmod 600 "$F"
BASE="https://api.z.ai/api/paas/v4"

have=""
grep -q '^ZAI_API_KEY=.' "$F" 2>/dev/null && have=" (Enter keeps the saved one)"
printf '\nZAI_API_KEY  [z.ai -> API keys: the pay-as-you-go key]%s\nPaste it, then press Enter (nothing is shown): ' "$have"
IFS= read -rs k
echo
k="${k//[$'\r\n\t ']/}"
if [ -n "$k" ]; then
  { grep -v '^ZAI_API_KEY=\|^ZAI_API_BASE=' "$F" 2>/dev/null; printf 'ZAI_API_KEY=%s\nZAI_API_BASE=%s\n' "$k" "$BASE"; } > "$F.new" && mv "$F.new" "$F" && chmod 600 "$F"
  echo "  saved ZAI_API_KEY (${#k} characters), ZAI_API_BASE=$BASE"
elif [ -n "$have" ]; then
  grep -q '^ZAI_API_BASE=' "$F" || printf 'ZAI_API_BASE=%s\n' "$BASE" >> "$F"
  echo "  kept the saved ZAI_API_KEY"
else
  echo "  nothing typed: ZAI_API_KEY not saved"; exit 1
fi

echo "checking the key with one request of a few tokens (glm-5.3-flash, thinking off) ..."
K="$(grep -m1 '^ZAI_API_KEY=' "$F" | cut -d= -f2-)" python3 - "$BASE" <<'PY'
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
