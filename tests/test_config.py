import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gctl import AuthMissingError
from gctl.config import (
    check_key_permissions,
    load_api_key,
    load_gemini_api_key,
    resolve_gemini_key_status,
    resolve_key_status,
    save_api_key,
    save_gemini_api_key,
)


class TestConfig(unittest.TestCase):
    def test_save_api_key_writes_0600(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key_path = Path(tmp) / "gctl" / "openrouter.key"
            saved = save_api_key("  test-key-123  ", key_path=key_path)
            self.assertEqual(saved, key_path)
            self.assertEqual(key_path.read_text(encoding="utf-8").strip(), "test-key-123")
            self.assertTrue(check_key_permissions(key_path))
            self.assertEqual(stat.S_IMODE(key_path.stat().st_mode), 0o600)

    def test_load_api_key_precedence_env_gctl_metactl_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gctl_key = Path(tmp) / "gctl" / "openrouter.key"
            meta_key = Path(tmp) / "metactl" / "openrouter.key"
            save_api_key("meta-fallback-key", key_path=meta_key)

            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    load_api_key(key_path=gctl_key, fallback_key_path=meta_key),
                    "meta-fallback-key",
                )
                status = resolve_key_status(key_path=gctl_key, fallback_key_path=meta_key)
                self.assertTrue(status["configured"])
                self.assertEqual(status["source"], "metactl_fallback")

                save_api_key("gctl-primary-key", key_path=gctl_key)
                self.assertEqual(
                    load_api_key(key_path=gctl_key, fallback_key_path=meta_key),
                    "gctl-primary-key",
                )
                status = resolve_key_status(key_path=gctl_key, fallback_key_path=meta_key)
                self.assertEqual(status["source"], "gctl")

            with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "env-key-999"}, clear=True):
                self.assertEqual(
                    load_api_key(key_path=gctl_key, fallback_key_path=meta_key),
                    "env-key-999",
                )
                status = resolve_key_status(key_path=gctl_key, fallback_key_path=meta_key)
                self.assertEqual(status["source"], "env")

    def test_load_api_key_missing_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gctl_key = Path(tmp) / "gctl" / "openrouter.key"
            meta_key = Path(tmp) / "metactl" / "openrouter.key"
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(AuthMissingError):
                    load_api_key(key_path=gctl_key, fallback_key_path=meta_key)
                status = resolve_key_status(key_path=gctl_key, fallback_key_path=meta_key)
                self.assertFalse(status["configured"])
                self.assertEqual(status["source"], "missing")

    def test_gemini_key_save_load_precedence_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gem_key = Path(tmp) / "gctl" / "gemini.key"
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(AuthMissingError):
                    load_gemini_api_key(key_path=gem_key)
                status = resolve_gemini_key_status(key_path=gem_key)
                self.assertFalse(status["configured"])
                self.assertEqual(status["source"], "missing")

                saved = save_gemini_api_key("  gemini-file-key  ", key_path=gem_key)
                self.assertEqual(saved, gem_key)
                self.assertEqual(stat.S_IMODE(gem_key.stat().st_mode), 0o600)
                self.assertEqual(load_gemini_api_key(key_path=gem_key), "gemini-file-key")
                status = resolve_gemini_key_status(key_path=gem_key)
                self.assertTrue(status["configured"])
                self.assertEqual(status["source"], "gctl")
                self.assertTrue(status["permissions_0600"])

            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-env-key"}, clear=True):
                self.assertEqual(load_gemini_api_key(key_path=gem_key), "gemini-env-key")
                status = resolve_gemini_key_status(key_path=gem_key)
                self.assertTrue(status["configured"])
                self.assertEqual(status["source"], "env")


if __name__ == "__main__":
    unittest.main()
