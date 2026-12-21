import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import build_site


class StaticSiteBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.data_path = self.root / "club_data.json"
        self.data_path.write_text(
            json.dumps({
                "cooking_tips": [{
                    "id": 1,
                    "title": "刀具保養",
                    "category": "基礎技巧",
                    "content": "保持乾燥。",
                }],
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        self.events_path = self.root / "events"
        self.events_path.mkdir()
        (self.events_path / "20260515-新活動.md").write_text(
            "# 新活動\n\n完整的 **活動介紹**。\n\n- 報名方式",
            encoding="utf-8",
        )
        (self.events_path / "20260401-過往活動.md").write_text(
            "# 過往活動\n\n活動紀錄全文。",
            encoding="utf-8",
        )
        self.photos_path = self.root / "static" / "images" / "events"
        event_dir = self.photos_path / "20260116 社課-微波巴斯克"
        event_dir.mkdir(parents=True)
        (event_dir / "photo.JPG").write_bytes(b"image")
        (event_dir / "notes.txt").write_text("not an image", encoding="utf-8")
        self.static_path = self.root / "static"
        (self.static_path / "style.css").write_text("body {}", encoding="utf-8")
        self.output_path = self.root / "output"

        self.patches = [
            patch.object(build_site, "ROOT", self.root),
            patch.object(build_site, "DATA_PATH", self.data_path),
            patch.object(build_site, "EVENT_MARKDOWN_PATH", self.events_path),
            patch.object(build_site, "EVENT_PHOTOS_PATH", self.photos_path),
            patch.object(build_site, "STATIC_PATH", self.static_path),
            patch.object(build_site, "load_sheet_urls", return_value={"tips": ""}),
        ]
        for active_patch in self.patches:
            active_patch.start()
            self.addCleanup(active_patch.stop)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_build_renders_pages_and_copies_static_assets(self):
        build_site.build_site(self.output_path)

        homepage = (self.output_path / "index.html").read_text(encoding="utf-8")
        gallery = (self.output_path / "gallery.html").read_text(encoding="utf-8")
        tips = (self.output_path / "tips.html").read_text(encoding="utf-8")

        self.assertIn("<strong>活動介紹</strong>", homepage)
        self.assertIn('href="./gallery.html"', homepage)
        self.assertNotIn("過往活動", homepage)
        self.assertIn("歷次活動內容", gallery)
        self.assertIn("活動紀錄全文。", gallery)
        self.assertIn("刀具保養", homepage)
        self.assertIn("基礎技巧", tips)
        self.assertIn("body {}", (self.output_path / "static" / "style.css").read_text())
        self.assertTrue((self.output_path / ".nojekyll").exists())

        for page in (homepage, gallery, tips):
            self.assertNotIn("管理者登入", page)
            self.assertNotIn("管理後台", page)
            self.assertNotIn("/admin", page)
            self.assertNotIn('name="password"', page)

    def test_gallery_uses_relative_encoded_urls_and_ignores_non_images(self):
        build_site.build_site(self.output_path)
        gallery = (self.output_path / "gallery.html").read_text(encoding="utf-8")

        self.assertIn("photo.JPG", gallery)
        self.assertNotIn("notes.txt", gallery)
        photo_url = gallery.split('src="', 1)[1].split('"', 1)[0]
        self.assertTrue(photo_url.startswith("./static/images/events/"))
        self.assertIn("20260116 社課-微波巴斯克", unquote(photo_url))


if __name__ == "__main__":
    unittest.main()
