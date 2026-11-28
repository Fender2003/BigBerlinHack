// Weekly digest as a visual report (VS Code webview). Data from `hindsight digest --json`; no network, no model.
const crypto = require("crypto");

const LABEL = { prompt_craft: "Prompt craft", design: "Design", debugging: "Debugging", verification: "Verification", security: "Security" };
const DIMS = Object.keys(LABEL);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dayName = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short" });
const longDay = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });
const col = (s) => (s == null ? "var(--track)" : s >= 75 ? "var(--good)" : s >= 55 ? "var(--orange)" : "var(--bad)");

function weekChart(daily) {
  const W = 560, H = 150, bw = 46, gap = (W - 7 * bw) / 8;
  let g = "";
  daily.forEach((d, i) => {
    const x = gap + i * (bw + gap), h = d.score == null ? 4 : Math.max(6, (d.score / 100) * (H - 40));
    g += `<rect x="${x}" y="${H - 22 - h}" width="${bw}" height="${h}" rx="8" fill="${col(d.score)}" opacity="${d.score == null ? 0.5 : 0.9}"><title>${esc(longDay(d.day))}: ${d.score ?? "no AI coding"}</title></rect>`;
    if (d.score != null) g += `<text x="${x + bw / 2}" y="${H - 28 - h}" text-anchor="middle" class="v">${d.score}</text>`;
    g += `<text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle" class="l">${esc(dayName(d.day))}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${g}</svg>`;
}

function areaRows(d) {
  return DIMS.map((k) => {
    const now = d.dims[k], before = d.dims_last[k];
    if (now == null) return `<div class="area na"><span>${LABEL[k]}</span><span class="track"></span><b>–</b><em></em></div>`;
    const delta = before == null ? null : now - before;
    const arrow = delta == null ? "" : delta > 0.05 ? `<em class="up">▲ ${delta.toFixed(1)}</em>` : delta < -0.05 ? `<em class="down">▼ ${Math.abs(delta).toFixed(1)}</em>` : `<em>•</em>`;
    return `<div class="area"><span>${LABEL[k]}</span><span class="track">${before != null ? `<i class="ghost" style="width:${before * 20}%"></i>` : ""}<i style="width:${now * 20}%;background:${col(now * 20)}"></i></span><b>${now.toFixed(1)}</b>${arrow}</div>`;
  }).join("");
}

function render(d) {
  const nonce = crypto.randomBytes(16).toString("hex");
  if (d.empty) return `<!doctype html><html><body style="font-family:var(--vscode-font-family);padding:24px">${esc(d.headline)}</body></html>`;
  const t = d.testing, st = d.stats || {}, m = d.moments || {};
  const trend = d.score_last == null ? "" : d.trend === "up" ? `<span class="pill up">▲ ${d.score - d.score_last} vs last week</span>` : d.trend === "down" ? `<span class="pill down">▼ ${d.score_last - d.score} vs last week</span>` : `<span class="pill">about the same as last week</span>`;
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>
:root { --accent: #c8784a; --good: #6a9a7e; --orange: #c9a06c; --bad: #c27e78; --soft: rgba(200,120,74,.12); --track: var(--vscode-editorWidget-border, rgba(128,128,128,.2)); }
body.vscode-dark, body.vscode-high-contrast { --accent: #d9a27c; --good: #8fbf9f; --bad: #d49a94; --soft: rgba(217,162,124,.14); }
body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); margin: 0; padding: 32px 40px 60px; max-width: 980px; }
h1 { font-size: 28px; margin: 0 0 4px; font-weight: 650; letter-spacing: -.01em; } .sub { opacity: .65; margin-bottom: 24px; }
.hero { display: grid; grid-template-columns: auto 1fr; gap: 28px; align-items: center; padding: 26px 28px; border-radius: 18px; background: linear-gradient(135deg, var(--soft), transparent 75%); border: 1px solid var(--track); margin-bottom: 22px; }
.big { font-size: 64px; font-weight: 650; line-height: 1; letter-spacing: -.03em; } .big small { font-size: 16px; opacity: .6; font-weight: 500; }
.pill { display: inline-block; padding: 3px 10px; border-radius: 99px; font-size: 12px; font-weight: 600; background: var(--track); margin-top: 8px; }
.pill.up { background: rgba(106,154,126,.18); color: var(--good); } .pill.down { background: rgba(194,126,120,.18); color: var(--bad); }
.headline { font-size: 17px; line-height: 1.5; } .stats { display: flex; gap: 22px; flex-wrap: wrap; margin-top: 12px; opacity: .8; font-size: 13px; } .stats b { font-size: 16px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 18px; } @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
.card { border: 1px solid var(--track); border-radius: 16px; padding: 20px 22px; }
h2 { font-size: 11px; letter-spacing: .1em; text-transform: uppercase; opacity: .6; margin: 0 0 14px; font-weight: 600; }
svg text.v { fill: var(--vscode-foreground); font-size: 12px; font-weight: 600; } svg text.l { fill: var(--vscode-foreground); opacity: .6; font-size: 11px; }
.area { display: grid; grid-template-columns: 110px 1fr 34px 58px; gap: 10px; align-items: center; padding: 7px 0; } .area.na { opacity: .45; }
.track { height: 8px; background: var(--track); border-radius: 99px; position: relative; overflow: hidden; }
.track i { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 99px; } .track i.ghost { background: var(--vscode-foreground); opacity: .18; }
.area b { text-align: right; } .area em { font-style: normal; font-size: 12px; opacity: .7; } em.up { color: var(--good); opacity: 1; } em.down { color: var(--bad); opacity: 1; }
.row { display: grid; grid-template-columns: 26px 1fr auto; gap: 10px; padding: 11px 0; border-top: 1px solid var(--track); } .row:first-of-type { border-top: 0; }
.rank { width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font-size: 12px; font-weight: 700; background: var(--soft); color: var(--accent); }
.fix { opacity: .7; font-size: 12.5px; margin-top: 3px; } .times { opacity: .7; font-size: 12px; white-space: nowrap; }
.quote { border-left: 3px solid var(--accent); padding: 4px 0 4px 12px; margin: 8px 0 4px; font-style: italic; opacity: .85; }
.meta { font-size: 12px; opacity: .6; }
.goal { padding: 22px 24px; border-radius: 16px; background: var(--soft); border: 1px solid var(--accent); }
.goal .t { font-size: 18px; font-weight: 600; margin: 6px 0; } .bar2 { height: 8px; border-radius: 99px; background: var(--track); overflow: hidden; margin-top: 10px; } .bar2 i { display: block; height: 100%; background: var(--accent); }
.proj { display: flex; justify-content: space-between; padding: 8px 0; border-top: 1px solid var(--track); } .proj:first-of-type { border-top: 0; }
</style></head><body>
<h1>Your week with AI agents</h1>
<div class="sub">${esc(longDay(d.from))} – ${esc(longDay(d.to))} · ${d.days} active day${d.days === 1 ? "" : "s"} · ${d.projects.map(esc).join(", ")}</div>
<div class="hero"><div><div class="big">${d.score ?? "–"}<small> /100</small></div>${trend}</div>
  <div><div class="headline">${esc(d.headline)}</div>
  <div class="stats"><span><b>${st.prompts ?? 0}</b> prompts</span><span><b>${st.lines ?? 0}</b> lines changed</span><span><b>${st.test_runs ?? 0}</b> test runs</span><span><b>${t.tested}/${t.coding}</b> coding days tested</span></div></div></div>
<div class="grid">
  <div class="card"><h2>Day by day</h2>${weekChart(d.daily || [])}</div>
  <div class="card"><h2>Your five areas · this week vs last</h2>${areaRows(d)}</div>
</div>
<div class="grid">
  <div class="card"><h2>Where you are lacking</h2>${(d.mistakes_top || []).map((x, i) => `<div class="row"><span class="rank">${i + 1}</span><div><div>${esc(x.label)}</div>${x.fix ? `<div class="fix">→ ${esc(x.fix)}</div>` : ""}</div><span class="times">${x.times}×</span></div>`).join("") || `<div class="meta">No recurring mistakes this week.</div>`}
    ${m.risk ? `<div class="quote">“${esc(m.risk.quote)}”</div><div class="meta">${esc(m.risk.note)} · ${esc(m.risk.project)}, ${esc(dayName(m.risk.day))}</div>` : ""}</div>
  <div class="card"><h2>Where you did well</h2>${(d.strengths_top || []).map((x, i) => `<div class="row"><span class="rank">${i + 1}</span><div>${esc(x.label)}</div><span class="times">${x.times}×</span></div>`).join("")}
    ${d.improved ? `<div class="row"><span class="rank">▲</span><div>${LABEL[d.improved]} improved ${d.dims_last[d.improved].toFixed(1)} → ${d.dims[d.improved].toFixed(1)}</div><span></span></div>` : ""}
    ${m.strength ? `<div class="quote">“${esc(m.strength.quote)}”</div><div class="meta">${esc(m.strength.note)} · ${esc(m.strength.project)}, ${esc(dayName(m.strength.day))}</div>` : ""}</div>
</div>
<div class="grid">
  <div class="card"><h2>Projects this week</h2>${(d.projects_week || []).map((p) => `<div class="proj"><span>${esc(p.project)}</span><span><b style="color:${col(p.score)}">${p.score}</b> <span class="meta">· ${p.days} day${p.days === 1 ? "" : "s"}</span></span></div>`).join("")}
    <div class="meta" style="margin-top:10px">Best day: ${esc(longDay(d.best_day.day))} on ${esc(d.best_day.project)} (${d.best_day.score})</div></div>
  ${d.goal ? `<div class="goal"><h2>Goal for next week</h2><div class="t">${esc(d.goal.text)}</div><div class="meta">${esc(d.goal.baseline)}</div>
    ${t.coding && /test/i.test(d.goal.text) ? `<div class="bar2"><i style="width:${Math.round((t.tested / t.coding) * 100)}%"></i></div>` : ""}</div>` : ""}
</div>
<div class="meta">Generated on this Mac from your stored reviews · no model, no network</div>
</body></html>`;
}

module.exports = { render };
