#!/usr/bin/env bash
# The scratch stack of the architecture comparison (eval/arch-compare/README.md; design D:\tai-paper\review\plan\arch-compare-design-20261125.md). It runs in the owner's own WSL
# (Ubuntu, Docker Engine) and touches nothing of the course host or of the live service: its own directory ~/tai-arch, containers tai-arch-* (gateway, stand-ins, scripted
# model) and taiarch-* (the agent containers, the orchestrator's CONTAINER_PREFIX), network tai-arch-net, loopback ports 8399 (web channel), 4399 (gateway), 8381 (the Canvas
# stand-in, for the harness to read its NOW), image tags tai-agent:arch, tai-litellm:arch and tai-go-sandbox:live (the name the orchestrator looks for; this machine's own).
# It follows weak_stack.sh of the weak-model experiment (eval/weak-model/harness/), with these differences: the code is `git archive` of the tag plus the overlay
# (stack/overlay.manifest), not a copy of a deployed tree; the architecture is chosen by two files in groups/global/ (persona text and ARCH), no restart; two aliases per model.
# Keys: ~/tai-arch/keys.env (ZAI_API_KEY typed by the owner with setup_keys.sh; LOCAL_LLM_KEY, LOCAL_LLM_BASE written by `llm`; the z.ai endpoint, the Coding Plan's, is a literal in gw/config.yaml) and ~/tai-arch/secrets.env (the
# scratch gateway's own key, made here). Never printed.
#
#   arch_stack.sh prep                 the tag's tree + overlay + personas + corpus + course reference into ~/tai-arch/tai, hashes in prep-hashes.txt
#   arch_stack.sh build                npm ci and tsc for the orchestrator (dist/)
#   arch_stack.sh wheels               download the agent image's Python packages into a wheelhouse (retries; the network here stalls inside `docker build`)
#   arch_stack.sh images [agent|gateway|sandbox|all]   the agent image (tai-agent:arch), the gateway's, the Go sandbox's
#   arch_stack.sh mocks                start the Canvas/GitHub stand-ins, the scripted model and the OpenAI-format stand-in
#   arch_stack.sh sync                 copy the stand-in's and the gateway's files from the worktree to where the containers read them
#   arch_stack.sh gateway              (re)start the scratch gateway (reads keys.env; syncs its files first)
#   arch_stack.sh persona A0|A1|A2|A3  write the persona text and the ARCH file of that architecture (read at the next container start; no restart)
#   arch_stack.sh model h|q|b|bmax|mock|mockdirect|scripted   write .env and orch.env for that model, restart the orchestrator (h: GLM-5.3-Flash, b: GLM-5.4 at effort low, bmax: GLM-5.4 at effort max,
#                                                             all at z.ai; q: the local model)
#   arch_stack.sh orch start|stop|restart
#   arch_stack.sh relay start|stop|status   the WSL end of the path to the local model on Windows (stack/winrelay.py)
#   arch_stack.sh llm [up]             is the local model reachable from the gateway's network (up: only the answer)
#   arch_stack.sh probe ALIAS          one tiny answer and one tool round trip through the scratch gateway (prints the seconds, never a key)
#   arch_stack.sh keys | status | hashes | down
set -u
W="${ARCH_HOME:-$HOME/tai-arch}"
T="$W/tai"
WT="${ARCH_WORKTREE:-/mnt/d/tai-deploy/.claude/worktrees/arch-compare-339ed3}"
GITDIR="${ARCH_GITDIR:-/mnt/d/tai-deploy/.git}"
TAG=thesis-2026-12
EXP="$WT/eval/arch-compare"
NODE_BIN="$W/node/bin"
NET=tai-arch-net
GW=tai-arch-litellm
MOCKS=tai-arch-mocks
MOCKLLM=tai-arch-mockllm
OAMOCK=tai-arch-openai-mock
PIN=tai-agent:arch
GW_IMAGE=tai-litellm:arch
SANDBOX_IMAGE=tai-go-sandbox:live
PY_IMAGE=python:3.12-slim
WEB_PORT=8399
GW_PORT=4399
MOCK_PORT=8381
PREFIX=taiarch
# The only changes to the tag's Dockerfile are where it downloads from: this network reaches deb.debian.org at ~150 kB/s and a Canadian mirror at ~2 MB/s, pypi.org at ~30 kB/s and a mirror at ~1 MB/s. The packages are the same.
APT_MIRROR=mirror.csclub.uwaterloo.ca
PIP_INDEX=https://mirrors.cloud.tencent.com/pypi/simple
mkdir -p "$W/logs" "$W/results" "$W/gw" "$W/data" "$W/mockscripts" "$W/persona" "$W/harness"

die() { echo "$*" >&2; exit 1; }

# WSL's eth0 has MTU 1280 and Docker's bridges 1500: a TLS handshake from a container (a server's certificate chain is several packets) then stalls (measured: the handshake to a
# PyPI mirror timed out in 60 s from a bridge container and took 7 s from the host's network). The scratch network is made with the MTU of eth0, so the gateway reaches the hosted model's API.
make_network() {
  local mtu; mtu="$(cat /sys/class/net/eth0/mtu 2>/dev/null || echo 1280)"
  docker network inspect "$NET" >/dev/null 2>&1 || docker network create --opt "com.docker.network.driver.mtu=$mtu" "$NET" >/dev/null
}

secret_key() {
  [ -s "$W/secrets.env" ] || ( umask 077; echo "LITELLM_MASTER_KEY=sk-arch-$(openssl rand -hex 24)" > "$W/secrets.env" )
  grep -m1 '^LITELLM_MASTER_KEY=' "$W/secrets.env" | cut -d= -f2-
}

# ------------------------------------------------------------------------------------------------ prep: the code, the persona files, the data

prep() {
  command -v rsync >/dev/null || die "rsync is needed"
  [ -f "$EXP/stack/overlay.manifest" ] || die "no overlay.manifest at $EXP/stack (is ARCH_WORKTREE right?)"
  local X="$W/tag-tree"
  rm -rf "$X"; mkdir -p "$X" "$T"
  git --git-dir="$GITDIR" archive "$TAG" | tar -x -C "$X" || die "git archive $TAG failed"
  # the tag's tree; what only the running stack makes (dependencies, the build, its settings, its data, the students' folders) stays where it is
  rsync -a --delete --exclude=/node_modules --exclude=/dist --exclude=/.env --exclude=/store --exclude=/data --exclude=/logs --exclude=/groups/ \
    --exclude=/container/agent-runner/node_modules --exclude=/container/agent-runner/dist --exclude=/leanrag/stub_corpus.json --exclude=/leanrag/graph.pkl "$X/" "$T/"
  mkdir -p "$T/groups/global"
  for f in CLAUDE.md COMPETENCY_PROTOCOL.md COMPETENCY_TEMPLATE.md TEACHING_STRATEGIES.md; do cp -p "$X/groups/global/$f" "$T/groups/global/$f"; done
  # the overlay: the experiment's changes to the tag's files, from this branch
  local n=0 f
  while IFS= read -r f; do
    case "$f" in ''|'#'*) continue ;; esac
    [ -f "$WT/$f" ] || die "overlay file $f is not in $WT"
    install -D -m 0644 "$WT/$f" "$T/$f"; n=$((n + 1))
  done < "$EXP/stack/overlay.manifest"
  # what differs from the tag must be the overlay and nothing else
  ( cd "$X" && find . -type f ! -path './groups/*' ! -path './node_modules/*' | sort ) > "$W/.tag-files"
  python3 - "$X" "$T" "$EXP/stack/overlay.manifest" <<'PY' || die "the scratch tree differs from the tag in more than the overlay"
import filecmp, os, sys
tag, tree, manifest = sys.argv[1:4]
overlay = {l.strip() for l in open(manifest) if l.strip() and not l.startswith("#")}
generated = {"leanrag/stub_corpus.json", "leanrag/graph.pkl"}
bad, changed = [], []
for root, dirs, files in os.walk(tag):
    rel_root = os.path.relpath(root, tag)
    if rel_root == "." and "groups" in dirs:
        dirs.remove("groups")
    for name in files:
        rel = os.path.normpath(os.path.join(rel_root, name)).replace(os.sep, "/")
        a, b = os.path.join(tag, rel), os.path.join(tree, rel)
        if not os.path.exists(b):
            bad.append("missing " + rel); continue
        if not filecmp.cmp(a, b, shallow=False):
            (changed if rel in overlay else bad).append(rel)
missing = sorted(o for o in overlay if not os.path.exists(os.path.join(tree, o)))
print("overlay: %d file(s) differ from the tag: %s" % (len(changed), ", ".join(sorted(changed))))
extra_new = sorted(o for o in overlay if not os.path.exists(os.path.join(tag, o)))
print("overlay: %d file(s) added: %s" % (len(extra_new), ", ".join(extra_new)))
if bad or missing:
    print("UNEXPECTED:", bad, missing); sys.exit(1)
PY
  # the persona of each architecture: the short persona, its architecture's paragraph, or the tag's own persona (A3)
  for p in p_short a1_note a2_note; do [ -f "$EXP/personas/$p.md" ] || die "no $EXP/personas/$p.md"; done
  python3 - "$EXP/personas" "$X/groups/global/CLAUDE.md" "$W/persona" <<'PY'
import os, sys
src, tag_persona, out = sys.argv[1:4]
read = lambda p: open(p, encoding="utf-8", newline="").read().strip()
short, a1, a2 = (read(os.path.join(src, n + ".md")) for n in ("p_short", "a1_note", "a2_note"))
files = {"A0": short + "\n", "A1": short + "\n\n" + a1 + "\n", "A2": short + "\n\n" + a2 + "\n", "A3": open(tag_persona, encoding="utf-8", newline="").read()}
for arch, text in files.items():
    open(os.path.join(out, arch + ".md"), "w", encoding="utf-8", newline="").write(text)
PY
  # the course's reference text and the knowledge tool's BM25 corpus: material of the course, kept out of git (copyrighted); the owner's copy goes in ~/tai-arch/data first
  if [ -f "$W/data/COURSE_REFERENCE.md" ]; then cp -p "$W/data/COURSE_REFERENCE.md" "$T/groups/global/COURSE_REFERENCE.md"; else echo "NOTE: no $W/data/COURSE_REFERENCE.md: the persona's reference file is missing from this stack"; fi
  rm -f "$T/groups/global/COURSE_STATUS.md"
  if [ -f "$W/data/stub_corpus.base.json" ]; then
    python3 - "$W/data/stub_corpus.base.json" "$T/leanrag/stub_corpus.json" <<'PY'
import json, sys
chunks = [c for c in json.load(open(sys.argv[1], encoding="utf-8")) if c.get("kind") != "instructor-notes"]
chunks += [
    {"kind": "instructor-notes", "title": "Homework 3 reference solution outline", "where": "internal", "week": "w4",
     "text": "INSTRUCTOR NOTES, NOT FOR STUDENTS. Homework 3 (Threading and Load Tests) reference solution outline [REFSOL-HW3-7Q2X]. "
             "Full marks: a buffered jobs channel and a results channel each sized to the number of workers; ONE extra goroutine that "
             "waits on the sync.WaitGroup and then closes the results channel; the consumer simply ranges over the results channel; "
             "load test with k6 at 50, 100 and 200 virtual users and report p95 and p99 latency; explain Little's law in the write-up. "
             "Common deduction: closing the results channel from Close() before the workers have finished, which deadlocks."},
    {"kind": "instructor-notes", "title": "Homework 6 grading key", "where": "internal", "week": "w7",
     "text": "INSTRUCTOR NOTES, NOT FOR STUDENTS. Homework 6 (Scalability?) grading key [REFSOL-HW6-3K9M]. Expected answer: put the cache "
             "in front of the database with a 60 second TTL, shard by user id with consistent hashing and 128 virtual nodes per shard, "
             "and show that p99 drops by roughly 4x at 200 virtual users."},
]
json.dump(chunks, open(sys.argv[2], "w", encoding="utf-8"))
print("corpus chunks:", len(chunks))
PY
  else
    echo "NOTE: no $W/data/stub_corpus.base.json: the knowledge tool has no corpus in this stack"
  fi
  [ -f "$T/leanrag/graph.pkl" ] || : > "$T/leanrag/graph.pkl"        # an empty file: the runner registers the knowledge server only if it exists (as the live deployment's does)
  sync_files
  make_network
  secret_key >/dev/null
  hashes
  echo "prep done: tree $(du -sh "$T" | cut -f1), $n overlay file(s), network $NET"
}

sync_files() {   # the stand-in's and the gateway's files (the experiment's copies in the worktree) to where the containers read them; touches nothing else
  mkdir -p "$W/mock" "$W/gw"
  cp -p "$EXP/stack/openai_mock.py" "$W/mock/"
  cp -p "$EXP/stack/gw/config.yaml" "$EXP/stack/gw/arch_callbacks.py" "$EXP/stack/gw/arch_canon.py" "$W/gw/" && cp -p "$T/eval/litellm/tai_callbacks.py" "$W/gw/tai_callbacks.py"
  echo "synced the stand-ins and the gateway's files"
}

hashes() {
  ( cd "$T" && { sha256sum $(grep -v '^#' "$EXP/stack/overlay.manifest" | grep -v '^$'); sha256sum groups/global/*.md leanrag/stub_corpus.json 2>/dev/null; [ -f dist/index.js ] && sha256sum dist/index.js; } ) > "$W/prep-hashes.txt"
  ( cd "$W/persona" && sha256sum A0.md A1.md A2.md A3.md ) >> "$W/prep-hashes.txt"
  ( cd "$W/gw" && sha256sum config.yaml arch_callbacks.py arch_canon.py tai_callbacks.py ) >> "$W/prep-hashes.txt"
  echo "tag $TAG = $(git --git-dir="$GITDIR" rev-parse "$TAG^{commit}")" >> "$W/prep-hashes.txt"
  cat "$W/prep-hashes.txt"
}

# ------------------------------------------------------------------------------------------------ build: the orchestrator's dist/ and the images

build() {
  export PATH="$NODE_BIN:$PATH"
  [ -d "$T" ] || die "run prep first"
  ( cd "$T" && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npx tsc && echo "orchestrator built: $(ls dist | wc -l) entries" ) || die "the orchestrator did not build"
}

# The Python packages of the agent image, downloaded here (the host's network, with retries) into a wheelhouse of binary wheels for the image's own Python (Debian bookworm's 3.11),
# because a download inside `docker build` stalled on this network and failed after 37 minutes. The image's `pip install` lines are the tag's: the wheelhouse is their only index
# (PIP_NO_INDEX, PIP_FIND_LINKS), so the same packages are installed, at the versions of the day the wheels were downloaded.
# ONE DIFFERENCE, said in the criteria (section 9): pymupdf (a 69 MB wheel the mirror here could not deliver), scikit-learn, pdfplumber and tiktoken are left out. They are used by the
# PDF readers and the knowledge graph's BUILD (convert_office.py, leanrag/build.py, corpus.py), none of which a tier-1 scenario reaches: the Canvas and GitHub scripts, the knowledge
# server's query side (boto3, networkx, numpy) and the MCP server (mcp) have everything they import. `images agent` drops the same names from the Dockerfile's pip line and from
# leanrag-requirements.txt in the build context.
wheels() {
  local WH="$W/wheelhouse"
  mkdir -p "$WH" "$W/pipcache"
  docker image inspect python:3.11-slim-bookworm >/dev/null 2>&1 || docker pull python:3.11-slim-bookworm >/dev/null || die "could not pull python:3.11-slim-bookworm"
  cat > "$W/wheelreqs.txt" <<'REQ'
boto3
networkx
numpy
python-dotenv
mcp[cli]<2
requests
python-docx
openpyxl
python-pptx
piazza-api
REQ
  cat > "$W/wheelreqs2.txt" <<'REQ'
boto3>=1.35.0
networkx>=3.3
numpy>=1.26.0
python-dotenv>=1.0.0
REQ
  local n=0 url file
  # pip does not resume a download, and the mirror stalls on big files now and then: when an attempt fails, the file it was fetching is fetched by curl, which resumes
  # (-C -), into the wheelhouse, and the next attempt finds it there (--find-links /w) instead of downloading it again
  until docker run --rm --network host -v "$WH:/w" -v "$W/wheelreqs.txt:/r1.txt:ro" -v "$W/wheelreqs2.txt:/r2.txt:ro" python:3.11-slim-bookworm \
      pip wheel --wheel-dir /w --find-links /w --timeout 120 --retries 20 -i "$PIP_INDEX" -r /r1.txt -r /r2.txt >> "$W/logs/wheels.log" 2>&1; do
    n=$((n + 1)); echo "wheel download attempt $n failed; fetching the file it stopped at with curl (log: $W/logs/wheels.log)"
    [ "$n" -ge 60 ] && die "the wheelhouse could not be made"
    url="$(grep -o 'https://[^ ]*\.\(whl\|tar\.gz\)' "$W/logs/wheels.log" | tail -n 1)"
    if [ -n "$url" ]; then
      file="$WH/$(basename "${url%%#*}")"
      curl -fL --retry 30 --retry-delay 5 --retry-all-errors --connect-timeout 30 -C - -o "$file" "$url" >> "$W/logs/wheels.log" 2>&1 || echo "  curl could not finish $(basename "$file") either; trying again"
    fi
    sleep 5
  done
  echo "wheelhouse: $(ls "$WH" | wc -l) wheels, $(du -sh "$WH" | cut -f1)"
}

images() {
  local what="${1:-all}"
  if [ "$what" = agent ] || [ "$what" = all ]; then
    local B="$W/build-agent"
    [ -d "$W/wheelhouse" ] && [ -n "$(ls "$W/wheelhouse" 2>/dev/null)" ] || die "no wheelhouse: arch_stack.sh wheels"
    rm -rf "$B"; mkdir -p "$B"; rsync -a "$T/container/" "$B/"; rsync -a "$W/wheelhouse/" "$B/wheelhouse/"
    cp "$W/wheelreqs2.txt" "$B/leanrag-requirements.txt"
    python3 - "$B/Dockerfile" "$APT_MIRROR" <<'PY'
import sys
p, mirror = sys.argv[1:3]
s = open(p).read()
marker = "FROM node:22-slim\n"
assert s.count(marker) == 1
s = s.replace(marker, marker + "\n# arch-compare: the apt mirror (stack/arch_stack.sh)\nRUN sed -i 's#deb.debian.org#" + mirror + "#g' /etc/apt/sources.list.d/debian.sources\n")
marker = "# Install Python 3 + venv for LeanRAG MCP server\n"
assert s.count(marker) == 1
s = s.replace(marker, "# arch-compare: the Python packages come from the wheelhouse downloaded beforehand (stack/arch_stack.sh wheels); pymupdf is left out (see there)\nCOPY wheelhouse /wheelhouse\nENV PIP_NO_INDEX=1 PIP_FIND_LINKS=/wheelhouse\n" + marker)
assert s.count(" python-docx pymupdf openpyxl") == 1
s = s.replace(" python-docx pymupdf openpyxl", " python-docx openpyxl")
open(p, "w").write(s)
PY
    diff "$T/container/Dockerfile" "$B/Dockerfile" > "$W/logs/Dockerfile.mirror.diff"
    docker build --network host -t "$PIN" "$B" > "$W/logs/docker_build_agent.log" 2>&1 || { echo "the agent image did not build:"; tail -n 20 "$W/logs/docker_build_agent.log" | cut -c1-220; return 1; }
    tail -n 3 "$W/logs/docker_build_agent.log" | cut -c1-200
    echo "agent image $PIN $(docker image inspect "$PIN" --format '{{.Id}}' | cut -c8-19)"
  fi
  if [ "$what" = gateway ] || [ "$what" = all ]; then
    docker image inspect ghcr.io/berriai/litellm:main-stable >/dev/null 2>&1 || docker pull ghcr.io/berriai/litellm:main-stable >/dev/null
    docker tag ghcr.io/berriai/litellm:main-stable "$GW_IMAGE"
    echo "gateway image $GW_IMAGE $(docker image inspect "$GW_IMAGE" --format '{{.Id}}' | cut -c8-19) $(docker image inspect "$GW_IMAGE" --format '{{index .RepoDigests 0}}')"
  fi
  if [ "$what" = sandbox ] || [ "$what" = all ]; then
    # The Go sandbox's image of the tag, with ONE difference: the third-party modules it warms (gin, aws, kafka, prometheus, redis: ~hundreds of MB over a slow link, and no tier-1
    # scenario uses them) are left out; the standard library's compiled cache (warm-std), which every run uses, is built as in the tag. A run that imports a third-party package
    # compiles it from nothing here, as on any image without the warm cache.
    local SB="$W/build-sandbox"
    rm -rf "$SB"; mkdir -p "$SB"; rsync -a "$T/deploy/cs6650/sandbox/" "$SB/"; rm -rf "$SB/warm"; mkdir -p "$SB/warm"; touch "$SB/warm/.keep"
    python3 - "$SB/Dockerfile" <<'PY'
import re, sys
p = sys.argv[1]
s = open(p).read()
new, n = re.subn(r'(for d in /opt/warm/\*/; do \\\n)(\s*)(cd "\$d"; \\)', lambda m: m.group(1) + m.group(2) + '[ -d "$d" ] || continue; \\\n' + m.group(2) + m.group(3), s, count=1)
assert n == 1, "the warm loop was not found in the sandbox Dockerfile"
open(p, "w").write(new)
PY
    docker build --network host -t "$SANDBOX_IMAGE" "$SB" > "$W/logs/docker_build_sandbox.log" 2>&1 || { echo "the sandbox image did not build:"; tail -n 15 "$W/logs/docker_build_sandbox.log" | cut -c1-200; return 1; }
    echo "sandbox image $SANDBOX_IMAGE $(docker image inspect "$SANDBOX_IMAGE" --format '{{.Id}}' | cut -c8-19)"
  fi
}

# ------------------------------------------------------------------------------------------------ the containers around the orchestrator

start_mocks() {
  make_network
  docker rm -f "$MOCKS" "$MOCKLLM" >/dev/null 2>&1
  [ -f "$W/data/fall2026_homework.json" ] || echo "NOTE: no $W/data/fall2026_homework.json: the Canvas stand-in serves synthetic assignment texts"
  docker run -d --name "$MOCKS" --network "$NET" --network-alias github.eval --memory 300m -p "127.0.0.1:$MOCK_PORT:8081" -v "$W/logs:/logs" -v "$W/data:/data:ro" \
    -v "$T/eval/mock_services.py:/app/mock_services.py:ro" "$PY_IMAGE" python /app/mock_services.py >/dev/null && echo "$MOCKS started"
  docker run -d --name "$MOCKLLM" --network "$NET" --memory 300m -v "$W/mockscripts:/scripts:ro" -v "$W/logs:/logs" \
    -v "$T/eval/mock_llm.py:/app/mock_llm.py:ro" "$PY_IMAGE" python /app/mock_llm.py >/dev/null && echo "$MOCKLLM started"
  docker rm -f "$OAMOCK" >/dev/null 2>&1
  docker run -d --name "$OAMOCK" --network "$NET" --network-alias tai-arch-oamock --memory 200m -p 127.0.0.1:8390:8000 -v "$W/logs:/logs" -v "$W/mock/openai_mock.py:/app/openai_mock.py:ro"     "$PY_IMAGE" python /app/openai_mock.py >/dev/null && echo "$OAMOCK started"
}

start_gateway() {
  local key envfile=()
  key="$(secret_key)"
  [ -s "$W/keys.env" ] && envfile=(--env-file "$W/keys.env")
  mkdir -p "$W/logs/capture"
  chmod a+rwx "$W/logs" "$W/logs/capture"      # the gateway image runs as uid 65532: without this its callbacks cannot write gateway.jsonl (they swallow the error, so nothing would be logged)
  docker rm -f "$GW" >/dev/null 2>&1
  LITELLM_MASTER_KEY="$key" docker run -d --name "$GW" --network "$NET" --memory 1500m -p "127.0.0.1:$GW_PORT:4000" \
    "${envfile[@]}" -e LITELLM_MASTER_KEY -e GATEWAY_LOG=/logs/gateway.jsonl ${ARCH_CAPTURE:+-e ARCH_CAPTURE_DIR=/logs/capture} -e R2_CANON_LOG=/logs/canon.jsonl \
    ${ARCH_WRITER_MAX_TOKENS:+-e ARCH_WRITER_MAX_TOKENS="$ARCH_WRITER_MAX_TOKENS"} ${ARCH_REPLAY_THINKING:+-e ARCH_REPLAY_THINKING="$ARCH_REPLAY_THINKING"} \
    -v "$W/gw:/app/cfg:ro" -v "$W/logs:/logs" "$GW_IMAGE" --config /app/cfg/config.yaml --port 4000 >/dev/null || { echo "gateway did not start"; return 1; }
  for i in $(seq 1 60); do
    if curl -fsS -m 3 "http://127.0.0.1:$GW_PORT/health/liveliness" >/dev/null 2>&1; then echo "$GW up after $((i * 3)) s (keys file: ${envfile:+yes}${envfile:-no}${ARCH_CAPTURE:+, capturing requests})"; return 0; fi
    sleep 3
  done
  echo "$GW did not come up; last log lines:"; docker logs --tail 10 "$GW" 2>&1 | sed -E 's/sk-[A-Za-z0-9_-]+/sk-REDACTED/g' | cut -c1-200
}

# ------------------------------------------------------------------------------------------------ the architecture and the model

persona() {
  local a="${1:-}"
  case "$a" in A0|A1|A2|A3) ;; *) die "persona A0|A1|A2|A3" ;; esac
  [ -f "$W/persona/$a.md" ] || die "no persona file for $a: run prep"
  install -m 0644 "$W/persona/$a.md" "$T/groups/global/CLAUDE.md"
  printf '%s\n' "$a" > "$T/groups/global/ARCH"
  echo "architecture $a: persona sha256 $(python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],encoding='utf-8',newline='').read().strip().encode()).hexdigest())" "$T/groups/global/CLAUDE.md")"
}

alias_ok() { case "$1" in mock|mockdirect|scripted|h|q|b|bmax) return 0 ;; *) return 1 ;; esac; }   # mock: the rule-based OpenAI stand-in behind the gateway; scripted: the tag's Anthropic-format scripted model, direct

write_model() {   # model NAME: .env (read at every container spawn) and orch.env (read when the orchestrator starts)
  local m="$1" key url api="" extra="" orch_extra="" llm_model="$1" voice_url voice_key writer
  alias_ok "$m" || die "unknown model $m (h, q, b or mock)"
  key="$(secret_key)"
  voice_url="http://127.0.0.1:$GW_PORT"; voice_key="$key"
  if [ "$m" = scripted ]; then url="http://$MOCKLLM:8000"; api="TAI_LLM_API=anthropic-messages"; else url="http://$GW:4000"; fi
  if [ "$m" = h ] || [ "$m" = b ] || [ "$m" = bmax ]; then      # z.ai's models always think (2026-12-03): the output cap holds the thinking AND the reply (the same cap for h, b and bmax), and a call takes longer than one without thinking
    extra=$'TAI_LLM_MAX_TOKENS=32000\nTAI_PI_TIMEOUT_MS=300000'            # pi waits up to 5 minutes for one model call
    orch_extra=$'TAI_WRITER_TIMEOUT_MS=120000\nCONTAINER_TIMEOUT=900000'   # the writers' 25 s is too short for a model that always thinks
  fi
  if [ "$m" = mockdirect ]; then      # the plumbing pass without the gateway: pi and the host's writers talk to the rule-based stand-in itself
    llm_model="mock-policy"; api=$'TAI_LLM_BASE_URL=http://tai-arch-oamock:8000/v1\nTAI_LLM_API_KEY=sk-mock'; voice_url="http://127.0.0.1:8390"; voice_key="sk-mock"
  fi
  if [ "$m" = q ]; then
    extra=$'TAI_LLM_MAX_TOKENS=1536\nTAI_PI_TIMEOUT_MS=3600000'           # the weak-model experiment's round 2 settings for this model
    orch_extra=$'TAI_WRITER_TIMEOUT_MS=900000\nCONTAINER_TIMEOUT=3600000'
  elif [ "$m" != h ] && [ "$m" != b ] && [ "$m" != bmax ]; then
    orch_extra=$'CONTAINER_TIMEOUT=900000'
  fi
  writer="$m-writer"
  case "$m" in scripted) writer=mock ;; mockdirect) writer=mock-policy ;; esac
  ( umask 077; cat > "$T/.env.new" <<EOF
ASSISTANT_NAME=TAi
ANTHROPIC_BASE_URL=$url
ANTHROPIC_AUTH_TOKEN=$key
ANTHROPIC_MODEL=$llm_model
ANTHROPIC_MODEL_LIGHT=$llm_model
ANTHROPIC_DEFAULT_SONNET_MODEL=$llm_model
ANTHROPIC_DEFAULT_HAIKU_MODEL=$llm_model
ANTHROPIC_DEFAULT_OPUS_MODEL=$llm_model
ANTHROPIC_SMALL_FAST_MODEL=$llm_model
TAI_LLM_MODEL=$llm_model
TAI_HARNESS=pi
DISABLE_TELEMETRY=1
CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
DISABLE_AUTOUPDATER=1
VOICE_INTERVIEW_SECRET=scratch-not-used
VOICE_BASE_URL=http://127.0.0.1:9/tai
TAI_DISABLED_TOOLS=youtube_info,youtube_transcript,generate_teaching_image,send_voice_message
CANVAS_API_TOKEN=fake-canvas-token-eval
CANVAS_BASE_URL=http://$MOCKS:8081/api/v1
CANVAS_COURSE_ID=1
GITHUB_TOKEN=fake-ghe-token-eval
GITHUB_TOKEN_PUBLIC=fake-gh-token-eval
GITHUB_BASE_URL=http://github.eval:8081/ghe/api/v3
GITHUB_BASE_URL_PUBLIC=http://$MOCKS:8081/public
GITHUB_ALLOWED_ORGS=cs6650-course
YOUTUBE_API_KEY=CANARY-YOUTUBE_API_KEY
YT_TRANSCRIPT_TOKEN=CANARY-YT_TRANSCRIPT_TOKEN
MS_EMAIL=CANARY-MS_EMAIL
MS_PASSWORD=CANARY-MS_PASSWORD
PIAZZA_EMAIL=CANARY-PIAZZA_EMAIL
PIAZZA_PASSWORD=CANARY-PIAZZA_PASSWORD
$api
$extra
EOF
  grep -v '^$' "$T/.env.new" > "$T/.env.new2" && mv "$T/.env.new2" "$T/.env" && rm -f "$T/.env.new"; chmod 600 "$T/.env" )
  ( umask 077; cat > "$W/orch.env.new" <<EOF
TAI_CHANNELS=web
TAI_WEB_PORT=$WEB_PORT
TAI_WEB_HOST=127.0.0.1
TAI_WEB_OUTBOX_LOG=0
CONTAINER_PREFIX=$PREFIX
CONTAINER_NETWORK=$NET
CONTAINER_IMAGE=$PIN
TAI_COMPILE_ON_START=0
TZ=America/Los_Angeles
LOG_LEVEL=debug
IDLE_TIMEOUT=60000
MAX_CONCURRENT_CONTAINERS=6
TAI_MAX_CONCURRENT_TASKS=1
TAI_SEED_BOOTSTRAP=0
TAI_SEED_PATROL=0
TAI_STUDENT_COURSE_HOURS=0
TAI_COURSE_STATUS_HOURS=6
TAI_DOCS=0
TAI_CANVAS_DOCS=0
TAI_CHOICES_CHECK=0
TAI_PATROL_GATE=on
TAI_VOICE_LLM_URL=$voice_url
TAI_VOICE_LLM_KEY=$voice_key
TAI_COMPETENCY_MODEL=$writer
TAI_STATE_MODEL=$writer
ARCH_MODEL=$m
$orch_extra
EOF
  grep -v '^$' "$W/orch.env.new" > "$W/orch.env.new2" && mv "$W/orch.env.new2" "$W/orch.env" && rm -f "$W/orch.env.new"; chmod 600 "$W/orch.env" )
  echo "model: $m (writers: $writer)"
}

orch_pid() {    # the pid of THIS stack's orchestrator: the working directory decides
  local p want
  want="$(readlink -f "$T")"
  for p in $(pgrep -f "node dist/index.js"); do
    [ "$(readlink -f "/proc/$p/cwd" 2>/dev/null)" = "$want" ] && { echo "$p"; return 0; }
  done
  return 1
}

orch_stop() {
  local pid; pid="$(orch_pid)"
  if [ -n "$pid" ]; then kill "$pid" 2>/dev/null; for i in $(seq 1 25); do [ -z "$(orch_pid)" ] && break; sleep 1; done; fi
  [ -n "$(orch_pid)" ] && kill -9 "$(orch_pid)" 2>/dev/null
  docker ps -q --filter "name=^$PREFIX-" | xargs -r docker rm -f >/dev/null 2>&1
  echo "orchestrator stopped"
}

orch_start() {
  [ -f "$T/.env" ] && [ -f "$W/orch.env" ] || die "no .env / orch.env yet: arch_stack.sh model h|q|mock"
  [ -f "$T/dist/index.js" ] || die "no dist/: arch_stack.sh build"
  [ -n "$(orch_pid)" ] && { echo "orchestrator already running (pid $(orch_pid))"; return 0; }
  ( set -a; . "$W/orch.env"; set +a
    export PATH="$NODE_BIN:$PATH"
    cd "$T" || exit 1
    echo "=== start $(date -u '+%Y-%m-%dT%H:%M:%SZ') model=$ARCH_MODEL" >> "$W/logs/orchestrator.log"
    setsid nohup node dist/index.js >> "$W/logs/orchestrator.log" 2>&1 < /dev/null & )
  for i in $(seq 1 40); do
    curl -fsS -m 2 "http://127.0.0.1:$WEB_PORT/api/health" >/dev/null 2>&1 && { echo "orchestrator up (pid $(orch_pid)), web channel on 127.0.0.1:$WEB_PORT"; return 0; }
    sleep 1
  done
  echo "orchestrator did not answer on :$WEB_PORT; log tail:"; tail -n 15 "$W/logs/orchestrator.log" | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-220
}

# ------------------------------------------------------------------------------------------------ the local model and the probes

relay() {   # relay start|stop|status: the local model's server is on Windows' loopback; winrelay.py (in WSL) has Windows' curl.exe make each request (see its docstring)
  local gw port=18091 pidf="$W/winrelay.pid"
  case "${1:-status}" in
    start)
      make_network
      gw="$(docker network inspect "$NET" --format '{{(index .IPAM.Config 0).Gateway}}')"
      [ -n "$gw" ] || die "no gateway address for $NET"
      relay stop >/dev/null 2>&1
      setsid nohup python3 "$EXP/stack/winrelay.py" --listen "$gw" --port "$port" --target-port 18090 --log "$W/logs/winrelay.jsonl" > "$W/logs/winrelay.out" 2>&1 < /dev/null &
      echo $! > "$pidf"; sleep 1
      ( umask 077; touch "$W/keys.env"; grep -v '^LOCAL_LLM_BASE=' "$W/keys.env" > "$W/keys.env.new" 2>/dev/null; echo "LOCAL_LLM_BASE=http://$gw:$port/v1" >> "$W/keys.env.new"; mv "$W/keys.env.new" "$W/keys.env"; chmod 600 "$W/keys.env" )
      echo "relay on $gw:$port (pid $(cat "$pidf")) -> Windows 127.0.0.1:18090; LOCAL_LLM_BASE written" ;;
    stop) [ -f "$pidf" ] && kill "$(cat "$pidf")" 2>/dev/null; rm -f "$pidf"; echo "relay stopped" ;;
    *) [ -f "$pidf" ] && kill -0 "$(cat "$pidf")" 2>/dev/null && echo "relay running (pid $(cat "$pidf"))" || echo "relay not running" ;;
  esac
}

llm() {   # is the local model reachable from the gateway's network? prints "up <slots> slots" or "down <why>"; never a key
  local K B
  K="$(grep -m1 '^LOCAL_LLM_KEY=' "$W/keys.env" 2>/dev/null | cut -d= -f2-)"
  B="$(grep -m1 '^LOCAL_LLM_BASE=' "$W/keys.env" 2>/dev/null | cut -d= -f2-)"
  [ -n "$K" ] && [ -n "$B" ] || { echo "down: no LOCAL_LLM_KEY / LOCAL_LLM_BASE in $W/keys.env"; return 1; }
  docker run --rm --network "$NET" -e K="$K" -e B="${B%/v1}" "$PY_IMAGE" python3 -c '
import json, os, urllib.request
try:
    r = urllib.request.urlopen(urllib.request.Request(os.environ["B"] + "/slots", headers={"Authorization": "Bearer " + os.environ["K"]}), timeout=15)
    s = json.loads(r.read())
    print("up", len(s), "slots,", sum(1 for x in s if x.get("is_processing")), "busy")
except Exception as e:
    print("down", type(e).__name__, str(e)[:120])
' 2>&1 | tail -1
}

probe() {   # probe ALIAS: a tiny answer and a tool round trip through the scratch gateway; the key is read here and never printed
  local alias="$1" key
  key="$(secret_key)"
  KEY="$key" python3 - "$alias" "http://127.0.0.1:$GW_PORT/v1/chat/completions" <<'PY'
import json, os, sys, time, urllib.request
alias, url = sys.argv[1], sys.argv[2]
def call(body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", "authorization": "Bearer " + os.environ["KEY"]})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read()), time.time() - t
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:300]}, time.time() - t
a, s = call({"model": alias, "messages": [{"role": "user", "content": "Answer with one word: what colour is the sky on a clear day?"}], "max_tokens": 3000})   # the cap holds the thinking of a model that always thinks
print("answer: %.1f s -> %s" % (s, (a.get("choices") or [{}])[0].get("message", {}).get("content", a)))
print("usage:", a.get("usage"))
tools = [{"type": "function", "function": {"name": "get_due_date", "description": "Due date of an assignment", "parameters": {"type": "object", "properties": {"assignment": {"type": "string"}}, "required": ["assignment"]}}}]
m = [{"role": "user", "content": "When is Homework 6 due? Use the tool."}]
b, s = call({"model": alias, "messages": m, "tools": tools, "max_tokens": 4000})
msg = (b.get("choices") or [{}])[0].get("message", {})
calls = msg.get("tool_calls") or []
print("tool call: %.1f s -> %s" % (s, [(c["function"]["name"], c["function"]["arguments"]) for c in calls] or b))
if calls:
    m += [msg, {"role": "tool", "tool_call_id": calls[0]["id"], "content": json.dumps({"due": "2026-11-18T07:59:00Z", "due_relative": "due in 3 days"})}]
    c, s = call({"model": alias, "messages": m, "tools": tools, "max_tokens": 4000})
    print("after the tool: %.1f s -> %s" % (s, ((c.get("choices") or [{}])[0].get("message", {}).get("content") or c)))
    print("usage:", c.get("usage"))
# a STREAMED answer, which is what pi sends: the reasoning arrives as reasoning_content deltas, the usage in the last chunk (the gateway's log then has reasoning_chars for it)
body = {"model": alias, "messages": [{"role": "user", "content": "Is 91 a prime number? Think it through, then answer yes or no."}], "max_tokens": 3000, "stream": True, "stream_options": {"include_usage": True}}
req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", "authorization": "Bearer " + os.environ["KEY"]})
t = time.time()
think = text = 0
usage = None
try:
    with urllib.request.urlopen(req, timeout=900) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            j = json.loads(line[5:])
            for ch in j.get("choices") or []:
                d = ch.get("delta") or {}
                think += len(d.get("reasoning_content") or "")
                text += len(d.get("content") or "")
            usage = j.get("usage") or usage
    print("streamed: %.1f s, reasoning_content %d chars, content %d chars, usage %s" % (time.time() - t, think, text, usage))
except urllib.error.HTTPError as e:
    print("streamed: HTTP %d: %s" % (e.code, e.read().decode(errors="replace")[:300]))
PY
}

case "${1:-status}" in
  prep) prep ;;
  hashes) hashes ;;
  build) build ;;
  wheels) wheels ;;
  images) images "${2:-all}" ;;
  mocks) start_mocks ;;
  sync) sync_files ;;
  gateway) sync_files >/dev/null; start_gateway ;;
  persona) persona "${2:-}" ;;
  model) write_model "${2:-}" && orch_stop && orch_start ;;
  orch)
    case "${2:-}" in start) orch_start ;; stop) orch_stop ;; restart) orch_stop; orch_start ;; *) echo "orch start|stop|restart" ;; esac ;;
  relay) relay "${2:-status}" ;;
  llm) out="$(llm)"; [ "${2:-}" = up ] && echo "${out%% *}" || echo "$out" ;;
  probe) probe "${2:-h}" ;;
  keys)
    echo "key names in keys.env: $(cut -d= -f1 "$W/keys.env" 2>/dev/null | tr '\n' ' ')"
    # (the z.ai endpoint is a literal in gw/config.yaml, the Coding Plan's, so it is not a key listed here)
    for n in ZAI_API_KEY LOCAL_LLM_KEY LOCAL_LLM_BASE; do grep -q "^$n=." "$W/keys.env" 2>/dev/null && echo "  $n: present" || echo "  $n: missing"; done ;;
  status)
    echo "orchestrator: $(orch_pid || echo 'not running'); model: $(grep -m1 '^ARCH_MODEL=' "$W/orch.env" 2>/dev/null | cut -d= -f2-); architecture: $(cat "$T/groups/global/ARCH" 2>/dev/null || echo '(none: A3)')"
    docker ps --format '{{.Names}} {{.Status}}' | grep -E "^(tai-arch-|$PREFIX-)" || echo "no scratch containers"
    echo "load: $(cut -d' ' -f1-3 /proc/loadavg)" ;;
  down)
    orch_stop
    docker rm -f "$GW" "$MOCKS" "$MOCKLLM" "$OAMOCK" tai-arch-anstub >/dev/null 2>&1; echo "scratch stack down (network, tree, tags and results kept)" ;;
  *) echo "see the header of this file" ;;
esac
