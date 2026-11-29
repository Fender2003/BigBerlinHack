---
name: hindsight-review
description: Show the developer how they did today with AI coding agents in this project, using Hindsight's local review (day score 0-100, five areas with the principle and a quote, what held the score back and what went well). Use when the user asks "how did I do", "review my day", "my score", or wants feedback on their prompting.
---

# Hindsight review

1. Call the MCP tool `hindsight_today` to show the latest stored review for this project.
2. If there is no review for today, or the user asks for a fresh one, call `hindsight_review` (20-40 s, uses the
   local fine-tuned model; it must be running: `hindsight model 4b`). Tell the user it takes a moment.
3. Present it briefly: the day score, the lowest-scoring area with its principle and quote, the top item under
   *Holding it back*, and one concrete thing to do differently tomorrow.
4. Do not argue with the scores; they are grounded in quotes from the session. Offer `hindsight_rules` if the same
   mistake keeps coming back.

Dashboard with the full report: http://127.0.0.1:8765
