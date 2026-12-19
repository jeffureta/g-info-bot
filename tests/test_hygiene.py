import re
import subprocess
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_USER_PATH_RE = re.compile(r"/Users/[A-Za-z0-9._-]+/")
_SECRET_PATTERNS = (
    ("OpenRouter API key", re.compile(r"sk-or-v1-[A-Za-z0-9]+")),
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("GitHub token", re.compile(r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("Private key header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    (
        "Hardcoded API key assignment",
        re.compile(r"(?:OPENROUTER_API_KEY|GEMINI_API_KEY)\s*=\s*[\"']?[A-Za-z0-9_-]{16,}"),
    ),
)
_FORBIDDEN_EXTENSIONS = (".key", ".pem", ".secret", ".token", ".db")


def _is_forbidden_filename(rel_path: str) -> bool:
    name = Path(rel_path).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if name.endswith(_FORBIDDEN_EXTENSIONS) or ".sqlite" in name:
        return True
    return False


class TestPublicHygiene(unittest.TestCase):
    def test_no_hardcoded_user_paths_or_secrets_in_tracked_files(self) -> None:
        out = subprocess.check_output(["git", "ls-files"], cwd=_REPO_ROOT, text=True)
        for rel in out.splitlines():
            if not rel or rel in {"tests/test_hygiene.py", ".githooks/pre-commit"}:
                continue
            self.assertFalse(_is_forbidden_filename(rel), f"Forbidden file tracked: {rel}")
            content = (_REPO_ROOT / rel).read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(_USER_PATH_RE.search(content), f"Hardcoded user path in {rel}")
            for label, pattern in _SECRET_PATTERNS:
                self.assertIsNone(pattern.search(content), f"{label} found in {rel}")

    def test_forbidden_filename_detection(self) -> None:
        for bad in (".env", ".env.local", "openrouter.key", "cert.pem", "api.secret", "auth.token", "data/g.db", "app.sqlite3"):
            self.assertTrue(_is_forbidden_filename(bad), f"Expected forbidden: {bad}")
        for ok in (".env.example", "README.md", "gctl/guard.py"):
            self.assertFalse(_is_forbidden_filename(ok), f"Expected allowed: {ok}")


if __name__ == "__main__":
    unittest.main()
