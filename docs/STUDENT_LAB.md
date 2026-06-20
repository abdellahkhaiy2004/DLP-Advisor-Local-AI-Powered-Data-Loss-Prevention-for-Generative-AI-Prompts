# STUDENT_LAB — DLP Advisor (QuillBot-style) with a semantic AI detector

This lab has two goals:

1. Get the local DLP service + Chrome extension running end-to-end.
2. Wire the **semantic AI detector** so that names, internal project codenames,
   health/context PII, locations, etc. are detected on top of the regex layer.

Under `ARCH-MST-018` the recommended backend is **OpenRouter** (cloud LLM,
primary), with **Ollama** (local LLM) and **spaCy NER** (local, fixed labels)
kept as alternates. OpenRouter trades the original local-only guarantee for
zero-install and access to stronger models; when it is active, your prompt
text transits `https://openrouter.ai` before masking. Pick the backend that
matches your threat model — the service resolves them automatically.

The service itself always runs locally on `http://127.0.0.1:8000`; only the
LLM inference step is outsourced when you choose OpenRouter.

---

## 0. What each layer detects (and what it doesn't)

The service has two detection layers. Understanding this is the most important
thing in the lab:

| Layer                     | Type      | Catches                                           | Needs AI? |
| ------------------------- | --------- | ------------------------------------------------- | --------- |
| `regex.pii`               | rule      | emails, French phones, IBAN, NIR                  | no        |
| `regex.secrets`           | rule      | AWS keys, JWT, GitHub/Stripe/Slack tokens, PEM    | no        |
| `regex.finance`           | rule      | **Luhn-valid** credit cards (13–19 digits), SIRET, TVA | no  |
| `heuristic.code`          | rule      | private IPs, internal hostnames, connection strings | no       |
| `ai.llm.openrouter`       | **AI**    | **any semantically sensitive substring** — names, codenames, health/context PII, unstructured addresses, internal project references | **yes** (cloud) |
| `ai.llm.ollama`           | **AI**    | same as above, fully local                        | **yes** (local) |
| `ai.spacy_ner`            | **AI**    | PERSON, GPE, LOC, ORG, MONEY (fixed NER labels)   | **yes** (local) |

Why your earlier tests behaved the way they did:

- `hi i am maxwell, and my email is x@x.x` — the **email** is caught by
  `regex.pii`. The **name** "maxwell" is an NER entity — the regex layer
  doesn't know what a person name looks like, only the AI layer does.
  **Install spaCy (Step 5) and "maxwell" gets flagged as `NER_PERSON`.**
- `my card number is 5646464668` — 10 digits is **not** a credit card.
  Real cards are 13–19 digits and must pass the **Luhn checksum**.
  If the detector flagged any 10-digit sequence it would misfire on phone
  numbers, order IDs, tracking numbers, etc. Use a valid test card instead,
  e.g. `4111 1111 1111 1111`.

---

## 1. Install Python deps

From the repo root:

```bash
cd local_service
python3 -m pip install -r requirements.txt
```

That installs FastAPI, Pydantic, uvicorn, httpx, pytest. Nothing AI yet.

Sanity check:

```bash
python3 -m pytest -q
```

You should see `13 passed` (4 smoke + 4 Ollama parse + 5 OpenRouter parse).
None of these tests touch the network.

---

## 2. Start the service (regex-only mode)

```bash
DLP_EXTENSION_TOKEN=dev-local-token \
  python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open another terminal and probe:

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

Expected:

```json
{
  "status": "ok",
  "service_state": "DEGRADED",
  "version": "0.2.0",
  "detectors_loaded": [
    "regex.pii",
    "regex.secrets",
    "regex.finance",
    "heuristic.code"
  ],
  "ai_available": false
}
```

`DEGRADED` + `ai_available: false` means: regex layer works, AI layer is off.
This is the state you saw when "maxwell" wasn't flagged.

Quick request to `/analyze`:

```bash
curl -s -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -H "x-dlp-extension-token: dev-local-token" \
  -d '{"source":{"site":"t","page_url":"http://x"},
       "prompt_text":"hi i am maxwell, email alice@example.com, card 4111 1111 1111 1111"}' \
  | python3 -m json.tool
```

You'll see `EMAIL` and `CREDIT_CARD_NUMBER` findings, but **no** `NER_PERSON`
for "maxwell". That's the missing piece we fix next.

---

## 3. Install the extension

1. Open `chrome://extensions` in Chrome/Chromium.
2. Enable **Developer mode** (top-right toggle).
3. **Load unpacked** → select `extension/`.
4. Pin the extension, click its icon, paste `dev-local-token` into the token
   field, press **Save**. The badge should turn **ready** (or **degraded** if
   AI isn't installed yet).
5. Go to https://chatgpt.com or https://claude.ai and start typing in the
   prompt box. A floating card appears next to the input. Click a highlighted
   span (or a card row) to replace it with a format-preserving fake.

The popup has a **History** panel showing, per prompt, the original text,
the current text, and every from→to replacement.

---

## 4. Why the AI layer is optional (and how the backend chain works)

The service **degrades gracefully**. `get_adapter()` walks a priority chain
and uses the first backend that reports `is_available() == True`:

```
OpenRouter  →  Ollama  →  spaCy  →  NullAIAdapter (no AI)
```

- **OpenRouter** is available iff `OPENROUTER_API_KEY` is set in the env.
- **Ollama** is available iff the Ollama daemon is running and the configured
  model is pulled.
- **spaCy** is available iff the `spacy` package is installed with
  `en_core_web_sm` downloaded.
- Otherwise the service reports `service_state=DEGRADED` and AI findings
  silently stay empty — regex detectors keep working.

You can pin a backend explicitly with `DLP_AI_BACKEND=openrouter|ollama|spacy|none`
(default `auto` walks the chain above). Pick your path:

- **§5** — OpenRouter (recommended default, zero local install, prompt text
  goes to openrouter.ai).
- **§5b** — Ollama (fully local LLM, ~2 GB model download, preserves the
  original local-only threat model).
- **§5c** — spaCy NER (lightest, fixed labels only — no semantic
  understanding).

---

## 5. Use the OpenRouter cloud LLM (recommended)

This is the mode you actually want for getting started: no install, access to
strong models, JSON mode native. Trade-off: prompt text transits
`https://openrouter.ai` before the DLP service masks it.

### 5.1. Get an OpenRouter API key

1. Sign up at https://openrouter.ai.
2. Create a key from https://openrouter.ai/keys. The string looks like
   `sk-or-v1-...`.
3. Add a few dollars of credit (or pick a `:free` model — see 5.3).

### 5.2. Export the key + start the service

```bash
cd local_service
export OPENROUTER_API_KEY="sk-or-v1-..."
export DLP_EXTENSION_TOKEN=dev-local-token
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

At boot uvicorn logs:

```
INFO  OpenRouter LLM adapter ready (model=meta-llama/llama-3.3-70b-instruct:free)
```

### 5.3. Pick a model

`DLP_OPENROUTER_MODEL` accepts any slug from https://openrouter.ai/models.
The **default is a free model** so the lab runs at zero cost out of the box:

- `meta-llama/llama-3.3-70b-instruct:free` — **default**, free, capable, but
  rate-limited (~20 requests/minute, ~200/day on the free tier).
- `google/gemini-2.0-flash-exp:free` — free, fast; availability varies.
- `deepseek/deepseek-chat-v3:free` — free, strong at JSON.
- `openai/gpt-4o-mini` — paid (~$0.001/call), highest reliability + JSON
  adherence. Use it if you are burning through the free rate limit.
- `anthropic/claude-3-haiku` — paid, fast, good recall on unstructured PII.

**Free-tier caveat**: the extension fires a debounced `/analyze` call every
700 ms while you type. A long prompt typed continuously can blow through 20
requests per minute. If you see `OpenRouter inference error: 429 ...` in
uvicorn, you hit the rate limit — switch to a paid model, raise the debounce
in `extension/src/content/live_analyzer.js`, or switch to Ollama (§5b) for
unlimited local inference.

### 5.4. Confirm `/health` shows the OpenRouter backend

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

Expected:

```json
{
  "service_state": "READY",
  "detectors_loaded": [
    "regex.pii",
    "regex.secrets",
    "regex.finance",
    "heuristic.code",
    "ai.llm.openrouter"
  ],
  "ai_available": true,
  "ai_backend": "OpenRouterLLMAdapter"
}
```

If you see `"ai_backend": "OllamaLLMAdapter"` or `null` instead, the key
wasn't picked up by the shell that runs uvicorn — `echo $OPENROUTER_API_KEY`
in that same terminal to check.

### 5.5. Retest the "maxwell" case semantically

```bash
curl -s -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -H "x-dlp-extension-token: dev-local-token" \
  -d '{"source":{"site":"t","page_url":"http://x"},
       "prompt_text":"hi i am maxwell, and my email is alice@example.com, also my coworker bob lives in Lyon and we ship Project Sparrow next week"}' \
  | python3 -m json.tool
```

You now get findings with `"detector": "ai.llm.openrouter"` and `LLM_*`
labels — including "maxwell" (lowercase), "bob", "Lyon", and "Project
Sparrow". Regex layer still flags `alice@example.com` as `EMAIL` in parallel.

### 5.6. Cost / latency notes

- **Default model is free** — `meta-llama/llama-3.3-70b-instruct:free` costs
  nothing per call but is rate-limited (~20 req/min, ~200 req/day). The 700 ms
  debounce + `AbortController` in the extension mean idle bursts are fine,
  sustained fast typing will trip it.
- Paid paths: `openai/gpt-4o-mini` is ~$0.15 / $0.60 per M input/output tokens
  (<$0.001 per typical 700-char prompt), with no rate-limit headaches.
- Network round-trip dominates latency on free 70B models (~500–2000 ms typical);
  `gpt-4o-mini` tends to respond in 100–400 ms.
- If free is non-negotiable and rate limits bite, either raise the debounce in
  `extension/src/content/live_analyzer.js` or move to Ollama (§5b) for
  unlimited local inference.

### 5.7. Optional attribution headers

OpenRouter lets you tag traffic for attribution / deduplication:

```bash
export DLP_OPENROUTER_REFERER="https://your.project.url"
export DLP_OPENROUTER_TITLE="DLP Advisor Lab"
```

These are sent as `HTTP-Referer` and `X-Title`. Safe to leave unset.

### 5.8. Fallback / disable

- `DLP_AI_BACKEND=none` — disable all AI (regex only, DEGRADED).
- `DLP_AI_BACKEND=ollama` — skip OpenRouter entirely, use the local LLM
  (requires §5b setup).
- `DLP_AI_BACKEND=spacy` — use the spaCy NER model (§5c).
- `DLP_AI_BACKEND=auto` (default) — OpenRouter → Ollama → spaCy → none.

Unset `OPENROUTER_API_KEY` if you want the chain to fall through to Ollama
without changing `DLP_AI_BACKEND`.

---

## 5b. Alternative: local Ollama LLM (zero cloud egress)

Use this path when the cloud egress of §5 is unacceptable — e.g. you are
handling data that must not leave the machine under any circumstance. The
backend is **Ollama** (https://ollama.com), running a small 3B-parameter
model entirely on your machine, so **no prompt leaves your laptop**. Same
semantic reach as OpenRouter, slower on CPU, ~2 GB of disk for the model.

To make Ollama the *only* backend even when an OpenRouter key happens to be
in your environment, set `DLP_AI_BACKEND=ollama` (or simply
`unset OPENROUTER_API_KEY`).

### 5.1. Install Ollama

Linux / WSL:

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

macOS: download the `.dmg` from https://ollama.com/download and install.

### 5.2. Start the Ollama daemon

```bash
ollama serve
```

By default it listens on `http://127.0.0.1:11434`. Leave this terminal open.

### 5.3. Pull a small, fast model

```bash
ollama pull llama3.2:3b
```

This downloads ~2 GB. Other good choices:

- `qwen2.5:3b` — similar size, often better at JSON.
- `phi3:mini` — 2.2 GB, slightly faster.
- `mistral:7b` — ~4 GB, higher quality, slower on CPU.

Pick one. The lab assumes `llama3.2:3b` below.

### 5.4. Tell the DLP service to use the LLM backend

The service auto-detects Ollama on startup. To force it explicitly (and to
pin a specific model), set env vars before launching uvicorn:

```bash
export DLP_AI_BACKEND=ollama
export DLP_LLM_MODEL=llama3.2:3b
export DLP_LLM_BASE_URL=http://127.0.0.1:11434
export DLP_EXTENSION_TOKEN=dev-local-token
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

At boot, uvicorn logs:

```
INFO  Ollama LLM adapter ready (model=llama3.2:3b)
```

### 5.5. Confirm `/health` now shows the LLM backend

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

Expected:

```json
{
  "service_state": "READY",
  "detectors_loaded": [
    "regex.pii",
    "regex.secrets",
    "regex.finance",
    "heuristic.code",
    "ai.llm.ollama"
  ],
  "ai_available": true,
  "ai_backend": "OllamaLLMAdapter"
}
```

### 5.6. Retest the "maxwell" case semantically

```bash
curl -s -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -H "x-dlp-extension-token: dev-local-token" \
  -d '{"source":{"site":"t","page_url":"http://x"},
       "prompt_text":"hi i am maxwell, and my email is alice@example.com, also my coworker bob lives in Lyon"}' \
  | python3 -m json.tool
```

You now get findings with `"detector": "ai.llm.ollama"` and labels like
`LLM_PERSON`, `LLM_LOCATION`, etc. — including "maxwell" (lowercase, no
regex would catch that) and "bob" and "Lyon".

In the extension's floating card every one of those is underlined; click a
span to get a synthetic replacement. The `/replace` endpoint keeps using
the same format-preserving generators — unknown LLM labels fall back to
`[REDACTED_<label>]`.

### 5.7. Notes on latency

- 3B models on CPU: expect ~200–800 ms per `/analyze` call.
- The extension debounces input events at 700 ms and aborts any in-flight
  `/analyze` when you type again, so slow models won't pile up.
- If you have a GPU and installed Ollama with GPU support, inference drops
  to <100 ms.

### 5.8. Fallback / disable

See §5.8 above — the fallback controls are the same regardless of which LLM
backend you choose. The only Ollama-specific nuance: if `DLP_AI_BACKEND=auto`
and `OPENROUTER_API_KEY` is set, OpenRouter wins and Ollama is bypassed even
if the daemon is running. Force `DLP_AI_BACKEND=ollama` to override.

---

## 5c. Alternative: spaCy NER (lighter, fixed labels)

### 5.1. Install spaCy itself

```bash
python3 -m pip install spacy
```

If pip complains about missing build tools on Debian/Kali:

```bash
sudo apt-get install -y build-essential python3-dev
```

Then retry the pip install.

### 5.2. Download the English model

```bash
python3 -m spacy download en_core_web_sm
```

This downloads ~15 MB and is what the `SpacyNERAdapter` loads at startup.

(If you work in French prompts a lot, you can also grab
`python3 -m spacy download fr_core_news_sm`, but the code currently loads
`en_core_web_sm` by default — see `app/detectors/ai/adapter.py` line 48.)

### 5.3. Restart uvicorn

Stop the running service (Ctrl-C) and start it again with the same command.
At boot you should see a log line like:

```
INFO  spaCy en_core_web_sm loaded.
```

Now:

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool
```

Expected change:

```json
{
  "service_state": "READY",
  "detectors_loaded": [
    "regex.pii",
    "regex.secrets",
    "regex.finance",
    "heuristic.code",
    "ai.spacy_ner"
  ],
  "ai_available": true
}
```

`READY` + `ai_available: true` = AI layer is online.

### 5.4. Retest "maxwell"

```bash
curl -s -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -H "x-dlp-extension-token: dev-local-token" \
  -d '{"source":{"site":"t","page_url":"http://x"},
       "prompt_text":"hi i am Maxwell, email alice@example.com"}' \
  | python3 -m json.tool
```

You should now see a finding with `"label": "NER_PERSON"`, detector
`"ai.spacy_ner"`, and `"matched_text": "Maxwell"`. In the extension's
floating card, "Maxwell" shows up underlined — clicking it replaces the name
with a synthetic one (e.g. `Camille Durand`) via `POST /replace`.

Tips:

- spaCy NER is case-sensitive: capitalise proper nouns (`Maxwell`, not
  `maxwell`) for reliable detection. The model was trained that way.
- If you type "my name is maxwell" (lowercase) and nothing lights up, that's
  the model's limitation, not a bug in the service.

---

## 6. Test vectors to try in the browser

| Prompt                                                                  | What should highlight                                     | Needs which layer?                 |
| ----------------------------------------------------------------------- | --------------------------------------------------------- | ---------------------------------- |
| `Contact Alice Martin at alice.martin@acme.com`                         | `LLM_PERSON` / `NER_PERSON` + `EMAIL`                     | AI for name, regex for email       |
| `My IBAN is FR76 3000 1007 9412 3456 7890 185`                          | `IBAN`                                                    | regex only                         |
| `Card 4111 1111 1111 1111 exp 12/27`                                    | `CREDIT_CARD_NUMBER`                                      | regex only                         |
| `ssh me: aws key AKIAIOSFODNN7EXAMPLE`                                  | `AWS_ACCESS_KEY_ID`                                       | regex only                         |
| `DB: postgres://admin:hunter2@db01.internal.corp:5432/prod`             | `CONNECTION_STRING` + `INTERNAL_HOSTNAME`                 | regex only                         |
| `hi i am maxwell (lowercase) and I ship Project Sparrow`                | `LLM_PERSON` (maxwell) + `LLM_INTERNAL_PROJECT` (Sparrow) | **LLM only** (OpenRouter / Ollama) |
| `Meet me in Paris next week`                                            | `LLM_LOCATION` or `NER_GPE` (Paris)                       | any AI layer                       |
| `Send $12,000 to Acme Corp`                                             | `LLM_MONEY` / `NER_MONEY` + `LLM_ORG` / `NER_ORG`         | any AI layer                       |
| `The patient's HIV status is positive and he lives at 12 rue de Lyon`   | health + unstructured address spans                       | **LLM only** (not regex, not spaCy)|

Rows marked **LLM only** require the semantic layer — spaCy's fixed NER
labels won't catch internal codenames or health context. Use §5 (OpenRouter)
or §5b (Ollama).

---

## 7. Going back to degraded mode

To see the graceful-degradation path:

```bash
export DLP_AI_BACKEND=none
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`/health` reports `DEGRADED` / `ai_available: false`. Regex-based findings
still work; all AI findings silently disappear. Equivalent moves:

- `unset OPENROUTER_API_KEY` and stop Ollama / uninstall spaCy — the chain
  walks to `NullAIAdapter`.
- `python3 -m pip uninstall -y spacy` — only relevant if you set
  `DLP_AI_BACKEND=spacy`.

---

## 8. Troubleshooting

- **`401 Unauthorized` on every request** — you forgot the header
  `x-dlp-extension-token: dev-local-token`, or the extension popup's token
  field is empty. Paste the token and press **Save**.
- **Extension card doesn't appear** — the host page may have loaded before
  the content script attached. Reload the tab after installing the extension.
- **`OPTIONS /analyze 401` in uvicorn log** — you're running an older build
  of the service where the middleware didn't allow CORS preflight. Pull the
  current `app/api/middleware_auth.py` — OPTIONS is now exempt from auth.
- **`ai_backend` is `null` even with a key set** — the shell running uvicorn
  didn't inherit the env var. Run `echo $OPENROUTER_API_KEY` in that terminal;
  if empty, `export` it there and restart uvicorn.
- **`ai_backend` shows `OllamaLLMAdapter` instead of OpenRouter** — your key
  is missing, malformed, or blank. The chain fell through to the next
  available backend. Re-export and restart.
- **OpenRouter returns 401 / 402 / 429 on `/analyze`** — 401 = bad key;
  402 = out of credits (you picked a paid model; either top up or revert to
  the free default); 429 = rate limit hit on a `:free` model (wait a minute,
  upgrade to a paid model, or raise the debounce). The uvicorn log shows
  `OpenRouter inference error: ...` and the adapter fails open (returns no
  AI findings — regex layer keeps working).
- **Address already in use on port 8000** — a previous uvicorn is still
  running. `lsof -ti:8000 | xargs kill` or pick another port
  (`--port 8001`) and update the extension token popup's base URL
  accordingly.
- **spaCy install fails with "failed building wheel"** — install the system
  build deps: `sudo apt-get install -y build-essential python3-dev`, retry.
- **spaCy loads but finds nothing** — check capitalisation (`Maxwell` not
  `maxwell`). The small English model is not strong on lowercase names.

---

## 9. Recap — which backend, when

- Detection is **two-layer**: regex (always on) + semantic AI (choose one).
- Three AI backends resolve in priority order **OpenRouter → Ollama → spaCy
  → Null**; `/health.ai_backend` tells you which one is live.
- **OpenRouter** (§5) — recommended default. Zero install, strong models, but
  prompts transit `openrouter.ai` before masking. Costs ~$0.001 per typical
  prompt on `openai/gpt-4o-mini`.
- **Ollama** (§5b) — fully local, preserves the original `ARCH-MST-001`
  local-only guarantee, requires ~2 GB disk and an extra daemon.
- **spaCy** (§5c) — lightest (~50 MB), no semantic reasoning — only fixed NER
  labels (PERSON, GPE, LOC, ORG, MONEY). Good fallback, weak on lowercase
  names and context-dependent PII.
- No backend at all (`DLP_AI_BACKEND=none` or no AI installed) is a
  supported mode: regex keeps working and the service reports `DEGRADED`.
