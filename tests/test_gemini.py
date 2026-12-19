import io
import unittest
import urllib.error
from unittest import mock

from gctl import (
    AuthMissingError,
    CostPolicyBlockedError,
    ModelUnavailableError,
    RateLimitedError,
)
from gctl.gemini import GeminiClient


class TestGeminiClient(unittest.TestCase):
    def test_mock_chat_returns_gemini_provider_and_default_model(self) -> None:
        client = GeminiClient()
        res = client.chat([{"role": "user", "content": "Hello"}], mock=True)
        self.assertTrue(res["mock"])
        self.assertEqual(res["provider"], "gemini")
        self.assertEqual(res["model"], "gemini-3.5-flash-lite")
        self.assertIn("Hello", res["content"])

    def test_blocked_model_rejected_before_network(self) -> None:
        client = GeminiClient(api_key="test-key")
        with self.assertRaises(CostPolicyBlockedError):
            client.chat([{"role": "user", "content": "Hi"}], model="gemini-2.5-pro")

    def test_missing_api_key_raises(self) -> None:
        client = GeminiClient(api_key=None)
        with self.assertRaises(AuthMissingError):
            client.chat([{"role": "user", "content": "Hi"}])

    def test_payload_uses_system_instruction_for_gemini_and_folds_for_gemma(self) -> None:
        messages = [
            {"role": "system", "content": "Be crisp."},
            {"role": "user", "content": "What is 2+2?"},
            {"role": "assistant", "content": "4"},
            {"role": "user", "content": "And 3+3?"},
        ]
        gemini_payload = GeminiClient._build_payload("gemini-2.5-flash", messages)
        self.assertEqual(gemini_payload["systemInstruction"], {"parts": [{"text": "Be crisp."}]})
        self.assertEqual(gemini_payload["contents"][0]["role"], "user")
        self.assertEqual(gemini_payload["contents"][1]["role"], "model")

        gemma_payload = GeminiClient._build_payload("gemma-3-27b-it", messages)
        self.assertNotIn("systemInstruction", gemma_payload)
        self.assertIn("Be crisp.", gemma_payload["contents"][0]["parts"][0]["text"])
        self.assertIn("What is 2+2?", gemma_payload["contents"][0]["parts"][0]["text"])

    def test_retry_429_and_rotate_across_free_tier_models(self) -> None:
        sleeps: list[float] = []
        client = GeminiClient(api_key="test-key", sleep_fn=sleeps.append)
        err_429 = urllib.error.HTTPError("https://generativelanguage.googleapis.com", 429, "Too Many Requests", {}, None)
        err_503 = urllib.error.HTTPError("https://generativelanguage.googleapis.com", 503, "Unavailable", {}, None)
        with mock.patch.object(
            client,
            "_post_generate_content",
            side_effect=[err_429, err_429, err_503, "Gemma 3 answer"],
        ):
            res = client.chat([{"role": "user", "content": "Hi"}], max_retries=1)
        self.assertEqual(res["provider"], "gemini")
        self.assertEqual(res["model"], "gemma-4-26b-a4b-it")
        self.assertEqual(res["content"], "Gemma 3 answer")
        self.assertEqual(sleeps, [1.0])

    def test_403_billing_or_quota_blocked_raises_cost_policy_blocked(self) -> None:
        client = GeminiClient(api_key="test-key")
        err_403 = urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com",
            403,
            "Forbidden",
            {},
            io.BytesIO(b'{"error": {"message": "Billing account not enabled"}}'),
        )
        with mock.patch.object(client, "_post_generate_content", side_effect=err_403):
            with self.assertRaises(CostPolicyBlockedError):
                client.chat([{"role": "user", "content": "Hi"}], model="gemini-2.5-flash")

    def test_exhausted_models_raise_rate_limited_or_unavailable(self) -> None:
        client = GeminiClient(api_key="test-key", sleep_fn=lambda _: None)
        err_429 = urllib.error.HTTPError("https://generativelanguage.googleapis.com", 429, "Too Many Requests", {}, None)
        with mock.patch.object(client, "_post_generate_content", side_effect=err_429):
            with self.assertRaises(RateLimitedError):
                client.chat([{"role": "user", "content": "Hi"}], model="gemini-3.5-flash-lite", max_retries=0)

        err_503 = urllib.error.HTTPError("https://generativelanguage.googleapis.com", 503, "Unavailable", {}, None)
        with mock.patch.object(client, "_post_generate_content", side_effect=err_503):
            with self.assertRaises(ModelUnavailableError):
                client.chat([{"role": "user", "content": "Hi"}], model="gemini-3.5-flash-lite", max_retries=0)


if __name__ == "__main__":
    unittest.main()
