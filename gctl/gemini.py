"""Google AI Studio (Gemini API) free-tier fallback client."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from gctl import (
    AuthMissingError,
    CostPolicyBlockedError,
    ModelUnavailableError,
    NetworkError,
    RateLimitedError,
)
from gctl.guard import GEMINI_FREE_MODELS, ZeroCostGuard

GEMINI_GENERATE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiClient:
    """Stdlib-only Google AI Studio client gated by ZeroCostGuard."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key
        self.sleep_fn = sleep_fn

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        max_retries: int = 1,
        mock: bool = False,
    ) -> dict[str, Any]:
        """Send chat completion strictly to an allowlisted Google AI Studio free-tier model."""
        if model:
            candidates = [ZeroCostGuard.validate_gemini_model_id(model)]
        else:
            candidates = list(GEMINI_FREE_MODELS)

        if mock:
            last_user = next(
                (m["content"] for m in reversed(messages) if m.get("role") == "user"),
                "",
            )
            return {
                "provider": "gemini",
                "model": candidates[0],
                "content": f"[MOCK {candidates[0]}] Crisp answer for: {last_user}",
                "mock": True,
            }

        if not self.api_key:
            raise AuthMissingError(
                "Gemini API key not found. Set GEMINI_API_KEY or run 'gctl auth set --provider gemini'."
            )

        saw_rate_limit = False
        last_error = "No Google AI Studio free-tier models succeeded."

        for candidate in candidates:
            ZeroCostGuard.validate_gemini_model_id(candidate)
            for attempt in range(max_retries + 1):
                try:
                    content = self._post_generate_content(candidate, messages)
                    return {"provider": "gemini", "model": candidate, "content": content, "mock": False}
                except urllib.error.HTTPError as exc:
                    if exc.code == 429:
                        saw_rate_limit = True
                        last_error = f"HTTP 429 on {candidate}"
                        if attempt < max_retries:
                            self.sleep_fn(float(2**attempt))
                            continue
                        break
                    if exc.code in (404, 503):
                        last_error = f"HTTP {exc.code} on {candidate}"
                        break
                    err_msg = self._extract_http_error_message(exc)
                    if self._is_billing_or_policy_error(exc.code, err_msg):
                        raise CostPolicyBlockedError(
                            f"Google AI Studio blocked request on {candidate} (HTTP {exc.code}): {err_msg}.",
                            details={
                                "provider": "gemini",
                                "http_status": exc.code,
                                "model": candidate,
                                "provider_message": err_msg,
                            },
                        ) from exc
                    raise NetworkError(
                        f"Google AI Studio HTTP {exc.code} on {candidate}: {err_msg}"
                    ) from exc
                except Exception as exc:
                    raise NetworkError(f"Google AI Studio request failed: {exc}") from exc

        if saw_rate_limit:
            raise RateLimitedError(
                f"All Google AI Studio free-tier models rate-limited ({last_error}).",
                details={"provider": "gemini", "provider_message": last_error},
            )
        raise ModelUnavailableError(
            f"All Google AI Studio free-tier models unavailable ({last_error}).",
            details={"provider": "gemini", "provider_message": last_error},
        )

    @staticmethod
    def _build_payload(model_id: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        """Translate OpenAI-style messages into Gemini generateContent payload."""
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            text = str(msg.get("content", ""))
            if role == "system":
                if text:
                    system_parts.append(text)
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": text}]})
            else:
                contents.append({"role": "user", "parts": [{"text": text}]})

        sys_text = "\n\n".join(system_parts).strip()
        payload: dict[str, Any] = {"contents": contents}
        if sys_text:
            if model_id.startswith("gemma-"):
                prefix = f"System instructions:\n{sys_text}\n\n"
                if contents and contents[0]["role"] == "user":
                    contents[0]["parts"][0]["text"] = prefix + contents[0]["parts"][0]["text"]
                else:
                    contents.insert(0, {"role": "user", "parts": [{"text": prefix.strip()}]})
            else:
                payload["systemInstruction"] = {"parts": [{"text": sys_text}]}
        return payload

    @staticmethod
    def _extract_http_error_message(exc: urllib.error.HTTPError) -> str:
        raw = ""
        try:
            if exc.fp is not None:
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
    def _is_billing_or_policy_error(code: int, message: str) -> bool:
        if code == 402:
            return True
        if code == 403:
            lowered = message.lower()
            return any(
                kw in lowered
                for kw in ("billing", "spend", "credit", "quota", "permission", "insufficient")
            )
        return False

    def _post_generate_content(self, model_id: str, messages: list[dict[str, str]]) -> str:
        url = GEMINI_GENERATE_URL.format(model=model_id)
        body = json.dumps(self._build_payload(model_id, messages)).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": str(self.api_key),
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        candidates = payload.get("candidates") or []
        if not candidates:
            raise ModelUnavailableError(f"Empty candidates returned by {model_id}")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise ModelUnavailableError(f"Empty text returned by {model_id}")
        return text
