// Offline check of the Worker's rate limits: node worker/test.mjs
// Uses an in-memory KV and a stubbed GitHub API; makes no network calls.
import assert from "node:assert/strict";
import worker from "./index.js";

function makeEnv(cap = "5") {
  const store = new Map();
  return {
    GITHUB_REPO: "x/y", WORKFLOW_FILE: "publish.yml", GITHUB_TOKEN: "t",
    RATE_LIMIT_SECONDS: "900", DAILY_RUN_CAP: cap,
    RATE_LIMIT: { store, get: async (k) => store.get(k) ?? null, put: async (k, v) => { store.set(k, v); } },
  };
}

let dispatches = 0, githubOk = true;
globalThis.fetch = async () => { dispatches++; return new Response(githubOk ? null : "no", { status: githubOk ? 204 : 403 }); };
const realNow = Date.now;
let clock = Date.parse("2026-12-21T10:00:00Z");
Date.now = () => clock;
const post = (env) => worker.fetch(new Request("https://w/trigger", { method: "POST" }), env);

// Five runs 16 minutes apart succeed, the sixth is refused without calling GitHub.
let env = makeEnv();
for (let i = 0; i < 5; i++) {
  const r = await post(env);
  assert.equal(r.status, 200, `run ${i + 1}`);
  clock += 16 * 60 * 1000;
}
assert.equal(dispatches, 5);
let r = await post(env), body = await r.json();
assert.equal(r.status, 429);
assert.equal(dispatches, 5, "capped request must not reach GitHub");
assert.match(body.message, /limit of 5 on-demand runs/);
assert.match(body.message, /06:00 UTC/);
assert.match(body.message, /midnight UTC/);
assert.equal(env.RATE_LIMIT.store.get("runs:2026-12-21"), "5");

// The next UTC day starts a fresh count.
clock = Date.parse("2026-12-22T00:01:00Z");
assert.equal((await post(env)).status, 200);
assert.equal(env.RATE_LIMIT.store.get("runs:2026-12-22"), "1");

// The 15 minute gap still applies under the cap.
r = await post(env);
assert.equal(r.status, 429);
assert.match((await r.json()).message, /triggered recently/);

// A dispatch GitHub refuses does not count toward the cap.
env = makeEnv();
githubOk = false;
assert.equal((await post(env)).status, 502);
assert.equal(env.RATE_LIMIT.store.get("runs:2026-12-22"), undefined);

Date.now = realNow;
console.log("worker tests passed");
