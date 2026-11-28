// Editor signals (opt-in: setting hindsight.trackEditor). Records only file paths, durations, counts:
// which files you looked at, how long, what you edited by hand, and how many errors the editor showed.
// Written locally to ~/.hindsight/editor/YYYY-MM-DD.jsonl (mode 600); hindsight/editor.py joins it with agent edits.
const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");

const DIR = path.join(os.homedir(), ".hindsight", "editor");

function write(rec) {
  try {
    fs.mkdirSync(DIR, { recursive: true, mode: 0o700 });
    const d = new Date(), day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    fs.appendFileSync(path.join(DIR, day + ".jsonl"), JSON.stringify({ ts: d.toISOString(), ...rec }) + "\n", { mode: 0o600 });
  } catch (e) { console.error("hindsight editor log", e); }
}

function startEditorSignals(context, cfg) {
  let subs = [], current = null, edits = new Map(), lastDiag = "", flushTimer;
  const ws = () => vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  const inWs = (doc) => doc && doc.uri.scheme === "file" && ws() && doc.uri.fsPath.startsWith(ws() + path.sep);
  const rel = (doc) => path.relative(ws(), doc.uri.fsPath);
  const leave = () => {
    if (current && Date.now() - current.since >= 2000) write({ type: "view", ws: ws(), file: current.file, seconds: Math.round((Date.now() - current.since) / 1000) });
    current = null;
  };
  const focus = (ed) => { leave(); if (ed && inWs(ed.document) && vscode.window.state.focused) current = { file: rel(ed.document), since: Date.now() }; };
  const flush = () => {
    for (const [file, lines] of edits) write({ type: "human_edit", ws: ws(), file, lines });
    edits = new Map();
    const all = vscode.languages.getDiagnostics().filter(([u]) => ws() && u.fsPath.startsWith(ws() + path.sep));
    const errors = all.reduce((a, [, ds]) => a + ds.filter((x) => x.severity === vscode.DiagnosticSeverity.Error).length, 0);
    const warnings = all.reduce((a, [, ds]) => a + ds.filter((x) => x.severity === vscode.DiagnosticSeverity.Warning).length, 0);
    const key = `${errors}/${warnings}`;
    if (key !== lastDiag && ws()) { write({ type: "diagnostics", ws: ws(), errors, warnings }); lastDiag = key; }
  };
  const start = () => {
    stop();
    if (!cfg("trackEditor")) return;
    subs = [
      vscode.window.onDidChangeActiveTextEditor(focus),
      vscode.window.onDidChangeWindowState((s) => (s.focused ? focus(vscode.window.activeTextEditor) : leave())),
      // Typing makes the document dirty; an agent writing the file on disk does not. So dirty changes = your hand edits.
      vscode.workspace.onDidChangeTextDocument((e) => {
        if (!inWs(e.document) || !e.document.isDirty || !e.contentChanges.length) return;
        const n = e.contentChanges.reduce((a, c) => a + Math.max(1, c.text.split("\n").length - 1, c.range.end.line - c.range.start.line), 0);
        edits.set(rel(e.document), (edits.get(rel(e.document)) || 0) + n);
      }),
    ];
    focus(vscode.window.activeTextEditor);
    flushTimer = setInterval(flush, 30000);
  };
  const stop = () => { leave(); if (flushTimer) { clearInterval(flushTimer); flush(); } flushTimer = undefined; subs.forEach((d) => d.dispose()); subs = []; };
  start();
  context.subscriptions.push(
    { dispose: stop },
    vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration("hindsight.trackEditor")) start(); }),
    vscode.commands.registerCommand("hindsight.toggleEditor", async () => {
      await vscode.workspace.getConfiguration("hindsight").update("trackEditor", !cfg("trackEditor"), vscode.ConfigurationTarget.Global);
      vscode.window.showInformationMessage(cfg("trackEditor")
        ? "Hindsight editor signals on: files you open, time spent, hand edits and error counts are logged locally (no file contents)."
        : "Hindsight editor signals off.");
    }),
  );
}

module.exports = { startEditorSignals };
