# IBM 烹飪社團網站

提供社團活動資訊、歷次活動照片與烹飪小知識的 Flask 網站。首頁顯示下次活動及最新三則小知識；「活動照片」和「烹飪小知識」頁面則呈現完整內容。

## 功能

- 顯示下次活動的名稱、時間、地點及備註
- 依活動分類顯示照片
- 自動讀取本機活動資料夾中的照片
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

首頁活動資訊與烹飪小知識的試算表 CSV 網址預設讀取 `data/sheet_urls.json`，也可用環境變數覆寫：

| 環境變數 | 用途 |
| --- | --- |
| `SHEET_NEXT_EVENT_CSV` | 下次活動 CSV |
| `SHEET_TIPS_CSV` | 烹飪小知識 CSV |

兩個網址都有設定時，網站會從 CSV 讀取資料；只要其中一個網址未設定，則改用 `data/club_data.json` 的資料。試算表欄位如下：

- 下次活動：`title`、`date`、`location`、`notes`
- 烹飪小知識：`id`、`title`、`category`、`content`

CSV 欄位名稱需符合上述名稱。

## 本機活動照片

將每次活動的照片放在 `static/images/events/` 下，活動資料夾名稱格式為「`YYYYMMDD 活動名稱`」，例如：

```text
static/
└── images/
    └── events/
        └── 20260116 社課-微波巴斯克/
            ├── photo-01.jpg
            └── photo-02.png
```

相簿只會以資料夾名稱顯示活動日期與名稱，並載入其中的 JPG、PNG、GIF、WebP 或 AVIF 圖片，不再從線上試算表讀取歷次活動資料。HEIC 圖片請先轉成 JPG，確保一般瀏覽器能顯示。部署網站時也需將這些圖片一併部署。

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
    ├── images/events/     # 依活動日期與名稱分類的照片
    └── style.css          # 網站樣式
```
