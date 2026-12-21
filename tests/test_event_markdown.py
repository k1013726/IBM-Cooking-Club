import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class EventMarkdownTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.events_path = Path(self.temp_dir.name)
        (self.events_path / "20260515-新活動.md").write_text(
            "# 新活動\n\n完整的 **活動介紹**。\n\n- 報名方式\n- 注意事項",
            encoding="utf-8",
        )
        (self.events_path / "20260401-過往活動.md").write_text(
            "# 過往活動\n\n活動紀錄全文。",
            encoding="utf-8",
        )
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_homepage_renders_latest_markdown_content(self):
        with patch.object(app_module.database, "content_is_imported", return_value=False):
            with patch.object(app_module, "EVENT_MARKDOWN_PATH", self.events_path):
                with patch.object(app_module, "load_club_data", return_value={}):
                    response = self.client.get("/")

        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("<strong>活動介紹</strong>", page)
        self.assertIn("<li>報名方式</li>", page)
        self.assertNotIn("過往活動", page)

    def test_gallery_lists_older_markdown_as_past_activity(self):
        with patch.object(app_module.database, "content_is_imported", return_value=False):
            with patch.object(app_module, "EVENT_MARKDOWN_PATH", self.events_path):
                with patch.object(app_module, "load_local_event_photos", return_value=[]):
                    response = self.client.get("/gallery")

        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("歷次活動內容", page)
        self.assertIn("過往活動", page)
        self.assertIn("<p>活動紀錄全文。</p>", page)
        self.assertNotIn("新活動", page)


if __name__ == "__main__":
    unittest.main()
