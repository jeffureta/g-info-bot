# Contributing to `g-info-bot`

Thank you for helping improve `g-info-bot`!

## Development Setup

1. Fork the repository and create a feature branch.
2. Install dependencies:
   ```bash
   python3 -m venv .venv && .venv/bin/pip install --no-build-isolation --no-deps -e .
   ```
3. Run the test suite before opening a pull request:
   ```bash
   python3 -m unittest discover -s tests -v
   ```

## Guidelines

- **Preserve the `$0` Cost Policy:** Keep `ZeroCostGuard` strictly enforced for `google/*:free` OpenRouter models and the free Google AI Studio allowlist.
- **No Secrets:** Never commit API keys, `.env*` files, or local SQLite databases. Enable `git config core.hooksPath .githooks` locally.
- **Keep Tests Offline:** Add mocked unit tests under `tests/` for any new CLI behavior.
