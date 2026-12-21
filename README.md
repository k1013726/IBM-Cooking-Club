# IBM 烹飪社團網站

提供社團活動資訊、歷次活動照片與烹飪小知識的 Flask 網站。首頁顯示下次活動及最新三則小知識；「活動照片」和「烹飪小知識」頁面則呈現完整內容。

## 功能

- 顯示下次活動的名稱、時間、地點及備註
- 依活動整理照片與說明文字
- 瀏覽並依分類篩選烹飪小知識
- 從 Google 試算表發布的 CSV 載入內容，或使用本機 JSON 資料

## 技術

- Python 3.9+
- Flask 3.1
- Jinja2 範本
- Gunicorn（部署用）

## 本機執行

在專案根目錄執行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

macOS 或 Linux 可用 `source .venv/bin/activate` 啟用虛擬環境。啟動後前往 <http://127.0.0.1:5000>。

直接執行 `app.py` 時，伺服器會使用 `PORT` 環境變數指定的連接埠，未設定時使用 `5000`。此啟動方式會開啟 Flask debug 模式；正式部署請使用 Gunicorn，例如：

```bash
gunicorn app:app
```

## 資料來源設定

試算表 CSV 網址預設讀取 `data/sheet_urls.json`，也可用環境變數覆寫：

| 環境變數 | 用途 |
| --- | --- |
| `SHEET_NEXT_EVENT_CSV` | 下次活動 CSV |
| `SHEET_PAST_EVENTS_CSV` | 歷次活動及照片 CSV |
| `SHEET_TIPS_CSV` | 烹飪小知識 CSV |

三個網址都有設定時，網站會從 CSV 讀取資料；只要其中一個網址未設定，則改用 `data/club_data.json` 的完整資料。試算表欄位如下：

- 下次活動：`title`、`date`、`location`、`notes`
- 歷次活動：`event_title`、`date`、`photo_url`、`caption`
- 烹飪小知識：`id`、`title`、`category`、`content`

CSV 欄位名稱需符合上述名稱。歷次活動可用相同的活動名稱與日期提供多張照片。

## 專案結構

```text
.
├── app.py                 # Flask 路由及資料載入
├── sheet_config.py        # 試算表網址設定
├── requirements.txt       # Python 套件
├── data/
│   ├── club_data.json     # 本機備援資料
│   └── sheet_urls.json    # 試算表 CSV 網址
├── templates/             # Jinja2 頁面範本
└── static/
    └── style.css          # 網站樣式
```
