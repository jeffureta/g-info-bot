"""OpenRouter API client enforcing strict Google :free models and fallback."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from gctl import (
    AuthMissingError,
    CostPolicyBlockedError,
    ModelUnavailableError,
    NetworkError,
    RateLimitedError,
)
from gctl.guard import ZeroCostGuard

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MOCK_MODEL = "google/gemma-4-31b-it:free"
CACHE_TTL_SECONDS = 900  # 15 minutes
MAX_RETRY_AFTER_SECONDS = 4.0


class OpenRouterClient:
    """Stdlib-only OpenRouter client with strict Google :free ZeroCostGuard."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        cache_path: Path | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key
        self.cache_path = cache_path
        self.sleep_fn = sleep_fn

    def list_google_free_models(
        self,
        *,
        force_refresh: bool = False,
        mock: bool = False,
    ) -> list[dict[str, Any]]:
        """Discover, validate, and rank active google/*:free models."""
        if mock:
            return [
                {
                    "id": DEFAULT_MOCK_MODEL,
                    "name": "Google: Gemma 4 31B IT (free)",
                    "context_length": 131072,
                    "pricing": {"prompt": "0", "completion": "0"},
                }
            ]

        if not force_refresh and self.cache_path and self.cache_path.exists():
            try:
                cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if time.time() - float(cached.get("fetched_at", 0)) < CACHE_TTL_SECONDS:
                    return ZeroCostGuard.rank_google_free_models(cached.get("models", []))
            except Exception:
                pass

        req = urllib.request.Request(
            OPENROUTER_MODELS_URL,
            headers={"User-Agent": "OpenMausBot-G/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise NetworkError(f"Failed to fetch OpenRouter model catalog: {exc}") from exc

        raw_models = payload.get("data", [])
        ranked = ZeroCostGuard.rank_google_free_models(raw_models)

        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps({"fetched_at": time.time(), "models": ranked}),
                encoding="utf-8",
            )
        return ranked

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        max_retries: int = 2,
        mock: bool = False,
    ) -> dict[str, Any]:
        """Send chat completion strictly to a Google :free model."""
        if model:
            candidates = [ZeroCostGuard.validate_model_id(model)]
        elif mock:
            candidates = [DEFAULT_MOCK_MODEL]
        else:
            ranked = self.list_google_free_models()
            candidates = [m["id"] for m in ranked]
            if not candidates:
                raise ModelUnavailableError(
                    "No active 'google/*:free' models found in OpenRouter catalog."
                )

        if mock:
            last_user = next(
                (m["content"] for m in reversed(messages) if m.get("role") == "user"),
                "",
            )
            return {
                "provider": "openrouter",
                "model": candidates[0],
                "content": f"[MOCK {candidates[0]}] Crisp answer for: {last_user}",
                "mock": True,
            }

        if not self.api_key:
            raise AuthMissingError(
                "OpenRouter API key not found. Set OPENROUTER_API_KEY or run 'gctl auth set'."
            )

        saw_rate_limit = False
        last_error = "No Google :free models succeeded."
        last_429_info: dict[str, Any] = {}

        for candidate in candidates:
            ZeroCostGuard.validate_model_id(candidate)
            for attempt in range(max_retries + 1):
                try:
                    content = self._post_completion(candidate, messages)
                    return {"provider": "openrouter", "model": candidate, "content": content, "mock": False}
                except urllib.error.HTTPError as exc:
                    if exc.code == 429:
                        info = self._classify_429(exc)
                        if info["quota_type"] == "daily":
                            raise RateLimitedError(
                                f"OpenRouter daily free-model quota exhausted on {candidate}: {info['provider_message']}",
                                details={
                                    "provider": "openrouter",
                                    "model": candidate,
                                    "quota_type": "daily",
                                    "provider_message": info["provider_message"],
                                    "reset_at": info["reset_at"],
                                },
                            ) from exc
                        saw_rate_limit = True
                        last_429_info = info
                        last_error = f"HTTP 429 on {candidate}"
                        if attempt < max_retries:
                            delay = info["retry_after"] if info["retry_after"] is not None else float(2**attempt)
                            self.sleep_fn(delay)
                            continue
                        break
                    if exc.code in (404, 503):
                        last_error = f"HTTP {exc.code} on {candidate}"
                        break
                    err_msg = self._extract_http_error_message(exc)
                    if self._is_spend_limit_error(exc.code, err_msg):
                        raise CostPolicyBlockedError(
                            f"OpenRouter blocked request on {candidate} (HTTP {exc.code}): {err_msg}. "
                            "Ensure you are using a $0 Google ':free' model.",
                            details={
                                "http_status": exc.code,
                                "model": candidate,
                                "provider_message": err_msg,
                            },
                        ) from exc
                    raise NetworkError(
                        f"OpenRouter HTTP {exc.code} on {candidate}: {err_msg}"
                    ) from exc
                except Exception as exc:
                    raise NetworkError(f"OpenRouter request failed: {exc}") from exc

        if saw_rate_limit:
            raise RateLimitedError(
                f"All Google :free models rate-limited ({last_error}).",
                details={
                    "provider": "openrouter",
                    "quota_type": last_429_info.get("quota_type", "per_minute"),
                    "provider_message": last_429_info.get("provider_message", last_error),
                    "reset_at": last_429_info.get("reset_at"),
                },
            )
        raise ModelUnavailableError(
            f"All Google :free models unavailable ({last_error})."
        )

    @classmethod
    def _classify_429(cls, exc: urllib.error.HTTPError) -> dict[str, Any]:
        """Classify an OpenRouter 429 as daily quota exhaustion vs transient per-minute."""
        provider_message = cls._extract_http_error_message(exc)
        headers_raw = getattr(exc, "headers", None)
        headers: dict[str, str] = {}
        if headers_raw is not None:
            for k, v in headers_raw.items():
                headers[str(k).lower()] = str(v).strip()

        retry_after: float | None = None
        ra_raw = headers.get("retry-after")
        if ra_raw:
            try:
                parsed_ra = float(ra_raw)
                if parsed_ra > 0:
                    retry_after = min(parsed_ra, MAX_RETRY_AFTER_SECONDS)
            except ValueError:
                pass

        remaining = headers.get("x-ratelimit-remaining")
        reset_at = headers.get("x-ratelimit-reset")
        lowered = provider_message.lower()
        daily_signals = (
            "free-models-per-day",
            "limit for free models",
            "per day",
            "daily limit",
            "daily quota",
        )
        is_daily = any(sig in lowered for sig in daily_signals)
        if not is_daily and remaining == "0" and reset_at:
            try:
                reset_num = float(reset_at)
                if reset_num > 1e12:
                    reset_num /= 1000.0
                if reset_num - time.time() > 60.0:
                    is_daily = True
            except ValueError:
                pass

        return {
            "quota_type": "daily" if is_daily else "per_minute",
            "provider_message": provider_message,
            "retry_after": retry_after,
            "reset_at": reset_at,
        }

    @staticmethod
    def _extract_http_error_message(exc: urllib.error.HTTPError) -> str:
        """Safely extract provider error message from an OpenRouter HTTPError."""
        raw = ""
        try:
            raw = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:
            raw = ""
        if raw:
            try:
                parsed = json.loads(raw)
                err = parsed.get("error")
                if isinstance(err, dict) and err.get("message"):
                    return str(err["message"])
                if isinstance(err, str) and err:
                    return err
            except Exception:
                pass
            return raw
        return str(exc.reason)

    @staticmethod
    def _is_spend_limit_error(code: int, message: str) -> bool:
        """Return True for OpenRouter HTTP 402/403 spend, credit, or key-limit errors."""
        if code == 402:
            return True
        if code == 403:
            lowered = message.lower()
            return any(kw in lowered for kw in ("key limit", "spend limit", "credit", "insufficient"))
        return False

    def _post_completion(self, model_id: str, messages: list[dict[str, str]]) -> str:
        body = json.dumps({"model": model_id, "messages": messages}).encode("utf-8")
        req = urllib.request.Request(
            OPENROUTER_CHAT_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/jeffureta/g-info-bot",
                "X-Title": "OpenMausBot-G",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        choices = payload.get("choices") or []
        if not choices:
            raise ModelUnavailableError(f"Empty choices returned by {model_id}")
        return str(choices[0].get("message", {}).get("content", "")).strip()
