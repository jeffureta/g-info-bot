import unittest
from unittest import mock

from gctl.web_lookup import FreeWebLookup


class TestFreeWebLookup(unittest.TestCase):
    def test_search_combines_and_deduplicates_wiki_and_ddg(self) -> None:
        wiki_payload = {
            "pages": [
                {
                    "key": "Tokyo",
                    "title": "Tokyo",
                    "excerpt": "<b>Tokyo</b> is the capital of Japan.",
                }
            ]
        }
        ddg_payload = {
            "Heading": "Tokyo",
            "AbstractText": "Tokyo is Japan's capital.",
            "AbstractURL": "https://en.wikipedia.org/wiki/Tokyo",
        }
        with mock.patch("gctl.web_lookup._fetch_json", side_effect=[wiki_payload, ddg_payload]):
            results, warnings = FreeWebLookup.search("Tokyo", max_results=3)

        self.assertEqual(warnings, [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["snippet"], "Tokyo is the capital of Japan.")
        self.assertEqual(results[0]["source"], "wikipedia")

    def test_search_collects_warnings_on_partial_failure(self) -> None:
        ddg_payload = {
            "Heading": "Python",
            "AbstractText": "Python is a programming language.",
            "AbstractURL": "https://www.python.org/",
        }
        with mock.patch(
            "gctl.web_lookup._fetch_json",
            side_effect=[RuntimeError("wiki down"), ddg_payload],
        ):
            results, warnings = FreeWebLookup.search("Python", max_results=3)

        self.assertEqual(len(warnings), 1)
        self.assertIn("Wikipedia lookup failed", warnings[0])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source"], "duckduckgo")


if __name__ == "__main__":
    unittest.main()
