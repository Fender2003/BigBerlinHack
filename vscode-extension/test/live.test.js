// node test/live.test.js : simulates a Claude Code and a Codex session and checks the live nudges.
const assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path");
const { Tailer } = require("../live");
const home = fs.mkdtempSync(path.join(os.tmpdir(), "hs-live-")), ws = path.join(home, "work", "shop");
fs.mkdirSync(ws, { recursive: true });
const cdir = path.join(home, ".claude", "projects", ws.replace(/[^A-Za-z0-9]/g, "-")); fs.mkdirSync(cdir, { recursive: true });
const cfile = path.join(cdir, "s1.jsonl");
const got = []; const t = new Tailer(ws, (n) => got.push(n.kind), { home, now: Date.now() - 1000 });
const W = (rec) => fs.appendFileSync(cfile, JSON.stringify({ sessionId: "s1", cwd: ws, ...rec }) + "\n");
const user = (text) => W({ type: "user", message: { content: text } });
const tool = (name, input, id = "t" + Math.random()) => (W({ type: "assistant", message: { content: [{ type: "tool_use", id, name, input }] } }), id);
const result = (id, err) => W({ type: "user", message: { content: [{ type: "tool_result", tool_use_id: id, is_error: err, content: err ? "Exit code 1" : "ok" }] } });

user("add a refund endpoint with validation and tests for the empty case please, it must return 422 on bad input");
tool("Write", { file_path: "a.py", content: "x\n".repeat(450) }); t.poll();
assert.deepStrictEqual(got, ["big_turn", "untested"], got);
user("ok"); t.poll(); assert.ok(got.includes("bare_ok"), got);
result(tool("Bash", { command: "pytest -q" }), true); t.poll(); assert.ok(got.includes("test_failed"), got);
user("fix it"); user("still broken"); user("fix it"); t.poll(); assert.ok(got.includes("fix_loop"), got);
user("use OPENAI_API" + "_KEY=" + "z".repeat(20) + " for it"); t.poll(); assert.ok(got.includes("secret"), got);
tool("Bash", { command: "git push --force origin main" }); t.poll(); assert.ok(got.includes("risky"), got);
// other folders are ignored
W({ type: "user", cwd: "/elsewhere", message: { content: "fix it" } }); const n = got.length; t.poll(); assert.strictEqual(got.length, n);

// Codex: patch edit + failing test, filtered by session cwd
const d = new Date(), xdir = path.join(home, ".codex", "sessions", String(d.getFullYear()), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0"));
fs.mkdirSync(xdir, { recursive: true }); const xfile = path.join(xdir, "rollout-x.jsonl");
const X = (rec) => fs.appendFileSync(xfile, JSON.stringify(rec) + "\n");
X({ type: "session_meta", payload: { id: "x", cwd: ws } });
const got2 = got.length;
X({ type: "response_item", payload: { type: "custom_tool_call", name: "apply_patch", call_id: "c1", input: "*** Begin Patch\n*** Add File: b.py\n" + "+y\n".repeat(420) + "*** End Patch" } });
t.poll();
assert.ok(got.slice(got2).includes("big_turn"), got.slice(got2));
console.log("live nudges OK:", got.join(", "));
fs.rmSync(home, { recursive: true, force: true });
