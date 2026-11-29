# Security

Hindsight reads private data (your AI coding sessions), so it is built to keep that data on your machine.

## Design

- **Local only.** `hindsight serve` binds to `127.0.0.1`, refuses any other `Host` header (DNS-rebinding guard),
  rejects non-GET methods except the same-origin voice endpoint, and sends a strict Content-Security-Policy
  (per-request script nonce, `default-src 'none'`, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`.
- **Redaction before anything leaves the parser.** API keys, tokens, JWTs, private keys, `*_API_KEY=` style
  assignments, emails and your home path are masked (`hindsight/redact.py`) before a packet is built.
- **The model cannot invent evidence.** Every score must carry a quote found verbatim in the packet, otherwise the
  score is dropped (`hindsight/schema.py`).
- **No shell interpolation.** Subprocesses (VS Code extension) use `execFile` with argument lists; the extension only
  talks to `127.0.0.1` and its webview has a CSP with a per-render nonce.
- **Pinned supply chain.** `requirements.txt` / `requirements-local.txt` pin every dependency; Hugging Face base models
  are loaded at pinned commit SHAs (`scripts/merge_adapter.py`).
- **Secrets stay out of git.** `.env` and all generated data (`data/**`, `runs/`, `models/`) are git-ignored.

- **Optional 2-step login.** `hindsight lock setup` puts the dashboard behind a password (scrypt) plus an SMS code from
  Vonage Verify; sessions are random 256-bit tokens (only their SHA-256 is kept, in `data/sessions.json`, mode 600, so a restart keeps you logged in), `HttpOnly; SameSite=Strict`, 12 h.

## Optional online features

Teacher labelling (Nebius), voice (Gradium) and the 2-step lock (Vonage) are opt-in, use keys from `.env`, and only ever receive redacted text.

## Keys and secrets

- API keys live only in `.env` (git-ignored, mode 600; Hindsight warns at start-up if other users can read it).
  `.env.example` holds names only. The dashboard and the VS Code extension never receive a key: voice runs through
  `hindsight serve`, which adds Gradium's key server-side.
- Redaction (`hindsight/redact.py`) masks keys, `KEY=value` assignments, emails and the home path before any session
  text is shown to a model or exported.
- Login: only SHA-256 hashes of session tokens and a scrypt password hash are stored (`data/sessions.json`,
  `data/auth.json`, mode 600, git-ignored).
- Last audit (29 Nov 2026): the real values in `.env` and the login phone number appear nowhere in the git history of
  this repo or the docs-site repo, in tracked files, in the packaged VS Code extension, in the model release or in
  local logs; the public test days (`data/samples/`) contain no personal data; all servers listen on 127.0.0.1 only.

## Checks we run

```bash
uvx semgrep scan --config p/python --config p/javascript --config p/secrets --config p/security-audit --metrics=off .
uvx bandit -r hindsight scripts
uvx pip-audit -r requirements.txt -r requirements-local.txt
```

All three report zero issues (the VS Code extension has no npm dependencies).

## Reporting

Open a private security advisory on the GitHub repository.
