# MCP server & skills

Hindsight can also live **inside your coding agent**. The MCP server lets Claude Code, Codex, Cursor or any MCP client
check how you are working, ask about your history and pull agent rules, all offline on your machine. The skills teach
the agent when to use those tools and how to work the way Hindsight rewards.

## MCP server

`hindsight mcp` speaks the [Model Context Protocol](https://modelcontextprotocol.io) over **stdio** (newline-delimited
JSON-RPC 2.0: `initialize`, `tools/list`, `tools/call`, `ping`). It is plain Python standard library
(`hindsight/mcp_server.py`), needs no network, and defaults the project to the folder the agent was started in.

### Tools

| Tool | What it returns | Speed | Model |
|---|---|---|---|
| `hindsight_check` | today's rule findings for this project so far: *Fix before you finish* (no tests, huge edit, failed test, pasted secret, risky command, vague / repeated prompts) and *Good so far* | instant | none |
| `hindsight_today` | the latest stored review: day score, the five areas with principle and quote, holding back / going well | instant | none |
| `hindsight_review` | reviews a project-day now and saves it (`day` optional, `YYYY-MM-DD`) | 20–40 s | local reviewer (`:8080`) |
| `hindsight_ask` | answers a question about your history: one-line answer, table, SQL | ~1 s | local SQL model (`:8082`), read-only |
| `hindsight_rules` | agent rules from the project's recurring mistakes, for `CLAUDE.md` / `AGENTS.md` | instant | none |
| `hindsight_principles` | the rubric: the principles per area | instant | none |

All tools take an optional `project` (default: the agent's working folder). Results are Markdown, which agents render
inline, and end with a link to the dashboard (`http://127.0.0.1:8765`) for the full visual report. That is the UI: the
agent shows the text, the dashboard shows the charts.

`hindsight_ask` uses its own ClickHouse copy (`~/.hindsight/mcp.chdb`) so it works while the dashboard is running.
Every Ask is logged to `logs/ask.jsonl` and shows up in `scripts/watch_local.sh`.

### Install

Easiest: in the VS Code panel open **Use in your agent** and click **Set up MCP & skills** (it shows ✓ for Claude
Code, Codex and the skills once done). Or from a terminal:

```bash
scripts/install_mcp.sh --print    # show the exact commands / config for this checkout, change nothing
scripts/install_mcp.sh            # register with Claude Code (user scope) and Codex
```

Or by hand (use the absolute path of your checkout):

```bash
claude mcp add --scope user hindsight -- /path/to/BigBerlinHack/.venv/bin/hindsight mcp
```

```toml
# ~/.codex/config.toml
[mcp_servers.hindsight]
command = "/path/to/BigBerlinHack/.venv/bin/hindsight"
args = ["mcp"]
```

```json
{"mcpServers": {"hindsight": {"command": "/path/to/BigBerlinHack/.venv/bin/hindsight", "args": ["mcp"]}}}
```

Then in Claude Code: `/mcp` should list **hindsight** with six tools. Try: *"run hindsight_check before we finish"*.

### Try it without an agent

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"hindsight_check","arguments":{}}}' \
  | .venv/bin/hindsight mcp
```

## Skills

Six [Agent Skills](https://docs.claude.com/en/docs/claude-code/skills) in `skills/` (one folder each with a
`SKILL.md`: a name, a description that tells the agent when to use it, and the steps). Four use the MCP tools; two are
pure working habits and need nothing installed.

| Skill | Use when | Uses |
|---|---|---|
| `hindsight-check` | about to say a task is done, "ship it", "wrap up" | `hindsight_check`; then tests, changed files, what's left |
| `hindsight-review` | "how did I do today", "my score" | `hindsight_today`, `hindsight_review` |
| `hindsight-ask` | questions about your own history | `hindsight_ask` |
| `hindsight-rules` | "update CLAUDE.md from my mistakes" | `hindsight_rules`, then `hindsight rules --apply` on your OK |
| `small-steps` | any non-trivial change: plan first, one or two files per step, run the check, finish green | nothing (habits) |
| `debug-with-evidence` | bugs, failing tests, "it's broken": reproduce, evidence, one hypothesis at a time, root cause, prove it | nothing (habits) |

The habit skills encode the same principles the reviewer scores (*Plan first*, *Small changes*, *Give the agent a
check to run*, *Finish green*, *Reproduce first*, *Evidence first*, *Root cause*), so following them improves your
day score.

### Install

```bash
scripts/install_skills.sh                   # user-wide: ~/.claude/skills (all projects)
scripts/install_skills.sh --project ~/myapp # one project: ~/myapp/.claude/skills (commit to share with your team)
scripts/install_skills.sh --codex           # also ~/.codex/skills
```

Re-running updates them. `tests/test_core.py::test_skills_are_valid` checks every skill's frontmatter.

## How the pieces fit

```
your agent ──MCP stdio──► hindsight mcp ─┬─ hindsight_check / today / rules / principles  (rules + store, no model)
   ▲                                     ├─ hindsight_review ──► reviewer 4B/2B  127.0.0.1:8080
   │ skills say when to call             └─ hindsight_ask    ──► SQL model 0.8B 127.0.0.1:8082 ─► ClickHouse (read-only)
   └─ dashboard link in every answer ──► http://127.0.0.1:8765
```
