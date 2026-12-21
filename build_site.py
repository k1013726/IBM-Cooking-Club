import argparse
import csv
import html
import io
import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from sheet_config import load_sheet_urls

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "club_data.json"
EVENT_MARKDOWN_PATH = ROOT / "data" / "events"
EVENT_PHOTOS_PATH = ROOT / "static" / "images" / "events"
STATIC_PATH = ROOT / "static"
TEMPLATES_PATH = ROOT / "templates"
IMAGE_EXTENSIONS = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp"}


def fetch_csv_rows(csv_url: str) -> list[dict[str, str]]:
    request = Request(csv_url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=10) as response:
        raw_bytes = response.read()
    reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig")))
    return [
        {key.strip(): (value or "").strip() for key, value in row.items() if key}
        for row in reader
    ]


def load_club_data() -> dict:
    tips_url = load_sheet_urls()["tips"]
    if not tips_url:
        with DATA_PATH.open("r", encoding="utf-8") as data_file:
            return json.load(data_file)

    tips = []
    for index, row in enumerate(fetch_csv_rows(tips_url), start=1):
        if not row.get("title") and not row.get("content"):
            continue
        raw_id = row.get("id", "")
        tips.append({
            "id": int(raw_id) if raw_id.isdigit() else index,
            "title": row.get("title", ""),
            "category": row.get("category", "一般"),
            "content": row.get("content", ""),
        })
    return {"cooking_tips": tips}


def load_markdown_events() -> list[dict]:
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
                logging.warning(
                    "Treating event Markdown filename with invalid date as undated: %s",
                    event_path.name,
                )

        content = html.escape(event_path.read_text(encoding="utf-8"))
        events.append({
            "title": title,
            "date": event_date.isoformat() if event_date else "",
            "content_html": Markup(markdown.markdown(content, extensions=["extra"])),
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
            logging.warning(
                "Ignoring event photo folder with unexpected name: %s",
                event_dir.name,
            )
            continue

        try:
            event_date = datetime.strptime(match.group(1), "%Y%m%d").date().isoformat()
        except ValueError as error:
            logging.warning(
                "Ignoring event photo folder with invalid date %s: %s",
                event_dir.name,
                error,
            )
            continue

        photos = []
        for image_path in sorted(
            event_dir.iterdir(),
            key=lambda path: path.name.casefold(),
        ):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            relative_path = image_path.relative_to(ROOT).as_posix()
            photos.append({
                "url": "./" + quote(relative_path, safe="/"),
                "caption": "",
            })

        events.append({
            "event_title": match.group(2).strip(),
            "date": event_date,
            "photos": photos,
        })

    return sorted(events, key=lambda event: event["date"], reverse=True)


def build_site(output_dir: Path) -> None:
    output_dir = output_dir.resolve()
    if output_dir == ROOT:
        raise ValueError("The output directory cannot be the project root.")
    output_dir.mkdir(parents=True, exist_ok=True)

    environment = Environment(
        loader=FileSystemLoader(TEMPLATES_PATH),
        autoescape=select_autoescape(["html"]),
    )
    events = load_markdown_events()
    tips = load_club_data().get("cooking_tips", [])
    pages = {
        "index.html": environment.get_template("index.html").render(
            page="index",
            next_event=events[0] if events else None,
            tips=tips[:3],
        ),
        "gallery.html": environment.get_template("gallery.html").render(
            page="gallery",
            past_events=load_local_event_photos(),
            past_markdown_events=events[1:],
        ),
        "tips.html": environment.get_template("tips.html").render(
            page="tips",
            tips=tips,
        ),
    }

    for filename, content in pages.items():
        (output_dir / filename).write_text(content, encoding="utf-8")
    shutil.copytree(STATIC_PATH, output_dir / "static", dirs_exist_ok=True)
    (output_dir / ".nojekyll").touch()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the static cooking club website.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "_site",
        help="Directory for generated website files (default: _site).",
    )
    arguments = parser.parse_args()
    build_site(arguments.output_dir)
    print(f"Static website generated in {arguments.output_dir.resolve()}")


if __name__ == "__main__":
    main()
