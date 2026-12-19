import unittest

from gctl import CostPolicyBlockedError
from gctl.guard import ZeroCostGuard


class TestZeroCostGuard(unittest.TestCase):
    def test_validate_model_id_accepts_google_free(self) -> None:
        self.assertEqual(
            ZeroCostGuard.validate_model_id("google/gemma-4-31b-it:free"),
            "google/gemma-4-31b-it:free",
        )
        self.assertEqual(
            ZeroCostGuard.validate_model_id("  google/gemini-2.5-flash:free  "),
            "google/gemini-2.5-flash:free",
        )

    def test_validate_model_id_blocks_paid_or_non_google(self) -> None:
        for bad in ("google/gemini-2.5-pro", "meta/muse-ember-1.1:free", "", "openai/gpt-4o:free"):
            with self.assertRaises(CostPolicyBlockedError):
                ZeroCostGuard.validate_model_id(bad)

    def test_validate_pricing_rejects_non_zero_or_unparseable(self) -> None:
        ZeroCostGuard.validate_pricing({"prompt": "0", "completion": 0, "request": None})
        with self.assertRaises(CostPolicyBlockedError):
            ZeroCostGuard.validate_pricing({"prompt": "0.0001", "completion": "0"})
        with self.assertRaises(CostPolicyBlockedError):
            ZeroCostGuard.validate_pricing({"prompt": "not-a-number"})

    def test_rank_google_free_models_orders_gemini_then_gemma_by_size(self) -> None:
        models = [
            {"id": "google/gemma-4-26b-a4b-it:free", "context_length": 131072, "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "google/gemma-4-31b-it:free", "context_length": 131072, "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "google/gemini-2.5-flash:free", "context_length": 1048576, "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "google/gemini-2.5-pro", "context_length": 1048576, "pricing": {"prompt": "1.25", "completion": "5.0"}},
            {"id": "meta-llama/llama-3.3-70b-instruct:free", "context_length": 131072, "pricing": {"prompt": "0", "completion": "0"}},
        ]
        ranked = ZeroCostGuard.rank_google_free_models(models)
        self.assertEqual(
            [m["id"] for m in ranked],
            [
                "google/gemini-2.5-flash:free",
                "google/gemma-4-31b-it:free",
                "google/gemma-4-26b-a4b-it:free",
            ],
        )

    def test_validate_gemini_model_id_accepts_allowlisted_and_normalizes(self) -> None:
        self.assertEqual(ZeroCostGuard.validate_gemini_model_id("gemini-3.5-flash-lite"), "gemini-3.5-flash-lite")
        self.assertEqual(ZeroCostGuard.validate_gemini_model_id("gemma-4-31b-it"), "gemma-4-31b-it")
        self.assertEqual(ZeroCostGuard.validate_gemini_model_id("gemma-4-26b-a4b-it"), "gemma-4-26b-a4b-it")
        self.assertEqual(ZeroCostGuard.validate_gemini_model_id("  models/gemini-3.5-flash-lite  "), "gemini-3.5-flash-lite")

    def test_validate_gemini_model_id_blocks_non_allowlisted(self) -> None:
        for bad in ("gemini-2.5-pro", "google/gemma-4-31b-it:free", "gpt-4o", ""):
            with self.assertRaises(CostPolicyBlockedError):
                ZeroCostGuard.validate_gemini_model_id(bad)


if __name__ == "__main__":
    unittest.main()
