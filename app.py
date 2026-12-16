import json
import os
from pathlib import Path
from flask import Flask, render_template

app = Flask(__name__)
DATA_PATH = Path(__file__).parent / "data" / "club_data.json"


def load_club_data() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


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
    data = load_club_data()
    return render_template("gallery.html", past_events=data.get("past_events", []))


@app.route("/tips")
def tips():
    data = load_club_data()
    return render_template("tips.html", tips=data.get("cooking_tips", []))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)