// Hindsight VS Code extension: today's offline review in the sidebar (PromptyQ-style report card).
// Talks only to 127.0.0.1 (`hindsight serve`) or runs the local `hindsight` CLI. No network beyond localhost.
const vscode = require("vscode");
const http = require("http");
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { execFile } = require("child_process");
const { Tailer } = require("./live");
const { startEditorSignals } = require("./editor");
const digestView = require("./digest_view");

const DIMS = ["prompt_craft", "design", "debugging", "verification", "security"];
const LABEL = { prompt_craft: "Prompt craft", design: "Design", debugging: "Debugging", verification: "Verification", security: "Security" };

function cfg(key) { return vscode.workspace.getConfiguration("hindsight").get(key); }
function workspaceProject() { return vscode.workspace.workspaceFolders?.[0]?.name; }

// Every HTTP request goes through this: http only, loopback hosts only, no credentials in the URL (no SSRF to other hosts).
const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);
function localUrl(raw) {
  let u; try { u = new URL(raw); } catch { throw new Error("invalid local URL"); }
  if (u.protocol !== "http:" || !LOCAL_HOSTS.has(u.hostname) || u.username || u.password) throw new Error("refusing non-local URL");
  return u;
}

function fetchLocal(url) {
  return new Promise((resolve, reject) => {
    let u; try { u = localUrl(url); } catch (e) { return reject(e); }
    const req = http.get(u, { timeout: 3000 }, (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      // Non-200 (e.g. 401 when the dashboard is behind the 2-step lock) -> reject, so callers fall back to the CLI.
      res.on("end", () => { if (res.statusCode !== 200) return reject(new Error(`server answered ${res.statusCode}`));
        try { resolve(JSON.parse(body)); } catch (e) { reject(e); } });
    });
    req.on("error", reject);
    req.on("timeout", () => req.destroy(new Error("timeout")));
  });
}

// Find the CLI: the setting if changed, else a .venv in the open workspace or the default checkout, else PATH.
function resolveCli() {
  const home = os.homedir();
  const set = (cfg("cliPath") || "hindsight").replace(/^~(?=\/)/, home);
  if (set !== "hindsight") return set;
  const roots = (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath).concat([path.join(home, "BigBerlinHack")]);
  for (const r of roots) { const c = path.join(r, ".venv", "bin", "hindsight"); if (fs.existsSync(c)) return c; }
  return set;
}

function runCli(args, timeout = 600000) {
  return new Promise((resolve, reject) => {
    const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    execFile(resolveCli(), args, { cwd, maxBuffer: 20 * 1024 * 1024, timeout }, (err, stdout, stderr) =>
      err ? reject(new Error((stderr || err.message).trim().split("\n").slice(-3).join(" "))) : resolve(stdout));
  });
}

// Local reviewer model: fine-tuned 4B (best) or 2B (lite), one server on 127.0.0.1:8080. Shown in the status bar.
let modelState = null, modelBusy = null, modelItemRef = null, todayViewRef = null;
async function refreshModel(item) {
  try {
    const st = JSON.parse(await runCli(["model", "--json"], 15000));
    modelState = st;
    const o = st.active && st.options[st.active];
    item.text = o ? `$(chip) ${st.active.toUpperCase()}` : "$(chip) model off";
    item.tooltip = o ? `Hindsight reviewer: ${o.label} · ${o.ram} RAM · ${o.speed}\nClick to switch` : "No local model running. Click to start one";
    item.show();
    return st;
  } catch { item.hide(); return null; }
}
async function switchTo(size, item) {
  if (modelBusy || modelState?.active === size) return;
  modelBusy = size; todayViewRef?.refresh();
  await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: `Hindsight: loading the ${size.toUpperCase()} model…` }, async () => {
    try { await runCli(["model", size, "--json"], 180000); }
    catch (e) { vscode.window.showErrorMessage(`Hindsight: ${e.message.slice(0, 300)}`); }
  });
  modelBusy = null;
  await refreshModel(item);
  todayViewRef?.refresh();
}
async function switchModel(item) {
  const st = await refreshModel(item);
  if (!st) return vscode.window.showErrorMessage("Hindsight: could not read the model status (is the CLI installed?)");
  const pick = await vscode.window.showQuickPick(Object.entries(st.options).map(([k, o]) => ({
    label: `${st.active === k ? "$(check) " : ""}${k.toUpperCase()}: ${o.label}`, description: `${o.ram} RAM · ${o.speed}`,
    detail: o.installed ? o.note : "not installed (scripts/install_tuned.sh)", size: k, installed: o.installed })),
    { placeHolder: "Local reviewer model (runs on this Mac, offline)" });
  if (!pick || !pick.installed || pick.size === st.active) return;
  await switchTo(pick.size, item);
}

let pickedProject; // set from the panel's dropdown; remembered per workspace
async function loadToday() {
  const project = pickedProject || workspaceProject();
  const q = project ? `?project=${encodeURIComponent(project)}` : "";
  try { return { ...(await fetchLocal(cfg("serverUrl") + "/api/today" + q)), via: "server" }; }
  catch { return { ...JSON.parse(await runCli(["today"].concat(project ? ["--project", project] : []), 60000)), via: "cli" }; }
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
function dayScore(r) { const m = mean(DIMS.map((d) => r.judgment.dimensions[d]?.score).filter((x) => x != null)); return m == null ? null : Math.round(m * 20); }
const fmtDay = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

function ring(v) {
  const size = 92, r = 38, c = 2 * Math.PI * r, val = Math.max(0, Math.min(100, v || 0));
  const col = val >= 75 ? "var(--good)" : val >= 55 ? "var(--orange)" : "var(--bad)";
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="46" cy="46" r="${r}" fill="none" stroke="var(--track)" stroke-width="7"/>
  <circle cx="46" cy="46" r="${r}" fill="none" stroke="${col}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${(c * val) / 100} ${c}" transform="rotate(-90 46 46)"/>
  <text x="46" y="47" text-anchor="middle" dominant-baseline="central" class="rn">${v ?? "–"}</text></svg>`;
}

function spark(history) {
  const pts = history.filter((h) => h.score != null);
  if (pts.length < 2) return "";
  const W = 220, H = 40, xs = (i) => 4 + (i * (W - 8)) / (pts.length - 1), ys = (v) => H - 4 - ((v - 20) * (H - 8)) / 80;
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="40"><polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${pts.map((p, i) => `${xs(i)},${ys(p.score)}`).join(" ")}"/>
  ${pts.map((p, i) => `<circle cx="${xs(i)}" cy="${ys(p.score)}" r="2.5" fill="var(--accent)"><title>${p.day}: ${p.score}</title></circle>`).join("")}</svg>`;
}

// Short labels for rule findings (grouped and counted instead of listing raw command lines).
const SHORT = [
  [/one turn changed/, "Very large single-turn edits"], [/no test run recorded/, "Changes without tests"],
  [/last test run of the day failed/, "Ended the day with failing tests"], [/test run failed/, "Failing test runs"],
  [/test run passed/, "Tests run and passing"], [/risky command/, "Risky commands"], [/pasted a secret/, "Secret pasted into a prompt"],
  [/repeated the same prompt/, "Same prompt repeated"], [/vague follow-up|fix it' prompts/, "Vague “fix it” prompts"],
  [/accepted a .*bare/, "Big change accepted with a bare “ok”"], [/never opened/, "Agent's files not opened"],
  [/detailed prompt/, "Prompts with acceptance criteria"], [/error output/, "Shared exact error output"],
  [/asked for a plan|plan mode/, "Planned before editing"], [/check to run/, "Gave the agent a check to run"],
  [/screenshot/, "Attached screenshots"], [/explained why/, "Corrected the agent with a reason"],
  [/test-first/, "Wrote the test first"], [/independent review/, "Asked for an independent review"],
  [/CLAUDE\.md|AGENTS\.md|project memory/, "Updated the agent's instructions"], [/clarifying questions/, "Agent asked questions first"],
];
const shortLabel = (t) => (SHORT.find(([re]) => re.test(t)) || [null, t.replace(/\s*\(.*?\)/g, "").replace(/:.*$/, "")])[1];

function grouped(items) {
  const m = new Map();
  for (const i of items) { const k = shortLabel(i.text); m.set(k, (m.get(k) || 0) + 1); }
  return [...m.entries()].sort((a, b) => b[1] - a[1]);
}

function reviewHtml(r) {
  const j = r.judgment, s = dayScore(r), st = r.day_stats || {};
  const scored = DIMS.filter((d) => j.dimensions[d]?.score != null), unscored = DIMS.filter((d) => j.dimensions[d]?.score == null);
  const dims = scored.map((d) => {
    const v = j.dimensions[d], m = /^([^:]{3,40}):\s*(.*)$/.exec(v.reason || "");
    return `<details class="dim"><summary><span class="dn">${LABEL[d]}</span><span class="bar"><i style="width:${v.score * 20}%" class="${v.score >= 4 ? "g" : v.score <= 2 ? "r" : "o"}"></i></span><b>${v.score}</b></summary>
      <div class="why">${m ? `<span class="ptag">${esc(m[1])}</span>${esc(m[2])}` : esc(v.reason)}</div><div class="q">“${esc(v.quote)}”</div></details>`;
  }).join("");
  const items = [];
  for (const f of r.findings || []) {
    const mm = /^\[([+-])\]\s*(\w+):\s*(.*?)(?:\s*\(chat \w+ T\d+\))?$/.exec(f);
    if (mm) items.push({ good: mm[1] === "+", text: mm[3] });
  }
  const bad = grouped(items.filter((i) => !i.good)), good = grouped(items.filter((i) => i.good));
  const chips = (arr, cls) => arr.slice(0, 3).map(([t, n]) => `<div class="fi ${cls}"><span class="dot"></span><span>${esc(t)}</span>${n > 1 ? `<em>×${n}</em>` : ""}</div>`).join("")
    + (arr.length > 3 ? `<div class="more">+${arr.length - 3} more</div>` : "");
  const risk = (j.moments || []).find((m) => m.kind === "risk");
  return `<section class="card">
    <div class="top">${ring(s)}<div><div class="proj">${esc(r.project)}</div><div class="day">${fmtDay(r.day)} · ${st.turns ?? "?"} prompts · ${st.test_runs ?? 0} tests</div></div></div>
    <details class="sumd"><summary>${esc(j.summary)}</summary></details>
    <div class="sec">Areas</div>${dims}
    ${unscored.length ? `<div class="na">Not scored today: ${unscored.map((d) => LABEL[d]).join(", ")}</div>` : ""}
    ${bad.length ? `<div class="sec">To improve</div>${chips(bad, "bad")}` : ""}
    ${risk ? `<div class="riskq">“${esc(risk.quote)}”<span>${esc(risk.note)}</span></div>` : ""}
    ${good.length ? `<div class="sec">Going well</div>${chips(good, "good")}` : ""}
  </section>`;
}

const svg = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICON = {
  plug: svg('<path d="M9 2v6M15 2v6M6 8h12v3a6 6 0 0 1-12 0zM12 17v5"/>'),
  speaker: svg('<path d="M11 5 6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>'),
  calendar: svg('<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 3v4M16 3v4M3 10h18"/><path d="M8 14h3v3H8z"/>'),
  rules: svg('<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17"/>'),
  gear: svg('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),
  chev: svg('<path d="m9 6 6 6-6 6"/>'),
  spark: svg('<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8"/>'),
};

function page(webview, data, error) {
  const nonce = crypto.randomBytes(16).toString("hex");
  const reviews = data?.reviews || [];
  const note = error ? `<div class="note err">${esc(error)}</div>`
    : !reviews.length ? `<div class="note">No review stored yet for this project.<button class="cta" data-cmd="hindsight.reviewNow">${ICON.spark}Review today</button></div>`
    : data.is_today ? "" : `<div class="note">Nothing reviewed for today yet; showing the latest day${data.project ? ` of <b>${esc(data.project)}</b>` : ""}.<button class="cta" data-cmd="hindsight.reviewNow">${ICON.spark}Review today</button></div>`;
  const choices = data?.projects || [];
  const picker = choices.length > 1 ? `<select id="proj" title="Your chosen projects (pick them in the dashboard)">${choices.map((p) =>
    `<option value="${esc(p.project)}" ${p.project === data.project ? "selected" : ""}>${esc(p.project)} · ${esc(p.last)}</option>`).join("")}</select>` : "";
  return `<!doctype html><html><head><meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
  <style>
  :root { --accent: #c8784a; --good: #6a9a7e; --orange: #c9a06c; --bad: #c27e78; --track: var(--vscode-editorWidget-border, rgba(128,128,128,.2));
          --soft: rgba(200,120,74,.12); --tile: var(--vscode-sideBar-background); }
  body.vscode-dark, body.vscode-high-contrast { --accent: #d9a27c; --good: #8fbf9f; --bad: #d49a94; --soft: rgba(217,162,124,.14); }
  body { font-family: var(--vscode-font-family); font-size: 13px; color: var(--vscode-foreground); padding: 8px 12px 24px; }
  .card { background: var(--vscode-editor-background); border: 1px solid var(--track); border-radius: 14px; padding: 18px 16px; margin-bottom: 14px; }
  .card .top { background: linear-gradient(135deg, var(--soft), transparent 70%); margin: -18px -16px 4px; padding: 16px; border-radius: 14px 14px 0 0; }
  .label { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; opacity: .6; margin: 2px 0 6px; }
  .acts { display: flex; gap: 6px; margin: 2px 0 14px; }
  .act { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 9px 4px; border-radius: 10px; cursor: pointer;
         background: transparent; border: 1px solid var(--track); color: var(--vscode-foreground); font: inherit; font-size: 11px; }
  .act:hover { background: var(--soft); border-color: var(--accent); }
  .act svg { width: 18px; height: 18px; stroke: var(--accent); }
  .cta { width: 100%; display: flex; align-items: center; justify-content: center; gap: 8px; padding: 9px; border: 0; border-radius: 10px;
         background: var(--accent); color: #fff; font: inherit; font-weight: 600; cursor: pointer; margin-top: 8px; }
  .cta svg { width: 15px; height: 15px; stroke: #fff; }
  details.settings { border: 1px solid var(--track); border-radius: 12px; padding: 2px 14px; margin: 4px 0 14px; }
  details.settings summary { cursor: pointer; padding: 10px 0; font-weight: 600; list-style: none; display: flex; align-items: center; gap: 8px; }
  details.settings summary::-webkit-details-marker { display: none; }
  details.settings summary svg { width: 15px; height: 15px; stroke: currentColor; opacity: .7; }
  details.settings summary .chev { margin-left: auto; transition: transform .15s; } details.settings[open] summary .chev { transform: rotate(90deg); }
  .top { display: flex; gap: 12px; align-items: center; }
  .rn { font-size: 22px; font-weight: 600; fill: var(--vscode-foreground); }
  .proj { font-weight: 700; font-size: 15px; }
  .sec { font-size: 11px; text-transform: uppercase; letter-spacing: .09em; opacity: .55; margin: 16px 0 6px; font-weight: 600; }
  details.dim { border-top: 1px solid var(--track); } details.dim:first-of-type { border-top: 0; }
  details.dim summary { list-style: none; display: grid; grid-template-columns: 88px 1fr 16px; gap: 10px; align-items: center; padding: 8px 0; cursor: pointer; }
  details.dim summary::-webkit-details-marker, details.sumd summary::-webkit-details-marker { display: none; }
  details.dim summary b { text-align: right; } details.dim .why { margin: 0 0 4px; line-height: 1.45; } details.dim .q { margin-bottom: 10px; }
  details.dim .bar { margin: 0; height: 6px; }
  details.sumd summary { list-style: none; cursor: pointer; line-height: 1.5; opacity: .85; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin: 10px 0 2px; }
  details.sumd[open] summary { display: block; }
  .na { font-size: 11.5px; opacity: .5; margin-top: 6px; }
  .fi { display: flex; align-items: center; gap: 8px; padding: 6px 0; } .fi em { margin-left: auto; font-style: normal; opacity: .55; font-size: 12px; }
  .fi .dot { width: 7px; height: 7px; border-radius: 50%; flex: none; } .fi.bad .dot { background: var(--bad); } .fi.good .dot { background: var(--good); }
  .more { font-size: 11.5px; opacity: .5; padding: 2px 0 0 15px; }
  .riskq { margin: 8px 0 2px; padding: 8px 10px; border-left: 2px solid var(--bad); background: rgba(194,126,120,.08); border-radius: 0 8px 8px 0; font-size: 12px; font-style: italic; opacity: .9; }
  .riskq span { display: block; font-style: normal; opacity: .65; margin-top: 3px; }
  .day { opacity: .65; font-size: 12px; margin-top: 2px; }

  .chip { display: inline-block; margin-top: 6px; background: var(--soft); color: var(--accent); border-radius: 99px; padding: 2px 9px; font-weight: 600; font-size: 11px; }
  .stats { opacity: .75; margin: 10px 0 4px; font-size: 12px; }
  .sum { margin: 8px 0 14px; line-height: 1.55; }
  .dim { padding: 11px 0; border-top: 1px solid var(--track); } .dim.na { opacity: .5; }
  .dh { display: flex; justify-content: space-between; font-weight: 600; }
  .bar { height: 4px; background: var(--track); border-radius: 99px; margin: 5px 0; overflow: hidden; }
  .bar i { display: block; height: 100%; border-radius: 99px; } .bar .g { background: var(--good); } .bar .o { background: var(--orange); } .bar .r { background: var(--bad); }
  .why { line-height: 1.4; } .q { opacity: .65; font-style: italic; margin-top: 3px; font-size: 12px; }
  .ptag { background: var(--soft); color: var(--accent); border-radius: 6px; padding: 0 6px; margin-right: 5px; font-weight: 600; font-size: 11px; }
  h3 { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; opacity: .7; margin: 14px 0 4px; } .n { opacity: .7; }
  .it { display: grid; grid-template-columns: 14px 1fr; gap: 8px; padding: 9px 0; border-top: 1px solid var(--track); }
  .sg { font-weight: 700; } .sg.p { color: var(--good); } .sg.m { color: var(--bad); }
  .dt { display: inline-block; margin-top: 3px; font-size: 11px; opacity: .7; border: 1px solid var(--track); border-radius: 5px; padding: 0 5px; }
  .note { background: var(--soft); border-radius: 10px; padding: 10px; margin-bottom: 10px; } .note.err { background: rgba(224,90,90,.15); }
  .btns { display: flex; gap: 8px; margin: 6px 0 16px; }
  select { width: 100%; margin: 0 0 12px; padding: 6px 8px; border-radius: 8px; font: inherit; color: var(--vscode-dropdown-foreground);
           background: var(--vscode-dropdown-background); border: 1px solid var(--vscode-dropdown-border, var(--track)); }
  button { flex: 1; border: 0; border-radius: 8px; padding: 7px 10px; font: inherit; font-weight: 600; cursor: pointer;
           background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
  button.primary { background: var(--accent); color: #fff; }
  .hist { margin-bottom: 10px; } .hist small { opacity: .65; }
  .foot { opacity: .55; font-size: 11px; margin-top: 8px; }
  .agent .arow { display: flex; gap: 8px; align-items: center; padding: 5px 0; } .agent .ok { color: var(--good); font-weight: 700; } .agent .no { opacity: .5; }
  .links { display: flex; gap: 14px; margin: 2px 2px 10px; font-size: 12px; } .links a { color: var(--accent); cursor: pointer; text-decoration: none; } .links a:hover { text-decoration: underline; }
  .segs { display: flex; gap: 0; margin: 4px 0 14px; border: 1px solid var(--track); border-radius: 10px; padding: 3px; }
  .seg { flex: 1; background: transparent; color: inherit; border-radius: 8px; padding: 6px 8px; text-align: center; font-weight: 400; }
  .seg b { display: block; font-size: 13px; } .seg small { opacity: .7; font-size: 11px; }
  .seg.on { background: var(--accent); color: #fff; } .seg.on small { opacity: .9; } .seg:disabled { opacity: .4; cursor: default; }
  .tg { display: flex; align-items: center; gap: 10px; padding: 10px 0; cursor: pointer; }
  .tg { border-top: 1px solid var(--track); }
  .tg + .tg { border-top: 1px solid var(--track); }
  .tg .txt { flex: 1; } .tg .txt b { display: block; font-weight: 600; } .tg .txt small { opacity: .65; font-size: 11px; line-height: 1.35; display: block; margin-top: 2px; }
  .sw { width: 32px; height: 18px; border-radius: 99px; background: var(--track); position: relative; flex: none; transition: background .15s; }
  .sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: #fff; transition: left .15s; }
  .sw.on { background: var(--accent); } .sw.on::after { left: 16px; }
  </style></head><body>
  ${picker ? `<div class="label">Project</div>${picker}` : ""}
  ${note}
  ${data?.history?.length > 1 ? `<div class="hist"><small>${esc(data.project)}: last ${data.history.length} days</small>${spark(data.history)}</div>` : ""}
  ${reviews.map(reviewHtml).join("")}
  ${modelToggle()}
  <details class="settings"><summary>${ICON.gear}Settings<span class="chev">${ICON.chev}</span></summary>
    <div class="tg" data-toggle="liveNudges" role="switch" aria-checked="${!!cfg("liveNudges")}"><div class="txt"><b>Live nudges</b><small>Warns you while you work: huge edits, “fix it” loops, pasted keys, risky commands, no tests.</small></div><span class="sw ${cfg("liveNudges") ? "on" : ""}"></span></div>
    <div class="tg" data-toggle="autoReview" role="switch" aria-checked="${!!cfg("autoReview")}"><div class="txt"><b>Auto review at ${esc(cfg("autoReviewTime") || "18:30")}</b><small>Reviews today's work with the local model on this Mac and tells you your day score and what to focus on.</small></div><span class="sw ${cfg("autoReview") ? "on" : ""}"></span></div>
    <div class="tg" data-toggle="trackEditor" role="switch" aria-checked="${!!cfg("trackEditor")}"><div class="txt"><b>Editor signals</b><small>Opt-in: notes which of the agent's files you open and edit (paths and counts only, stays on this Mac).</small></div><span class="sw ${cfg("trackEditor") ? "on" : ""}"></span></div>
  </details>
  ${agentSection()}
  <div class="foot">● offline · ${data?.via === "server" ? "from hindsight serve" : "from the hindsight CLI"}</div>
  <script nonce="${nonce}">const vs = acquireVsCodeApi(); document.querySelectorAll("[data-cmd]").forEach(b => b.onclick = () => vs.postMessage({ cmd: b.dataset.cmd }));
  const sel = document.getElementById("proj"); if (sel) sel.onchange = () => vs.postMessage({ pick: sel.value });
  document.querySelectorAll("[data-toggle]").forEach(t => t.onclick = () => vs.postMessage({ toggle: t.dataset.toggle }));
  document.querySelectorAll("[data-model]").forEach(b => b.onclick = () => vs.postMessage({ model: b.dataset.model }));
  document.querySelectorAll("[data-open]").forEach(b => b.onclick = () => vs.postMessage({ open: b.dataset.open }));
  document.querySelectorAll("[data-setup]").forEach(b => b.onclick = () => vs.postMessage({ setup: true }));</script>
  </body></html>`;
}

// Weekly digest (offline): opens as a Markdown preview; a notification once per week.
let digestPanel;
async function showDigest() {
  let d;
  try { d = JSON.parse(await runCli(["digest", "--json"], 120000)); }
  catch (e) { vscode.window.showErrorMessage(`Hindsight digest: ${e.message.slice(0, 200)}`); return; }
  if (!digestPanel) {
    digestPanel = vscode.window.createWebviewPanel("hindsight.digest", "Hindsight · Your week", vscode.ViewColumn.One, { enableScripts: false });
    digestPanel.onDidDispose(() => (digestPanel = undefined));
  }
  digestPanel.webview.html = digestView.render(d);
  digestPanel.reveal();
}

// Suggested agent rules (CLAUDE.md / AGENTS.md) from your recurring mistakes; offline, via the hindsight CLI.
async function agentRules(view) {
  const project = view.last?.project || pickedProject || workspaceProject();
  if (!project) return;
  let info;
  try { info = JSON.parse(await runCli(["rules", "--project", project, "--json"], 120000)); }
  catch (e) { vscode.window.showErrorMessage(`Hindsight rules: ${e.message.slice(0, 200)}`); return; }
  if (!info.rules.length) { vscode.window.showInformationMessage(`No recurring problems in ${project}'s recent days: nothing to add.`); return; }
  if (!info.root) { vscode.window.showWarningMessage(`Could not find ${project}'s folder on this machine.`); return; }
  const picks = await vscode.window.showQuickPick(info.rules.map((r, i) => ({ label: r.rule, description: `${r.principle} · ${r.days} day(s)`, picked: true, i })),
    { canPickMany: true, title: `Working agreements for ${project}`, placeHolder: "Pick the rules your agent should follow" });
  if (!picks?.length) return;
  const file = info.files.length > 1 ? await vscode.window.showQuickPick(info.files, { title: "Which file does your agent read?" }) : info.files[0];
  if (!file) return;
  const ok = await vscode.window.showWarningMessage(`Add ${picks.length} rule(s) to ${file} in ${info.root}? Your own text is kept; Hindsight only updates its marked section.`, { modal: true }, "Add");
  if (ok !== "Add") return;
  try {
    await runCli(["rules", "--project", project, "--file", file, "--apply", "--only", ...picks.map((p) => String(p.i))], 120000);
    const doc = await vscode.workspace.openTextDocument(path.join(info.root, file));
    vscode.window.showTextDocument(doc, { preview: true });
  } catch (e) { vscode.window.showErrorMessage(`Hindsight rules: ${e.message.slice(0, 200)}`); }
}

function weekKey(d = new Date()) { const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())); const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day); const y = new Date(Date.UTC(t.getUTCFullYear(), 0, 1)); return `${t.getUTCFullYear()}-W${Math.ceil(((t - y) / 864e5 + 1) / 7)}`; }
async function weeklyNudge(context) {
  const key = weekKey();
  if (context.globalState.get("hindsight.digestWeek") === key) return;
  let d; try { d = JSON.parse(await runCli(["digest", "--json"], 120000)); } catch { return; }
  if (d.empty) return;
  await context.globalState.update("hindsight.digestWeek", key);
  const pick = await vscode.window.showInformationMessage(`Hindsight weekly digest: ${d.headline}`, "Open digest");
  if (pick) showDigest();
}

// Auto end-of-day review: at the chosen time, review today's work in this project with the LOCAL model (offline).
function localDay(d = new Date()) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function modelUp() {
  return new Promise((resolve) => {
    let u; try { u = localUrl(cfg("modelUrl") + "/models"); } catch { return resolve(false); }
    const req = http.get(u, { timeout: 2000 }, (res) => { res.resume(); resolve(res.statusCode === 200); });
    req.on("error", () => resolve(false)); req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}
function startAutoReview(context, view) {
  let busy = false, snoozeUntil = 0;
  const tick = async () => {
    if (busy || !cfg("autoReview") || Date.now() < snoozeUntil) return;
    const project = pickedProject || workspaceProject();
    const [hh, mm] = String(cfg("autoReviewTime") || "18:30").split(":").map(Number);
    const now = new Date(), due = new Date(now); due.setHours(hh || 18, mm || 0, 0, 0);
    const key = `hindsight.autoReviewed.${project}`;
    if (!project || now < due || context.workspaceState.get(key) === localDay()) return;
    busy = true;
    try {
      if (!(await modelUp())) {
        const pick = await vscode.window.showWarningMessage("Hindsight: start your local model to get today's review (scripts/serve_local.sh tuned).", "Remind me in 1h", "Skip today");
        if (pick === "Skip today") await context.workspaceState.update(key, localDay()); else snoozeUntil = Date.now() + 3600e3;
        return;
      }
      let out;
      try { out = await runCli(["review", "--project", project, "--day", localDay(), "--json"], 600000); }
      catch (e) { await context.workspaceState.update(key, localDay()); return; }  // no agent work today in this project
      await context.workspaceState.update(key, localDay());
      const r = JSON.parse(out.trim().split("\n").pop());
      const vals = DIMS.map((d) => r.judgment.dimensions[d]?.score).filter((x) => x != null);
      const score = vals.length ? Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 20) : "–";
      const worst = DIMS.filter((d) => r.judgment.dimensions[d]?.score != null).sort((a, b) => r.judgment.dimensions[a].score - r.judgment.dimensions[b].score)[0];
      const focus = worst ? (r.judgment.dimensions[worst].reason || "").split(":")[0] : "";
      await view.refresh();
      const pick = await vscode.window.showInformationMessage(`Hindsight · today on ${project}: day score ${score}${focus ? ` · focus next: ${focus}` : ""}`, "Open review");
      if (pick === "Open review") vscode.commands.executeCommand("hindsight.today.focus");
    } finally { busy = false; }
  };
  const timer = setInterval(tick, 60000);
  context.subscriptions.push({ dispose: () => clearInterval(timer) });
  setTimeout(tick, 20000);
}

// "Use in your agent": is Hindsight's MCP server registered with Claude Code / Codex, are the skills installed?
const LINKS = { docs: "https://fender2003.github.io/Hindsight_docs/", mcp: "https://fender2003.github.io/Hindsight_docs/mcp-and-skills.html",
  repo: "https://github.com/Fender2003/BigBerlinHack" };
const SKILLS = ["hindsight-check", "hindsight-review", "hindsight-ask", "hindsight-rules", "small-steps", "debug-with-evidence"];
function agentStatus() {
  const home = os.homedir(), read = (f) => { try { const st = fs.statSync(f); return st.size < 20e6 ? fs.readFileSync(f, "utf8") : ""; } catch { return ""; } };
  let claude = false; try { claude = !!JSON.parse(read(path.join(home, ".claude.json")) || "{}").mcpServers?.hindsight; } catch {}
  const codex = /^\[mcp_servers\.hindsight\]/m.test(read(path.join(home, ".codex", "config.toml")));
  const skills = SKILLS.filter((n) => fs.existsSync(path.join(home, ".claude", "skills", n, "SKILL.md"))).length;
  return { claude, codex, skills };
}
function agentSection() {
  const a = agentStatus(), ok = (b) => b ? `<span class="ok">✓</span>` : `<span class="no">–</span>`;
  const all = a.claude && a.codex && a.skills === SKILLS.length;
  return `<details class="settings agent"><summary>${ICON.plug}Use in your agent<span class="chev">${ICON.chev}</span></summary>
    <div class="arow">${ok(a.claude)}<span>MCP server in Claude Code</span></div>
    <div class="arow">${ok(a.codex)}<span>MCP server in Codex</span></div>
    <div class="arow">${ok(a.skills === SKILLS.length)}<span>Skills (${a.skills}/${SKILLS.length})</span></div>
    <div class="foot" style="margin:6px 0 10px">Tools: hindsight_check, today, review, ask, rules, principles. New agent sessions pick them up.</div>
    ${all ? "" : `<div class="btns"><button class="primary" data-setup="1">Set up MCP &amp; skills</button></div>`}
  </details>
  <div class="links"><a data-open="docs">Docs ↗</a><a data-open="mcp">MCP &amp; skills ↗</a><a data-open="repo">GitHub ↗</a></div>`;
}
async function setupAgent() {
  const cli = resolveCli();
  if (!path.isAbsolute(cli)) return vscode.window.showErrorMessage("Hindsight: set hindsight.cliPath to your checkout's .venv/bin/hindsight first.");
  const root = path.dirname(path.dirname(path.dirname(cli)));
  const go = await vscode.window.showInformationMessage("Register Hindsight's MCP server with Claude Code and Codex, and install the 6 skills into ~/.claude/skills and ~/.codex/skills?", { modal: true }, "Set up");
  if (go !== "Set up") return;
  const run = (script, args) => new Promise((res) => execFile(path.join(root, "scripts", script), args, { cwd: root, timeout: 120000 }, (err, out, errOut) => res(err ? (errOut || err.message) : out)));
  await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: "Hindsight: setting up MCP & skills…" }, async () => {
    const out = (await run("install_mcp.sh", [])) + (await run("install_skills.sh", ["--codex"]));
    vscode.window.showInformationMessage("Hindsight: " + out.trim().split("\n").filter(Boolean).slice(-4).join(" · "));
  });
  todayViewRef?.refresh();
}

function modelToggle() {
  const st = modelState; if (!st) return "";
  const seg = (k, label, sub) => {
    const o = st.options[k] || {}, on = (modelBusy || st.active) === k;
    return `<button class="seg ${on ? "on" : ""}" ${o.installed ? `data-model="${k}"` : "disabled"} title="${esc(o.label || "")} · ${esc(o.ram || "")} RAM · ${esc(o.speed || "")}">
      <b>${label}</b><small>${modelBusy === k ? "loading…" : sub}</small></button>`;
  };
  return `<div class="label">Reviewer model <span class="n">· on this Mac</span></div>
    <div class="segs">${seg("2b", "2B", "lite · faster")}${seg("4b", "4B", "best quality")}</div>
    ${st.active ? "" : `<div class="foot" style="margin:-6px 0 12px">No model running: pick one to start it.</div>`}`;
}

class TodayView {
  constructor(status, state) { this.status = status; this.view = undefined; this.state = state; pickedProject = state?.get("hindsight.project"); }
  resolveWebviewView(view) {
    this.view = view;
    view.webview.options = { enableScripts: true };
    view.webview.onDidReceiveMessage((m) => {
      if (typeof m?.pick === "string" && m.pick.length < 200) { pickedProject = m.pick; this.state?.update("hindsight.project", m.pick); this.refresh(); }
      else if (["liveNudges", "trackEditor", "autoReview"].includes(m?.toggle)) {
        const conf = vscode.workspace.getConfiguration("hindsight"), on = !conf.get(m.toggle);
        conf.update(m.toggle, on, vscode.ConfigurationTarget.Global).then(() => {
          this.refresh();
          vscode.window.setStatusBarMessage(`Hindsight: ${{ liveNudges: "live nudges", trackEditor: "editor signals", autoReview: "auto review" }[m.toggle]} ${on ? "on" : "off"}`, 3000);
        });
      }
      else if (m?.model === "2b" || m?.model === "4b") switchTo(m.model, modelItemRef);
      else if (typeof m?.open === "string" && LINKS[m.open]) vscode.env.openExternal(vscode.Uri.parse(LINKS[m.open]));
      else if (m?.setup === true) setupAgent();
      else if (typeof m?.cmd === "string" && m.cmd.startsWith("hindsight.")) vscode.commands.executeCommand(m.cmd);
    });
    view.onDidChangeVisibility(() => view.visible && this.refresh());
    this.refresh();
  }
  async refresh() {
    let data, error;
    try { data = await loadToday(); } catch (e) { error = `Could not load reviews: ${e.message}. Start \`hindsight serve\` or set hindsight.cliPath.`; }
    this.last = data;
    if (this.view) this.view.webview.html = page(this.view.webview, data, error);
    if (data) updateStatus(this.status, data);
  }
}

function updateStatus(status, data) {
  const scores = (data.reviews || []).map(dayScore).filter((s) => s != null);
  const avg = scores.length ? Math.round(mean(scores)) : null;
  status.text = `$(eye) Hindsight ${avg ?? "–"}`;
  status.tooltip = data.is_today ? "Today's day score (click to open)" : "No review for today yet (click for the latest)";
}

// Live coach: nudges while you work (watches the agent's own logs for the open folder; offline, no model).
function startLiveCoach(context, status) {
  let tailer, timer, muteUntil = 0, count = 0;
  const start = () => {
    stop();
    const ws = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    if (!ws || !cfg("liveNudges")) return;
    tailer = new Tailer(ws, async (n) => {
      count += 1;
      status.tooltip = `${count} live nudge(s) this session · latest: ${n.principle}`;
      if (Date.now() < muteUntil) return;
      const pick = await vscode.window.showWarningMessage(`Hindsight · ${n.principle}: ${n.message}`, "Why?", "Mute 1h");
      if (pick === "Why?") vscode.window.showInformationMessage(`${n.principle}: ${n.why}`, { modal: false });
      if (pick === "Mute 1h") muteUntil = Date.now() + 3600e3;
    });
    timer = setInterval(() => { try { tailer.poll(); } catch (e) { console.error("hindsight live", e); } }, 2000);
  };
  const stop = () => { if (timer) clearInterval(timer); timer = undefined; tailer = undefined; };
  start();
  context.subscriptions.push(
    { dispose: stop },
    vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration("hindsight.liveNudges")) start(); }),
    vscode.workspace.onDidChangeWorkspaceFolders(start),
    vscode.commands.registerCommand("hindsight.toggleLive", async () => {
      await vscode.workspace.getConfiguration("hindsight").update("liveNudges", !cfg("liveNudges"), vscode.ConfigurationTarget.Global);
      vscode.window.showInformationMessage(`Hindsight live nudges ${cfg("liveNudges") ? "on" : "off"}.`);
    }),
  );
}

function activate(context) {
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  status.command = "hindsight.showToday";
  status.text = "$(eye) Hindsight";
  status.show();
  const modelItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 99);
  modelItem.command = "hindsight.switchModel";
  modelItemRef = modelItem;
  const view = new TodayView(status, context.workspaceState);
  todayViewRef = view;
  refreshModel(modelItem).then(() => view.refresh());
  const reviewNow = async () => {
    const project = pickedProject || workspaceProject();
    await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: "Hindsight: reviewing today with the local model…" }, async () => {
      try { await runCli(["review", "--json"].concat(project ? ["--project", project] : [])); }
      catch (e) { vscode.window.showErrorMessage(`Hindsight review failed: ${e.message.slice(0, 300)}`); }
    });
    await view.refresh();
  };
  context.subscriptions.push(
    status, modelItem,
    vscode.commands.registerCommand("hindsight.switchModel", () => switchModel(modelItem)),
    vscode.window.registerWebviewViewProvider("hindsight.today", view),
    vscode.commands.registerCommand("hindsight.showToday", () => vscode.commands.executeCommand("hindsight.today.focus")),
    vscode.commands.registerCommand("hindsight.refresh", () => view.refresh()),
    vscode.commands.registerCommand("hindsight.rules", () => agentRules(view)),
    vscode.commands.registerCommand("hindsight.digest", showDigest),
    vscode.commands.registerCommand("hindsight.reviewNow", reviewNow),
    vscode.commands.registerCommand("hindsight.openDashboard", () => {
      try { vscode.env.openExternal(vscode.Uri.parse(localUrl(cfg("serverUrl")).toString())); }
      catch (e) { vscode.window.showErrorMessage(`Hindsight: ${e.message}`); }
    }),
  );
  loadToday().then((d) => updateStatus(status, d)).catch(() => {});
  startLiveCoach(context, status);
  startEditorSignals(context, cfg);
  setTimeout(() => weeklyNudge(context), 15000);
  startAutoReview(context, view);
  context.subscriptions.push(vscode.workspace.onDidChangeConfiguration((e) => {
    if (["liveNudges", "trackEditor", "autoReview", "autoReviewTime"].some((k) => e.affectsConfiguration("hindsight." + k))) view.refresh();
  }));
}

function deactivate() {}

module.exports = { activate, deactivate };
