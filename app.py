import csv
import html
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.request import Request, urlopen
import click
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
import markdown
from markupsafe import Markup
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
import db as database
from sheet_config import load_sheet_urls

app = Flask(__name__)
DEFAULT_SQLITE_PATH = Path(app.instance_path) / "club.sqlite3"
DATA_PATH = Path(__file__).parent / "data" / "club_data.json"
EVENT_MARKDOWN_PATH = Path(__file__).parent / "data" / "events"
STATIC_PATH = Path(app.static_folder)
EVENT_PHOTOS_PATH = STATIC_PATH / "images" / "events"
IMAGE_EXTENSIONS = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp"}
UPLOAD_EXTENSIONS = {".gif", ".jpeg", ".jpg", ".png", ".webp"}
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY"),
    DATABASE_URL=os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}",
    ),
    LEGACY_SQLITE_PATH=os.environ.get("LEGACY_SQLITE_PATH", str(DEFAULT_SQLITE_PATH)),
    PHOTO_UPLOAD_DIR=os.environ.get(
        "PHOTO_UPLOAD_DIR",
        str(Path(app.instance_path) / "uploads" / "events"),
    ),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "").lower() == "true",
)


@app.teardown_appcontext
def close_database(_error=None):
    database.close_db(_error)


@app.before_request
def load_logged_in_admin():
    admin_id = session.get("admin_id")
    g.admin_user = None
    if admin_id is not None:
        g.admin_user = database.get_db().execute(
            "SELECT id, username FROM admins WHERE id = ?",
            (admin_id,),
        ).fetchone()
        if g.admin_user is None:
            session.clear()


@app.before_request
def protect_post_requests():
    if request.method != "POST":
        return
    if not app.config.get("SECRET_KEY"):
        abort(503, description="請先設定 SECRET_KEY 環境變數。")
    expected_token = session.get("_csrf_token")
    submitted_token = request.form.get("_csrf_token", "")
    if not expected_token or not secrets.compare_digest(expected_token, submitted_token):
        abort(400, description="表單驗證失敗，請重新載入頁面後再試。")


@app.context_processor
def inject_template_helpers():
    def csrf_token():
        token = session.get("_csrf_token")
        if token is None:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    return {"csrf_token": csrf_token}


def fetch_csv_rows(csv_url: str) -> list[dict[str, str]]:
    req = Request(csv_url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=10) as resp:
        raw_bytes = resp.read()
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return [
        {k.strip(): (v or "").strip() for k, v in row.items() if k}
        for row in reader
    ]


def load_local_event_photos() -> list[dict]:
    if database.content_is_imported():
        db = database.get_db()
        albums = db.execute(
            "SELECT id, title, event_date FROM photo_albums "
            "ORDER BY event_date DESC, LOWER(title)"
        ).fetchall()
        return [
            {
                "event_title": album["title"],
                "date": album["event_date"],
                "photos": [
                    {
                        "url": url_for("uploaded_photo", filename=photo["filename"]),
                        "caption": photo["caption"],
                    }
                    for photo in db.execute(
                        "SELECT filename, caption FROM photos "
                        "WHERE album_id = ? ORDER BY id",
                        (album["id"],),
                    ).fetchall()
                ],
            }
            for album in albums
        ]

    if not EVENT_PHOTOS_PATH.exists():
        return []

    events = []
    for event_dir in sorted(
        EVENT_PHOTOS_PATH.iterdir(),
        key=lambda path: path.name.casefold(),
    ):
        if not event_dir.is_dir():
            continue

        match = re.fullmatch(r"(\d{8})\s+(\S.*)", event_dir.name)
        if not match:
            app.logger.warning(
                "Ignoring event photo folder with unexpected name: %s",
                event_dir.name,
            )
            continue

        try:
            event_date = datetime.strptime(match.group(1), "%Y%m%d").date().isoformat()
        except ValueError as error:
            app.logger.warning(
                "Ignoring event photo folder with invalid date %s: %s",
                event_dir.name,
                error,
            )
            continue

        photos = []
        for image_path in sorted(event_dir.iterdir(), key=lambda path: path.name.casefold()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            relative_path = image_path.relative_to(STATIC_PATH).as_posix()
            photos.append({
                "url": url_for("static", filename=relative_path),
                "caption": "",
            })

        events.append({
            "event_title": match.group(2).strip(),
            "date": event_date,
            "photos": photos,
        })

    return sorted(events, key=lambda event: event["date"], reverse=True)


def load_markdown_events() -> list[dict]:
    if database.content_is_imported():
        rows = database.get_db().execute(
            "SELECT title, event_date, content FROM activities "
            "ORDER BY event_date DESC, LOWER(title)"
        ).fetchall()
        return [
            {
                "title": row["title"],
                "date": row["event_date"],
                "content_html": Markup(markdown.markdown(
                    html.escape(row["content"]),
                    extensions=["extra"],
                )),
            }
            for row in rows
        ]

    if not EVENT_MARKDOWN_PATH.exists():
        return []

    events = []
    for event_path in EVENT_MARKDOWN_PATH.iterdir():
        if not event_path.is_file() or event_path.suffix.lower() != ".md":
            continue

        match = re.match(r"^(\d{8})(?:[\s_-]+)?(.*)$", event_path.stem)
        event_date = None
        title = event_path.stem
        if match:
            try:
                event_date = datetime.strptime(match.group(1), "%Y%m%d").date()
                title = match.group(2).strip() or event_date.isoformat()
            except ValueError:
                app.logger.warning(
                    "Treating event Markdown filename with invalid date as undated: %s",
                    event_path.name,
                )

        content = event_path.read_text(encoding="utf-8")
        rendered_content = markdown.markdown(
            html.escape(content),
            extensions=["extra"],
        )
        events.append({
            "title": title,
            "date": event_date.isoformat() if event_date else "",
            "content_html": Markup(rendered_content),
            "sort_date": event_date,
            "sort_name": event_path.name.casefold(),
        })

    events.sort(
        key=lambda event: (
            event["sort_date"] or datetime.min.date(),
            event["sort_name"],
        ),
        reverse=True,
    )
    for event in events:
        del event["sort_date"]
        del event["sort_name"]
    return events


def load_from_fallback_json() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_club_data() -> dict:
    if database.content_is_imported():
        rows = database.get_db().execute(
            "SELECT id, title, category, content FROM tips ORDER BY id"
        ).fetchall()
        return {
            "cooking_tips": [dict(row) for row in rows],
        }

    sheet_urls = load_sheet_urls()
    tips_url = sheet_urls["tips"]

    if not tips_url:
        return load_from_fallback_json()

    tips = []
    for idx, row in enumerate(fetch_csv_rows(tips_url), start=1):
        if not row.get("title") and not row.get("content"):
            continue
        raw_id = row.get("id", "")
        tip_id = int(raw_id) if raw_id.isdigit() else idx
        tips.append({
            "id": tip_id,
            "title": row.get("title", ""),
            "category": row.get("category", "一般"),
            "content": row.get("content", ""),
        })

    return {
        "cooking_tips": tips,
    }


@app.route("/")
def index():
    data = load_club_data()
    events = load_markdown_events()
    return render_template(
        "index.html",
        next_event=events[0] if events else None,
        tips=data.get("cooking_tips", [])[:3],
    )


@app.route("/gallery")
def gallery():
    markdown_events = load_markdown_events()
    return render_template(
        "gallery.html",
        past_events=load_local_event_photos(),
        past_markdown_events=markdown_events[1:],
    )


@app.route("/tips")
def tips():
    data = load_club_data()
    return render_template("tips.html", tips=data.get("cooking_tips", []))


def admin_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.admin_user is None:
            return redirect(url_for("admin_login"))
        return view(**kwargs)

    return wrapped_view


def parse_iso_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError as error:
        raise ValueError("日期格式必須為 YYYY-MM-DD。") from error


def require_imported_content():
    if database.content_is_imported():
        return True
    flash("請先在伺服器執行 flask --app app init-db 匯入現有內容。", "error")
    return False


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if not app.config.get("SECRET_KEY"):
        return render_template("login.html", configuration_error=True), 503

    if g.admin_user is not None:
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = database.get_db().execute(
            "SELECT id, username, password_hash FROM admins "
            "WHERE LOWER(username) = LOWER(?)",
            (username,),
        ).fetchone()
        if admin is None or not check_password_hash(admin["password_hash"], password):
            flash("帳號或密碼錯誤。", "error")
        else:
            session.clear()
            session["admin_id"] = admin["id"]
            return redirect(url_for("admin_dashboard"))

    return render_template("login.html", configuration_error=False)


@app.post("/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    flash("已安全登出。", "success")
    return redirect(url_for("index"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    return render_template(
        "admin_dashboard.html",
        content_ready=database.content_is_imported(),
        admin_count=database.get_db().execute(
            "SELECT COUNT(*) FROM admins"
        ).fetchone()[0],
    )


def parse_activity_form():
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        raise ValueError("活動名稱與內容皆不可空白。")
    if len(title) > 200:
        raise ValueError("活動名稱不得超過 200 個字元。")
    return (
        title,
        parse_iso_date(request.form.get("event_date", "")),
        content,
    )


@app.route("/admin/activities")
@admin_required
def admin_activities():
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    activities = database.get_db().execute(
        "SELECT id, title, event_date FROM activities "
        "ORDER BY event_date DESC, LOWER(title)"
    ).fetchall()
    return render_template("admin_activities.html", activities=activities)


@app.route("/admin/activities/new", methods=["GET", "POST"])
@admin_required
def new_activity():
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        try:
            values = parse_activity_form()
        except ValueError as error:
            flash(str(error), "error")
        else:
            with database.get_db():
                database.get_db().execute(
                    "INSERT INTO activities (title, event_date, content) "
                    "VALUES (?, ?, ?)",
                    values,
                )
            flash("活動已新增。", "success")
            return redirect(url_for("admin_activities"))
    return render_template("activity_form.html", activity=None)


@app.route("/admin/activities/<int:activity_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_activity(activity_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    activity = db.execute(
        "SELECT id, title, event_date, content FROM activities WHERE id = ?",
        (activity_id,),
    ).fetchone()
    if activity is None:
        abort(404)
    if request.method == "POST":
        try:
            values = parse_activity_form()
        except ValueError as error:
            flash(str(error), "error")
        else:
            with db:
                db.execute(
                    "UPDATE activities SET title = ?, event_date = ?, content = ? "
                    "WHERE id = ?",
                    (*values, activity_id),
                )
            flash("活動已更新。", "success")
            return redirect(url_for("admin_activities"))
    return render_template("activity_form.html", activity=activity)


@app.post("/admin/activities/<int:activity_id>/delete")
@admin_required
def delete_activity(activity_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    activity = db.execute(
        "SELECT id FROM activities WHERE id = ?",
        (activity_id,),
    ).fetchone()
    if activity is None:
        abort(404)
    with db:
        db.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
    flash("活動已刪除。", "success")
    return redirect(url_for("admin_activities"))


def parse_tip_form():
    title = request.form.get("title", "").strip()
    category = request.form.get("category", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        raise ValueError("小知識標題與內容皆不可空白。")
    if len(title) > 200 or len(category) > 100:
        raise ValueError("標題最多 200 個字元，分類最多 100 個字元。")
    return title, category or "一般", content


@app.route("/admin/tips")
@admin_required
def admin_tips():
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    tips = database.get_db().execute(
        "SELECT id, title, category FROM tips ORDER BY id"
    ).fetchall()
    return render_template("admin_tips.html", tips=tips)


@app.route("/admin/tips/new", methods=["GET", "POST"])
@admin_required
def new_tip():
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        try:
            values = parse_tip_form()
        except ValueError as error:
            flash(str(error), "error")
        else:
            db = database.get_db()
            with db:
                db.execute(
                    "INSERT INTO tips (title, category, content) VALUES (?, ?, ?)",
                    values,
                )
            flash("烹飪小知識已新增。", "success")
            return redirect(url_for("admin_tips"))
    return render_template("tip_form.html", tip=None)


@app.route("/admin/tips/<int:tip_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_tip(tip_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    tip = db.execute(
        "SELECT id, title, category, content FROM tips WHERE id = ?",
        (tip_id,),
    ).fetchone()
    if tip is None:
        abort(404)
    if request.method == "POST":
        try:
            values = parse_tip_form()
        except ValueError as error:
            flash(str(error), "error")
        else:
            with db:
                db.execute(
                    "UPDATE tips SET title = ?, category = ?, content = ? "
                    "WHERE id = ?",
                    (*values, tip_id),
                )
            flash("烹飪小知識已更新。", "success")
            return redirect(url_for("admin_tips"))
    return render_template("tip_form.html", tip=tip)


@app.post("/admin/tips/<int:tip_id>/delete")
@admin_required
def delete_tip(tip_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    tip = db.execute(
        "SELECT id FROM tips WHERE id = ?",
        (tip_id,),
    ).fetchone()
    if tip is None:
        abort(404)
    with db:
        db.execute("DELETE FROM tips WHERE id = ?", (tip_id,))
    flash("烹飪小知識已刪除。", "success")
    return redirect(url_for("admin_tips"))


def validate_image_upload(upload):
    if not upload.filename:
        raise ValueError("請選擇照片檔案。")
    extension = Path(secure_filename(upload.filename)).suffix.lower()
    if extension not in UPLOAD_EXTENSIONS:
        raise ValueError("照片格式僅支援 JPG、PNG、GIF 或 WebP。")
    try:
        with Image.open(upload.stream) as image:
            expected_formats = {
                ".jpg": "JPEG",
                ".jpeg": "JPEG",
                ".png": "PNG",
                ".gif": "GIF",
                ".webp": "WEBP",
            }
            if image.format != expected_formats[extension]:
                raise ValueError("照片副檔名與實際格式不符。")
            if image.width * image.height > 30_000_000:
                raise ValueError("照片解析度過大。")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("無法讀取照片，請確認檔案完整且為支援的圖片格式。") from error
    finally:
        upload.stream.seek(0)
    return extension


@app.route("/admin/photos", methods=["GET", "POST"])
@admin_required
def admin_photos():
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        title = request.form.get("event_title", "").strip()
        try:
            event_date = parse_iso_date(request.form.get("event_date", ""))
            if not title or len(title) > 200:
                raise ValueError("活動名稱不可空白，且不得超過 200 個字元。")
            if not event_date:
                raise ValueError("請填寫活動日期。")
            uploads = [file for file in request.files.getlist("photos") if file.filename]
            if not uploads:
                raise ValueError("請選擇至少一張照片。")
            validated_uploads = [
                (upload, validate_image_upload(upload)) for upload in uploads
            ]
        except ValueError as error:
            flash(str(error), "error")
        else:
            db = database.get_db()
            upload_dir = Path(app.config["PHOTO_UPLOAD_DIR"])
            upload_dir.mkdir(parents=True, exist_ok=True)
            saved_paths = []
            try:
                with db:
                    album = db.execute(
                        "SELECT id FROM photo_albums WHERE title = ? AND event_date = ?",
                        (title, event_date),
                    ).fetchone()
                    if album is None:
                        album_id = db.execute(
                            "INSERT INTO photo_albums (title, event_date) VALUES (?, ?) "
                            "RETURNING id",
                            (title, event_date),
                        ).fetchone()["id"]
                    else:
                        album_id = album["id"]

                    for upload, extension in validated_uploads:
                        filename = f"{uuid.uuid4().hex}{extension}"
                        destination = upload_dir / filename
                        upload.save(destination)
                        saved_paths.append(destination)
                        db.execute(
                            "INSERT INTO photos "
                            "(album_id, filename, original_filename) VALUES (?, ?, ?)",
                            (album_id, filename, secure_filename(upload.filename)),
                        )
            except (OSError, SQLAlchemyError):
                for saved_path in saved_paths:
                    saved_path.unlink(missing_ok=True)
                raise
            flash(f"已上傳 {len(validated_uploads)} 張照片。", "success")
            return redirect(url_for("admin_photos"))

    albums = database.get_db().execute(
        "SELECT id, title, event_date FROM photo_albums "
        "ORDER BY event_date DESC, LOWER(title)"
    ).fetchall()
    photos_by_album = {
        album["id"]: database.get_db().execute(
            "SELECT id, filename, original_filename, caption FROM photos "
            "WHERE album_id = ? ORDER BY id",
            (album["id"],),
        ).fetchall()
        for album in albums
    }
    return render_template(
        "admin_photos.html",
        albums=albums,
        photos_by_album=photos_by_album,
    )


@app.route("/admin/photos/<int:photo_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_photo(photo_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    photo = db.execute(
        "SELECT photos.id, photos.filename, photos.original_filename, photos.caption, "
        "photo_albums.title, photo_albums.event_date "
        "FROM photos JOIN photo_albums ON photo_albums.id = photos.album_id "
        "WHERE photos.id = ?",
        (photo_id,),
    ).fetchone()
    if photo is None:
        abort(404)
    if request.method == "POST":
        title = request.form.get("event_title", "").strip()
        caption = request.form.get("caption", "").strip()
        try:
            event_date = parse_iso_date(request.form.get("event_date", ""))
            if not title or not event_date:
                raise ValueError("活動名稱與日期皆不可空白。")
            if len(title) > 200 or len(caption) > 200:
                raise ValueError("活動名稱與照片說明皆不得超過 200 個字元。")
        except ValueError as error:
            flash(str(error), "error")
        else:
            with db:
                db.execute(
                    "UPDATE photo_albums SET title = ?, event_date = ? "
                    "WHERE id = (SELECT album_id FROM photos WHERE id = ?)",
                    (title, event_date, photo_id),
                )
                db.execute(
                    "UPDATE photos SET caption = ? WHERE id = ?",
                    (caption, photo_id),
                )
            flash("照片資訊已更新。", "success")
            return redirect(url_for("admin_photos"))
    return render_template("photo_form.html", photo=photo)


@app.post("/admin/photos/<int:photo_id>/delete")
@admin_required
def delete_photo(photo_id):
    if not require_imported_content():
        return redirect(url_for("admin_dashboard"))
    db = database.get_db()
    photo = db.execute(
        "SELECT filename FROM photos WHERE id = ?",
        (photo_id,),
    ).fetchone()
    if photo is None:
        abort(404)
    photo_path = Path(app.config["PHOTO_UPLOAD_DIR"]) / photo["filename"]
    if photo_path.exists():
        photo_path.unlink()
    with db:
        db.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
        db.execute(
            "DELETE FROM photo_albums WHERE id NOT IN "
            "(SELECT DISTINCT album_id FROM photos)"
        )
    flash("照片已刪除。", "success")
    return redirect(url_for("admin_photos"))


@app.get("/uploads/<filename>")
def uploaded_photo(filename):
    photo = database.get_db().execute(
        "SELECT 1 FROM photos WHERE filename = ?",
        (filename,),
    ).fetchone()
    if photo is None:
        abort(404)
    response = send_from_directory(
        app.config["PHOTO_UPLOAD_DIR"],
        filename,
        conditional=True,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _legacy_activity_records():
    records = []
    if not EVENT_MARKDOWN_PATH.exists():
        return records
    for event_path in EVENT_MARKDOWN_PATH.iterdir():
        if not event_path.is_file() or event_path.suffix.lower() != ".md":
            continue
        match = re.match(r"^(\d{8})(?:[\s_-]+)?(.*)$", event_path.stem)
        event_date = ""
        title = event_path.stem
        if match:
            try:
                parsed_date = datetime.strptime(match.group(1), "%Y%m%d").date()
                event_date = parsed_date.isoformat()
                title = match.group(2).strip() or event_date
            except ValueError:
                app.logger.warning(
                    "Importing event Markdown without a valid date: %s",
                    event_path.name,
                )
        records.append((title, event_date, event_path.read_text(encoding="utf-8")))
    return records


@app.cli.command("init-db")
def init_db_command():
    """Create the database and import current website content."""
    db = database.get_db()
    if database.content_is_imported(db):
        raise click.ClickException("網站內容已匯入；不會覆寫現有資料。")
    existing_content = sum(
        db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("activities", "tips", "photo_albums", "photos")
    )
    if existing_content:
        raise click.ClickException(
            "資料庫已有內容但尚未標記匯入，為避免覆寫請先檢查資料庫。"
        )

    tips = load_club_data().get("cooking_tips", [])
    activities = _legacy_activity_records()
    upload_dir = Path(app.config["PHOTO_UPLOAD_DIR"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    copied_paths = []
    completed = False
    try:
        with db:
            if activities:
                db.executemany(
                    "INSERT INTO activities (title, event_date, content) "
                    "VALUES (?, ?, ?)",
                    activities,
                )
            for tip in tips:
                tip_id = tip.get("id")
                if not isinstance(tip_id, int) or tip_id < 1:
                    db.execute(
                        "INSERT INTO tips (title, category, content) VALUES (?, ?, ?)",
                        (tip["title"], tip.get("category", "一般"), tip["content"]),
                    )
                else:
                    db.execute(
                        "INSERT INTO tips (id, title, category, content) "
                        "VALUES (?, ?, ?, ?)",
                        (
                            tip_id,
                            tip["title"],
                            tip.get("category", "一般"),
                            tip["content"],
                        ),
                    )

            if EVENT_PHOTOS_PATH.exists():
                for event_dir in EVENT_PHOTOS_PATH.iterdir():
                    if not event_dir.is_dir():
                        continue
                    match = re.fullmatch(r"(\d{8})\s+(\S.*)", event_dir.name)
                    if not match:
                        continue
                    try:
                        event_date = datetime.strptime(
                            match.group(1), "%Y%m%d"
                        ).date().isoformat()
                    except ValueError:
                        continue
                    title = match.group(2).strip()
                    album_id = db.execute(
                        "INSERT INTO photo_albums (title, event_date) VALUES (?, ?) "
                        "RETURNING id",
                        (title, event_date),
                    ).fetchone()["id"]
                    for image_path in event_dir.iterdir():
                        if (
                            not image_path.is_file()
                            or image_path.suffix.lower() not in IMAGE_EXTENSIONS
                        ):
                            continue
                        filename = f"{uuid.uuid4().hex}{image_path.suffix.lower()}"
                        destination = upload_dir / filename
                        shutil.copy2(image_path, destination)
                        copied_paths.append(destination)
                        db.execute(
                            "INSERT INTO photos "
                            "(album_id, filename, original_filename) VALUES (?, ?, ?)",
                            (album_id, filename, image_path.name),
                        )
            database.mark_content_imported(db)
        completed = True
    finally:
        if not completed:
            for copied_path in copied_paths:
                copied_path.unlink(missing_ok=True)
    click.echo(
        f"已匯入 {len(activities)} 筆活動、{len(tips)} 則小知識，"
        f"以及 {len(copied_paths)} 張照片。"
    )


@app.cli.command("migrate-sqlite")
@click.option(
    "--source",
    "source_path",
    type=click.Path(exists=True, dir_okay=False),
    default=app.config["LEGACY_SQLITE_PATH"],
    show_default=True,
)
def migrate_sqlite_command(source_path):
    """Copy existing SQLite accounts and content to DATABASE_URL."""
    source_path = Path(source_path).resolve()
    engine = database.get_engine()
    if engine.dialect.name == "sqlite":
        target_path = Path(engine.url.database).resolve()
        if source_path == target_path:
            raise click.ClickException(
                "來源與目標都是同一個 SQLite 檔案；請先設定 PostgreSQL DATABASE_URL。"
            )

    try:
        source = sqlite3.connect(source_path)
        source.row_factory = sqlite3.Row
    except sqlite3.Error as error:
        raise click.ClickException(f"無法開啟 SQLite 資料庫：{error}") from error

    tables = ("admins", "activities", "tips", "photo_albums", "photos", "settings")
    fields = {
        "admins": ("id", "username", "password_hash", "created_at"),
        "activities": ("id", "title", "event_date", "content"),
        "tips": ("id", "title", "category", "content"),
        "photo_albums": ("id", "title", "event_date"),
        "photos": (
            "id",
            "album_id",
            "filename",
            "original_filename",
            "caption",
        ),
        "settings": ("key", "value"),
    }
    try:
        available_tables = {
            row["name"]
            for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        missing_tables = set(tables) - available_tables
        if missing_tables:
            raise click.ClickException(
                "SQLite 資料庫缺少必要資料表：" + ", ".join(sorted(missing_tables))
            )

        source_rows = {
            table: source.execute(f"SELECT * FROM {table}").fetchall()
            for table in tables
        }
        target = database.get_db()
        existing_rows = sum(
            target.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        )
        if existing_rows or database.content_is_imported(target):
            raise click.ClickException(
                "PostgreSQL 目標資料庫不是空的；為避免重複或覆寫，已取消搬移。"
            )

        with target:
            for table in tables:
                if not source_rows[table]:
                    continue
                available_fields = [
                    field
                    for field in fields[table]
                    if field in source_rows[table][0].keys()
                ]
                columns = ", ".join(available_fields)
                placeholders = ", ".join("?" for _ in available_fields)
                values = [
                    tuple(row[field] for field in available_fields)
                    for row in source_rows[table]
                ]
                target.executemany(
                    f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
                    values,
                )

            imported = any(
                source_rows[table]
                for table in ("activities", "tips", "photo_albums", "photos")
            )
            imported = imported or any(
                row["key"] == "content_imported" and row["value"] == "1"
                for row in source_rows["settings"]
            )
            if imported:
                database.mark_content_imported(target)

            if engine.dialect.name == "postgresql":
                for table in ("admins", "activities", "tips", "photo_albums", "photos"):
                    target.execute(
                        "SELECT setval("
                        f"pg_get_serial_sequence('{table}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table}), 1), "
                        f"EXISTS(SELECT 1 FROM {table}))"
                    )
    except sqlite3.Error as error:
        raise click.ClickException(f"讀取 SQLite 資料失敗：{error}") from error
    finally:
        source.close()

    click.echo(
        "已搬移 SQLite 資料："
        + "、".join(f"{len(source_rows[table])} 筆 {table}" for table in tables)
        + "。照片檔案本身請保留在 PHOTO_UPLOAD_DIR。"
    )


@app.cli.command("create-admin")
def create_admin_command():
    """Create an individual administrator account."""
    username = click.prompt("管理者帳號").strip()
    if not username or len(username) > 100:
        raise click.ClickException("帳號不可空白，且長度不得超過 100 個字元。")
    password = click.prompt("密碼", hide_input=True, confirmation_prompt=True)
    if len(password) < 12:
        raise click.ClickException("密碼至少需要 12 個字元。")

    db = database.get_db()
    try:
        with db:
            db.execute(
                "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                (username, generate_password_hash(password)),
            )
    except IntegrityError as error:
        raise click.ClickException("此管理者帳號已存在。") from error
    click.echo(f"已建立管理者帳號：{username}")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)