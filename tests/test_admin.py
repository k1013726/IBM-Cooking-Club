import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from werkzeug.security import check_password_hash

import app as app_module
import db as database


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.original_config = {
            key: app_module.app.config[key]
            for key in ("DATABASE_URL", "PHOTO_UPLOAD_DIR", "SECRET_KEY", "TESTING")
        }
        app_module.app.config.update(
            DATABASE_URL=f"sqlite:///{(self.root / 'club.sqlite3').as_posix()}",
            PHOTO_UPLOAD_DIR=str(self.root / "uploads"),
            SECRET_KEY="test-secret",
            TESTING=True,
        )
        with app_module.app.app_context():
            connection = database.get_db()
            connection.execute(
                "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                ("manager", app_module.generate_password_hash("correct-password-123")),
            )
            connection.execute(
                "INSERT INTO settings (key, value) VALUES ('content_imported', '1')"
            )
            connection.commit()
        self.client = app_module.app.test_client()

    def tearDown(self):
        cached_engine = app_module.app.extensions.pop("club_database_engine", None)
        if cached_engine:
            cached_engine[1].dispose()
        for key, value in self.original_config.items():
            app_module.app.config[key] = value
        self.temp_dir.cleanup()

    def csrf_token(self):
        with self.client.session_transaction() as session:
            return session["_csrf_token"]

    def login(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            "/admin/login",
            data={
                "_csrf_token": self.csrf_token(),
                "username": "manager",
                "password": "correct-password-123",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.client.get("/admin")

    def test_login_hashes_password_and_protects_admin_routes(self):
        response = self.client.get("/admin/activities")
        self.assertEqual(response.status_code, 302)
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)

        with app_module.app.app_context():
            stored_hash = database.get_db().execute(
                "SELECT password_hash FROM admins WHERE username = 'manager'"
            ).fetchone()["password_hash"]
        self.assertNotEqual(stored_hash, "correct-password-123")
        self.assertTrue(check_password_hash(stored_hash, "correct-password-123"))

        response = self.client.post(
            "/admin/login",
            data={
                "_csrf_token": self.csrf_token(),
                "username": "manager",
                "password": "wrong-password",
            },
        )
        self.assertIn("帳號或密碼錯誤", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/admin").status_code, 302)

        self.login()
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_create_admin_cli_requires_long_password_and_stores_a_hash(self):
        runner = app_module.app.test_cli_runner()
        rejected = runner.invoke(
            args=["create-admin"],
            input="new-manager\nshort\nshort\n",
        )
        self.assertNotEqual(rejected.exit_code, 0)
        self.assertIn("至少需要 12 個字元", rejected.output)

        created = runner.invoke(
            args=["create-admin"],
            input=(
                "new-manager\n"
                "a-very-long-password\n"
                "a-very-long-password\n"
            ),
        )
        self.assertEqual(created.exit_code, 0, created.output)
        with app_module.app.app_context():
            saved_hash = database.get_db().execute(
                "SELECT password_hash FROM admins WHERE username = 'new-manager'"
            ).fetchone()["password_hash"]
        self.assertNotEqual(saved_hash, "a-very-long-password")
        self.assertTrue(check_password_hash(saved_hash, "a-very-long-password"))

    def test_login_requires_configured_session_secret(self):
        app_module.app.config["SECRET_KEY"] = None
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 503)
        self.assertIn("SECRET_KEY", response.get_data(as_text=True))

    def test_csrf_is_required_and_activity_crud_updates_public_content(self):
        self.login()
        response = self.client.post(
            "/admin/activities/new",
            data={"title": "防偽活動", "event_date": "2026-12-01", "content": "活動正文"},
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            "/admin/activities/new",
            data={
                "_csrf_token": self.csrf_token(),
                "title": "新活動",
                "event_date": "2026-12-01",
                "content": "活動正文",
            },
        )
        self.assertEqual(response.status_code, 302)
        activity_id = self._first_row_id("activities")
        response = self.client.get("/")
        self.assertIn("新活動", response.get_data(as_text=True))

        response = self.client.post(
            f"/admin/activities/{activity_id}/edit",
            data={
                "_csrf_token": self.csrf_token(),
                "title": "更新活動",
                "event_date": "2026-12-02",
                "content": "更新內容",
            },
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get("/")
        self.assertIn("更新活動", response.get_data(as_text=True))

        response = self.client.post(
            f"/admin/activities/{activity_id}/delete",
            data={"_csrf_token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("更新活動", self.client.get("/").get_data(as_text=True))

    def test_tip_crud_and_photo_upload_edit_delete(self):
        self.login()
        response = self.client.post(
            "/admin/tips/new",
            data={
                "_csrf_token": self.csrf_token(),
                "title": "新技巧",
                "category": "料理",
                "content": "內容",
            },
        )
        self.assertEqual(response.status_code, 302)
        tip_id = self._first_row_id("tips")
        self.assertIn("新技巧", self.client.get("/tips").get_data(as_text=True))

        response = self.client.post(
            f"/admin/tips/{tip_id}/edit",
            data={
                "_csrf_token": self.csrf_token(),
                "title": "更新技巧",
                "category": "保存",
                "content": "更新內容",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("更新技巧", self.client.get("/tips").get_data(as_text=True))
        response = self.client.post(
            f"/admin/tips/{tip_id}/delete",
            data={"_csrf_token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("更新技巧", self.client.get("/tips").get_data(as_text=True))

        invalid_image = io.BytesIO(b"not an image")
        response = self.client.post(
            "/admin/photos",
            data={
                "_csrf_token": self.csrf_token(),
                "event_title": "照片活動",
                "event_date": "2026-12-03",
                "photos": (invalid_image, "notes.txt"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("照片格式", response.get_data(as_text=True))

        image_buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="orange").save(image_buffer, format="PNG")
        image_buffer.seek(0)
        response = self.client.post(
            "/admin/photos",
            data={
                "_csrf_token": self.csrf_token(),
                "event_title": "照片活動",
                "event_date": "2026-12-03",
                "photos": (image_buffer, "photo.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        photo = self._first_photo()
        stored_photo = Path(app_module.app.config["PHOTO_UPLOAD_DIR"]) / photo["filename"]
        self.assertTrue(stored_photo.is_file())
        response = self.client.get(f"/uploads/{photo['filename']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["X-Content-Type-Options"],
            "nosniff",
        )
        response.close()
        self.assertIn("照片活動", self.client.get("/gallery").get_data(as_text=True))

        response = self.client.post(
            f"/admin/photos/{photo['id']}/edit",
            data={
                "_csrf_token": self.csrf_token(),
                "event_title": "更新照片活動",
                "event_date": "2026-12-04",
                "caption": "照片說明",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("照片說明", self.client.get("/gallery").get_data(as_text=True))

        response = self.client.post(
            f"/admin/photos/{photo['id']}/delete",
            data={"_csrf_token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(stored_photo.exists())
        self.assertEqual(self.client.get(f"/uploads/{photo['filename']}").status_code, 404)

    def test_init_db_imports_existing_content_once(self):
        source_root = self.root / "source"
        events_path = source_root / "events"
        photos_path = source_root / "photos"
        events_path.mkdir(parents=True)
        event_photo_dir = photos_path / "20261205 活動照片"
        event_photo_dir.mkdir(parents=True)
        (events_path / "20261201-匯入活動.md").write_text(
            "# 匯入活動\n\n內容。",
            encoding="utf-8",
        )
        (event_photo_dir / "legacy.png").write_bytes(
            self._png_bytes()
        )
        data_path = source_root / "club_data.json"
        data_path.write_text(
            json.dumps({
                "cooking_tips": [{
                    "id": 8,
                    "title": "匯入技巧",
                    "category": "匯入",
                    "content": "內容",
                }],
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        runner = app_module.app.test_cli_runner()
        with patch.object(app_module, "EVENT_MARKDOWN_PATH", events_path):
            with patch.object(app_module, "EVENT_PHOTOS_PATH", photos_path):
                with patch.object(app_module, "DATA_PATH", data_path):
                    with patch.object(app_module, "load_sheet_urls", return_value={"tips": ""}):
                        with app_module.app.app_context():
                            database.get_db().execute("DELETE FROM settings")
                            database.get_db().commit()
                        result = runner.invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("已匯入 1 筆活動、1 則小知識，以及 1 張照片", result.output)
        self.assertIn("匯入活動", self.client.get("/").get_data(as_text=True))
        self.assertIn("匯入技巧", self.client.get("/tips").get_data(as_text=True))

        repeat = runner.invoke(args=["init-db"])
        self.assertNotEqual(repeat.exit_code, 0)
        self.assertIn("不會覆寫現有資料", repeat.output)

    def test_migrate_sqlite_copies_existing_content_and_admins(self):
        source_path = self.root / "legacy.sqlite3"
        source = sqlite3.connect(source_path)
        source.executescript("""
            CREATE TABLE admins (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE activities (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL,
                content TEXT NOT NULL
            );
            CREATE TABLE tips (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL
            );
            CREATE TABLE photo_albums (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL
            );
            CREATE TABLE photos (
                id INTEGER PRIMARY KEY,
                album_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                caption TEXT NOT NULL
            );
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        source.execute(
            "INSERT INTO admins VALUES (3, 'legacy', ?, '2026-01-01 00:00:00')",
            (app_module.generate_password_hash("legacy-password"),),
        )
        source.execute(
            "INSERT INTO activities VALUES (5, '舊活動', '2026-12-01', '舊內容')"
        )
        source.execute("INSERT INTO settings VALUES ('content_imported', '1')")
        source.commit()
        source.close()

        with app_module.app.app_context():
            target = database.get_db()
            for table in (
                "photos",
                "photo_albums",
                "tips",
                "activities",
                "admins",
                "settings",
            ):
                target.execute(f"DELETE FROM {table}")
            target.commit()

        result = app_module.app.test_cli_runner().invoke(
            args=["migrate-sqlite", "--source", str(source_path)]
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("已搬移 SQLite 資料", result.output)
        self.assertIn("舊活動", self.client.get("/").get_data(as_text=True))
        with app_module.app.app_context():
            migrated_admin = database.get_db().execute(
                "SELECT username, password_hash FROM admins WHERE id = ?",
                (3,),
            ).fetchone()
        self.assertEqual(migrated_admin["username"], "legacy")
        self.assertTrue(
            app_module.check_password_hash(
                migrated_admin["password_hash"],
                "legacy-password",
            )
        )

    def _first_row_id(self, table):
        with app_module.app.app_context():
            return database.get_db().execute(
                f"SELECT id FROM {table} ORDER BY id LIMIT 1"
            ).fetchone()["id"]

    def _first_photo(self):
        with app_module.app.app_context():
            row = database.get_db().execute(
                "SELECT id, filename FROM photos ORDER BY id LIMIT 1"
            ).fetchone()
            return dict(row)

    @staticmethod
    def _png_bytes():
        buffer = io.BytesIO()
        Image.new("RGB", (3, 3), color="green").save(buffer, format="PNG")
        return buffer.getvalue()


if __name__ == "__main__":
    unittest.main()
