"""Build the GitHub Pages docs site (https://fender2003.github.io/Hindsight_docs/) from docs/*.md.

    uv run --with markdown==3.7 python scripts/build_docs_site.py OUT_DIR

Static HTML only (no Jekyll, no JavaScript framework): one page per Markdown file, a sidebar, light/dark from the
system setting. Links between .md files become links between .html pages; links to repo files go to GitHub.
"""
from __future__ import annotations

import html
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Fender2003/BigBerlinHack"
SITE = "https://fender2003.github.io/Hindsight_docs/"

# (source, output, sidebar title)
PAGES = [
    ("docs/README.md", "index.html", "Overview"),
    ("docs/getting-started.md", "getting-started.html", "Getting started"),
    ("docs/features.md", "features.html", "Features"),
    ("docs/mcp-and-skills.md", "mcp-and-skills.html", "MCP server & skills"),
    ("docs/architecture.md", "architecture.html", "Architecture"),
    ("docs/internals.md", "internals.html", "Engineering deep dive"),
    ("docs/model.md", "model.html", "Model & evaluation"),
    ("docs/integrations.md", "integrations.html", "Integrations"),
    ("docs/cli.md", "cli.html", "CLI reference"),
    ("docs/api.md", "api.html", "HTTP API"),
    ("docs/configuration.md", "configuration.html", "Configuration"),
    ("SECURITY.md", "security.html", "Security & privacy"),
    ("docs/faq.md", "faq.html", "FAQ"),
    ("distil/RUNS.md", "runs.html", "Training runs"),
    ("DEMO.md", "demo.html", "Demo script"),
]
OUT_OF = {src: out for src, out, _ in PAGES}

CSS = """
:root { --bg: #fdfaf6; --panel: #fff; --soft: #f5efe8; --ink: #2d2a27; --muted: #7a726a; --line: #efe6dc;
  --accent: #c8784a; --accent-soft: #fbeee4; --code: #f6f0e9; color-scheme: light; }
@media (prefers-color-scheme: dark) { :root { --bg: #161719; --panel: #1c1d20; --soft: #1f2023; --ink: #e6e6e8;
  --muted: #9c9ea5; --line: #2a2b2f; --accent: #d9a27c; --accent-soft: #2e2621; --code: #222326; color-scheme: dark; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.65 -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif; -webkit-font-smoothing: antialiased; }
.side { position: fixed; inset: 0 auto 0 0; width: 250px; padding: 22px 14px; border-right: 1px solid var(--line); background: var(--panel); overflow-y: auto; }
.brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 18px; padding: 0 8px 18px; color: var(--ink); text-decoration: none; }
.logo { width: 30px; height: 30px; border-radius: 8px; background: var(--accent-soft); display: grid; place-items: center; }
.side nav a { display: block; padding: 7px 10px; border-radius: 6px; color: var(--muted); text-decoration: none; font-size: 14px; font-weight: 500; }
.side nav a:hover { background: var(--soft); color: var(--ink); }
.side nav a.on { background: var(--accent-soft); color: var(--accent); }
.side .ext { margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--line); }
main { margin-left: 250px; padding: 48px 48px 96px; }
article { max-width: 860px; margin: 0 auto; }
h1 { font-size: 40px; letter-spacing: -.03em; line-height: 1.1; margin: 0 0 18px; }
h2 { font-size: 25px; letter-spacing: -.02em; margin: 44px 0 12px; padding-top: 6px; }
h3 { font-size: 19px; margin: 30px 0 8px; }
a { color: var(--accent); }
p, li { color: var(--ink); }
code { font: 13.5px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; background: var(--code); padding: 1px 5px; border-radius: 4px; }
pre { background: var(--code); padding: 16px 18px; border-radius: 12px; overflow-x: auto; }
pre code { background: none; padding: 0; font-size: 13px; }
table { border-collapse: collapse; width: 100%; margin: 14px 0 22px; font-size: 14.5px; display: block; overflow-x: auto; }
th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 600; font-size: 13px; }
blockquote { margin: 16px 0; padding: 10px 16px; background: var(--soft); border-radius: 10px; }
.foot { margin-top: 64px; padding-top: 18px; border-top: 1px solid var(--line); color: var(--muted); font-size: 13px; }
.menu { display: none; }
@media (max-width: 860px) { .side { position: static; width: auto; border-right: 0; border-bottom: 1px solid var(--line); }
  main { margin-left: 0; padding: 28px 18px 64px; } h1 { font-size: 32px; } }
"""

LOGO = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" style="color:var(--accent)"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/>'
        '<circle cx="12" cy="12" r="3"/></svg>')


def fix_links(md_text: str, src: str) -> str:
    """Rewrite relative links: other docs -> their .html page, anything else in the repo -> GitHub."""
    base = Path(src).parent

    def repl(m: re.Match) -> str:
        text, target = m.group(1), m.group(2)
        if re.match(r"^[a-z]+:|^#", target):
            return m.group(0)
        path, _, anchor = target.partition("#")
        resolved = str((base / path).resolve().relative_to(ROOT)) if path else src
        if resolved in OUT_OF:
            return f"[{text}]({OUT_OF[resolved]}{'#' + anchor if anchor else ''})"
        kind = "tree" if (ROOT / resolved).is_dir() else "blob"
        return f"[{text}]({REPO}/{kind}/main/{resolved}{'#' + anchor if anchor else ''})"

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", repl, md_text)


def page(title: str, body: str, current: str) -> str:
    nav = "".join(f'<a href="{out}" class="{"on" if out == current else ""}">{html.escape(t)}</a>' for _, out, t in PAGES)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · Hindsight docs</title><meta name="description" content="Hindsight: a private, offline coach for how you work with AI coding agents.">
<style>{CSS}</style></head><body>
<aside class="side"><a class="brand" href="index.html"><span class="logo">{LOGO}</span>Hindsight</a>
<nav>{nav}<div class="ext"><a href="landing/">The story (animated) ↗</a><a href="{REPO}">GitHub repository ↗</a></div></nav></aside>
<main><article>{body}
<div class="foot">Hindsight · Big Berlin Hack 2026 · distil labs <i>Going Offline</i> track · <a href="{REPO}">source on GitHub</a></div>
</article></main></body></html>"""


def main(out_dir: str) -> None:
    out = Path(out_dir)
    for p in out.iterdir() if out.exists() else []:
        if p.name not in (".git", "CNAME"):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    for src, dst, title in PAGES:
        text = fix_links((ROOT / src).read_text(encoding="utf-8"), src)
        body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"],
                                 extension_configs={"toc": {"permalink": False}})
        (out / dst).write_text(page(title, body, dst), encoding="utf-8")
    # the animated landing page lives next to the docs: SITE + "landing/"
    if (ROOT / "landing").is_dir():
        shutil.copytree(ROOT / "landing", out / "landing", dirs_exist_ok=True)
    (out / ".nojekyll").write_text("")
    (out / "README.md").write_text(f"# Hindsight docs\n\nPublished at {SITE}. Generated from "
                                   f"[{REPO}]({REPO}) by `scripts/build_docs_site.py`; edit the Markdown there.\n")
    print(f"built {len(PAGES)} pages into {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
