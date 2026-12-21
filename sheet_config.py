import json
import os
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "data" / "sheet_urls.json"
ENVIRONMENT_VARIABLES = {
    "next_event": "SHEET_NEXT_EVENT_CSV",
    "past_events": "SHEET_PAST_EVENTS_CSV",
    "tips": "SHEET_TIPS_CSV",
}


def load_sheet_urls() -> dict[str, str]:
    with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
        configured_urls = json.load(config_file)

    return {
        key: os.environ.get(environment_variable, "").strip()
        or configured_urls.get(key, "").strip()
        for key, environment_variable in ENVIRONMENT_VARIABLES.items()
    }
