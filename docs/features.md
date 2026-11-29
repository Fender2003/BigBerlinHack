# Features

- [Daily review](#daily-review) · [How a day is judged](#how-a-day-is-judged)
- [VS Code extension](#vs-code-extension): today's panel, live nudges, automatic review, editor signals
- [Dashboard](#dashboard)
- [Agent rules](#agent-rules)
- [Weekly report](#weekly-report)
- [Ask your history](#ask-your-history) (Gradium + ClickHouse)
- [Insights](#insights) (ClickHouse)
- [2-step lock](#2-step-lock) (Vonage)

## Daily review

A review covers **one project on one day**: all Claude Code and Codex sessions whose working folder is that project,
split by local date. It contains:

- a **day score** 0-100 (the average of the scored areas × 20)
- up to five **area scores** 1-5, each with the principle it is judged on, a one-line reason and a **verbatim quote**
- a 2-3 sentence **summary** (what was built, its state, what needs attention)
- up to two **moments** (a strength or a risk, with a quote)
- the rule-based **findings** of the day (+ good / − to improve)

Run it with `hindsight review`, the ✨ button in VS Code, or let the automatic review do it at 18:30.

## How a day is judged

| Area | Principles | 1 means | 5 means |
|---|---|---|---|
| **Prompt craft** | Clear and direct · Give context · Acceptance criteria · Examples · Steer with reasons | the agent must guess | precise goals, constraints, context, examples |
| **Design** | Plan first · Modular design · Small changes · Own the architecture | fragile design accepted unquestioned | planned, reviewable steps, deliberate structure |
| **Debugging** | Reproduce first · Evidence first · Hypothesis-driven · Root cause | blind "fix it" loops | exact errors, hypotheses, root-cause fixes |
| **Verification** | Test-first · Give the agent a check to run · Own the output · Independent review · Finish green | no or hollow checks | tests that cover the change, green at the end |
| **Security** | No secrets · Least privilege · Validate untrusted input · Safe commands | secrets pasted, risky commands | threats considered, safe defaults |

Sources: Anthropic's Claude Code best practices and common workflows, *Claude Code in Action*, and Anthropic's prompt
engineering guide (links in `hindsight/schema.py`).

**Rules (measured, no model)** produce findings such as: test run passed/failed, last test run of the day failed,
N lines changed with no test run, risky command (`rm -rf`, force push, `reset --hard`, `curl | sh`, `--no-verify`,
`DROP TABLE`), secret pasted into a prompt, vague "fix it" prompts and fix loops, detailed prompt with acceptance
criteria, shared error output, asked for a plan / used plan mode, agent asked clarifying questions, one turn changed
400+ lines, a 200+ line change accepted with a bare "ok", repeated prompt, screenshot attached, correction with a
reason, CLAUDE.md / AGENTS.md updated, test written before code, independent review requested, and (opt-in) files the
agent changed that you never opened. They also decide which areas the day gives evidence for (**SCORE ONLY**).

**The model** reads the facts and the day summary, scores the allowed areas, names the principle, and quotes the
evidence. **Code then checks the contract**: scores on areas outside SCORE ONLY and scores whose quote is not found
word for word are dropped.

## VS Code extension

Click the eye icon in the activity bar to open **Hindsight: Today**.

- **Project picker**: your chosen projects (shared with the dashboard); defaults to the open folder.
- **Score card**: day score ring, project and day, a two-line summary (click to expand).
- **Areas**: compact bars; click an area to see the principle, reason and quote.
- **To improve / Going well**: the top findings, grouped with counts.
- **Toolbar**: ✨ review today with the local model · 📅 your week · ☑ agent rules · 📊 open dashboard · ⟳ refresh
  (re-reads stored reviews, no model).
- **Status bar**: today's day score.

**Settings** (bottom of the panel):

- **Live nudges** (on by default). The extension follows your Claude Code / Codex logs for the open folder as they are
  written and warns you in the moment: a 400-line edit in one turn, a 200-line change accepted with "ok", a third vague
  "fix it", a secret in a prompt, a risky command, 150 lines changed with no test run, a failing test, a repeated
  prompt. Each nudge names its principle, with **Why?** and **Mute 1h**. Offline, no model.
- **Auto review** (on, 18:30 by default, setting `hindsight.autoReviewTime`). Reviews today's work in the open
  project with the local model and shows the day score and what to focus on. If the model is not running it tells
  you how to start it.
- **Editor signals** (opt-in). Logs which files you open and for how long, which you edit by hand, and the editor's
  error count: paths and counts only, to `~/.hindsight/editor/`. Reviews then know whether you opened what the agent
  changed.

## Dashboard

`hindsight serve`, then http://127.0.0.1:8765 (local only; optional 2-step lock).

Left sidebar (collapses to icons); the Hindsight logo opens the [landing page](https://fender2003.github.io/Hindsight_docs/landing/), and there are links to these docs and the GitHub repository:

- **Overview**: pick a project; its score, *Why this score* (top mistakes and good habits from the rule findings, plus
  one tip), score over time, skills radar, a **performance calendar** (one square per day for the last year (GitHub-style), green
  for day scores ≥ 50, red below, colour strength = distance from 50; click a square to open that day), day reports (open in a side drawer, ← → keys), agent rules.
- **Insights**: *Ask your history* (typed or spoken), each area's average and direction, the per-area chart, recurring
  mistakes, days with tests, projects. ClickHouse queries, each with its SQL.
- **Model evals**: base vs fine-tuned (distil labs judge and our offline check); the SQL model in its own section.
- **Theme**: Auto / Light / Dark.

## In your coding agent (MCP & skills)

`hindsight mcp` is an MCP server for Claude Code, Codex, Cursor and other agents: `hindsight_check` (today's habits so
far, instant), `hindsight_today`, `hindsight_review`, `hindsight_ask`, `hindsight_rules`, `hindsight_principles`.
The VS Code panel's **Use in your agent** section shows whether it is set up (Claude Code, Codex, skills), sets it up
in one click, and links to these docs and the GitHub repo. Six skills in `skills/` tell the agent when to use them (check before finishing, review, ask, rules) and two encode the
habits themselves (*small-steps*, *debug-with-evidence*). Setup and details: [mcp-and-skills.md](mcp-and-skills.md).

## Agent rules

Hindsight turns your recurring mistakes in a project into short working agreements for the agent and, on your
confirmation, writes them into that project's `CLAUDE.md` (Claude Code) or `AGENTS.md` (Codex), the files the agent
reads at the start of every session. Examples:

- *Before saying a task is done, run `uv run pytest -q` and show me the result. Never finish with failing tests.*
- *Keep changes small: propose a short plan first, then change one or two files per step and stop for my review.*
- *Before running destructive commands (rm -rf, git push --force, ...), show the command and wait for my OK.*

The project's real test command is detected from your sessions. Rules go into a marked block
(`<!-- hindsight:rules:start -->` ... `end -->`) that is replaced on the next update; the rest of the file is never
touched. Use it from VS Code (☑), the dashboard card, or `hindsight rules --project NAME [--apply]`.
Rule definitions: `hindsight/agent_rules.py` (`RULES`).

## Weekly report

The last 7 days compared with the 7 before, for your chosen projects: week score and trend, prompts / lines / test
runs, a day-by-day chart, the five areas this week vs last, the top 3 things you are lacking (each with a fix) and the
riskiest moment quoted, the top habits and the best moment, projects of the week, best day, and one measurable goal.
Opens as a page in VS Code (📅) or `hindsight digest`. Offered once a week in VS Code.

## Ask your history

Dashboard → the round mic button or the Ask bar on the Insights tab (or `hindsight ask "..."`). Type, or click the mic and
speak: your words appear in the box **while you talk** (Gradium streaming speech-to-text, relayed by `hindsight serve`
so the key never reaches the browser); a short pause or a second click asks the question. A fine-tuned **Qwen3.5-0.8B** on this Mac (`127.0.0.1:8082`) writes one ClickHouse query; it runs
read-only over your history; you get a one-line answer (spoken by Gradium), a small result table and the SQL.

Examples: "which project did I break the most commands in?", "how many lines did I change in BigBerlinHack?",
"when did I last run a risky command?", "avg security per month", "days I changed code but ran no tests",
"which weekday do I score worst on?", "top 3 mistakes".

Safety: the query must be a single SELECT over `reviews` / `findings` (no writes, no other tables, no file/url
functions, no SETTINGS); ClickHouse runs it read-only with a 200-row, 5-second cap. If the model is off, or its query
is refused or fails, Ask falls back to fixed template queries, then to the rule-based coach.
Model and evaluation: [model.md](model.md#ask-your-history-the-sql-model).

## Insights

Dashboard → **Insights**, powered by an embedded ClickHouse (chDB): Ask your history, the five areas with weekly mini
charts, recurring mistakes, days with tests by month, and a projects table, each with its SQL. From the terminal:

```bash
hindsight sql "SELECT kind, count() AS times FROM findings WHERE positive = 0 GROUP BY kind ORDER BY times DESC LIMIT 5"
```

## 2-step lock

The dashboard shows your prompts and habits, so it can be locked: password, then a 6-digit code sent by SMS through
Vonage Verify, then a 12-hour session. `hindsight lock setup | on | off | status`. Details in
[integrations.md](integrations.md#vonage-verify).
