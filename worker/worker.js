// 台股籌碼異狀觀察：Cloudflare Worker（私人入口 + 分點即時查詢）
// 這支程式貼一次就好；網頁與資料都從 GitHub 的 chips-data 分支讀，之後改版不用再貼。
// Settings → Variables：
//   REPO     = 例如 janeytu/twse-notion-new（必填）
//   BRANCH   = chips-data（可不填）
//   GH_TOKEN = GitHub fine-grained token，勾 Secret。私人存放庫必填（Contents: Read）；
//              要用網頁上的「立刻手動更新」再加 Actions: Read and write。
// 建議替這個 Worker 開 Cloudflare Access，只允許自己的帳號。
const SRC = "https://fubon-ebrokerdj.fbs.com.tw/z/zc/zco/zco.djhtm";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";

export default {
  async fetch(req, env) {
    const u = new URL(req.url), repo = env.REPO, br = env.BRANCH || "chips-data";
    if (!repo) return new Response("還沒設定 REPO 變數", { status: 500 });
    const gh = path => env.GH_TOKEN
      ? fetch(`https://api.github.com/repos/${repo}/contents/${path}?ref=${br}`, { headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: "application/vnd.github.raw+json", "User-Agent": "twchips" } })
      : fetch(`https://raw.githubusercontent.com/${repo}/${br}/${path}`, { cf: { cacheTtl: 60 } });
    const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "content-type": "application/json; charset=utf-8" } });
    try {
      if (u.pathname === "/") {
        const r = await gh("index.html");
        if (!r.ok) return new Response("讀不到網頁（GitHub 回 " + r.status + "）。確認 REPO、GH_TOKEN，以及收集器至少跑過一次。", { status: 502 });
        const cfg = `<script>window.CHIPS_CFG=${JSON.stringify({ data: "/data/", api: "/api", repo })};</script>`;
        return new Response((await r.text()).replace("<script>", cfg + "<script>"), { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
      }
      if (u.pathname.startsWith("/data/")) {
        const p = u.pathname.slice(1);
        if (!/^data\/[\w\/.-]+\.json$/.test(p) || p.includes("..")) return json({ error: "bad path" }, 400);
        const r = await gh(p);
        return new Response(r.body, { status: r.status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "max-age=60" } });
      }
      if (u.pathname === "/api/branch") {
        const code = (u.searchParams.get("code") || "").toUpperCase();
        if (!/^[0-9A-Z]{4,6}$/.test(code)) return json({ error: "代號格式不對" }, 400);
        const meta = await (await gh("data/meta.json")).json().catch(() => ({})), days = meta.days || [];
        const f = s => s.split("-").map(Number).join("-"), pages = {};
        for (const n of [1, 5, 10, 20]) {
          const url = n === 1 || days.length < n ? `${SRC}?a=${code}` : `${SRC}?a=${code}&e=${f(days[days.length - n])}&f=${f(days[days.length - 1])}`;
          const r = await fetch(url, { headers: { "User-Agent": UA, "Accept-Language": "zh-TW" } });
          if (!r.ok) return json({ error: "來源回 " + r.status }, 502);
          pages[n] = new TextDecoder("big5").decode(await r.arrayBuffer());
        }
        return json({ pages, src: `${SRC}?a=${code}` });
      }
      if (u.pathname === "/api/refresh" && req.method === "POST") {
        if (!env.GH_TOKEN) return json({ error: "沒有設定 GH_TOKEN" }, 400);
        if (!req.headers.get("Cf-Access-Authenticated-User-Email")) return json({ error: "要先開 Cloudflare Access 才能從網頁手動更新" }, 403);
        const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/chips.yml/dispatches`, { method: "POST", headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: "application/vnd.github+json", "User-Agent": "twchips" }, body: JSON.stringify({ ref: env.CODE_BRANCH || "main" }) });
        return json({ ok: r.status === 204 }, r.status === 204 ? 200 : 502);
      }
      return new Response("找不到這個頁面", { status: 404 });
    } catch (e) {
      return json({ error: String(e && e.message || e) }, 500);
    }
  }
};
