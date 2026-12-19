# Security Policy

## API Key Management

**Never commit API keys, tokens, `.env` files, or local SQLite databases to this repository.**

- **OpenRouter:** Set `OPENROUTER_API_KEY` or store the key outside the repo at `~/.config/gctl/openrouter.key` (`chmod 600` via `gctl auth set`).
- **Google AI Studio (fallback):** Set `GEMINI_API_KEY` or store the key outside the repo at `~/.config/gctl/gemini.key` (`chmod 600` via `gctl auth set --provider gemini`).

## Automated Secret-Leak Prevention

This repository uses layered controls to keep secrets out of version control:

1. **`.gitignore`** excludes `.env`, `.env.*` (except `.env.example`), `*.key`, `*.pem`, `*.secret`, `*.token`, `data/*.db*`, and `data/catalog_cache.json`.
2. **Local pre-commit hook (`.githooks/pre-commit`)** blocks staging forbidden credential filenames and secret patterns. Enable it with:
   ```bash
   git config core.hooksPath .githooks
   ```
3. **Hygiene unit tests (`tests/test_hygiene.py`)** scan all tracked files for forbidden filenames, secret token patterns, and hardcoded local user paths.
4. **CI secret scanning (`.github/workflows/ci.yml`)** runs `gitleaks` across full git history on every push and pull request.
5. **GitHub Secret Scanning & Push Protection** provide an additional remote safeguard on the public repository.

## Reporting a Vulnerability or Exposed Secret

If you discover a security vulnerability or an accidentally exposed secret:

1. **Do not** open a public issue containing sensitive details or credentials.
2. Revoke and rotate any affected API key immediately in your OpenRouter or Google AI Studio dashboard.
3. Contact the repository owner privately via GitHub security advisories (if enabled) or direct account contact.
