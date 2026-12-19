import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gctl import RateLimitedError
from gctl.cli import main
from gctl.openrouter import DEFAULT_MOCK_MODEL


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(argv)
        return code, json.loads(buf.getvalue())

    def test_doctor_and_models_mock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, doc = self._run_cli(["doctor", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(doc["ok"])
            self.assertIn("key_source", doc)

            code, mods = self._run_cli(["models", "--mock", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(mods["models"][0]["id"], DEFAULT_MOCK_MODEL)

    def test_ask_mock_persists_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, ans = self._run_cli(
                ["ask", "What is the capital of Japan?", "--mock", "--session", "s1", "--data-dir", tmp, "--json"]
            )
            self.assertEqual(code, 0)
            self.assertTrue(ans["ok"])
            self.assertEqual(ans["model"], DEFAULT_MOCK_MODEL)

            code, hist = self._run_cli(["history", "--session", "s1", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(len(hist["messages"]), 2)
            self.assertEqual(hist["messages"][0]["role"], "user")
            self.assertEqual(hist["messages"][1]["role"], "assistant")

    def test_blocked_model_returns_exit_code_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, err = self._run_cli(
                ["ask", "Hi", "--model", "google/gemini-2.5-pro", "--mock", "--data-dir", tmp, "--json"]
            )
            self.assertEqual(code, 2)
            self.assertFalse(err["ok"])
            self.assertEqual(err["error"]["code"], "COST_POLICY_BLOCKED")

    def test_auth_status_missing_returns_exit_code_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_primary = Path(tmp) / "gctl" / "openrouter.key"
            missing_fallback = Path(tmp) / "metactl" / "openrouter.key"
            with (
                mock.patch.dict(os.environ, {}, clear=True),
                mock.patch("gctl.cli.DEFAULT_KEY_PATH", missing_primary),
                mock.patch("gctl.cli.FALLBACK_KEY_PATH", missing_fallback),
            ):
                code, res = self._run_cli(["auth", "status", "--json"])
            self.assertEqual(code, 3)
            self.assertFalse(res["ok"])
            self.assertEqual(res["key_source"], "missing")

    def test_doctor_reports_gemini_key_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, doc = self._run_cli(["doctor", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertIn("gemini_api_key_configured", doc)
            self.assertIn("gemini_key_source", doc)

    def test_ask_provider_gemini_mock_and_blocked_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, ans = self._run_cli(
                ["ask", "Hi", "--provider", "gemini", "--mock", "--data-dir", tmp, "--json"]
            )
            self.assertEqual(code, 0)
            self.assertEqual(ans["provider"], "gemini")
            self.assertEqual(ans["model"], "gemini-3.5-flash-lite")

            code, err = self._run_cli(
                ["ask", "Hi", "--provider", "gemini", "--model", "gemini-2.5-pro", "--mock", "--data-dir", tmp, "--json"]
            )
            self.assertEqual(code, 2)
            self.assertEqual(err["error"]["code"], "COST_POLICY_BLOCKED")

    def test_ask_auto_falls_back_to_gemini_on_openrouter_daily_429(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            daily_err = RateLimitedError(
                "OpenRouter daily free-model quota exhausted",
                details={"provider": "openrouter", "quota_type": "daily"},
            )
            with (
                mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-key", "GEMINI_API_KEY": "gem-key"}, clear=True),
                mock.patch("gctl.cli.OpenRouterClient.chat", side_effect=daily_err),
                mock.patch(
                    "gctl.cli.GeminiClient.chat",
                    return_value={
                        "provider": "gemini",
                        "model": "gemini-2.5-flash",
                        "content": "Fallback answer",
                        "mock": False,
                    },
                ),
            ):
                code, res = self._run_cli(["ask", "What is 2+2?", "--session", "s-fb", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(res["ok"])
            self.assertEqual(res["provider"], "gemini")
            self.assertTrue(res["fallback_used"])
            self.assertEqual(res["model"], "gemini-2.5-flash")
            self.assertTrue(any("fallback" in w.lower() for w in res["warnings"]))

    def test_ask_auto_without_gemini_key_returns_exit_code_4_with_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_gem = Path(tmp) / "gctl" / "gemini.key"
            daily_err = RateLimitedError(
                "OpenRouter daily free-model quota exhausted",
                details={"provider": "openrouter", "quota_type": "daily"},
            )
            with (
                mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-key"}, clear=True),
                mock.patch("gctl.cli.DEFAULT_GEMINI_KEY_PATH", missing_gem),
                mock.patch("gctl.cli.OpenRouterClient.chat", side_effect=daily_err),
            ):
                code, err = self._run_cli(["ask", "What is 2+2?", "--data-dir", tmp, "--json"])
            self.assertEqual(code, 4)
            self.assertFalse(err["ok"])
            self.assertEqual(err["error"]["code"], "RATE_LIMITED")
            self.assertFalse(err["error"]["details"]["fallback_attempted"])
            self.assertIn("gctl auth set --provider gemini", err["error"]["details"]["hint"])


if __name__ == "__main__":
    unittest.main()
