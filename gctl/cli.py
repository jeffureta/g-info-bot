"""Command-line interface for gctl."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path
from typing import Any

from gctl import (
    AuthMissingError,
    GError,
    ModelUnavailableError,
    RateLimitedError,
    __version__,
)
from gctl.config import (
    DEFAULT_GEMINI_KEY_PATH,
    DEFAULT_KEY_PATH,
    FALLBACK_KEY_PATH,
    get_catalog_cache_path,
    get_db_path,
    load_api_key,
    load_gemini_api_key,
    resolve_gemini_key_status,
    resolve_key_status,
    save_api_key,
    save_gemini_api_key,
)
from gctl.gemini import GeminiClient
from gctl.openrouter import OpenRouterClient
from gctl.store import SessionStore
from gctl.web_lookup import FreeWebLookup

SYSTEM_PROMPT = (
    "You are G, a crisp and direct general-information assistant powered by Google's free models. "
    "Give the core answer first in 1-2 sentences, use concise bullets when helpful, "
    "and cite any provided web lookup sources inline."
)


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    if "answer" in payload:
        print(payload["answer"])
        if payload.get("sources"):
            print("\nSources:")
            for src in payload["sources"]:
                print(f"- {src['title']}: {src['url']}")
    elif "models" in payload:
        for m in payload["models"]:
            print(m["id"])
    elif "results" in payload:
        for r in payload["results"]:
            print(f"- [{r['source']}] {r['title']}: {r['snippet']} ({r['url']})")
    else:
        print(json.dumps(payload, indent=2))


def _build_parser() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Emit structured JSON output")
    common.add_argument("--data-dir", type=Path, default=None, help="Override data directory")

    parser = argparse.ArgumentParser(
        prog="gctl",
        description="Strictly $0 Google OpenRouter Info Bot CLI",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check environment, key permissions, and SQLite health")

    auth_p = sub.add_parser("auth", help="Manage OpenRouter or Gemini API keys")
    auth_sub = auth_p.add_subparsers(dest="auth_cmd", required=True)
    auth_set_p = auth_sub.add_parser("set", help="Store API key with 0600 permissions")
    auth_set_p.add_argument(
        "--provider",
        choices=("openrouter", "gemini"),
        default="openrouter",
        help="Target provider key to store",
    )
    auth_sub.add_parser("status", help="Check API key availability")

    models_p = sub.add_parser("models", help="List ranked google/*:free models")
    models_p.add_argument("--refresh", action="store_true", help="Bypass 15-min catalog cache")
    models_p.add_argument("--mock", action="store_true", help="Use offline mock catalog")

    search_p = sub.add_parser("search", help="Run $0 free web lookup (Wikipedia + DuckDuckGo)")
    search_p.add_argument("query", help="Search query")
    search_p.add_argument("--limit", type=int, default=3)

    ask_p = sub.add_parser("ask", help="Ask G a general question")
    ask_p.add_argument("question", help="Question to ask")
    ask_p.add_argument("--web", action="store_true", help="Include $0 free web lookup grounding")
    ask_p.add_argument("--session", default="default", help="Session ID in SQLite WAL store")
    ask_p.add_argument(
        "--provider",
        choices=("auto", "openrouter", "gemini"),
        default="auto",
        help="Inference provider (auto: OpenRouter google/*:free -> Google AI Studio free tier)",
    )
    ask_p.add_argument("--model", default=None, help="Specific $0 Google model ID")
    ask_p.add_argument("--mock", action="store_true", help="Offline deterministic mock mode")

    hist_p = sub.add_parser("history", help="View sessions or messages")
    hist_p.add_argument("--session", default=None, help="Session ID to inspect")
    hist_p.add_argument("--limit", type=int, default=10)
    return common, parser


def main(argv: list[str] | None = None) -> int:
    common, parser = _build_parser()
    common_args, remaining = common.parse_known_args(argv)
    args = parser.parse_args(remaining)
    as_json = bool(common_args.json)
    data_dir = common_args.data_dir

    try:
        if args.command == "auth":
            if args.auth_cmd == "set":
                if args.provider == "gemini":
                    key = getpass.getpass("Google AI Studio (Gemini) API key: ")
                    path = save_gemini_api_key(key, key_path=DEFAULT_GEMINI_KEY_PATH)
                else:
                    key = getpass.getpass("OpenRouter API key: ")
                    path = save_api_key(key)
                _emit(
                    {"ok": True, "provider": args.provider, "key_path": str(path), "permissions": "0600"},
                    as_json,
                )
                return 0
            status = resolve_key_status(DEFAULT_KEY_PATH, FALLBACK_KEY_PATH)
            gemini_status = resolve_gemini_key_status(DEFAULT_GEMINI_KEY_PATH)
            any_ok = bool(status["configured"] or gemini_status["configured"])
            _emit(
                {
                    "ok": any_ok,
                    "key_source": status["source"],
                    "key_path": status["key_path"],
                    "permissions_0600": status["permissions_0600"],
                    "gemini_key_source": gemini_status["source"],
                    "gemini_key_path": gemini_status["key_path"],
                    "gemini_permissions_0600": gemini_status["permissions_0600"],
                    "providers": {"openrouter": status, "gemini": gemini_status},
                },
                as_json,
            )
            return 0 if any_ok else 3

        if args.command == "doctor":
            store = SessionStore(get_db_path(data_dir))
            status = resolve_key_status(DEFAULT_KEY_PATH, FALLBACK_KEY_PATH)
            gemini_status = resolve_gemini_key_status(DEFAULT_GEMINI_KEY_PATH)
            _emit(
                {
                    "ok": True,
                    "version": __version__,
                    "python": sys.version.split()[0],
                    "api_key_configured": status["configured"],
                    "key_source": status["source"],
                    "key_permissions_0600": status["permissions_0600"],
                    "gemini_api_key_configured": gemini_status["configured"],
                    "gemini_key_source": gemini_status["source"],
                    "gemini_key_permissions_0600": gemini_status["permissions_0600"],
                    "db_path": str(store.db_path),
                },
                as_json,
            )
            return 0

        if args.command == "models":
            client = OpenRouterClient(cache_path=get_catalog_cache_path(data_dir))
            models = client.list_google_free_models(force_refresh=args.refresh, mock=args.mock)
            _emit({"ok": True, "models": models}, as_json)
            return 0

        if args.command == "search":
            results, warnings = FreeWebLookup.search(args.query, max_results=args.limit)
            _emit({"ok": True, "results": results, "warnings": warnings}, as_json)
            return 0

        if args.command == "ask":
            store = SessionStore(get_db_path(data_dir))
            store.ensure_session(args.session)

            sources: list[dict[str, str]] = []
            warnings: list[str] = []
            if args.web and not args.mock:
                sources, warnings = FreeWebLookup.search(args.question, max_results=3)

            messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
            for msg in store.get_recent_messages(args.session, limit=8):
                messages.append({"role": msg["role"], "content": msg["content"]})

            user_content = args.question
            if sources:
                grounding = "\n".join(
                    f"- [{s['source']}] {s['title']}: {s['snippet']} ({s['url']})"
                    for s in sources
                )
                user_content = f"{args.question}\n\nWeb Grounding:\n{grounding}"
            messages.append({"role": "user", "content": user_content})

            fallback_used = False
            if args.provider == "gemini":
                gemini_key = None if args.mock else load_gemini_api_key(DEFAULT_GEMINI_KEY_PATH)
                res = GeminiClient(api_key=gemini_key).chat(messages, model=args.model, mock=args.mock)
            elif args.provider == "openrouter":
                api_key = None if args.mock else load_api_key(DEFAULT_KEY_PATH, FALLBACK_KEY_PATH)
                res = OpenRouterClient(api_key=api_key, cache_path=get_catalog_cache_path(data_dir)).chat(
                    messages, model=args.model, mock=args.mock
                )
            else:
                if args.mock:
                    res = OpenRouterClient(cache_path=get_catalog_cache_path(data_dir)).chat(
                        messages, model=args.model, mock=True
                    )
                else:
                    or_key: str | None = None
                    or_missing: AuthMissingError | None = None
                    try:
                        or_key = load_api_key(DEFAULT_KEY_PATH, FALLBACK_KEY_PATH)
                    except AuthMissingError as exc:
                        or_missing = exc

                    if or_key is not None:
                        try:
                            res = OpenRouterClient(
                                api_key=or_key, cache_path=get_catalog_cache_path(data_dir)
                            ).chat(messages, model=args.model)
                        except (RateLimitedError, ModelUnavailableError) as or_err:
                            try:
                                gem_key = load_gemini_api_key(DEFAULT_GEMINI_KEY_PATH)
                            except AuthMissingError:
                                or_err.details["fallback_attempted"] = False
                                or_err.details["hint"] = (
                                    "Configure a free Google AI Studio key via 'gctl auth set --provider gemini' "
                                    "or wait for OpenRouter's daily reset."
                                )
                                raise or_err
                            try:
                                res = GeminiClient(api_key=gem_key).chat(messages, model=None)
                                fallback_used = True
                                warnings.append(f"OpenRouter fallback to Google AI Studio: {or_err.message}")
                            except (RateLimitedError, ModelUnavailableError) as gem_err:
                                gem_err.details["fallback_attempted"] = True
                                raise gem_err
                    else:
                        try:
                            gem_key = load_gemini_api_key(DEFAULT_GEMINI_KEY_PATH)
                        except AuthMissingError:
                            assert or_missing is not None
                            raise or_missing
                        res = GeminiClient(api_key=gem_key).chat(messages, model=None)
                        fallback_used = True
                        warnings.append("OpenRouter key missing; used Google AI Studio free tier.")

            store.add_message(args.session, "user", args.question)
            store.add_message(
                args.session,
                "assistant",
                res["content"],
                model=res["model"],
                sources=sources,
            )
            _emit(
                {
                    "ok": True,
                    "session": args.session,
                    "provider": res.get("provider", "openrouter"),
                    "fallback_used": fallback_used,
                    "model": res["model"],
                    "answer": res["content"],
                    "sources": sources,
                    "warnings": warnings,
                    "mock": res["mock"],
                },
                as_json,
            )
            return 0

        if args.command == "history":
            store = SessionStore(get_db_path(data_dir))
            if args.session:
                msgs = store.get_recent_messages(args.session, limit=args.limit)
                _emit({"ok": True, "session": args.session, "messages": msgs}, as_json)
            else:
                sessions = store.list_sessions(limit=args.limit)
                _emit({"ok": True, "sessions": sessions}, as_json)
            return 0

    except GError as exc:
        err_payload = {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "details": exc.details},
        }
        if as_json:
            print(json.dumps(err_payload, indent=2))
        else:
            print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
