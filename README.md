# DLP Advisor — Local AI-Powered Data Loss Prevention for Generative-AI Prompts

> A local, privacy-first **Data Loss Prevention (DLP)** assistant that inspects the
> text you type into public AI chatbots (ChatGPT, Claude, Gemini) **before it
> leaves your machine** — highlighting sensitive data and offering
> format-preserving synthetic replacements. QuillBot-style, advisory by design:
> it advises and rewrites, it never silently blocks you.

<p align="center">
  <img src="docs/architecture.png" alt="DLP Advisor — global architecture" width="900">
</p>

---

## Why this project

People paste sensitive content into public AI assistants every day: internal
source code, API keys, customer emails, financial figures, personal data. Once
sent, the organisation loses control over it.

**DLP Advisor does not forbid AI usage — it secures it.** A browser extension
intercepts the prompt as you type, a local service analyses it with a hybrid
rule + AI pipeline, and a floating card shows what is sensitive and proposes a
safe, format-preserving rewrite — all on `127.0.0.1`, before anything is sent.

## Key features

- **Real-time, in-page advisory** — a floating findings card appears next to the
  prompt box on ChatGPT / Claude / Gemini, with inline highlights and
  click-to-regenerate synthetic values. Never blocks the send button.
- **Hybrid detection** — fast deterministic regex/heuristics **plus** an optional
  semantic AI layer for names, internal codenames, locations and context PII.
- **Pluggable AI backend with graceful degradation** — priority chain
  **OpenRouter → Ollama → spaCy → none**. If no AI is available the service stays
  up in `DEGRADED` mode and the regex layer keeps working.
- **Format-preserving sanitisation** — replacements keep the shape of the
  original (a fake but Luhn-valid card, a plausible name, a structurally valid
  IBAN) so the prompt stays useful.
- **Privacy-respecting audit log** — append-only JSONL storing categories,
  decisions and hashes, **never the raw prompt text**.
- **Token-authenticated local API** — every non-public route requires a shared
  `x-dlp-extension-token` header; CORS is scoped to the extension.

## Architecture

The system is split into a browser front-end and a local back-end:

```
Browser (Chrome MV3 extension)          Local service (FastAPI @ 127.0.0.1:8000)
─────────────────────────────           ─────────────────────────────────────────
content scripts                         API gateway (auth token + CORS)
  dom_adapter / interceptor               /health  /analyze  /replace  /reformulate
  live_analyzer / highlight_overlay              │
  findings_card                                  ▼
background service_worker  ──POST──▶      orchestrator
popup (detection history)                  ├─ rule detectors: pii · secrets · finance · code
                                           ├─ AI detector: OpenRouter | Ollama | spaCy
                                           ├─ policy engine  (risk score → decision)
                                           ├─ sanitizer + synthetic generators
                                           └─ audit logger  → audit.log.jsonl (append-only)
                                                   │
                                                   ▼  (optional, only if OpenRouter chosen)
                                           OpenRouter LLM API
```

**Detection layers**

| Layer              | Type   | Catches                                                        | Needs AI? |
| ------------------ | ------ | ------------------------------------------------------------- | --------- |
| `regex.pii`        | rule   | emails, French phones, IBAN, NIR                              | no        |
| `regex.secrets`    | rule   | AWS keys, JWT, GitHub/Stripe/Slack tokens, PEM blocks         | no        |
| `regex.finance`    | rule   | Luhn-valid credit cards, SIRET, TVA                           | no        |
| `heuristic.code`   | rule   | private IPs, internal hostnames, connection strings           | no        |
| `ai.llm.*`         | AI     | any semantically sensitive span — names, codenames, locations, context PII | yes |
| `ai.spacy_ner`     | AI     | PERSON, GPE, LOC, ORG, MONEY (fixed NER labels)               | yes       |

**Decision model** — the policy engine scores findings by severity × confidence
and emits `ALLOW`, `SANITIZE_AND_ALLOW`, or `BLOCK`. The extension treats the
decision as *advisory*: it surfaces the recommendation but the user always
stays in control.

## Repository layout

```
dlp-advisor/
├── extension/              Chrome MV3 extension (vanilla JS, no build step)
│   └── src/
│       ├── background/     service worker
│       ├── content/        in-page scripts: interceptor, live analyzer, findings card
│       ├── popup/          detection-history popup UI
│       └── shared/         contracts, event bus, history store
├── local_service/          FastAPI DLP service (Python)
│   ├── app/
│   │   ├── api/            routes + token-auth middleware
│   │   ├── core/           orchestrator, policy engine, sanitizer
│   │   ├── detectors/      rules/ (regex) + ai/ (LLM & NER adapters)
│   │   ├── generators/     format-preserving synthetic value generators
│   │   ├── audit/          append-only JSONL logger
│   │   └── models/         Pydantic data contracts
│   ├── tests/             pytest suite (offline, no network)
│   ├── requirements.txt
│   └── .env.example
└── docs/
    ├── architecture.png
    └── STUDENT_LAB.md      full end-to-end walkthrough
```

## Quick start

### 1. Run the local service

```bash
cd local_service
python3 -m pip install -r requirements.txt
cp .env.example .env          # then fill in OPENROUTER_API_KEY if you want the cloud LLM

# regex-only mode (no AI key needed) — service comes up DEGRADED but functional
DLP_EXTENSION_TOKEN=dev-local-token \
  python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check it is alive:

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

### 2. Enable the semantic AI layer (optional)

Pick the backend that matches your threat model:

- **OpenRouter** (cloud, zero install) — set `OPENROUTER_API_KEY=sk-or-v1-...` in `.env`.
  Strongest models; note prompt text transits `openrouter.ai` before masking.
- **Ollama** (fully local, zero cloud egress) — `ollama pull llama3.2:3b`, then
  start the service with `DLP_AI_BACKEND=ollama`.
- **spaCy** (lightest, local, fixed labels) — `pip install spacy && python -m spacy download en_core_web_sm`.

See [`docs/STUDENT_LAB.md`](docs/STUDENT_LAB.md) for the full walkthrough of each path.

### 3. Load the Chrome extension

1. Open `chrome://extensions`, enable **Developer mode**.
2. **Load unpacked** → select the `extension/` folder.
3. Click the icon, paste `dev-local-token` into the token field, **Save**.
4. Open ChatGPT / Claude / Gemini and start typing — the floating card appears.
   Click a highlighted span to replace it with a synthetic value.

## API endpoints

| Method | Route          | Purpose                                                         |
| ------ | -------------- | -------------------------------------------------------------- |
| GET    | `/health`      | service state, loaded detectors, active AI backend             |
| POST   | `/analyze`     | run detection on a prompt → findings + decision + risk score   |
| POST   | `/replace`     | generate format-preserving synthetic values for findings       |
| POST   | `/reformulate` | LLM-assisted safe rewrite of the whole prompt                  |

Example:

```bash
curl -s -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -H "x-dlp-extension-token: dev-local-token" \
  -d '{"source":{"site":"t","page_url":"http://x"},
       "prompt_text":"hi i am maxwell, email alice@example.com, card 4111 1111 1111 1111"}' \
  | python3 -m json.tool
```

## Running the tests

```bash
cd local_service
python3 -m pytest -q     # offline: smoke + Ollama/OpenRouter parse tests, no network
```

## Tech stack

**Back-end:** Python · FastAPI · Pydantic v2 · uvicorn · httpx · pytest
**AI:** OpenRouter (cloud LLM, OpenAI-compatible) · Ollama (local LLM) · spaCy NER
**Front-end:** Chrome Extension Manifest V3 · vanilla JavaScript (content scripts, service worker, popup)

## Configuration reference

| Variable                  | Used by            | Default                                    |
| ------------------------- | ------------------ | ------------------------------------------ |
| `DLP_EXTENSION_TOKEN`     | auth middleware    | `dev-local-token`                          |
| `DLP_AI_BACKEND`          | adapter resolver   | `auto` (OpenRouter → Ollama → spaCy → none)|
| `OPENROUTER_API_KEY`      | OpenRouter adapter | (unset → adapter unavailable)              |
| `DLP_OPENROUTER_MODEL`    | OpenRouter adapter | `meta-llama/llama-3.3-70b-instruct:free`   |
| `DLP_LLM_MODEL`           | Ollama adapter     | `llama3.2:3b`                              |
| `DLP_LLM_BASE_URL`        | Ollama adapter     | `http://127.0.0.1:11434`                   |
| `DLP_LLM_TIMEOUT`         | LLM adapters       | `30` (seconds)                             |
| `DLP_AUDIT_PATH`          | audit logger       | `audit.log.jsonl`                          |

## Security notes

- The local service binds to `127.0.0.1` only and authenticates every request
  with a shared token.
- The audit log never stores raw prompt text — only categories, decisions and hashes.
- **Never commit your `.env`** — it is git-ignored. If you use OpenRouter, treat
  the API key as a secret and rotate it if it is ever exposed.

## Disclaimer

This is an educational / proof-of-concept project (engineering study). It
demonstrates a DLP architecture and is not a hardened, production-ready security
product.
