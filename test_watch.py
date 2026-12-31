import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import watch


def page(n, extra=""):
    return "# Title\n" + "".join(
        f'### <a id="m-{i}" />Model {i}\n* **Model service name**: `system.ai.m-{i}`\n'
        f"Use the model service name `system.ai.m-{i}` in your requests\n" for i in range(n)
    ) + "A hosted `system.ai` model service does not identify your checkpoint.\n" + extra


HELIUM = '### <a id="gemini-helium" />Google Gemini Helium\n* **Model service name**: `system.ai.gemini-helium`\n'
FEED = """<rss><channel>
<item><title>DeepSeek V4.1 Flash 1214 Fast on Unity Gateway</title><link>https://x/fast</link><pubDate>Thu, 17 Dec 2026 00:00:00 GMT</pubDate></item>
<item><title>Google Gemini Helium is now available on Unity Gateway</title><link>https://x/helium</link><pubDate>Sat, 19 Dec 2026 00:00:00 GMT</pubDate></item>
</channel></rss>"""


class WatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "data" / "models.json"
        self.issues = []
        self.existing = []
        for p in (
            mock.patch.object(watch, "STATE", self.state),
            mock.patch.object(watch, "create_issue", lambda *a: self.issues.append(a)),
            mock.patch.object(watch, "list_issues", lambda *a: self.existing),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_check(self, markdown, feed=FEED):
        with mock.patch.object(watch, "fetch", lambda url: feed if url == watch.FEED else markdown):
            watch.check()

    def test_parse(self):
        models = watch.parse_models(page(2, HELIUM))
        self.assertEqual(set(models), {"system.ai.m-0", "system.ai.m-1", "system.ai.gemini-helium"})
        self.assertEqual(models["system.ai.gemini-helium"]["title"], "Google Gemini Helium")
        self.assertTrue(models["system.ai.gemini-helium"]["url"].endswith("#gemini-helium"))

    def test_first_run_then_notifies_once(self):
        self.run_check(page(12))
        self.assertEqual([i[2] for i in self.issues], ["watch-started"])
        self.issues.clear()
        self.run_check(page(12, HELIUM))
        self.assertEqual(len(self.issues), 1)
        self.assertIn("Google Gemini Helium", self.issues[0][0])
        self.assertIn("https://x/helium", self.issues[0][1])
        self.run_check(page(12))
        self.run_check(page(12, HELIUM))
        self.assertEqual(len(self.issues), 1)

    def test_no_duplicate_when_state_was_not_saved(self):
        self.run_check(page(12))
        self.issues.clear()
        self.existing = [{"number": 1, "body": "`system.ai.gemini-helium`"}]
        self.run_check(page(12, HELIUM))
        self.assertEqual(self.issues, [])
        self.assertIn("system.ai.gemini-helium", json.loads(self.state.read_text())["seen"])

    def test_broken_page_keeps_state(self):
        self.run_check(page(30))
        before = self.state.read_text()
        for bad in ("", page(11)):
            with self.assertRaises(ValueError):
                self.run_check(bad)
        self.assertEqual(self.state.read_text(), before)

    def test_bad_feed_still_notifies(self):
        self.run_check(page(12))
        self.issues.clear()
        self.run_check(page(12, HELIUM), feed="not xml")
        self.assertEqual(len(self.issues), 1)

    def test_announcement_does_not_match_longer_name(self):
        self.assertIsNone(watch.find_announcement("DeepSeek V4.1 Flash", FEED))
        self.assertEqual(watch.find_announcement("DeepSeek V4.1 Flash 1214 Fast", FEED)[1], "https://x/fast")

    def test_error_issue_not_repeated(self):
        watch.report_error(ValueError("x"))
        self.existing = [{"number": 1, "body": ""}]
        watch.report_error(ValueError("x"))
        self.assertEqual(len(self.issues), 1)


if __name__ == "__main__":
    unittest.main()
