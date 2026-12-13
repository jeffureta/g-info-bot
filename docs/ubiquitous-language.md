# Ubiquitous Language (`g-info-bot`)

- **Google Free Model:** An OpenRouter model whose ID starts with `google/`, ends with `:free`, and reports `0` for all pricing fields (`prompt`, `completion`, `request`, `image`), or an allowlisted Google AI Studio free-tier model (`gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemma-3-27b-it`).
- **ZeroCostGuard:** Deterministic policy gate executed before every outbound inference call; rejects any non-Google or non-free model with exit code `2` (`COST_POLICY_BLOCKED`).
- **Catalog Snapshot:** Locally cached list of active Google `:free` models fetched from OpenRouter's public `/api/v1/models` endpoint (15-minute TTL), ranking `google/gemini-*` first, then `google/gemma-*`, then other `google/*:free` models by parameter size, context window, and instruction-tuned preference.
- **Grounding Snippet:** Bounded, cited text excerpt returned by `FreeWebLookup` (Wikipedia REST API + DuckDuckGo Instant Answer).
- **Session:** Named local Q&A thread persisted in `data/g.db` (SQLite WAL).

## Exit Code Contract
- `0`: Success
- `1`: Generic Error
- `2`: `COST_POLICY_BLOCKED`
- `3`: `AUTH_MISSING`
- `4`: `RATE_LIMITED`
- `5`: `MODEL_UNAVAILABLE`
- `6`: `NETWORK_ERROR`
