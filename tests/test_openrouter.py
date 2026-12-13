import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from gctl import (
    AuthMissingError,
    CostPolicyBlockedError,
    ModelUnavailableError,
    RateLimitedError,
)
from gctl.openrouter import DEFAULT_MOCK_MODEL, OpenRouterClient


class TestOpenRouterClient(unittest.TestCase):
    def test_mock_models_and_chat(self) -> None:
        client = OpenRouterClient()
        models = client.list_google_free_models(mock=True)
        self.assertEqual(models[0]["id"], DEFAULT_MOCK_MODEL)
        res = client.chat([{"role": "user", "content": "Hello"}], mock=True)
        self.assertTrue(res["mock"])
        self.assertEqual(res["model"], DEFAULT_MOCK_MODEL)
        self.assertIn("Hello", res["content"])

    def test_blocked_model_rejected_before_network(self) -> None:
        client = OpenRouterClient(api_key="test-key")
        with self.assertRaises(CostPolicyBlockedError):
            client.chat([{"role": "user", "content": "Hi"}], model="google/gemini-2.5-pro")

    def test_missing_api_key_raises(self) -> None:
        client = OpenRouterClient(api_key=None)
        with self.assertRaises(AuthMissingError):
            client.chat([{"role": "user", "content": "Hi"}], model=DEFAULT_MOCK_MODEL)

    def test_retry_429_and_rotate_to_next_google_free_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "catalog_cache.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "fetched_at": 9999999999.0,
                        "models": [
                            {"id": "google/gemma-4-31b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                            {"id": "google/gemma-4-26b-a4b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            sleeps: list[float] = []
            client = OpenRouterClient(
                api_key="test-key",
                cache_path=cache_path,
                sleep_fn=sleeps.append,
            )
            err_429 = urllib.error.HTTPError("https://openrouter.ai", 429, "Too Many Requests", {}, None)
            with mock.patch.object(
                client,
                "_post_completion",
                side_effect=[err_429, err_429, "Rotated answer"],
            ):
                res = client.chat([{"role": "user", "content": "Hi"}], max_retries=1)
            self.assertEqual(res["model"], "google/gemma-4-26b-a4b-it:free")
            self.assertEqual(res["content"], "Rotated answer")
            self.assertEqual(res["provider"], "openrouter")
            self.assertEqual(sleeps, [1.0])

    def test_daily_429_fails_fast_without_sleep_or_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "catalog_cache.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "fetched_at": 9999999999.0,
                        "models": [
                            {"id": "google/gemma-4-31b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                            {"id": "google/gemma-4-26b-a4b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            sleeps: list[float] = []
            client = OpenRouterClient(
                api_key="test-key",
                cache_path=cache_path,
                sleep_fn=sleeps.append,
            )
            err_429 = urllib.error.HTTPError(
                "https://openrouter.ai",
                429,
                "Too Many Requests",
                {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "9999999999"},
                io.BytesIO(
                    b'{"error": {"message": "Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day"}}'
                ),
            )
            with mock.patch.object(client, "_post_completion", side_effect=[err_429]) as post_mock:
                with self.assertRaises(RateLimitedError) as ctx:
                    client.chat([{"role": "user", "content": "Hi"}], max_retries=2)
            self.assertEqual(post_mock.call_count, 1)
            self.assertEqual(sleeps, [])
            self.assertEqual(ctx.exception.details.get("provider"), "openrouter")
            self.assertEqual(ctx.exception.details.get("quota_type"), "daily")

    def test_per_minute_429_honors_capped_retry_after_and_rotates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "catalog_cache.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "fetched_at": 9999999999.0,
                        "models": [
                            {"id": "google/gemma-4-31b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                            {"id": "google/gemma-4-26b-a4b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            sleeps: list[float] = []
            client = OpenRouterClient(
                api_key="test-key",
                cache_path=cache_path,
                sleep_fn=sleeps.append,
            )
            err_429 = urllib.error.HTTPError(
                "https://openrouter.ai",
                429,
                "Too Many Requests",
                {"Retry-After": "30"},
                io.BytesIO(b'{"error": {"message": "Rate limit exceeded: free-models-per-min"}}'),
            )
            with mock.patch.object(
                client,
                "_post_completion",
                side_effect=[err_429, err_429, "Recovered"],
            ):
                res = client.chat([{"role": "user", "content": "Hi"}], max_retries=1)
            self.assertEqual(res["model"], "google/gemma-4-26b-a4b-it:free")
            self.assertEqual(res["content"], "Recovered")
            self.assertEqual(sleeps, [4.0])

    def test_402_raises_cost_policy_blocked(self) -> None:
        client = OpenRouterClient(api_key="test-key")
        err_402 = urllib.error.HTTPError(
            "https://openrouter.ai",
            402,
            "Payment Required",
            {},
            io.BytesIO(b'{"error": {"message": "Insufficient credits"}}'),
        )
        with mock.patch.object(client, "_post_completion", side_effect=err_402):
            with self.assertRaises(CostPolicyBlockedError):
                client.chat([{"role": "user", "content": "Hi"}], model=DEFAULT_MOCK_MODEL)

    def test_exhausted_models_raise_rate_limited_or_unavailable(self) -> None:
        client = OpenRouterClient(api_key="test-key", sleep_fn=lambda _: None)
        err_429 = urllib.error.HTTPError("https://openrouter.ai", 429, "Too Many Requests", {}, None)
        with mock.patch.object(client, "_post_completion", side_effect=err_429):
            with self.assertRaises(RateLimitedError):
                client.chat([{"role": "user", "content": "Hi"}], model=DEFAULT_MOCK_MODEL, max_retries=0)

        err_503 = urllib.error.HTTPError("https://openrouter.ai", 503, "Unavailable", {}, None)
        with mock.patch.object(client, "_post_completion", side_effect=err_503):
            with self.assertRaises(ModelUnavailableError):
                client.chat([{"role": "user", "content": "Hi"}], model=DEFAULT_MOCK_MODEL, max_retries=0)


if __name__ == "__main__":
    unittest.main()
