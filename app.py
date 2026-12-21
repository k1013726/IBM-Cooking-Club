import csv
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from flask import Flask, render_template, url_for
from sheet_config import load_sheet_urls

app = Flask(__name__)
DATA_PATH = Path(__file__).parent / "data" / "club_data.json"
STATIC_PATH = Path(app.static_folder)
EVENT_PHOTOS_PATH = STATIC_PATH / "images" / "events"
IMAGE_EXTENSIONS = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp"}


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


def load_from_fallback_json() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_club_data() -> dict:
    sheet_urls = load_sheet_urls()
    next_url = sheet_urls["next_event"]
    tips_url = sheet_urls["tips"]

    if not (next_url and tips_url):
        return load_from_fallback_json()

    next_rows = fetch_csv_rows(next_url)
    next_event = next_rows[0] if next_rows else None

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
        "next_event": next_event,
        "cooking_tips": tips,
    }


@app.route("/")
def index():
    data = load_club_data()
    return render_template(
        "index.html",
        next_event=data.get("next_event"),
        tips=data.get("cooking_tips", [])[:3],
    )


@app.route("/gallery")
def gallery():
    return render_template(
        "gallery.html",
        past_events=load_local_event_photos(),
    )


@app.route("/tips")
def tips():
    data = load_club_data()
    return render_template("tips.html", tips=data.get("cooking_tips", []))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)