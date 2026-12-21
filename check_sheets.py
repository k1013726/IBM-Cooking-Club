import csv
import io
from urllib.request import Request, urlopen
from sheet_config import load_sheet_urls

URLS = load_sheet_urls()

EXPECTED_COLUMNS = {
    "next_event": {"title", "date", "location", "notes"},
    "past_events": {"event_title", "date", "photo_url", "caption"},
    "tips": {"id", "title", "category", "content"},
}


def inspect_csv(name: str, url: str, expected: set[str]) -> None:
    print(f"=== 檢查 {name} ===")
    if not url:
        print("❌ 尚未設定網址（請檢查 data/sheet_urls.json 或環境變數）\n")
        return

    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=10) as resp:
            status = resp.status
            raw = resp.read()

        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        columns = [col.strip() for col in (reader.fieldnames or []) if col]
        rows = [
            {k.strip(): (v or "").strip() for k, v in row.items() if k}
            for row in reader
            if any((v or "").strip() for v in row.values())
        ]

        print(f"HTTP 狀態: {status}")
        print(f"有效資料列數: {len(rows)}")
        print(f"實際欄位: {columns}")

        missing = expected - set(columns)
        if missing:
            print(f"⚠️ 缺少預期欄位: {sorted(missing)}")
        else:
            print("✅ 預期欄位齊全")

        if len(rows) == 0:
            print("⚠️ 沒有抓到任何資料列（請確認分頁是否有填寫資料或是否已發布為 CSV）")
        else:
            print(f"第一筆資料: {rows[0]}")
    except Exception as exc:
        print(f"❌ 讀取失敗: {type(exc).__name__}: {exc}")
    print()


if __name__ == "__main__":
    for key, url in URLS.items():
        inspect_csv(key, url, EXPECTED_COLUMNS[key])