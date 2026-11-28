// Live coach: tails Claude Code / Codex session logs as they are written and applies Hindsight's rules in real time.
// Pure logic (Coach) is separate from file watching (Tailer) so it can be tested without VS Code. Offline, no model.
const fs = require("fs");
const os = require("os");
const path = require("path");

// Same rules as hindsight/signals.py, hindsight/models.py and hindsight/redact.py.
const VAGUE_RE = /^(fix( it| this)?|still (broken|not working|failing)|doesn'?t work|not working|try again|again|same error|it'?s broken|wrong)\b/i;
const DESTRUCTIVE_RE = /(rm\s+-[a-z]*r[a-z]*f|git\s+push\s+(-f|--force)|git\s+reset\s+--hard|chmod\s+(-R\s+)?777|curl[^|]*\|\s*(sudo\s+)?(ba|z)?sh|DROP\s+(TABLE|DATABASE)|--no-verify)/i;
const TEST_RE = /\b(pytest|unittest|vitest|jest|mocha|go test|cargo test|npm (run )?test|pnpm (run )?test|yarn test|bun test|mvn test|gradle test|rspec|phpunit|tox|nox|make test|ctest|swift test|dotnet test)\b/;
const ACK_RE = /^(ok(ay)?|thanks?( you)?|great|nice|cool|perfect|looks good|lgtm|continue|go on|next|yes|yep|sure|done)[.! ]*$/i;
const SECRET_RES = [/\bsk-[A-Za-z0-9_-]{16,}/, /\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/, /\bgh[pousr]_[A-Za-z0-9]{20,}/, /\bxox[abpr]-[A-Za-z0-9-]{10,}/,
  /\bAIza[0-9A-Za-z_-]{30,}/, /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}/, /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
  /\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD)(?:_[A-Z0-9]+)?)\b(?<!_TOKENS)\s*[=:]\s*["']?[^\s"']{6,}/i];
const EDIT_TOOLS = new Set(["Edit", "Write", "MultiEdit", "NotebookEdit"]);
const BIG_TURN = 400, BIG_ACCEPT = 200, UNTESTED = 150;

// What each nudge says, and the principle it comes from (shown by "Why?").
const NUDGES = {
  big_turn: { principle: "Small changes", why: "Large single-turn edits are hard to review. Ask for a plan, then one file or function at a time." },
  bare_ok: { principle: "Own the output", why: "Skim the diff and ask one question before accepting a big change; you own what you merge." },
  fix_loop: { principle: "Evidence first", why: "Blind 'fix it' loops make the agent guess. Paste the exact error or failing test and say what you expected." },
  secret: { principle: "No secrets", why: "Keys pasted into prompts end up in logs and provider data. Put them in .env and refer to the variable name; rotate this one." },
  risky: { principle: "Safe commands", why: "Destructive commands (rm -rf, force push, reset --hard, curl | sh, --no-verify) deserve a second look before they run." },
  untested: { principle: "Give the agent a check to run", why: "Tell the agent which command proves the work is done (tests, typecheck, build) and have it run that command." },
  repeated: { principle: "Steer with reasons", why: "Re-sending the same prompt rarely changes the result. Say what is wrong and why." },
  test_failed: { principle: "Finish green", why: "The last test run failed. Share the failure with the agent or fix it before moving on." },
};

// Heredoc bodies (cat > f <<'EOF' ... EOF) are file contents, not commands.
function commandPart(cmd) {
  const out = []; let skip = null;
  for (const line of String(cmd).split("\n")) {
    if (skip !== null) { if (line.trim() === skip) skip = null; continue; }
    out.push(line); const m = /<<-?\s*['"]?(\w+)['"]?/.exec(line); if (m) skip = m[1];
  }
  return out.join("\n");
}

function countLines(s) { return s ? String(s).split("\n").filter((l) => l.trim()).length : 0; }

class Coach {
  constructor() { this.sessions = new Map(); }
  session(id) {
    if (!this.sessions.has(id)) this.sessions.set(id, { turnLines: 0, lastTurnLines: 0, sinceTest: 0, vague: 0, lastPrompt: "", pending: new Map(), fired: new Set() });
    return this.sessions.get(id);
  }
  // One nudge kind fires once per session (and again for big turns / bare ok, which are per-turn events).
  emit(s, out, kind, message, perTurn = false) {
    const key = perTurn ? `${kind}:${s.turnNo}` : kind;
    if (s.fired.has(key)) return;
    s.fired.add(key);
    out.push({ kind, message, ...NUDGES[kind] });
  }
  prompt(s, text, out) {
    const t = String(text || "").trim();
    if (!t) return;
    s.lastTurnLines = s.turnLines; s.turnLines = 0; s.turnNo = (s.turnNo || 0) + 1;
    const words = t.split(/\s+/).length;
    if (SECRET_RES.some((re) => re.test(t))) this.emit(s, out, "secret", "That prompt looks like it contains a secret or API key.", true);
    if (s.lastTurnLines >= BIG_ACCEPT && ACK_RE.test(t)) this.emit(s, out, "bare_ok", `You accepted a ${s.lastTurnLines}-line change with a bare “${t.slice(0, 12)}”.`, true);
    if (VAGUE_RE.test(t) && words <= 8) {
      s.vague += 1;
      if (s.vague >= 3) { this.emit(s, out, "fix_loop", "Third vague “fix it” prompt in a row.", true); s.vague = 0; }
    } else s.vague = 0;
    if (t.length >= 20 && t.toLowerCase() === s.lastPrompt) this.emit(s, out, "repeated", "You sent the same prompt again.", true);
    s.lastPrompt = t.toLowerCase();
  }
  edit(s, lines, out) {
    s.turnLines += lines; s.sinceTest += lines;
    if (s.turnLines >= BIG_TURN) this.emit(s, out, "big_turn", `The agent changed ${s.turnLines} lines in one turn.`, true);
    if (s.sinceTest >= UNTESTED) this.emit(s, out, "untested", `${s.sinceTest} lines changed and no test run yet.`);
  }
  command(s, id, cmd, out) {
    if (DESTRUCTIVE_RE.test(commandPart(cmd))) this.emit(s, out, "risky", `Risky command: ${cmd.slice(0, 70)}`, true);
    if (TEST_RE.test(cmd)) { s.sinceTest = 0; s.fired.delete("untested"); s.pending.set(id, true); }
  }
  result(s, id, failed, out) {
    if (!s.pending.has(id)) return;
    s.pending.delete(id);
    if (failed) this.emit(s, out, "test_failed", "A test run just failed.", true);
  }

  // Claude Code transcript line (~/.claude/projects/<folder>/<session>.jsonl).
  claude(rec) {
    const out = [];
    if (!rec || rec.isSidechain || rec.isMeta || !["user", "assistant"].includes(rec.type)) return out;
    const s = this.session("claude:" + (rec.sessionId || "?"));
    const content = rec.message?.content;
    if (rec.type === "user") {
      if (typeof content === "string") this.prompt(s, stripHarness(content), out);
      else if (Array.isArray(content)) {
        const results = content.filter((c) => c?.type === "tool_result");
        if (results.length) for (const r of results) this.result(s, r.tool_use_id, !!r.is_error || /exit code [1-9]/i.test(JSON.stringify(r.content || "")), out);
        else this.prompt(s, stripHarness(content.filter((c) => c?.type === "text").map((c) => c.text).join("\n")), out);
      }
      return out;
    }
    for (const b of Array.isArray(content) ? content : []) {
      if (b?.type !== "tool_use") continue;
      const inp = b.input || {};
      if (b.name === "Bash" && inp.command) this.command(s, b.id, String(inp.command), out);
      else if (EDIT_TOOLS.has(b.name)) {
        const lines = b.name === "Write" ? countLines(inp.content) : b.name === "MultiEdit"
          ? (inp.edits || []).reduce((a, e) => a + countLines(e.new_string), 0) : countLines(inp.new_string || inp.new_source);
        this.edit(s, lines, out);
      }
    }
    return out;
  }

  // Codex rollout line (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl).
  codex(rec, sessionId) {
    const out = [], p = rec?.payload || {};
    if (rec?.type !== "response_item") return out;
    const s = this.session("codex:" + sessionId);
    if (p.type === "message" && p.role === "user") {
      const text = (p.content || []).map((c) => c?.text || "").join("\n").trim();
      if (text && !/^(<environment_context>|<permissions|<user_instructions>|# AGENTS\.md|<turn_aborted>)/.test(text)) this.prompt(s, text, out);
    } else if (p.type === "function_call" || p.type === "custom_tool_call") {
      const raw = p.type === "custom_tool_call" ? p.input : p.arguments;
      if (typeof raw === "string" && raw.includes("*** Begin Patch")) this.edit(s, raw.split("\n").filter((l) => l.startsWith("+") && !l.startsWith("+++")).length, out);
      else {
        let cmd; try { const d = typeof raw === "string" ? JSON.parse(raw) : raw || {}; cmd = d.cmd || d.command; } catch {}
        if (Array.isArray(cmd)) cmd = cmd.slice(["bash", "zsh", "sh"].includes(cmd[0]) ? 2 : 0).join(" ");
        if (cmd) this.command(s, p.call_id, String(cmd), out);
      }
    } else if (p.type === "function_call_output" || p.type === "custom_tool_call_output") {
      const o = p.output; const code = typeof o === "object" ? o?.metadata?.exit_code : (/exit code[:\s]+(-?\d+)/i.exec(String(o || "")) || [])[1];
      this.result(s, p.call_id, code != null && Number(code) !== 0, out);
    }
    return out;
  }
}

function stripHarness(text) {
  const t = String(text || "").replace(/<(system-reminder|local-command-stdout|command-name|command-message|command-args)>[\s\S]*?<\/\1>/g, "").trim();
  return /^<(task-notification|bash-|local-command|command-|side-sessions-event|ci-monitor-event|user-prompt-submit-hook)/.test(t) ? "" : t;
}

// Only ever read the agents' own session logs: resolved (symlinks followed) inside these folders, .jsonl only.
function safeLogPath(file, home) {
  let real; try { real = fs.realpathSync(file); } catch { return null; }
  const roots = [path.join(home, ".claude", "projects"), path.join(home, ".codex", "sessions")]
    .map((r) => { try { return fs.realpathSync(r); } catch { return r; } });
  return real.endsWith(".jsonl") && roots.some((r) => real.startsWith(r + path.sep)) ? real : null;
}

// Follows growing JSONL files; starts at the end of files that existed before it started (only new activity counts).
class Tailer {
  constructor(workspace, onNudge, { home = os.homedir(), now = Date.now() } = {}) {
    this.ws = path.resolve(workspace); this.onNudge = onNudge; this.home = home; this.started = now;
    this.coach = new Coach(); this.offsets = new Map(); this.codexCwd = new Map(); this.buf = new Map();
  }
  claudeDir() { return path.join(this.home, ".claude", "projects", this.ws.replace(/[^A-Za-z0-9]/g, "-")); }
  codexDirs() {
    const out = [];
    for (const back of [0, 1]) { const d = new Date(Date.now() - back * 864e5);
      out.push(path.join(this.home, ".codex", "sessions", String(d.getFullYear()), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0"))); }
    return out;
  }
  files() {
    const list = [];
    const add = (dir, re, provider) => {
      try { for (const f of fs.readdirSync(dir)) { if (!re.test(f)) continue; const p = safeLogPath(path.join(dir, f), this.home); if (p) list.push([p, provider]); } } catch {}
    };
    add(this.claudeDir(), /\.jsonl$/, "claude");
    for (const d of this.codexDirs()) add(d, /^rollout-.*\.jsonl$/, "codex");
    return list;
  }
  poll() {
    for (const [file, provider] of this.files()) {
      let st; try { st = fs.statSync(file); } catch { continue; }
      if (st.mtimeMs < this.started - 12 * 3600e3 && !this.offsets.has(file)) { this.offsets.set(file, st.size); continue; }  // stale session
      const first = !this.offsets.has(file);
      // Existing content is replayed silently once (builds context such as "lines since last test"); only new lines nudge.
      if (first) this.offsets.set(file, Math.max(0, st.size - 8 * 1024 * 1024));
      if (provider === "codex" && !this.codexCwd.has(file)) this.codexCwd.set(file, readCodexCwd(file, this.home));
      const off = this.offsets.get(file);
      if (st.size < off) { this.offsets.set(file, 0); this.buf.delete(file); continue; }  // truncated / rotated
      if (st.size === off) continue;
      const len = Math.min(st.size - off, 8 * 1024 * 1024);
      const b = readLogChunk(file, this.home, off, len);
      if (!b) continue;
      this.offsets.set(file, off + b.length);
      const lines = ((this.buf.get(file) || "") + b.toString("utf8")).split("\n"); this.buf.set(file, lines.pop());
      const silent = first && st.mtimeMs < this.started;
      for (const line of lines) {
        if (!line.trim()) continue;
        let rec; try { rec = JSON.parse(line); } catch { continue; }
        let nudges;
        if (provider === "claude") {
          if (rec.cwd && !inside(rec.cwd, this.ws)) continue;
          nudges = this.coach.claude(rec);
        } else {
          if (!inside(this.codexCwd.get(file), this.ws)) continue;
          nudges = this.coach.codex(rec, path.basename(file));
        }
        if (!silent) for (const n of nudges) this.onNudge({ ...n, provider });
      }
    }
  }
}

function inside(dir, ws) { if (!dir) return false; const d = path.resolve(dir); return d === ws || d.startsWith(ws + path.sep); }

// The only place a file is opened. The path is re-validated here and only the validated real path is opened,
// read-only and with O_NOFOLLOW (a symlink swapped in after the check is refused).
function readLogChunk(file, home, offset, length) {
  const safe = safeLogPath(file, home);
  if (!safe || length <= 0) return null;
  const flags = fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0);
  let fd;
  try {
    fd = fs.openSync(safe, flags);
    const b = Buffer.alloc(Math.min(length, 8 * 1024 * 1024));
    const n = fs.readSync(fd, b, 0, b.length, offset);
    return b.subarray(0, n);
  } catch { return null; } finally { if (fd !== undefined) fs.closeSync(fd); }
}

function readCodexCwd(file, home) {
  const b = readLogChunk(file, home, 0, 64 * 1024);
  if (!b) return "";
  try { return JSON.parse(b.toString("utf8").split("\n")[0])?.payload?.cwd || ""; } catch { return ""; }
}

module.exports = { Coach, Tailer, NUDGES };
