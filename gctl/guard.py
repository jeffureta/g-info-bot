"""Strict $0 Google :free policy enforcement and deterministic model ranking."""

from __future__ import annotations

import re
from typing import Any

from gctl import CostPolicyBlockedError

_PARAM_RE = re.compile(r"(\d+(?:\.\d+)?)b\b", re.IGNORECASE)
_PRICING_FIELDS = ("prompt", "completion", "request", "image")
_ALLOWED_PREFIXES = ("google/",)
GEMINI_FREE_MODELS = ("gemini-3.5-flash-lite", "gemma-4-31b-it", "gemma-4-26b-a4b-it")


class ZeroCostGuard:
    """Enforces that only $0 Google (:free) models on OpenRouter are used."""

    @staticmethod
    def validate_model_id(model_id: str) -> str:
        """Validate that model_id is a Google :free model."""
        cleaned = (model_id or "").strip()
        if not cleaned.startswith(_ALLOWED_PREFIXES) or not cleaned.endswith(":free"):
            raise CostPolicyBlockedError(
                f"Blocked model '{cleaned}': only 'google/*:free' models are permitted.",
                details={"model": cleaned},
            )
        return cleaned

    @staticmethod
    def validate_gemini_model_id(model_id: str) -> str:
        """Validate that model_id is in the strict $0 Google AI Studio allowlist."""
        cleaned = (model_id or "").strip()
        if cleaned.startswith("models/"):
            cleaned = cleaned[len("models/") :]
        if cleaned not in GEMINI_FREE_MODELS:
            raise CostPolicyBlockedError(
                f"Blocked Gemini model '{cleaned}': only {GEMINI_FREE_MODELS} are permitted.",
                details={"model": cleaned, "provider": "gemini"},
            )
        return cleaned

    @staticmethod
    def validate_pricing(pricing: dict[str, Any] | None) -> None:
        """Verify all pricing fields in an OpenRouter model entry are zero."""
        if not pricing:
            return
        for field in _PRICING_FIELDS:
            if field not in pricing or pricing[field] is None:
                continue
            try:
                cost = float(pricing[field])
            except (TypeError, ValueError) as exc:
                raise CostPolicyBlockedError(
                    f"Blocked model with unparseable '{field}' pricing: {pricing[field]!r}",
                    details={"field": field, "value": pricing[field]},
                ) from exc
            if cost != 0.0:
                raise CostPolicyBlockedError(
                    f"Blocked non-zero '{field}' pricing ({cost}); strictly $0 only.",
                    details={"field": field, "cost": cost},
                )

    @classmethod
    def rank_google_free_models(cls, models: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Filter to valid Google :free models and rank by capability tier."""
        valid: list[dict[str, Any]] = []
        for entry in models:
            model_id = str(entry.get("id", ""))
            try:
                cls.validate_model_id(model_id)
                cls.validate_pricing(entry.get("pricing"))
            except CostPolicyBlockedError:
                continue
            valid.append(entry)

        def _sort_key(entry: dict[str, Any]) -> tuple[int, float, int, int, str]:
            mid = str(entry.get("id", "")).lower()
            match = _PARAM_RE.search(mid)
            params_b = float(match.group(1)) if match else 0.0
            is_instruct = 1 if ("-it" in mid or "instruct" in mid) else 0
            ctx = int(entry.get("context_length") or 0)
            if mid.startswith("google/gemini-"):
                tier = 0
            elif mid.startswith("google/gemma-"):
                tier = 1
            else:
                tier = 2
            return (tier, -params_b, -ctx, -is_instruct, mid)

        return sorted(valid, key=_sort_key)
