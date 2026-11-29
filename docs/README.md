# Hindsight documentation

Hindsight is a private, offline coach for developers who work with AI coding agents. It reviews your Claude Code and
Codex sessions with a small fine-tuned model that runs on your own machine.

Online version: **https://fender2003.github.io/Hindsight_docs/**

## Start here

| | |
|---|---|
| [Getting started](getting-started.md) | install, get the models, your first review, the dashboard and VS Code, going offline |
| [Features](features.md) | everything Hindsight does and how to use it |
| [MCP server & skills](mcp-and-skills.md) | use Hindsight inside Claude Code, Codex or Cursor; the six skills |
| [How reviews are judged](features.md#how-a-day-is-judged) | the five areas, the principles, day score |

## Reference

| | |
|---|---|
| [Architecture](architecture.md) | data flow, components, the evidence packet, the contract check, Ask, storage |
| [Engineering deep dive](internals.md) | every rule and threshold, scoring, both models' training, local serving, the SQL guard, voice, login, security |
| [Model & evaluation](model.md) | the training pipeline with distil labs, local inference, how we measure quality, results |
| [CLI reference](cli.md) | every `hindsight` command |
| [HTTP API](api.md) | the local dashboard server's endpoints |
| [Configuration](configuration.md) | `.env` variables, VS Code settings, files and folders |
| [Integrations](integrations.md) | every external API, framework and tool: distil labs, Gradium, ClickHouse, Vonage, Aikido, Nebius, MLX |
| [Security & privacy](../SECURITY.md) | what stays local, what is sent where, hardening |
| [FAQ & troubleshooting](faq.md) | common questions and fixes |

## Principles

- **Local first.** Reviews, dashboard, analytics and the VS Code extension work with the network off. Online features
  (voice, SMS login, training) are opt-in and only ever receive redacted text.
- **Evidence, not vibes.** Every score cites a quote copied from your session; code drops any score whose quote is not
  really there.
- **Facts are measured, judgement is learned.** Test results, risky commands and pasted secrets are detected by rules;
  the model judges quality and explains it, without contradicting the facts.
