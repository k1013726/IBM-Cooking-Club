import csv
import io
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
import markdown
from flask import Flask, render_template
from markupsafe import Markup
from sheet_config import load_sheet_urls

app = Flask(__name__)
DATA_PATH = Path(__file__).parent / "data" / "club_data.json"
NEXT_EVENT_PATH = Path(__file__).parent / "data" / "next_event.md"


def load_club_data() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)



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


def load_from_fallback_json() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_club_data() -> dict:
    sheet_urls = load_sheet_urls()
    next_url = sheet_urls["next_event"]
    past_url = sheet_urls["past_events"]
    tips_url = sheet_urls["tips"]

    if not (next_url and past_url and tips_url):
        return load_from_fallback_json()

    next_rows = fetch_csv_rows(next_url)
    next_event = next_rows[0] if next_rows else None

    grouped_events: dict[tuple[str, str], dict] = {}
    for row in fetch_csv_rows(past_url):
        title = row.get("event_title", "")
        date = row.get("date", "")
        photo_url = row.get("photo_url", "")
        caption = row.get("caption", "")
        if not title and not photo_url:
            continue
        key = (title, date)
        if key not in grouped_events:
            grouped_events[key] = {
                "event_title": title,
                "date": date,
                "photos": [],
            }
        if photo_url:
            grouped_events[key]["photos"].append({
                "url": photo_url,
                "caption": caption,
            })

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
        "past_events": list(grouped_events.values()),
        "cooking_tips": tips,
    }


@app.route("/")
def index():
    data = load_club_data()
    return render_template(
        "index.html",
        next_event_content=Markup(
            markdown.markdown(NEXT_EVENT_PATH.read_text(encoding="utf-8"))
        ),
        tips=data.get("cooking_tips", [])[:3],
    )


@app.route("/gallery")
def gallery():
    data = load_club_data()
    return render_template("gallery.html", past_events=data.get("past_events", []))


@app.route("/tips")
def tips():
    data = load_club_data()
    return render_template("tips.html", tips=data.get("cooking_tips", []))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)