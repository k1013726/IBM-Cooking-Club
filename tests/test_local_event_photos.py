import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class LocalEventPhotosTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(dir=app_module.STATIC_PATH)
        self.event_photos_path = Path(self.temp_dir.name)
        event_dir = self.event_photos_path / "20260116 社課-微波巴斯克"
        event_dir.mkdir()
        (event_dir / "photo.JPG").write_bytes(b"image")
        (event_dir / "notes.txt").write_text("not an image", encoding="utf-8")
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_gallery_uses_local_folder_without_loading_online_data(self):
        with patch.object(app_module.database, "content_is_imported", return_value=False):
            with patch.object(app_module, "EVENT_PHOTOS_PATH", self.event_photos_path):
                with patch.object(app_module, "load_club_data") as load_online_data:
                    response = self.client.get("/gallery")
                    load_online_data.assert_not_called()

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("2026-01-16", page)
        self.assertIn("社課-微波巴斯克", page)
        self.assertIn("photo.JPG", page)
        self.assertNotIn("notes.txt", page)
        self.assertNotIn("<details class=\"photo-more\">", page)

    def test_gallery_shows_first_ten_photos_and_expands_the_rest(self):
        event_dir = self.event_photos_path / "20260116 社課-微波巴斯克"
        for index in range(1, 12):
            (event_dir / f"photo-{index:02}.jpg").write_bytes(b"image")

        with patch.object(app_module.database, "content_is_imported", return_value=False):
            with patch.object(app_module, "EVENT_PHOTOS_PATH", self.event_photos_path):
                response = self.client.get("/gallery")

        page = response.get_data(as_text=True)
        initial_photos, expanded_photos = page.split(
            '<details class="photo-more">',
            maxsplit=1,
        )
        self.assertEqual(initial_photos.count('<figure class="photo-card">'), 10)
        self.assertEqual(expanded_photos.count('<figure class="photo-card">'), 2)
        self.assertIn("查看更多照片（2）", expanded_photos)

if __name__ == "__main__":
    unittest.main()
