# 把模擬資料塞進網頁，做成單檔示範頁（給人看版面用，數字全是假的）。
import json, os, sys
root, out = sys.argv[1], sys.argv[2]
emb = {}
for d, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(d, f)
        emb[os.path.relpath(p, root)] = json.load(open(p, encoding="utf-8"))
page = open(os.path.join(os.path.dirname(__file__), "..", "site", "index.html"), encoding="utf-8").read()
inj = "<script>window.CHIPS_DEMO=1;window.CHIPS_EMBED=%s;</script>" % json.dumps(emb, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
open(out, "w", encoding="utf-8").write(page.replace("<script>\n/* ===== 設定", inj + "\n<script>\n/* ===== 設定", 1).replace("<title>台股籌碼異狀觀察</title>", "<title>台股籌碼異狀觀察（示範）</title>"))
print(os.path.getsize(out))
