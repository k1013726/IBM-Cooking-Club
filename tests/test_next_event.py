import unittest
from unittest.mock import patch

from app import app


class NextEventAnnouncementTest(unittest.TestCase):
    def test_homepage_renders_full_markdown_announcement(self):
        with patch("app.load_club_data", return_value={"cooking_tips": []}):
            with app.test_client() as client:
                response = client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("義式手工麵與青醬實作".encode(), response.data)
        self.assertIn("<strong>時間：</strong>".encode(), response.data)
        self.assertIn("請自備圍裙與保鮮盒，食材由社團統一採買。".encode(), response.data)
