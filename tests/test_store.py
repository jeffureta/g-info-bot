import sqlite3
import tempfile
import unittest
from pathlib import Path

from gctl.store import SessionStore


class TestSessionStore(unittest.TestCase):
    def test_wal_mode_and_roundtrip_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "g.db"
            store = SessionStore(db_path)

            with sqlite3.connect(db_path) as conn:
                mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
                self.assertEqual(mode.lower(), "wal")

            store.ensure_session("s1", title="Test Session")
            store.add_message("s1", "user", "First question")
            store.add_message(
                "s1",
                "assistant",
                "First answer",
                model="google/gemma-4-31b-it:free",
                sources=[{"title": "Wiki", "url": "https://en.wikipedia.org/wiki/Test"}],
            )
            store.add_message("s1", "user", "Second question")

            recent = store.get_recent_messages("s1", limit=2)
            self.assertEqual(len(recent), 2)
            self.assertEqual(recent[0]["content"], "First answer")
            self.assertEqual(recent[0]["model"], "google/gemma-4-31b-it:free")
            self.assertEqual(recent[0]["sources"][0]["title"], "Wiki")
            self.assertEqual(recent[1]["content"], "Second question")

            sessions = store.list_sessions()
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0]["id"], "s1")


if __name__ == "__main__":
    unittest.main()
