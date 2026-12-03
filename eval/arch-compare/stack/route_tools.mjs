// The hands of A1r's router (tier 2, design 8.1 item 5): runs the tools that a ROUTING RULE written as code decided on, as a student's tool host runs them (src/voice/tool-host.ts: the student's
// agent container, the same image, mounts and identity binding, started with TAI_MODE=tool-host), so that the router's data is what the tools the other architectures' models call return.
//
//   cd ~/tai-arch/tai && ( set -a; . ~/tai-arch/orch.env; set +a; ~/tai-arch/node/bin/node PATH/route_tools.mjs FOLDER )
//
// It reads one JSON object per line on stdin and answers each with one line on stdout, starting with @@ROUTE@@ (the orchestrator's modules print their own log lines too, so a reader takes only
// the lines with the marker):
//   in   {"tool": "github_query", "args": {...}, "timeoutMs": 60000}      (server nanoclaw; timeoutMs optional, at most 120000)
//   out  @@ROUTE@@ {"ready": true, "startMs": 8123}                       once, when the tool host is up   |   @@ROUTE@@ {"ready": false, "error": "..."}  and exit 1
//   out  @@ROUTE@@ {"ok": true, "text": "...", "ms": 913}                 one per request (ok false: the tool refused or failed; the text says why)
// End of input (or {"quit": true}) closes the tool host and exits 0. The student must be a registered group in the stack's database (the harness registers it when it opens the chat).
// It writes nothing but the tool host's own container and the IPC files the tools write (a run_go request goes to the orchestrator's IPC watcher, as in a voice call). Never prints a key.
import path from 'path';
import readline from 'readline';
import { pathToFileURL } from 'url';

const folder = process.argv[2];
const marker = '@@ROUTE@@ ';
const say = (obj) => process.stdout.write(marker + JSON.stringify(obj) + '\n');
const fail = (error) => {
  say({ ready: false, error: String(error).slice(0, 600) });
  process.exit(1);
};
if (!folder) fail('usage: route_tools.mjs FOLDER');

const load = (rel) => import(pathToFileURL(path.join(process.cwd(), 'dist', rel)).href);
let host;
try {
  const [{ initDatabase, getAllRegisteredGroups }, { spawnToolHost }, { DockerToolHost }] = await Promise.all([load('db.js'), load('container-runner.js'), load('voice/tool-host.js')]);
  initDatabase();
  const entry = Object.entries(getAllRegisteredGroups()).find(([, g]) => g.folder === folder);
  if (!entry) fail(`no registered group for ${folder}`);
  host = new DockerToolHost({ readyTimeoutMs: 90_000, spawn: async () => spawnToolHost(entry[1], entry[0]) });
  const t0 = Date.now();
  await host.start();
  say({ ready: true, startMs: Date.now() - t0 });
} catch (err) {
  fail(err && err.message ? err.message : err);
}

const rl = readline.createInterface({ input: process.stdin });
let chain = Promise.resolve();
rl.on('line', (line) => {
  chain = chain.then(async () => {
    let req;
    try {
      req = JSON.parse(line);
    } catch {
      say({ ok: false, text: 'the request line is not JSON', ms: 0 });
      return;
    }
    if (req.quit) {
      await host.close();
      process.exit(0);
    }
    const s = Date.now();
    try {
      const r = await host.call(String(req.tool), req.args && typeof req.args === 'object' ? req.args : {}, req.timeoutMs ? { timeoutMs: Number(req.timeoutMs) } : {});
      say({ ok: r.ok, text: r.text, ms: Date.now() - s });
    } catch (err) {
      say({ ok: false, text: `the call threw: ${err && err.message ? err.message : err}`, ms: Date.now() - s });
    }
  });
});
rl.on('close', () => {
  chain.then(async () => {
    try {
      await host.close();
    } finally {
      process.exit(0);
    }
  });
});
