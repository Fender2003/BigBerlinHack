---
name: hindsight-ask
description: Answer questions about the developer's own AI-coding history (scores, habits, mistakes, tests, lines changed, projects, trends over weeks or months) with Hindsight's local SQL model over ClickHouse. Use when the user asks things like "which project did I break the most commands in", "is my security getting better", "how often did I run tests last week".
---

# Ask your history

1. Call the MCP tool `hindsight_ask` with the user's question in plain words. Keep one thing per question: one
   measure, optionally a project, a time range ("last week", "in October") or a ranking ("top 3").
2. Show the one-line answer and the table if there is one. Show the SQL only if the user asks how it was computed.
3. If the question combines two things (e.g. "score on days I pasted a secret"), split it into two simpler questions
   and combine the answers yourself.

Everything runs locally and read-only; nothing leaves the machine.
