# 台股籌碼異狀觀察

平日 21:40（台灣時間）由 GitHub Actions 抓上市＋上櫃全市場籌碼、算異狀，結果寫到 `chips-data` 分支；網頁讀那個分支的資料。

## 檔案
- `collector/chips.py`：收集器與異狀規則（只用 Python 內建函式庫）
- `.github/workflows/chips.yml`：排程（平日 21:40）與手動按鈕（完整更新／分點即時查詢／補抓歷史）
- `site/index.html`：查詢網頁（單一檔案）
- `worker/worker.js`：Cloudflare Worker，私人入口＋分點即時查詢（選用）
- `config/watchlist.txt`：分點掃描優先名單
- `tests/`：用虛構數字模擬各來源格式的離線測試

## 自動監控範圍
- 全市場（每天一次整包）：三大法人、融資融券與券資比、借券賣出、借券成交明細、當沖、當沖券差、鉅額、注意／處置、外資持股、權證依標的彙總。
- 分點：每天上限 40 檔 × 近 1／5／10／20 日（`BRANCH_CAP` 可改）。先掃 `config/watchlist.txt`，再依當日異狀嚴重度補滿。其餘代號用即時查詢。
- 異狀只算普通股、日成交量 300 張以上。

## 第一次啟用
1. 把這個資料夾的內容放進 GitHub 存放庫的 main 分支。
2. Actions → 籌碼異狀觀察 → Run workflow，`backfill` 填 20（補 20 個交易日歷史，約 15–20 分鐘）。
3. 看網頁的方式擇一：
   - 私人（建議）：Cloudflare 建一個 Worker 貼上 `worker/worker.js`，設 `REPO`（與 `GH_TOKEN`），再開 Access。
   - 公開：存放庫 Settings → Pages → Branch 選 `chips-data` / root。

## 尚未用真實連線驗證的部分
收集器是照 2026-12 實際看到的欄位寫的，但還沒在 GitHub 上對真實來源跑過。第一次跑完請看網頁「資料狀態」分頁：每個來源都會顯示正常／無資料／失敗與筆數。已知風險：上櫃鉅額交易與上櫃權證的網址是推測的；分點頁的區間參數（e、f）若沒生效，狀態欄會出現「1 日與 20 日結果相同」。
