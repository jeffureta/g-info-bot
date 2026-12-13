import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
