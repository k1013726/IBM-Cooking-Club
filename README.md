# IBM 烹飪社團網站

提供社團活動資訊、歷次活動照片與烹飪小知識的 Flask 網站。首頁顯示最新一篇活動 Markdown 及最新三則小知識；「活動照片」和「烹飪小知識」頁面則呈現歷次活動與完整內容。

## 功能

- 從 Markdown 檔顯示完整的下次活動內容
- 將較舊的活動 Markdown 歸入歷次活動
- 依活動分類顯示照片
- 自動讀取本機活動資料夾中的照片
- 瀏覽並依分類篩選烹飪小知識
- 從 Google 試算表發布的 CSV 載入內容，或使用本機 JSON 資料
- 以獨立管理者帳號登入後管理活動、小知識與照片

## 技術

- Python 3.9+
- Flask 3.1
- PostgreSQL（正式部署的管理者與網站內容資料庫）
- SQLite（本機開發預設，可透過 `DATABASE_URL` 切換資料庫）
- Jinja2 範本
- Gunicorn（部署用）
- Pillow（驗證上傳的照片）

## 本機執行

在專案根目錄執行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
flask --app app init-db
flask --app app create-admin
python app.py
```

macOS 或 Linux 可用 `source .venv/bin/activate` 啟用虛擬環境。啟動後前往 <http://127.0.0.1:5000>。

`SECRET_KEY` 請使用隨機且保密的值。首次啟動前，`init-db` 會將現有活動 Markdown、小知識來源與活動照片匯入資料庫；小知識會使用目前設定的試算表 CSV（若未設定則使用本機 JSON）。若匯入試算表時網路連線失敗，請檢查 `SHEET_TIPS_CSV` 或改用備援 JSON 後再執行。`create-admin` 會互動式詢問管理者帳號與密碼，密碼至少 12 個字元，程式只保存密碼雜湊。每位管理者都可再執行一次此命令新增帳號。

macOS 或 Linux 的初次設定指令：

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app init-db
flask --app app create-admin
python app.py
```

直接執行 `app.py` 時，伺服器會使用 `PORT` 環境變數指定的連接埠，未設定時使用 `5000`。此啟動方式會開啟 Flask debug 模式；正式部署請使用 Gunicorn，例如：

```bash
gunicorn app:app
```

## 資料來源設定

烹飪小知識的試算表 CSV 網址預設讀取 `data/sheet_urls.json`，也可用環境變數覆寫：

| 環境變數 | 用途 |
| --- | --- |
| `SHEET_TIPS_CSV` | 烹飪小知識 CSV |

未設定小知識 CSV 網址時，網站會使用 `data/club_data.json` 的小知識資料。試算表欄位如下：

- 烹飪小知識：`id`、`title`、`category`、`content`

CSV 欄位名稱需符合上述名稱。

完成首次資料匯入後，活動、小知識及照片中繼資料皆以資料庫為準；管理介面對小知識的修改不會回寫 Google 試算表，試算表也不會再覆蓋網站內容。本機若未設定 `DATABASE_URL`，預設使用 `instance/club.sqlite3`；設定 PostgreSQL 連線字串即可改用 PostgreSQL。

## 管理者後台與部署設定

登入網址為 `/admin/login`。後台提供活動 Markdown、小知識及照片的新增、編輯與刪除；不提供公開註冊。使用 `flask --app app create-admin` 在伺服器上建立每位管理者的獨立帳號。密碼以 Werkzeug 安全雜湊保存，不可將明文密碼或 `SECRET_KEY` 寫入程式碼或提交至 Git。

部署環境需設定：

| 環境變數 | 用途 |
| --- | --- |
| `SECRET_KEY` | Flask session 簽章金鑰；請使用高熵隨機值並存放於平台 Secret Manager |
| `DATABASE_URL` | PostgreSQL 連線字串；Render 請使用同一個 Render PostgreSQL 的 Internal Database URL |
| `PHOTO_UPLOAD_DIR` | 上傳照片路徑；Render 範例為 `/var/data/uploads/events` |
| `SESSION_COOKIE_SECURE` | 正式 HTTPS 部署請設為 `true` |
| `LEGACY_SQLITE_PATH` | 選填；舊 SQLite 資料庫路徑，僅供搬移時使用 |

Render 建議使用託管 PostgreSQL 儲存資料，並為上傳照片掛載持久化磁碟（例如掛載 `/var/data`，設定 `PHOTO_UPLOAD_DIR=/var/data/uploads/events`）。只有照片檔案需要磁碟持久化；資料庫由 PostgreSQL 管理。此專案目前以單一 Web Service 使用 SQLite 或 PostgreSQL，不建議多個服務副本共用本機 SQLite。

第一次建立新 PostgreSQL 資料庫時，執行 `flask --app app init-db` 匯入網站目前的檔案／試算表內容，再執行 `flask --app app create-admin`。若要從舊 SQLite 搬移已建立的管理者與管理資料，請先把舊資料庫檔案和上傳照片放到新服務可讀取的位置，將 `DATABASE_URL` 設為 PostgreSQL 連線字串，再執行 `flask --app app migrate-sqlite --source <舊 SQLite 檔案路徑>`；此命令要求目標 PostgreSQL 尚未有資料，且只搬資料庫內容，不會複製照片檔案。部署時最後使用 Gunicorn 啟動服務。

## 活動 Markdown

將活動 Markdown 檔放在 `data/events/`。檔名請以活動日期 `YYYYMMDD` 開頭，例如 `20260515-義式手工麵.md`；網站會依檔名日期由新到舊排序，最新一篇完整顯示在首頁，其餘篇目列在「活動照片」頁面的歷次活動內容中。檔案內容使用 UTF-8 編碼，並支援 Markdown 標題、清單、連結及表格。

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
├── db.py                  # PostgreSQL／SQLite 資料表與連線管理
├── sheet_config.py        # 試算表網址設定
├── requirements.txt       # Python 套件
├── instance/              # 本機 SQLite 資料庫及上傳照片（不納入 Git）
├── data/
│   ├── club_data.json     # 本機備援資料
│   ├── events/            # 依日期命名的活動 Markdown
│   └── sheet_urls.json    # 烹飪小知識 CSV 網址
├── templates/             # Jinja2 頁面範本
└── static/
    ├── images/events/     # 依活動日期與名稱分類的照片
    └── style.css          # 網站樣式
```
