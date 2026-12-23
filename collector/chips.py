#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""台股籌碼異狀觀察：每日收集器（只用 Python 內建函式庫）。

每個交易日晚上跑一次：抓上市＋上櫃全市場籌碼 → 算異狀 → 寫成 data/ 底下的 JSON，網頁讀這些檔。
分點資料無法全市場自動抓，每天只掃 BRANCH_CAP 檔（見 pick_branch_codes）。
"""
import argparse, datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
ROOT = os.environ.get("CHIPS_DATA", "data")
CONFIG = os.environ.get("CHIPS_CONFIG", "config")
BRANCH_CAP = int(os.environ.get("BRANCH_CAP", "40"))      # 每日自動掃分點的檔數上限
BRANCH_PERIODS = [1, 5, 10, 20]
KEEP_DAYS = 120
HIST_DAYS = 60
TW = dt.timezone(dt.timedelta(hours=8))
T = "https://www.twse.com.tw/rwd/zh"
P = "https://www.tpex.org.tw/www/zh-tw"
BR = "https://fubon-ebrokerdj.fbs.com.tw/z/zc/zco/zco.djhtm"

COLS = ["n", "m", "c", "ch", "pc", "v", "f", "t", "d", "h", "i", "mb", "mp", "sb", "sp",
        "lb", "lp", "ls", "lr", "dv", "q", "wc", "wp", "sd"]
SOURCES = []           # 資料狀態頁用
_last = {}


# ---------------- 連線 ----------------
def _get(url, enc="utf-8"):
    host = url.split("/")[2]
    gap = 3.3 if "twse.com.tw" in host and "openapi" not in host else 2.2 if "tpex" in host else 1.3
    wait = _last.get(host, 0) + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    err = None
    for n in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "application/json, text/html, */*",
                "Accept-Language": "zh-TW,zh;q=0.9",
                "Referer": "https://%s/" % host})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            _last[host] = time.time()
            return raw.decode(enc, "replace")
        except urllib.error.HTTPError as e:
            _last[host] = time.time()
            if 400 <= e.code < 500 and e.code != 429:     # 網址不存在之類：重試也沒用
                raise RuntimeError("HTTP %s" % e.code)
            err = e
            time.sleep(6 * (n + 1))
        except Exception as e:               # 逾時或被限流：等一下再試
            err = e
            _last[host] = time.time()
            time.sleep(6 * (n + 1))
    raise RuntimeError("%s" % err)


def get_json(url):
    return json.loads(_get(url))


def src(sid, name, mkt, url, status, rows=0, ddate="", note=""):
    SOURCES.append({"id": sid, "name": name, "mkt": mkt, "url": url, "status": status,
                    "rows": rows, "date": ddate, "note": note})
    print("  [%s] %s %s %s筆 %s" % (status, mkt, name, rows, note), flush=True)


# ---------------- 小工具 ----------------
def num(x):
    if x is None:
        return None
    s = re.sub(r"<[^>]+>", "", str(x)).replace(",", "").replace("%", "").strip()
    if s in ("", "-", "--", "---", "----", "X", "N/A", "除權息", "除息", "除權"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def lots(x):
    v = num(x)
    return None if v is None else round(v / 1000.0, 1)


def is_stock(code):
    """普通股、ETF、TDR 留下；權證（6 碼 0/7 開頭）濾掉。"""
    code = code.strip()
    if re.fullmatch(r"\d{4}", code):
        return True
    return bool(re.fullmatch(r"00\d{2,4}[A-Z]?", code)) or bool(re.fullmatch(r"\d{4}[A-Z]", code)) \
        or bool(re.fullmatch(r"91\d{2,4}", code))


def tables(j):
    """證交所與櫃買的回應格式統一成 [(title, fields, data)]。"""
    out = []
    if isinstance(j, dict) and j.get("tables"):
        for t in j["tables"]:
            if t and t.get("fields"):
                out.append((t.get("title", ""), t["fields"], t.get("data") or []))
    elif isinstance(j, dict) and j.get("fields"):
        out.append((j.get("title", ""), j["fields"], j.get("data") or []))
    return out


def pick(tbls, *kws):
    """找欄位名稱同時含這些關鍵字的表，取列數最多的。"""
    best = None
    for title, fields, data in tbls:
        joined = "|".join(fields)
        if all(k in joined for k in kws) and (best is None or len(data) > len(best[2])):
            best = (title, fields, data)
    return best


def fidx(fields, *kws, nth=0):
    hit = [i for i, f in enumerate(fields) if all(k in f.replace("\n", "") for k in kws)]
    return hit[nth] if len(hit) > nth else None


def ok(j):
    return isinstance(j, dict) and str(j.get("stat", "")).lower() == "ok"


def put(stocks, code, **kw):
    code = code.strip()
    if not is_stock(code):
        return False
    rec = stocks.setdefault(code, {})
    for k, v in kw.items():
        if v is not None:
            rec[k] = v
    return True


def run(sid, name, mkt, url, fn):
    """包一層：單一來源掛掉只記錄，不影響其他來源。url 可以是多個候選網址，依序試到有資料為止。"""
    urls, last = (url if isinstance(url, list) else [url]), None
    for u in urls:
        try:
            j = get_json(u)
            if isinstance(j, dict) and "stat" in j and not ok(j):
                last = (u, "無資料", str(j.get("stat"))[:40])
                continue
            rows = fn(j)
            if rows:
                return src(sid, name, mkt, u, "正常", rows, "")
            last = (u, "無資料", "")
        except Exception as e:
            last = last if last and last[1] == "無資料" else (u, "失敗", str(e)[:80])
    src(sid, name, mkt, last[0], last[1], 0, "", last[2])


# ---------------- 各來源 ----------------
def collect_day(d, stocks, extra, light=False):
    ymd = d.strftime("%Y%m%d")
    sl = d.strftime("%Y/%m/%d")

    # 行情（上市）
    def twse_quotes(j):
        t = pick(tables(j), "證券代號", "收盤價", "成交股數")
        if not t:
            return 0
        _, f, data = t
        ic, inn, iv, icl, isg, idf = (fidx(f, "證券代號"), fidx(f, "證券名稱"), fidx(f, "成交股數"),
                                      fidx(f, "收盤價"), fidx(f, "漲跌(+/-)"), fidx(f, "漲跌價差"))
        n = 0
        for r in data:
            close, diff = num(r[icl]), num(r[idf]) or 0.0
            if "-" in re.sub(r"<[^>]+>", "", str(r[isg])):
                diff = -diff
            pc = round(diff / (close - diff) * 100, 2) if close and close - diff else None
            n += put(stocks, r[ic], n=r[inn].strip(), m="上市", c=close, ch=diff, pc=pc, v=lots(r[iv]))
        return n
    run("twse_quotes", "每日收盤行情", "上市", T + "/afterTrading/MI_INDEX?date=%s&type=ALLBUT0999&response=json" % ymd, twse_quotes)

    def tpex_quotes(j):
        n = 0
        for _, f, data in tables(j):
            ic, inn, icl, idf, iv = fidx(f, "代號"), fidx(f, "名稱"), fidx(f, "收盤"), fidx(f, "漲跌"), fidx(f, "成交股數")
            if None in (ic, icl, iv):
                continue
            for r in data:
                close, diff = num(r[icl]), num(r[idf])
                pc = round(diff / (close - diff) * 100, 2) if close and diff is not None and close - diff else None
                n += put(stocks, r[ic], n=r[inn].strip(), m="上櫃", c=close, ch=diff, pc=pc, v=lots(r[iv]))
        return n
    run("tpex_quotes", "上櫃股票行情", "上櫃", P + "/afterTrading/dailyQuotes?date=%s&type=EW&response=json" % sl, tpex_quotes)

    # 三大法人
    def twse_inst(j):
        t = pick(tables(j), "證券代號", "投信買賣超")
        if not t:
            return 0
        _, f, data = t
        i_f, i_fd = fidx(f, "外陸資買賣超"), fidx(f, "外資自營商買賣超")
        if i_f is None:
            i_f = fidx(f, "外資", "買賣超")
        i_t, i_d, i_h, i_i = fidx(f, "投信買賣超"), fidx(f, "自營商買賣超", "自行"), fidx(f, "自營商買賣超", "避險"), fidx(f, "三大法人買賣超")
        n = 0
        for r in data:
            fo = (num(r[i_f]) or 0) + ((num(r[i_fd]) or 0) if i_fd is not None else 0)
            n += put(stocks, r[0], f=round(fo / 1000, 1), t=lots(r[i_t]),
                     d=lots(r[i_d]) if i_d is not None else None,
                     h=lots(r[i_h]) if i_h is not None else None, i=lots(r[i_i]))
        return n
    run("twse_inst", "三大法人買賣超日報 T86", "上市", T + "/fund/T86?date=%s&selectType=ALLBUT0999&response=json" % ymd, twse_inst)

    def tpex_inst(j):
        t = pick(tables(j), "代號", "三大法人買賣超")
        if not t or len(t[1]) != 24:          # 欄位順序固定 24 欄；格式變了就寧可不寫
            raise RuntimeError("欄位數不是 24，格式可能改了（%s 欄）" % (len(t[1]) if t else 0))
        n = 0
        for r in t[2]:
            n += put(stocks, r[0], f=lots(r[10]), t=lots(r[13]), d=lots(r[16]), h=lots(r[19]), i=lots(r[23]))
        return n
    run("tpex_inst", "三大法人買賣明細", "上櫃", P + "/insti/dailyTrade?type=Daily&sect=EW&date=%s&response=json" % sl, tpex_inst)

    # 融資融券（單位：張）
    def twse_margin(j):
        t = pick(tables(j), "前日餘額", "今日餘額", "現金償還")
        if not t:
            return 0
        _, f, data = t
        p1, p2, b1, b2 = fidx(f, "前日餘額"), fidx(f, "前日餘額", nth=1), fidx(f, "今日餘額"), fidx(f, "今日餘額", nth=1)
        n = 0
        for r in data:
            n += put(stocks, r[0], mb=num(r[b1]), mp=num(r[p1]), sb=num(r[b2]), sp=num(r[p2]))
        return n
    run("twse_margin", "融資融券彙總 MI_MARGN", "上市", T + "/marginTrading/MI_MARGN?date=%s&selectType=ALL&response=json" % ymd, twse_margin)

    def tpex_margin(j):
        t = pick(tables(j), "前資餘額", "券餘額")
        if not t:
            return 0
        _, f, data = t
        ia, ib, ic, idd = fidx(f, "前資餘額"), [i for i, x in enumerate(f) if x.strip() == "資餘額"], fidx(f, "前券餘額"), [i for i, x in enumerate(f) if x.strip() == "券餘額"]
        n = 0
        for r in data:
            n += put(stocks, r[0], mb=num(r[ib[0]]), mp=num(r[ia]), sb=num(r[idd[0]]), sp=num(r[ic]))
        return n
    run("tpex_margin", "上櫃股票融資融券餘額", "上櫃", P + "/margin/balance?date=%s&response=json" % sl, tpex_margin)

    # 借券賣出（原始單位：股 → 張）。兩邊都是 15 欄：融券 6 欄 + 借券賣出 6 欄
    def sbl_short(j):
        t = pick(tables(j), "前日餘額", "當日還券")
        if not t or len(t[1]) != 15:
            raise RuntimeError("欄位數不是 15，格式可能改了")
        n = 0
        for r in t[2]:
            n += put(stocks, r[0], lp=lots(r[8]), ls=lots(r[9]), lr=lots(r[10]), lb=lots(r[12]))
        return n
    run("twse_sbl", "融券借券賣出餘額 TWT93U", "上市", T + "/marginTrading/TWT93U?date=%s&response=json" % ymd, sbl_short)
    run("tpex_sbl", "融券借券賣出餘額", "上櫃", P + "/margin/sbl?date=%s&response=json" % sl, sbl_short)

    # 當沖
    def daytrade(j):
        t = pick(tables(j), "當日沖銷交易成交股數")
        if not t:
            return 0
        _, f, data = t
        iv = fidx(f, "當日沖銷交易成交股數")
        n = 0
        for r in data:
            n += put(stocks, r[0], dv=lots(r[iv]))
        return n
    run("twse_dt", "當日沖銷交易標的及成交量值 TWTB4U", "上市", T + "/dayTrading/TWTB4U?date=%s&selectType=All&response=json" % ymd, daytrade)
    run("tpex_dt", "現股當沖交易統計", "上櫃", [P + "/intraday/stat?type=Daily&date=%s&response=json" % sl,
                                              P + "/intraday/stat?type=Daily&date=%s&id=&response=json" % sl,
                                              P + "/intraday/stat?date=%s&response=json" % sl], daytrade)

    # 外資持股比率
    def qfii(j):
        t = pick(tables(j), "持股比率")
        if not t:
            return 0
        _, f, data = t
        ic = fidx(f, "代號")
        iq = fidx(f, "全體", "持股比率")
        if iq is None:
            iq = fidx(f, "持股比率")
        n = 0
        for r in data:
            n += put(stocks, str(r[ic]), q=num(r[iq]))
        return n
    run("twse_qfii", "外資及陸資持股統計 MI_QFIIS", "上市", T + "/fund/MI_QFIIS?date=%s&selectType=ALLBUT0999&response=json" % ymd, qfii)
    run("tpex_qfii", "僑外資及陸資持股比例", "上櫃", P + "/insti/qfii?date=%s&response=json" % sl, qfii)

    # 鉅額交易
    blocks = extra.setdefault("blocks", [])

    def block(mkt):
        def fn(j):
            t = pick(tables(j), "代號", "成交價", "成交金額")
            if not t:
                return 0
            _, f, data = t
            ic, inn, ity, ipx, ish, iam = fidx(f, "代號"), fidx(f, "名稱"), fidx(f, "交易"), fidx(f, "成交價"), fidx(f, "成交股數"), fidx(f, "成交金額")
            n = 0
            for r in data:
                code = str(r[ic]).strip()
                if not is_stock(code) or num(r[iam]) is None:
                    continue
                blocks.append({"code": code, "name": re.sub(r"\*$", "", str(r[inn]).strip()), "m": mkt,
                               "type": str(r[ity]).strip() if ity is not None else "",
                               "px": num(r[ipx]), "lots": lots(r[ish]), "amt": num(r[iam])})
                n += 1
            return n
        return fn
    run("twse_block", "鉅額交易日成交資訊 BFIAUU", "上市", T + "/block/BFIAUU?date=%s&selectType=S&response=json" % ymd, block("上市"))
    run("tpex_block", "鉅額交易日成交資訊", "上櫃", [P + "/block/day?date=%s&response=json" % sl,
                                                P + "/afterTrading/block?date=%s&response=json" % sl,
                                                P + "/block/daily?date=%s&response=json" % sl], block("上櫃"))

    # 當沖券差（應付現股當日沖銷券差借券）：來源一次給整個月，只挑當天的列，同一檔加總
    roc = "%d/%02d/%02d" % (d.year - 1911, d.month, d.day)
    short = extra.setdefault("shortfall", [])

    def gap(mkt):
        def fn(j):
            t = pick(tables(j), "券差日期", "借券股數")
            if not t:
                return 0
            _, f, data = t
            idt, ic, inn, ish, irt = fidx(f, "券差日期"), fidx(f, "代號"), fidx(f, "名稱"), fidx(f, "借券股數"), fidx(f, "費率")
            agg = {}
            for r in data:
                if str(r[idt]).strip() != roc:
                    continue
                sh, rt = num(r[ish]) or 0, num(r[irt]) or 0
                a = agg.setdefault(str(r[ic]).strip(), [str(r[inn]).strip(), 0, 0.0, 0.0, 0])
                a[1] += sh
                a[2] = max(a[2], rt)
                a[3] += sh * rt
                a[4] += 1
            for code, a in agg.items():
                n_lots = round(a[1] / 1000, 1)
                short.append({"code": code, "name": a[0], "m": mkt, "lots": n_lots, "max": a[2],
                              "avg": round(a[3] / a[1], 3) if a[1] else None, "n": a[4]})
                put(stocks, code, sd=n_lots)
            return len(agg)
        return fn
    run("twse_gap", "應付現股當日沖銷券差借券費率 BFIF8U", "上市", T + "/dayTrading/BFIF8U?startDate=%s&endDate=%s&response=json" % (ymd, ymd), gap("上市"))
    run("tpex_gap", "應付現股當日沖銷券差借券費率", "上櫃", P + "/intraday/fee?date=%s&response=json" % sl, gap("上櫃"))

    if light:
        return

    # 權證：依標的彙總認購 / 認售成交金額
    def warrant(key):
        def fn(j):
            t = pick(tables(j), "標的代號", "成交金額")
            if not t:
                return 0
            _, f, data = t
            iu, iam = fidx(f, "標的代號"), fidx(f, "成交金額")
            agg = {}
            for r in data:
                u, a = str(r[iu]).strip(), num(r[iam])
                if a:
                    agg[u] = agg.get(u, 0) + a
            for u, a in agg.items():
                if u in stocks:
                    stocks[u][key] = stocks[u].get(key, 0) + a
            return len(agg)
        return fn
    run("twse_wc", "認購權證每日行情（依標的彙總）", "上市", T + "/afterTrading/MI_INDEX?date=%s&type=0999&response=json" % ymd, warrant("wc"))
    run("twse_wp", "認售權證每日行情（依標的彙總）", "上市", T + "/afterTrading/MI_INDEX?date=%s&type=0999P&response=json" % ymd, warrant("wp"))
    run("tpex_wc", "上櫃認購權證行情（依標的彙總）", "上櫃", P + "/afterTrading/dailyQuotes?date=%s&type=WW&response=json" % sl, warrant("wc"))

    # 借券成交明細（證交所借券系統，上市櫃都在這）
    def sbl_deals(j):
        t = pick(tables(j), "費率") or pick(tables(j), "成交")
        if not t:
            return 0
        _, f, data = t
        g = lambda *k: fidx(f, *k)
        ic, ity, iq, ir, ird, idy = g("代號"), g("交易方式"), g("數量"), g("費率"), g("還券"), g("天數")
        rows = []
        for r in data:
            m = re.match(r"\s*(\w+)\s*(.*)", str(r[ic]))
            rows.append([m.group(1) if m else str(r[ic]).strip(), m.group(2).strip() if m else "",
                         str(r[ity]).strip() if ity is not None else "", num(r[iq]) if iq is not None else None,
                         num(r[ir]) if ir is not None else None,
                         str(r[ird]).strip() if ird is not None else "", num(r[idy]) if idy is not None else None])
        extra["sbl_deals"] = rows
        extra["sbl_unit"] = f[iq] if iq is not None else ""
        return len(rows)
    run("sbl_deals", "借券成交明細 t13sa710", "上市櫃", "https://www.twse.com.tw/SBL/t13sa710?response=json&startDate=%s&endDate=%s&stockNo=&tradeType=" % (ymd, ymd), sbl_deals)


def collect_lists(d, extra):
    """注意股、處置股（近 30 天公告）。"""
    a, b = (d - dt.timedelta(days=30)).strftime("%Y%m%d"), d.strftime("%Y%m%d")
    notice, punish = [], []

    def roc(s):
        m = re.search(r"(\d{2,3})[/.年]?(\d{2})[/.月]?(\d{2})", str(s))
        return "%d-%s-%s" % (int(m.group(1)) + 1911, m.group(2), m.group(3)) if m else ""

    def tw_notice(j):
        f = {n: i for i, n in enumerate(j.get("fields", []))}
        for r in j.get("data", []):
            g = lambda k: str(r[f[k]]).strip() if k in f else ""
            if is_stock(g("證券代號")):
                notice.append({"code": g("證券代號"), "name": g("證券名稱"), "m": "上市", "date": roc(g("日期")),
                               "times": g("累計次數"), "why": re.sub(r"\s+", " ", g("注意交易資訊"))[:160]})
        return len(notice)
    run("twse_notice", "公布注意有價證券", "上市", T + "/announcement/notice?startDate=%s&endDate=%s&response=json" % (b, b), tw_notice)

    def tw_punish(j):
        f = {n: i for i, n in enumerate(j.get("fields", []))}
        for r in j.get("data", []):
            g = lambda k: str(r[f[k]]).strip() if k in f else ""
            if is_stock(g("證券代號")):
                span = re.findall(r"(\d{2,3})/(\d{2})/(\d{2})", g("處置起迄時間"))
                dd = ["%d-%s-%s" % (int(x[0]) + 1911, x[1], x[2]) for x in span]
                punish.append({"code": g("證券代號"), "name": g("證券名稱"), "m": "上市", "pub": roc(g("公布日期")),
                               "from": dd[0] if dd else "", "to": dd[1] if len(dd) > 1 else "",
                               "act": g("處置措施"), "why": g("處置條件")[:80]})
        return len(punish)
    run("twse_punish", "公布處置有價證券", "上市", T + "/announcement/punish?startDate=%s&endDate=%s&response=json" % (a, b), tw_punish)

    def tp_generic(target, kind):
        def fn(j):
            n = 0
            if isinstance(j, dict):                      # 新版網站格式：轉成一列一個 dict
                j = [dict(zip(f, r)) for _, f, data in tables(j) for r in data]
            for o in j if isinstance(j, list) else []:
                kv = {k: str(v).strip() for k, v in o.items()}
                code = next((v for k, v in kv.items() if "Code" in k or "代號" in k), "")
                name = next((v for k, v in kv.items() if "Name" in k or "名稱" in k), "")
                date = next((v for k, v in kv.items() if "Date" in k or "日期" in k or "公布" in k), "")
                per = next((v for k, v in kv.items() if "Period" in k or "起迄" in k or "期間" in k), "")
                why = next((v for k, v in kv.items() if "Reason" in k or "Information" in k or "原因" in k or "條件" in k or "資訊" in k or "事項" in k), "")
                if not is_stock(code):
                    continue
                if kind == "notice":
                    target.append({"code": code, "name": name, "m": "上櫃", "date": roc(date) or d.isoformat(), "times": "",
                                   "why": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", why))[:160]})
                else:
                    span = re.findall(r"(\d{2,3})/?(\d{2})/?(\d{2})", per)
                    dd = ["%d-%s-%s" % (int(x[0]) + 1911, x[1], x[2]) for x in span]
                    target.append({"code": code, "name": name, "m": "上櫃", "pub": roc(date), "from": dd[0] if dd else "",
                                   "to": dd[1] if len(dd) > 1 else "", "act": "", "why": why[:80]})
                n += 1
            return n
        return fn
    run("tpex_notice", "上櫃注意股資訊", "上櫃", ["https://www.tpex.org.tw/openapi/v1/tpex_attention_information",
         P + "/bulletin/attention?startDate=%s&endDate=%s&response=json" % (d.strftime("%Y/%m/%d"), d.strftime("%Y/%m/%d"))], tp_generic(notice, "notice"))
    run("tpex_punish", "上櫃處置股資訊", "上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information", tp_generic(punish, "punish"))
    extra["notice"], extra["punish"] = notice, punish


def collect_company():
    """公司所在地（給「地緣分點」比對用），一週更新一次。"""
    path = os.path.join(ROOT, "company.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 6 * 86400:
        return
    out = {}
    for mkt, url in (("上市", "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"),
                     ("上櫃", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O")):
        try:
            rows = get_json(url)
            for o in rows:
                code = next((str(v).strip() for k, v in o.items() if k in ("公司代號", "SecuritiesCompanyCode")), "")
                addr = next((str(v).strip() for k, v in o.items() if k in ("住址", "Address")), "")
                if code and addr:
                    out[code] = addr[:30]
            src("company_" + mkt, "公司基本資料（住址）", mkt, url, "正常", len(rows))
        except Exception as e:
            src("company_" + mkt, "公司基本資料（住址）", mkt, url, "失敗", 0, "", str(e)[:80])
    if out:
        dump(path, out)


# ---------------- 分點（每日上限掃描） ----------------
def parse_branch(page):
    """解析「主力進出」頁：每列左邊 5 欄是買超分點、右邊 5 欄是賣超分點。"""
    buy, sell = [], []
    for tr in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", page, re.I):
        tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
        if len(tds) != 10:
            continue
        for side, cells in ((buy, tds[:5]), (sell, tds[5:])):
            name = html.unescape(re.sub(r"<[^>]+>", "", cells[0])).strip()
            b, s, net = num(cells[1]), num(cells[2]), num(cells[3])
            if not name or net is None or b is None:
                continue
            m = re.search(r"[?&](?:amp;)?b=([0-9A-Za-z]+)(?:&(?:amp;)?BHID=([0-9A-Za-z]+))?", cells[0])
            side.append({"name": name, "id": m.group(1) if m else "", "hq": (m.group(2) or "") if m else "",
                         "b": b, "s": s, "net": net, "pct": num(cells[4])})
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))

    def grab(label):
        m = re.search(label + r"\s*([\-\d,\.]+)", text)
        return num(m.group(1)) if m else None
    m = re.search(r"最後更新日[：:]\s*(\d{4}/\d{1,2}/\d{1,2})", text)
    return {"buy": buy, "sell": sell, "sum_buy": grab("合計買超張數"), "sum_sell": grab("合計賣超張數"),
            "avg_buy": grab("平均買超成本"), "avg_sell": grab("平均賣超成本"), "asof": m.group(1) if m else ""}


def branch_url(code, n, days):
    if n == 1 or len(days) < n:
        return "%s?a=%s" % (BR, code)
    fmt = lambda s: "%d-%d-%d" % tuple(int(x) for x in s.split("-"))
    return "%s?a=%s&e=%s&f=%s" % (BR, code, fmt(days[-n]), fmt(days[-1]))


def scan_branches(codes, days, date_str):
    os.makedirs(os.path.join(ROOT, "branch"), exist_ok=True)
    done, fail, same = [], 0, 0
    for code in codes:
        path = os.path.join(ROOT, "branch", code + ".json")
        prev = load(path) or {}
        rec = {"code": code, "date": date_str, "periods": {}, "src": BR + "?a=" + code}
        if prev.get("date") and prev["date"] != date_str and prev.get("periods", {}).get("1"):
            rec["prev1"] = {"date": prev["date"], "buy": prev["periods"]["1"]["buy"], "sell": prev["periods"]["1"]["sell"]}
        elif prev.get("prev1"):
            rec["prev1"] = prev["prev1"]
        try:
            for n in BRANCH_PERIODS:
                rec["periods"][str(n)] = parse_branch(_get(branch_url(code, n, days), "big5"))
            if not rec["periods"]["1"]["buy"] and not rec["periods"]["1"]["sell"]:
                fail += 1
                continue
            if json.dumps(rec["periods"]["1"]["buy"]) == json.dumps(rec["periods"]["20"]["buy"]) and len(days) >= 20:
                same += 1
            dump(path, rec)
            done.append(code)
        except Exception as e:
            fail += 1
            print("  分點 %s 失敗：%s" % (code, str(e)[:60]))
    note = "解析不到 %d 檔" % fail if fail else ""
    if same and same == len(done):
        note += "；1 日與 20 日結果相同，區間參數可能未生效"
    src("branch", "券商分點主力進出（每日上限掃描）", "上市櫃", BR, "正常" if done else "失敗", len(done), date_str, note)
    return done


# ---------------- 異狀規則 ----------------
def fmt(x, nd=0):
    if x is None:
        return "—"
    return ("{:,.%df}" % nd).format(x)


def anomalies(stocks, extra, hist):
    """hist：{code: [前幾日的紀錄 dict，舊→新]}。回傳依嚴重度排序的清單。"""
    out = []

    def add(sev, typ, code, title, text, facts, srcs):
        s = stocks.get(code, {})
        out.append({"sev": sev, "type": typ, "code": code, "name": s.get("n", ""), "m": s.get("m", ""),
                    "pc": s.get("pc"), "c": s.get("c"), "title": title, "text": text, "facts": facts, "src": srcs})

    def streak(code, key, sign):
        n = 0
        for rec in reversed(hist.get(code, []) + [stocks[code]]):
            v = rec.get(key)
            if v is None or v * sign <= 0:
                break
            n += 1
        return n

    for code, s in stocks.items():
        v = s.get("v") or 0
        if v < 300 or not re.fullmatch(r"\d{4}", code):   # 成交量太小或非普通股：比率沒有意義
            continue
        pre = "twse_" if s.get("m") == "上市" else "tpex_"
        # 1. 法人
        for key, who in (("t", "投信"), ("f", "外資")):
            net = s.get(key)
            if net is None:
                continue
            share = abs(net) / v * 100
            n = streak(code, key, 1 if net > 0 else -1)
            big = (share >= 15 and abs(net) >= 500) if key == "t" else (share >= 25 and abs(net) >= 2000)
            high = (share >= 30 and abs(net) >= 2000) if key == "t" else (share >= 40 and abs(net) >= 5000)
            if big or (n >= 5 and abs(net) >= 300 and share >= 5):
                sev = 3 if high else 2          # 連續天數只會列為「中」，要量夠大才是「高」
                act = "買超" if net > 0 else "賣超"
                txt = "%s今天%s %s 張，佔當日成交量 %s%%" % (who, act, fmt(abs(net)), fmt(share, 1))
                if n >= 3:
                    txt += "，已連續 %d 個交易日%s" % (n, act)
                txt += "。白話：%s" % (
                    "單一法人吃掉這麼大比例的量，代表有明確的建倉或加碼動作，不是零星買盤。" if net > 0 else
                    "單一法人倒出這麼大比例的量，短線賣壓集中；要看隔天是否續賣。")
                add(sev, "法人", code, "%s大幅%s" % (who, act), txt,
                    {who + "買賣超(張)": net, "佔成交量%": round(share, 1), "連續日數": n}, [pre + "inst"])
        f, t, d = s.get("f"), s.get("t"), s.get("d")
        if None not in (f, t, d) and min(abs(f), abs(t)) >= 200 and abs(f + t + d) / v * 100 >= 15:
            if f > 0 and t > 0 and d > 0 or f < 0 and t < 0 and d < 0:
                act = "買" if f > 0 else "賣"
                add(2, "法人", code, "三大法人同步%s超" % act,
                    "外資 %s、投信 %s、自營（自行買賣）%s 張，三者同方向，合計佔成交量 %s%%。白話：法人看法一致時，籌碼集中度變化最快。"
                    % (fmt(f), fmt(t), fmt(d), fmt(abs(f + t + d) / v * 100, 1)),
                    {"外資": f, "投信": t, "自營(自行)": d}, [pre + "inst"])
        # 2. 融資融券
        mb, mp, sb, sp = s.get("mb"), s.get("mp"), s.get("sb"), s.get("sp")
        if mb is not None and mp:
            chg = mb - mp
            r = chg / mp * 100
            if abs(chg) >= 500 and abs(r) >= 8:
                up = chg > 0
                pc = s.get("pc") or 0
                note = ("股價下跌還融資大增，是散戶逢低攤平的型態，後續若續跌容易有停損賣壓。" if up and pc < 0 else
                        "融資跟著股價上漲大增，代表散戶追價，籌碼變得比較浮動。" if up else
                        "融資大減：可能是停損／斷頭，也可能是獲利了結；配合股價方向判讀。")
                add(3 if abs(r) >= 20 else 2, "融資融券", code, "融資單日%s %s%%" % ("增" if up else "減", fmt(abs(r), 1)),
                    "融資餘額 %s → %s 張（%s%s 張）。白話：%s" % (fmt(mp), fmt(mb), "+" if up else "", fmt(chg), note),
                    {"融資餘額(張)": mb, "增減(張)": chg, "增減%": round(r, 1)}, [pre + "margin"])
        if sb and mb and sb >= 300:
            ratio = sb / mb * 100
            if ratio >= 30:
                add(3 if ratio >= 60 else 2, "融資融券", code, "券資比 %s%%" % fmt(ratio, 1),
                    "融券餘額 %s 張，融資餘額 %s 張。白話：放空的量相對偏高；股價若續強有回補（軋空）壓力，但也可能是可轉債或權證的避險空單，不能單看這個數字就判斷會軋空。"
                    % (fmt(sb), fmt(mb)), {"融券餘額(張)": sb, "融資餘額(張)": mb, "券資比%": round(ratio, 1)}, [pre + "margin"])
        if sb is not None and sp and sb - sp >= 300 and (sb - sp) / sp * 100 >= 30:
            add(2, "融資融券", code, "融券單日增 %s%%" % fmt((sb - sp) / sp * 100, 0),
                "融券餘額 %s → %s 張。白話：今天新增的放空明顯變多。" % (fmt(sp), fmt(sb)),
                {"融券餘額(張)": sb, "增減(張)": sb - sp}, [pre + "margin"])
        # 3. 借券
        ls_, lr, lb, lp = s.get("ls"), s.get("lr"), s.get("lb"), s.get("lp")
        if ls_ and ls_ >= 500 and ls_ / v * 100 >= 15:
            add(3 if ls_ / v * 100 >= 30 else 2, "借券", code, "借券賣出佔成交量 %s%%" % fmt(ls_ / v * 100, 1),
                "今天借券賣出 %s 張，借券賣出餘額 %s 張。白話：借券賣出多半是外資或法人的放空／避險，量這麼大代表有法人在賣壓方；但也可能是套利或避險部位，不等於看空。"
                % (fmt(ls_), fmt(lb)), {"借券賣出(張)": ls_, "借券賣出餘額(張)": lb, "佔成交量%": round(ls_ / v * 100, 1)}, [pre + "sbl"])
        if lr and lp and lr >= 500 and lr / lp * 100 >= 10:
            add(2, "借券", code, "借券大量還券 %s 張" % fmt(lr),
                "借券賣出餘額 %s → %s 張，今天還券 %s 張（佔前日餘額 %s%%）。白話：空方在回補，賣壓來源減少。"
                % (fmt(lp), fmt(lb), fmt(lr), fmt(lr / lp * 100, 1)), {"還券(張)": lr, "借券賣出餘額(張)": lb}, [pre + "sbl"])
        # 4. 當沖
        dv = s.get("dv")
        if dv and v >= 3000 and dv / v * 100 >= 60:
            r = dv / v * 100
            add(3 if r >= 75 else 2, "當沖", code, "當沖比 %s%%" % fmt(r, 1),
                "成交 %s 張裡有 %s 張是當沖。白話：今天的量大部分是當天買當天賣，留倉的實際買盤很少，量能不能當成真實換手看。"
                % (fmt(v), fmt(dv)), {"當沖(張)": dv, "成交量(張)": v, "當沖比%": round(r, 1)}, [pre + "dt"])
        # 5. 外資持股比率變動（要有前一日資料）
        h = hist.get(code, [])
        if s.get("q") is not None and h and h[-1].get("q") is not None:
            dq = s["q"] - h[-1]["q"]
            if abs(dq) >= 0.5:
                add(3 if abs(dq) >= 1 else 2, "外資持股", code, "外資持股比率單日%s %s 個百分點" % ("增" if dq > 0 else "減", fmt(abs(dq), 2)),
                    "外資持股 %s%% → %s%%。白話：一天變動超過 0.5 個百分點很少見，可能是大額轉讓、鉅額交易、借券返還或 ADR 轉換造成，不一定是市場上買賣，要對照當天法人買賣超與鉅額交易。"
                    % (fmt(h[-1]["q"], 2), fmt(s["q"], 2)), {"外資持股%": s["q"], "變動(百分點)": round(dq, 2)}, [pre + "qfii"])
        # 6. 權證
        wc, wp = s.get("wc") or 0, s.get("wp") or 0
        if wc + wp >= 5e7:
            share = wc / (wc + wp) * 100
            if share >= 90 or share <= 40:
                call = share >= 90
                add(2, "權證", code, "權證成交集中在%s" % ("認購" if call else "認售"),
                    "以這檔為標的的權證今天成交 %s 萬元，其中認購 %s%%。白話：%s權證買盤偏多時，發行券商要%s現股避險，會反映在自營商避險買賣超（今天 %s 張）。"
                    % (fmt((wc + wp) / 1e4), fmt(share, 0), "認購" if call else "認售", "買" if call else "賣", fmt(s.get("h"))),
                    {"認購金額(萬)": round(wc / 1e4), "認售金額(萬)": round(wp / 1e4), "自營避險(張)": s.get("h")},
                    ["twse_wc", "twse_wp", pre + "inst"])

    # 7. 鉅額交易
    by = {}
    for b in extra.get("blocks", []):
        by.setdefault(b["code"], []).append(b)
    for code, bs in by.items():
        amt = sum(b["amt"] or 0 for b in bs)
        s = stocks.get(code, {})
        if amt < 1e8:
            continue
        px = bs[0]["px"]
        gap = (px / s["c"] - 1) * 100 if s.get("c") and px else None
        sev = 3 if amt >= 2e9 or (gap is not None and abs(gap) >= 5) else 2 if amt >= 5e8 or (gap is not None and abs(gap) >= 3) else 1
        add(sev, "鉅額交易", code, "鉅額交易 %s 億元" % fmt(amt / 1e8, 2),
            "共 %d 筆、%s 張，成交價 %s%s。白話：鉅額交易是買賣雙方事先談好的大筆轉手，常見於法人換手、大股東轉讓或配對交易；價格明顯偏離收盤價時值得留意是誰願意折價賣或溢價買。"
            % (len(bs), fmt(sum(b["lots"] or 0 for b in bs)), fmt(px, 2),
               "（較收盤價 %s%s%%）" % ("+" if gap > 0 else "", fmt(gap, 1)) if gap is not None else ""),
            {"金額(億)": round(amt / 1e8, 2), "筆數": len(bs), "較收盤%": round(gap, 1) if gap is not None else None},
            ["twse_block" if bs[0]["m"] == "上市" else "tpex_block"])
    # 當沖券差
    for g in extra.get("shortfall", []):
        if g["code"] in stocks and g["lots"] >= 10:
            add(3 if g["lots"] >= 200 else 2 if g["lots"] >= 50 else 1, "券差", g["code"], "當沖券差 %s 張" % fmt(g["lots"]),
                "今天有 %s 張現股當沖先賣之後沒買回來，由券商代為借券交割；借券費率最高 %s%%、加權平均 %s%%。白話：多半是當沖放空後股價鎖漲停買不回來，這些人隔天必須買回還券，短線有被迫回補的買盤；費率越高代表券越難借。"
                % (fmt(g["lots"]), fmt(g["max"], 2), fmt(g["avg"], 2)),
                {"券差(張)": g["lots"], "最高費率%": g["max"], "平均費率%": g["avg"], "筆數": g["n"]},
                ["twse_gap" if g["m"] == "上市" else "tpex_gap"])
    # 8. 注意／處置
    today = extra.get("date", "")
    for p in extra.get("punish", []):
        if p["code"] in stocks and p.get("from") and p["from"] <= today <= (p.get("to") or "9999"):
            new = p.get("pub") == today or p["from"] >= today
            add(3 if new else 2, "處置", p["code"], "處置中（%s）" % (p.get("act") or "分盤交易"),
                "處置期間 %s ～ %s。%s 白話：處置期間改成分盤撮合（幾分鐘才撮合一次）、可能要預收款券，流動性變差，當沖與短線資金會退場。"
                % (p["from"], p.get("to", ""), p.get("why", "")), {"起": p["from"], "迄": p.get("to", "")},
                ["twse_punish" if p["m"] == "上市" else "tpex_punish"])
    for nrec in extra.get("notice", []):
        if nrec["code"] in stocks and nrec.get("date") == today:
            add(1, "注意股", nrec["code"], "列入注意股" + ("（累計 %s 次）" % nrec["times"] if nrec.get("times") else ""),
                "%s 白話：注意股本身不限制交易，但連續被列入就會進處置，是短線過熱的警示。" % nrec.get("why", ""),
                {}, ["twse_notice" if nrec["m"] == "上市" else "tpex_notice"])

    # 同一檔同時觸發 3 種以上：升一級
    cnt = {}
    for a in out:
        cnt.setdefault(a["code"], set()).add(a["type"])
    for a in out:
        a["multi"] = len(cnt[a["code"]])
        if a["multi"] >= 3 and a["sev"] < 3:
            a["sev"] += 1
            a["text"] += "（這檔今天同時觸發 %d 類訊號，嚴重度上調一級。）" % a["multi"]
    out.sort(key=lambda a: (-a["sev"], -a["multi"], a["code"]))
    return out


# ---------------- 檔案 ----------------
def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def day_files():
    d = os.path.join(ROOT, "day")
    return sorted(x for x in os.listdir(d) if re.fullmatch(r"\d{8}\.json", x)) if os.path.isdir(d) else []


def save_day(d, stocks, extra):
    rows = {c: [s.get(k) for k in COLS] for c, s in sorted(stocks.items()) if s.get("n")}
    dump(os.path.join(ROOT, "day", d.strftime("%Y%m%d") + ".json"),
         {"date": d.isoformat(), "cols": COLS, "rows": rows, "blocks": extra.get("blocks", []),
          "notice": extra.get("notice", []), "punish": extra.get("punish", []),
          "shortfall": sorted(extra.get("shortfall", []), key=lambda g: -g["lots"])})
    if extra.get("sbl_deals"):
        dump(os.path.join(ROOT, "sbl", d.strftime("%Y%m%d") + ".json"),
             {"date": d.isoformat(), "unit": extra.get("sbl_unit", ""),
              "cols": ["代號", "名稱", "交易方式", "數量", "費率%", "約定還券日", "天數"], "rows": extra["sbl_deals"]})


def build_hist():
    """把最近 HIST_DAYS 天的日檔轉成「每檔個股一條時間序列」，依代號前兩碼分檔。"""
    files = day_files()
    for old in files[:-KEEP_DAYS]:
        os.remove(os.path.join(ROOT, "day", old))
    shards, dates = {}, []
    for fn in files[-HIST_DAYS:]:
        j = load(os.path.join(ROOT, "day", fn))
        if not j:
            continue
        dates.append(j["date"])
        for code, row in j["rows"].items():
            shards.setdefault(code[:2], {}).setdefault(code, {})[j["date"]] = row[2:]
    for k, v in shards.items():
        dump(os.path.join(ROOT, "hist", k + ".json"), {"cols": COLS[2:], "stocks": v})
    return dates


def load_hist(before, n=20):
    hist = {}
    for fn in [f for f in day_files() if f[:8] < before][-n:]:
        j = load(os.path.join(ROOT, "day", fn))
        for code, row in (j or {}).get("rows", {}).items():
            hist.setdefault(code, []).append(dict(zip(COLS, row)))
    return hist


def trading_days(d, back):
    """用證交所每月成交統計反推交易日清單（舊→新）。"""
    days, m = set(), d.replace(day=1)
    for _ in range(back // 18 + 2):
        try:
            j = get_json("https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date=%s&response=json" % m.strftime("%Y%m%d"))
            for r in j.get("data", []):
                y, mo, da = str(r[0]).split("/")
                days.add(dt.date(int(y) + 1911, int(mo), int(da)))
        except Exception as e:
            print("  交易日清單 %s 失敗 %s" % (m, e))
        m = (m - dt.timedelta(days=1)).replace(day=1)
    return sorted(x for x in days if x <= d)


def pick_branch_codes(anoms, stocks):
    """分點掃描名單：先放 config/watchlist.txt，再依異狀嚴重度補滿到上限。"""
    codes, why = [], {}
    wl = os.path.join(CONFIG, "watchlist.txt")
    if os.path.exists(wl):
        for line in open(wl, encoding="utf-8"):
            c = line.split("#")[0].strip().split(" ")[0]
            if c and c not in codes:
                codes.append(c)
                why[c] = "關注清單"
    score = {}
    for a in anoms:
        if re.fullmatch(r"\d{4}", a["code"]):
            score[a["code"]] = score.get(a["code"], 0) + a["sev"] ** 2
    for c, _ in sorted(score.items(), key=lambda kv: (-kv[1], -(stocks[kv[0]].get("v") or 0))):
        if c not in codes:
            codes.append(c)
            why[c] = "今日異狀"
    codes = codes[:BRANCH_CAP]
    return codes, {c: why[c] for c in codes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYYMMDD，預設今天（台北時間）")
    ap.add_argument("--backfill", type=int, default=0, help="補抓前 N 個交易日（不含分點與借券明細）")
    ap.add_argument("--skip-if-done", action="store_true", help="這個交易日已經收集過就直接結束（排程重複觸發用）")
    ap.add_argument("--codes", default="", help="只做分點即時查詢：逗號分隔的代號")
    a = ap.parse_args()
    now = dt.datetime.now(TW)
    d = dt.datetime.strptime(a.date, "%Y%m%d").date() if a.date else now.date()
    meta = load(os.path.join(ROOT, "meta.json")) or {}

    if a.codes:                                   # 即時查詢模式：只掃指定代號的分點
        days = meta.get("days") or [d.isoformat()]
        codes = [c.strip() for c in a.codes.split(",") if c.strip()][:20]
        done = scan_branches(codes, days, days[-1])
        idx = load(os.path.join(ROOT, "branch_index.json")) or {"codes": {}}
        for c in done:
            idx["codes"][c] = {"date": days[-1], "why": "手動查詢"}
        dump(os.path.join(ROOT, "branch_index.json"), idx)
        return

    days = trading_days(d, max(a.backfill, 25))
    if a.backfill:
        have = {f[:8] for f in day_files()}
        for x in days[-a.backfill - 1:-1]:
            if x.strftime("%Y%m%d") in have:
                continue
            print("補抓 %s" % x)
            st, ex = {}, {"date": x.isoformat()}
            collect_day(x, st, ex, light=True)
            if sum(1 for s in st.values() if s.get("n")) > 500:
                save_day(x, st, ex)
        SOURCES.clear()

    if days and days[-1] != d and days[-1].strftime("%Y%m%d") + ".json" not in day_files():
        print("%s 沒有交易資料，改抓最近一個交易日 %s。" % (d, days[-1]))    # 例如半夜或假日手動更新
        d = days[-1]
    if a.skip_if_done and days and days[-1] == d and meta.get("date") == d.isoformat() \
            and d.strftime("%Y%m%d") + ".json" in day_files():
        print("%s 已經收集過，這次排程不重跑。" % d)
        return
    if not days or days[-1] != d:
        print("%s 不是交易日或資料還沒出來，保留上一次的結果。" % d)
        meta["checked_at"] = now.isoformat(timespec="minutes")
        meta["note"] = "%s 無交易資料（休市或尚未公布）" % d
        dump(os.path.join(ROOT, "meta.json"), meta)
        return

    print("收集 %s" % d)
    stocks, extra = {}, {"date": d.isoformat()}
    collect_day(d, stocks, extra)
    collect_lists(d, extra)
    collect_company()
    n = sum(1 for s in stocks.values() if s.get("n"))
    if n < 500:
        print("行情只有 %d 檔，視為資料未齊，不覆蓋舊資料。" % n)
        sys.exit(1)
    stocks = {c: s for c, s in stocks.items() if s.get("n")}
    hist = load_hist(d.strftime("%Y%m%d"))
    anoms = anomalies(stocks, extra, hist)
    save_day(d, stocks, extra)
    dates = build_hist()
    dump(os.path.join(ROOT, "anomalies.json"), {"date": d.isoformat(), "items": anoms})

    codes, why = pick_branch_codes(anoms, stocks)
    done = scan_branches(codes, [x.isoformat() for x in days[-25:]], d.isoformat())
    dump(os.path.join(ROOT, "branch_index.json"),
         {"date": d.isoformat(), "codes": {c: {"date": d.isoformat(), "why": why[c]} for c in done}})
    dump(os.path.join(ROOT, "meta.json"), {
        "date": d.isoformat(), "updated_at": now.isoformat(timespec="minutes"),
        "days": [x.isoformat() for x in days[-25:]], "hist_days": len(dates), "hist_from": dates[0] if dates else "",
        "stocks": len(stocks), "anomalies": len(anoms), "sources": SOURCES,
        "sbl_days": sorted(f[:8] for f in os.listdir(os.path.join(ROOT, "sbl")))[-20:] if os.path.isdir(os.path.join(ROOT, "sbl")) else [],
        "scan": {"branch_cap": BRANCH_CAP, "branch_done": len(done), "periods": BRANCH_PERIODS,
                 "rule": "先放關注清單（config/watchlist.txt），再依當日異狀嚴重度補滿"}})
    print("完成：%d 檔、%d 則異狀、分點 %d 檔" % (len(stocks), len(anoms), len(done)))


if __name__ == "__main__":
    main()
