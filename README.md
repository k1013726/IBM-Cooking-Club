# IBM 烹飪社團網站

社團活動、歷次活動照片與烹飪小知識的純靜態網站。GitHub Actions 會在更新 `main` 分支時產生 HTML，並部署至 GitHub Pages。網站沒有登入、管理後台或伺服器資料庫；更新內容後提交並推送變更即可重新部署。

## GitHub Pages 設定

1. 在 GitHub repository 開啟 **Settings → Pages**。
2. 在 **Build and deployment → Source** 選擇 **GitHub Actions**。
3. 推送到 `main`，或在 **Actions** 手動執行「Deploy static website to GitHub Pages」工作流程。
4. 工作流程成功後，Pages 網址會顯示在 **Settings → Pages**。

專案型 Pages 網址會包含 repository 名稱；網站使用相對路徑連結，無需另設 base path。

## 本機預覽

需要 Python 3.9 或更新版本：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python build_site.py
python -m http.server 8000 --directory _site
```

接著開啟 <http://127.0.0.1:8000>。macOS 或 Linux 可用 `source .venv/bin/activate` 啟用虛擬環境。

建置時會下載 `data/sheet_urls.json` 所指定的烹飪小知識 CSV；若下載失敗，建置會顯示錯誤並停止。沒有設定 CSV 網址時，會改用 `data/club_data.json`。

## 更新內容

- **活動資訊：** 將 UTF-8 Markdown 檔放在 `data/events/`。檔名以 `YYYYMMDD` 開頭，例如 `20260515-義式手工麵.md`。最新活動顯示於首頁，較舊活動列在活動照片頁。
- **烹飪小知識：** 編輯已發布的 Google 試算表 CSV，或更新 `data/club_data.json`。CSV 欄位需為 `id`、`title`、`category`、`content`。
- **活動照片：** 將照片放在 `static/images/events/YYYYMMDD 活動名稱/`，例如 `static/images/events/20260116 社課-微波巴斯克/`。網站支援 JPG、PNG、GIF、WebP 及 AVIF；HEIC 請先轉成 JPG。
- **版面樣式：** 修改 `static/style.css`。

每次把變更推送到 `main`，GitHub Actions 會重新建置並發布。

## 本機測試

```powershell
python -m unittest discover -s tests
```

## 專案結構

```text
.
├── .github/workflows/pages.yml # GitHub Pages 建置與部署
├── build_site.py               # 靜態網站產生器
├── check_sheets.py             # Google 試算表 CSV 檢查工具
├── data/
│   ├── club_data.json          # 小知識本機備援資料
│   ├── events/                 # 活動 Markdown
│   └── sheet_urls.json         # 小知識 CSV 網址
├── templates/                  # 靜態 HTML 頁面範本
└── static/
    ├── images/events/          # 活動照片
    └── style.css               # 網站樣式
```
