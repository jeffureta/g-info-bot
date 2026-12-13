# G (`g-info-bot`)

Strictly **$0 cost-free** general-information OpenMausBot backed by Google's `:free` models on **OpenRouter** (`google/*:free`, e.g. `google/gemma-4-31b-it:free` and `google/gemma-4-26b-a4b-it:free`) and a stdlib-only Python CLI (`gctl`), engineered for Apple Silicon Macs (M1 8GB RAM).

## Strictly $0 Google `:free` Architecture
- **`ZeroCostGuard`:** Hard-blocks any OpenRouter model that does not match `google/*:free` or reports non-zero pricing, and restricts Google AI Studio fallback to the strict `$0` allowlist (`gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemma-3-27b-it`) (exit code `2`, `COST_POLICY_BLOCKED`).
- **Dynamic Catalog Discovery:** Fetches active `google/*:free` models from OpenRouter's public catalog (`15m` local TTL cache) and ranks them deterministically (`google/gemini-*` > `google/gemma-*` > other `google/*:free`, then by parameter size, context window, and instruction-tuned preference).
- **Resilient Free-Tier Handling & Google AI Studio Fallback:** Detects OpenRouter daily `:free` quota exhaustion (`HTTP 429`) and fails fast without wasted sleeps/rotations, automatically falling back to Google AI Studio's free tier (`gemini-2.5-flash` -> `gemini-2.5-flash-lite` -> `gemma-3-27b-it`) when `GEMINI_API_KEY` or `~/.config/gctl/gemini.key` is configured (`--provider auto`, or override with `--provider openrouter|gemini`).
- **Optional $0 Web Lookup:** Wikipedia REST API + DuckDuckGo Instant Answer (`--web`) with cited snippets.
- **Local Session Memory:** Lightweight SQLite WAL (`data/g.db`) for bounded recent turn context.
- **API Key Resolution:**
  - OpenRouter: `OPENROUTER_API_KEY` env var -> `$HOME/.config/gctl/openrouter.key` -> read-only fallback `$HOME/.config/metactl/openrouter.key`.
  - Google AI Studio (fallback): `GEMINI_API_KEY` env var -> `$HOME/.config/gctl/gemini.key` (`gctl auth set --provider gemini`).

## Quickstart
```bash
python3 -m venv .venv
.venv/bin/pip install --no-build-isolation --no-deps -e .
.venv/bin/gctl auth set       # stores key at $HOME/.config/gctl/openrouter.key (chmod 600)
.venv/bin/gctl doctor --json
.venv/bin/gctl models --json
.venv/bin/gctl ask "What is the capital of Japan?" --json
```

## Automated Tests (Offline & Mocked)
```bash
python3 -m unittest discover -s tests -v
.venv/bin/gctl ask "What is the capital of Japan?" --mock --json
```
