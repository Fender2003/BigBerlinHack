// Hindsight VS Code extension: shows today's offline review. No network calls beyond 127.0.0.1.
const vscode = require("vscode");
const http = require("http");
const { execFile } = require("child_process");

const DIMS = ["prompt_craft", "design", "debugging", "verification", "security"];

function cfg(key) { return vscode.workspace.getConfiguration("hindsight").get(key); }

function fetchLocal(url) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    if (!["127.0.0.1", "localhost", "::1"].includes(u.hostname)) return reject(new Error("refusing non-local URL"));
    http.get(u, { timeout: 3000 }, (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      res.on("end", () => { try { resolve(JSON.parse(body)); } catch (e) { reject(e); } });
    }).on("error", reject).on("timeout", function () { this.destroy(new Error("timeout")); });
  });
}

// Find the CLI: the setting if changed, else a .venv in the open workspace or the default repo checkout, else PATH.
function resolveCli() {
  const fs = require("fs"), path = require("path"), home = require("os").homedir();
  const set = cfg("cliPath").replace(/^~(?=\/)/, home);
  if (set !== "hindsight") return set;
  const roots = (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath).concat([path.join(home, "BigBerlinHack")]);
  for (const r of roots) { const c = path.join(r, ".venv", "bin", "hindsight"); if (fs.existsSync(c)) return c; }
  return set;
}

function runCli(args) {
  return new Promise((resolve, reject) => {
    const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    const cli = resolveCli();
    execFile(cli, args, { cwd, maxBuffer: 10 * 1024 * 1024, timeout: 600000 }, (err, stdout, stderr) =>
      err ? reject(new Error(stderr || err.message)) : resolve(stdout));
  });
}

async function loadToday() {
  try { return await fetchLocal(cfg("serverUrl") + "/api/today"); }
  catch { return JSON.parse(await runCli(["today"])); }
}

function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

function html(data) {
  const reviews = data.reviews || [];
  const body = reviews.length ? reviews.map((r) => {
    const j = r.judgment;
    const dims = DIMS.map((d) => {
      const v = j.dimensions[d] || {};
      if (v.score == null) return `<tr><td>${d}</td><td class="na">–</td><td class="na">not scored</td></tr>`;
      return `<tr><td>${d}</td><td><b>${v.score}/5</b> ${"●".repeat(v.score)}${"○".repeat(5 - v.score)}</td><td>${esc(v.reason)}<div class="q">“${esc(v.quote)}”</div></td></tr>`;
    }).join("");
    const moments = (j.moments || []).map((m) => `<div class="m ${m.kind}"><b>${m.kind}</b>: ${esc(m.note)}<div class="q">“${esc(m.quote)}”</div></div>`).join("");
    return `<h2>${esc(r.project)} <small>${esc(r.day)} · ${esc(r.model || "")}</small></h2><p>${esc(j.summary)}</p><table>${dims}</table>${moments}`;
  }).join("<hr>") : `<p>No review stored yet. Run “Hindsight: Review today now”.</p>`;
  const note = data.is_today ? "" : `<p class="na">Nothing reviewed for ${esc(data.today)} yet; showing the latest review.</p>`;
  return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';">
  <style>body{font-family:var(--vscode-font-family);color:var(--vscode-foreground);padding:8px 16px}
  table{border-collapse:collapse;width:100%}td{padding:6px 8px;border-top:1px solid var(--vscode-panel-border);vertical-align:top}
  td:first-child{font-weight:600;white-space:nowrap}.q{opacity:.7;font-style:italic;font-size:.92em}.na{opacity:.6}
  small{opacity:.6;font-weight:400}.m{margin-top:8px;padding:6px 10px;border-left:3px solid #2b8a3e}.m.risk{border-left-color:#c92a2a}</style>
  </head><body><h1>Hindsight: today's review</h1>${note}${body}</body></html>`;
}

let panel, status;

async function showToday() {
  let data;
  try { data = await loadToday(); }
  catch (e) { vscode.window.showErrorMessage(`Hindsight: ${e.message}. Start \`hindsight serve\` or set hindsight.cliPath.`); return; }
  if (!panel) {
    panel = vscode.window.createWebviewPanel("hindsight", "Hindsight", vscode.ViewColumn.Beside, { enableScripts: false });
    panel.onDidDispose(() => (panel = undefined));
  }
  panel.webview.html = html(data);
  updateStatus(data);
}

function updateStatus(data) {
  const scores = (data.reviews || []).flatMap((r) => DIMS.map((d) => r.judgment.dimensions[d]?.score).filter((s) => s != null));
  const avg = scores.length ? (scores.reduce((a, b) => a + b, 0) / scores.length).toFixed(1) : "–";
  status.text = `$(eye) Hindsight ${avg}`;
  status.tooltip = data.is_today ? "Today's average score (click for details)" : "No review for today yet (click for latest)";
}

async function reviewNow() {
  const project = vscode.workspace.workspaceFolders?.[0]?.name;
  const args = ["review", "--json"].concat(project ? ["--project", project] : []);
  await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: "Hindsight: reviewing with the local model…" }, async () => {
    try { await runCli(args); } catch (e) { vscode.window.showErrorMessage(`Hindsight review failed: ${e.message.slice(0, 300)}`); return; }
  });
  await showToday();
}

function activate(context) {
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  status.command = "hindsight.showToday";
  status.text = "$(eye) Hindsight";
  status.show();
  context.subscriptions.push(
    status,
    vscode.commands.registerCommand("hindsight.showToday", showToday),
    vscode.commands.registerCommand("hindsight.reviewNow", reviewNow),
    vscode.commands.registerCommand("hindsight.openDashboard", () => vscode.env.openExternal(vscode.Uri.parse(cfg("serverUrl")))),
  );
  loadToday().then(updateStatus).catch(() => {});
}

function deactivate() {}

module.exports = { activate, deactivate };
