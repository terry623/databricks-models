import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import watch


def entry(title, body="Details.", date="December 1, 2026"):
    return f'### {title}\n\n**{date}**\n\n{body}\n\n'


BASE = "# Unity Gateway release notes\n\n## December 2026\n\n" + entry(
    "Zhipu AI GLM 5.4 is now available on Unity Gateway") + entry("Request-level cost tracking (Beta)")
HELIUM = entry("Google Gemini Helium is now available on Unity Gateway",
               "Use `system.ai.gemini-helium`.", "December 19, 2026")


class ClassifyTest(unittest.TestCase):
    def model(self, title, body="Details."):
        return watch.parse_entries(entry(title, body))[0]["model"]

    def test_models(self):
        for title, name in {
            "Google Gemini Helium is now available on Unity Gateway": "Google Gemini Helium",
            "DeepSeek V4.1 Flash 1214 Fast on Unity Gateway": "DeepSeek V4.1 Flash 1214 Fast",
            "DeepSeek V4.1 Flash (1214) is now available on Unity Gateway": "DeepSeek V4.1 Flash (1214)",
            "OpenAI GPT-6.2 Astra and Sol are now available on Unity Gateway": "OpenAI GPT-6.2 Astra and Sol",
            "Google Gemini 3.8 Flash now available as a Databricks-hosted model": "Google Gemini 3.8 Flash",
        }.items():
            self.assertEqual(self.model(title), name)

    def test_not_models(self):
        for title in (
            "Request-level cost tracking (Beta)",
            "TypeSafe AI Jev 1.14.0 is now a legacy model",
            "GPT, Gemini, GLM, Kimi, and DeepSeek models support the Anthropic Messages API",
            "Bring your own ChatGPT subscription to Codex with Unity Gateway",
            "Connect coding agents to Unity Gateway with the `ug` CLI",
            "Unity Gateway is now generally available",
            "Unity Gateway supports Amazon Bedrock Mantle",
            "Consumer access to query Unity Gateway services is generally available",
        ):
            self.assertIsNone(self.model(title), title)

    def test_body_is_ignored(self):
        body = "You can access this model using [Foundation Model APIs](/x)."
        self.assertIsNone(self.model("Introducing Foo 9", body))

    def test_link_and_date(self):
        e = watch.parse_entries(entry('<a id="x" />TypeSafe AI Jev 1.16.0 is now available on Unity Gateway'))[0]
        self.assertEqual(e["url"], watch.PAGE + "#typesafe-ai-jev-1160-is-now-available-on-unity-gateway")
        self.assertEqual(e["date"], "2026-12-01")


class CheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "data" / "announcements.json"
        self.issues = []
        self.existing = []
        for p in (
            mock.patch.object(watch, "STATE", self.state),
            mock.patch.object(watch, "create_issue", lambda *a: self.issues.append(a)),
            mock.patch.object(watch, "list_issues", lambda *a: self.existing),
            mock.patch("builtins.print"),
            mock.patch.dict("os.environ", {"TEAMS_WEBHOOK_URL": ""}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_check(self, markdown):
        with mock.patch.object(watch, "fetch", lambda url: markdown):
            watch.check()

    def start(self):
        self.run_check(BASE)
        self.assertEqual([i[2] for i in self.issues], [watch.LABEL_START])
        self.issues.clear()

    def test_notifies_once(self):
        self.start()
        self.run_check(HELIUM + BASE)
        self.assertEqual(len(self.issues), 1)
        title, body, _ = self.issues[0]
        self.assertEqual(title, "新模型上架：Google Gemini Helium")
        self.assertIn("2026-12-19", body)
        self.assertIn("`system.ai.gemini-helium`", body)
        self.run_check(BASE)
        self.run_check(HELIUM + BASE)
        self.assertEqual(len(self.issues), 1)

    def test_feature_entry_is_silent(self):
        self.start()
        self.run_check(entry("New dashboard (Beta)") + BASE)
        self.assertEqual(self.issues, [])

    def test_no_duplicate_when_state_was_not_saved(self):
        self.start()
        before = self.state.read_text()
        self.run_check(HELIUM + BASE)
        self.existing = [{"number": 1, "body": self.issues[0][1]}]
        self.state.write_text(before)
        self.run_check(HELIUM + BASE)
        self.assertEqual(len(self.issues), 1)
        self.assertIn("google gemini helium", json.loads(self.state.read_text())["seen"])

    def test_new_year_page_without_old_entries(self):
        self.start()
        self.run_check(HELIUM)
        self.assertEqual(len(self.issues), 1)

    def test_broken_page(self):
        self.start()
        before = self.state.read_text()
        for bad in ("", "<html></html>", entry("Feature (Beta)") * 20):
            with self.assertRaises(ValueError):
                self.run_check(bad)
        self.assertEqual(self.state.read_text(), before)

    def test_error_issue_not_repeated(self):
        watch.report_error(ValueError("x"))
        self.existing = [{"number": 1, "body": ""}]
        watch.report_error(ValueError("x"))
        self.assertEqual(len(self.issues), 1)

    def test_teams_replaces_issue(self):
        self.start()
        with mock.patch.dict("os.environ", {"TEAMS_WEBHOOK_URL": "https://example.com/hook"}), \
                mock.patch("urllib.request.urlopen") as urlopen:
            self.run_check(HELIUM + BASE)
            self.run_check(HELIUM + BASE)
        self.assertEqual(self.issues, [])
        urlopen.assert_called_once()
        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://example.com/hook")
        card = json.loads(req.data)["attachments"][0]["content"]
        self.assertEqual(card["body"][1]["text"], "新模型上架：1 個")
        self.assertEqual(card["body"][2]["selectAction"]["url"],
                         watch.PAGE + "#google-gemini-helium-is-now-available-on-unity-gateway")

    def test_teams_failure_retries_next_time_and_hides_url(self):
        self.start()
        before = self.state.read_text()
        with mock.patch.dict("os.environ", {"TEAMS_WEBHOOK_URL": "bad-url?sig=secret"}):
            with self.assertRaises(RuntimeError) as caught:
                self.run_check(HELIUM + BASE)
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(self.state.read_text(), before)

    def test_teams_batch_fits_size_limit(self):
        e = {"model": "M" * 80, "date": "2026-12-19", "url": watch.PAGE + "#" + "m" * 120}
        size = len(json.dumps(watch.teams_message([e] * watch.TEAMS_BATCH), ensure_ascii=False).encode())
        self.assertLess(size, 28 * 1024)


if __name__ == "__main__":
    unittest.main()
