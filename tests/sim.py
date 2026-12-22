# 用「虛構數字」模擬各來源的回應格式（格式照 2026-12 實際看到的欄位），在沒有網路的地方測收集器。
import datetime as dt, json, os, random, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "collector"))
import chips

TW = [("%04d" % c, "示範上市%04d" % c) for c in range(1101, 1101 + 620)]
OT = [("%04d" % c, "示範上櫃%04d" % c) for c in range(5201, 5201 + 380)]
BROKERS = [("1040", "臺銀"), ("9600", "富邦"), ("9100", "群益金鼎"), ("1440", "美林"), ("8900", "法銀巴黎"), ("1480", "美商高盛"),
           ("9800", "元大"), ("9200", "凱基"), ("9268", "凱基-台北"), ("9658", "富邦-建國"), ("98B5", "元大-土城永寧"),
           ("8440", "摩根大通"), ("1470", "台灣摩根士丹利"), ("8880", "國泰"), ("9A00", "永豐金"), ("5850", "統一"),
           ("7000", "兆豐"), ("1030", "土銀"), ("5380", "第一金"), ("9300", "華南永昌"), ("9217", "凱基-松山"),
           ("9136", "群益金鼎-大安"), ("700c", "兆豐-竹科"), ("9A9K", "永豐金-新竹"), ("1650", "新加坡商瑞銀"), ("8960", "香港上海匯豐"),
           ("1560", "港商野村"), ("5920", "元富"), ("6160", "中國信託"), ("1260", "宏遠"), ("8150", "台新"), ("1020", "合庫")]
c = lambda x: "{:,}".format(int(x))


def rnd(code, d, salt=""):
    return random.Random("%s|%s|%s" % (code, d, salt))


def base(code, d):
    r = rnd(code, d)
    px = round(20 + (int(code) * 37 % 900) * (1 + (r.random() - .5) * .04), 2)
    diff = round(px * (r.random() - .48) * .06, 2)
    vol = int(r.lognormvariate(8.2, 1.3)) * 1000
    return px, diff, vol


def special(code):
    return {"1101": "inst", "1102": "margin", "1103": "sbl", "1104": "dt", "1105": "multi", "5201": "inst", "5202": "ratio"}.get(code)


def fake(url, enc="utf-8"):
    m = re.search(r"date=(\d{8})", url) or re.search(r"date=(\d{4})/(\d{2})/(\d{2})", url) or re.search(r"endDate=(\d{8})", url)
    ymd = "".join(m.groups()) if m else "20261222"
    d = dt.datetime.strptime(ymd, "%Y%m%d").date()
    J = lambda o: json.dumps(o, ensure_ascii=False)
    tw = "twse.com.tw" in url
    uni = TW if tw else OT
    if "FMTQIK" in url:
        days = [d.replace(day=x) for x in range(1, 29) if d.replace(day=x).weekday() < 5]
        return J({"stat": "OK", "data": [["%d/%02d/%02d" % (x.year - 1911, x.month, x.day)] for x in days]})
    if "MI_INDEX" in url and "ALLBUT0999" in url:
        rows = []
        for code, name in TW:
            px, diff, vol = base(code, ymd)
            rows.append([code, name, c(vol), "100", c(vol * px), str(px), str(px), str(px), str(px),
                         "<p style= color:%s>%s</p>" % ("red" if diff >= 0 else "green", "+" if diff >= 0 else "-"), str(abs(diff)), "", "", "", "", ""])
        f = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)", "漲跌價差", "最後揭示買價", "最後揭示買量", "最後揭示賣價", "最後揭示賣量", "本益比"]
        return J({"stat": "OK", "date": ymd, "tables": [{}, {"title": "價格指數", "fields": ["指數", "收盤指數"], "data": [["加權", "1"]]}, {"title": "每日收盤行情(全部(不含權證、牛熊證))", "fields": f, "data": rows}]})
    if "dailyQuotes" in url:
        rows = []
        for code, name in OT:
            px, diff, vol = base(code, ymd)
            rows.append([code, name, str(px), ("+" if diff >= 0 else "") + str(diff), str(px), str(px), str(px), str(px), c(vol), c(vol * px), "100", "", "", "", "", c(5e8), "", "", ""])
        f = ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "均價", "成交股數", "成交金額(元)", "成交筆數", "最後買價", "最後買量(張數)", "最後賣價", "最後賣量(張數)", "發行股數", "次日 參考價", "次日 漲停價", "次日 跌停價"]
        return J({"date": ymd, "stat": "ok", "tables": [{"title": "上櫃股票行情", "fields": f, "data": rows}, {"title": "管理股票", "fields": f, "data": []}]})
    if "/fund/T86" in url or "insti/dailyTrade" in url:
        rows = []
        for code, name in uni:
            px, diff, vol = base(code, ymd)
            r = rnd(code, ymd, "inst")
            sp = special(code)
            fo, tr = int(vol * (r.random() - .5) * .15), int(vol * (r.random() - .5) * .04) if r.random() < .3 else 0
            dl, hg = int(vol * (r.random() - .5) * .02), int(vol * (r.random() - .5) * .03)
            if sp in ("inst", "multi"):
                fo, tr, dl = int(vol * .3), int(vol * .22), int(vol * .01) + 1000
            if tw:
                rows.append([code, name, c(max(fo, 0)), c(max(-fo, 0)), c(fo), "0", "0", "0", c(max(tr, 0)), c(max(-tr, 0)), c(tr), c(dl + hg), c(max(dl, 0)), c(max(-dl, 0)), c(dl), c(max(hg, 0)), c(max(-hg, 0)), c(hg), c(fo + tr + dl + hg)])
            else:
                rows.append([code, name, c(max(fo, 0)), c(max(-fo, 0)), c(fo), "0", "0", "0", c(max(fo, 0)), c(max(-fo, 0)), c(fo), c(max(tr, 0)), c(max(-tr, 0)), c(tr), c(max(dl, 0)), c(max(-dl, 0)), c(dl), c(max(hg, 0)), c(max(-hg, 0)), c(hg), "0", "0", c(dl + hg), c(fo + tr + dl + hg)])
        if tw:
            f = ["證券代號", "證券名稱", "外陸資買進股數(不含外資自營商)", "外陸資賣出股數(不含外資自營商)", "外陸資買賣超股數(不含外資自營商)", "外資自營商買進股數", "外資自營商賣出股數", "外資自營商買賣超股數", "投信買進股數", "投信賣出股數", "投信買賣超股數", "自營商買賣超股數", "自營商買進股數(自行買賣)", "自營商賣出股數(自行買賣)", "自營商買賣超股數(自行買賣)", "自營商買進股數(避險)", "自營商賣出股數(避險)", "自營商買賣超股數(避險)", "三大法人買賣超股數"]
            return J({"stat": "OK", "date": ymd, "title": "三大法人買賣超日報", "fields": f, "data": rows})
        f = ["代號", "名稱"] + ["買進股數", "賣出股數", "買賣超股數"] * 7 + ["三大法人買賣超股數合計"]
        return J({"stat": "ok", "date": ymd, "tables": [{"title": "三大法人買賣明細資訊", "fields": f, "data": rows}, {}]})
    if "MI_MARGN" in url or "margin/balance" in url:
        rows = []
        for code, name in uni:
            px, diff, vol = base(code, ymd)
            r = rnd(code, "x", "margin")
            mp_ = int(vol / 1000 * (1 + r.random() * 3))
            sp_ = int(mp_ * r.random() * .12)
            rr = rnd(code, ymd, "mg")
            mb, sb = int(mp_ * (1 + (rr.random() - .5) * .06)), int(sp_ * (1 + (rr.random() - .5) * .2))
            sp = special(code)
            if sp in ("margin", "multi"):
                mp_, mb = max(mp_, 4000), int(max(mp_, 4000) * 1.24)
            if sp == "ratio":
                mp_, mb, sp_, sb = 3000, 3050, 1900, 2100
            if tw:
                rows.append([code, name, "0", "0", "0", c(mp_), c(mb), "0", "0", "0", "0", c(sp_), c(sb), "0", "0", ""])
            else:
                rows.append([code, name, c(mp_), "0", "0", "0", c(mb), "0", "1.0", "0", c(sp_), "0", "0", "0", c(sb), "0", "1.0", "0", "0", ""])
        if tw:
            f = ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額", "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額", "次一營業日限額", "資券互抵", "註記"]
            return J({"stat": "OK", "date": ymd, "tables": [{"title": "信用交易統計", "fields": ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"], "data": [["融資(交易單位)", "1", "1", "1", "1", "1"]]}, {"title": "融資融券彙總", "fields": f, "data": rows}]})
        f = ["代號", "名稱", "前資餘額(張)", "資買", "資賣", "現償", "資餘額", "資屬證金", "資使用率(%)", "資限額", "前券餘額(張)", "券賣", "券買", "券償", "券餘額", "券屬證金", "券使用率(%)", "券限額", "資券相抵(張)", "備註"]
        return J({"stat": "ok", "date": ymd, "tables": [{"title": "上櫃股票融資融券餘額", "fields": f, "data": rows}]})
    if "TWT93U" in url or "margin/sbl" in url:
        rows = []
        for code, name in uni:
            px, diff, vol = base(code, ymd)
            r = rnd(code, ymd, "sbl")
            lp_ = int(vol * (1 + r.random() * 4))
            ls_, lr = int(vol * r.random() * .08), int(lp_ * r.random() * .03)
            if special(code) in ("sbl", "multi"):
                ls_ = int(vol * .34)
            rows.append([code, name, "0", "0", "0", "0", "0", "0", c(lp_), c(ls_), c(lr), "0", c(lp_ + ls_ - lr), c(lp_ * 3), " "])
        f = ["代號", "名稱", "前日餘額", "賣出", "買進", "現券", "今日餘額", "次一營業日限額", "前日餘額", "當日賣出", "當日還券", "當日調整", "當日餘額", "次一營業日可限額", "備註"]
        if tw:
            return J({"stat": "OK", "date": ymd, "title": "信用額度總量管制餘額表", "fields": f, "data": rows})
        return J({"stat": "ok", "date": ymd, "tables": [{"title": "信用額度總量管制餘額表", "fields": f, "data": rows}]})
    if "TWTB4U" in url or "intraday/stat" in url:
        rows = []
        for code, name in uni:
            px, diff, vol = base(code, ymd)
            sh = .82 if special(code) == "dt" else rnd(code, ymd, "dt").random() * .5
            vv = max(vol, 9000000) if special(code) == "dt" else vol
            rows.append([code, name, "", c(vv * sh), c(vv * sh * px), c(vv * sh * px)])
        f = ["證券代號", "證券名稱", "暫停現股賣出後現款買進當沖註記", "當日沖銷交易成交股數", "當日沖銷交易買進成交金額", "當日沖銷交易賣出成交金額"]
        return J({"stat": "OK" if tw else "ok", "date": ymd, "tables": [{"title": "統計", "fields": ["當日沖銷交易總成交股數", "比重"], "data": [["1", "1"]]}, {"title": "當日沖銷交易標的及成交量值", "fields": f, "data": rows}]})
    if "MI_QFIIS" in url or "insti/qfii" in url:
        rows = []
        for i, (code, name) in enumerate(uni):
            q = round(5 + int(code) % 60 + (d.day % 7) * .03 + (1.3 if special(code) == "multi" and d.day == 22 else 0), 2)
            rows.append([code, name, "TW", c(1e9), c(5e8), c(q * 1e7), "50.00", "%.2f" % q, "100.00", "100.00", "", ""] if tw else [str(i + 1), code, name, c(1e9), c(5e8), c(q * 1e7), "50.00%", "%.2f%%" % q, "100.00%", ""])
        if tw:
            f = ["證券代號", "證券名稱", "國際證券編碼", "發行股數", "外資及陸資尚可投資股數", "全體外資及陸資持有股數", "外資及陸資尚可投資比率", "全體外資及陸資持股比率", "外資及陸資共用法令投資上限比率", "陸資法令投資上限比率", "與前日異動原因", "最近一次上市公司申報外資持股異動日期"]
            return J({"stat": "OK", "date": ymd, "title": "外資及陸資投資持股統計", "fields": f, "data": rows})
        f = ["排行", "代號", "名稱", "發行股數(A)", "僑外資及陸資尚可投資股數B=A*F-C", "僑外資及陸資持有股數(C)", "僑外資及陸資尚可投資比率(D=B/A)", "僑外資及陸資持股比率(E=C/A)", "法令投資上限比率(F)", "備註"]
        return J({"stat": "ok", "date": ymd, "tables": [{"title": "僑外資及陸資持股比例排行表", "fields": f, "data": rows}]})
    if "BFIF8U" in url or "intraday/fee" in url:
        roc = "%d/%02d/%02d" % (d.year - 1911, d.month, d.day)
        f = ["券差日期", "證券代號", "證券名稱", "投資人借券股數" if tw else "借券股數 (股)", "投資人借券費率" if tw else "借券費率 (%)"]
        rows = [["115/12/01", uni[0][0], uni[0][1], "9,000", "1.000"]] + [[roc, cd, nm, c(sh), rt] for (cd, nm), sh, rt in
                ((uni[3], 60000, "3.000"), (uni[3], 180000, "7.000"), (uni[9], 35000, "0.160"), (uni[20], 4000, "0.100"))]
        return J({"stat": "OK", "title": "應付現股當日沖銷券差借券費率", "fields": f, "data": rows} if tw else {"stat": "ok", "tables": [{"title": "應付現股當日沖銷券差借券費率", "fields": f, "data": rows}]})
    if "BFIAUU" in url:
        px = base("1105", ymd)[0]
        rows = [["1105", "示範上市1105", "配對交易", str(round(px * .95, 2)), "9,000,000", c(9e6 * px * .95)], ["1110", "示範上市1110*", "逐筆交易", "50.00", "3,000,000", "150,000,000"], ["", "總計", "", "", "12,000,000", c(9e6 * px * .95 + 1.5e8)]]
        return J({"stat": "OK", "date": ymd, "title": "鉅額交易日成交資訊-單一證券", "fields": ["證券代號", "證券名稱", "交易別", "成交價", "成交股數", "成交金額"], "data": rows})
    if "blockTrading" in url:
        raise RuntimeError("HTTP Error 404: Not Found")
    if "type=0999" in url:
        put = "0999P" in url
        f = ["暫停交易", "證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)", "漲跌價差", "最後揭示買價", "最後揭示買量", "最後揭示賣價", "最後揭示賣量", "本益比", "標的代號", "標的名稱", "標的收盤價/指數"]
        rows = [["", "03%04d" % i, "示範購%02d" % i, "1,000", "10", c((6e7 if u == "1105" and not put else 3e6) / (9 if put else 1)), "1", "1", "1", "1", "<p>X</p>", "0", "1", "1", "1", "1", "", u, "示範", "1"]
                for i, u in enumerate(["1105", "1105", "1101", "1120", "1130", "IX0001"])]
        return J({"stat": "OK", "date": ymd, "tables": [{}] * 9 + [{"title": "每日收盤行情(認%s權證)" % ("售" if put else "購"), "fields": f, "data": rows}]})
    if "t13sa710" in url:
        f = ["成交日期", "股票代號", "交易方式", "成交數量(交易單位)", "成交費率(%)", "收盤價", "約定還券日期", "約定借券天數"]
        rows = [["115年12月22日", "1103 示範上市1103", t, c(q), str(rt), "50", "116年06月18日", "180"] for t, q, rt in (("定價", 300, 3.5), ("競價", 1200, 1.25), ("議借", 5000, 0.4))] + [["115年12月22日", "1105 示範上市1105", "議借", "2,000", "0.5", "50", "116年03月22日", "90"]]
        return J({"stat": "OK", "title": "借券成交明細", "fields": f, "data": rows})
    if "announcement/notice" in url:
        roc = "%d.%02d.%02d" % (d.year - 1911, d.month, d.day)
        return J({"stat": "OK", "fields": ["編號", "證券代號", "證券名稱", "累計次數", "注意交易資訊", "日期", "收盤價", "本益比"], "data": [["1", "1104", "示範上市1104", "2", "最近六個營業日累積收盤價漲幅達 32%", roc, "50", "20"]]})
    if "announcement/punish" in url:
        return J({"stat": "OK", "fields": ["編號", "公布日期", "證券代號", "證券名稱", "累計", "處置條件", "處置起迄時間", "處置措施", "處置內容", "備註"], "data": [["1", "115/12/21", "1105", "示範上市1105", "1", "連續三次", "115/12/22～116/01/05", "第一次處置", "", ""]]})
    if "tpex_attention" in url:
        return J([{"Date": "1151222", "SecuritiesCompanyCode": "5202", "CompanyName": "示範上櫃5202", "TradingInformation": "最近六個營業日累積收盤價跌幅達 28%"}])
    if "tpex_disposal" in url:
        return J([])
    if "t187ap03_L" in url:
        return J([{"公司代號": c_, "公司簡稱": n, "住址": "新竹科學園區示範路1號" if int(c_) % 3 == 0 else "新北市土城區示範路2號"} for c_, n in TW])
    if "t187ap03_O" in url:
        return J([{"SecuritiesCompanyCode": c_, "CompanyAbbreviation": n, "Address": "台北市大安區示範路3號"} for c_, n in OT])
    if "zco.djhtm" in url:
        code = re.search(r"a=(\w+)", url).group(1)
        span = re.search(r"e=([\d-]+)&f=([\d-]+)", url)
        r = rnd(code, url)
        bs = BROKERS[:]
        r.shuffle(bs)
        k = 1 if not span else 4
        trs = ""
        for i in range(15):
            (bi, bn), (si, sn) = bs[i], bs[15 + i]
            b1, s1 = int((900 - i * 50) * k * (1 + r.random())), int(40 * r.random())
            b2, s2 = int(40 * r.random()), int((800 - i * 45) * k * (1 + r.random()))
            link = lambda i_, n_: '<a href="/z/zc/zco/zco0/zco0.djhtm?a=%s&b=%s&BHID=%s">%s</a>' % (code, i_, i_[:3] + "0", n_)
            trs += '<TR><TD class="t4t1" nowrap>%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%.2f%%</TD><TD class="t4t1" nowrap>%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%s</TD><TD class="t3n1">%.2f%%</TD></TR>\n' % (
                link(bi, bn), c(b1), c(s1), c(b1 - s1), (b1 - s1) / 300, link(si, sn), c(b2), c(s2), c(s2 - b2), (s2 - b2) / 300)
        px = base(code if code.isdigit() and len(code) == 4 else "1101", "20261222")[0]
        return ('<html><title>主力賣買超-%s</title><table><tr><td colspan=10>最後更新日：2026/12/22 單位：張</td></tr>'
                '<TR><TD>買超券商</TD><TD>買進</TD><TD>賣出</TD><TD>買超</TD><TD>佔成交比重</TD><TD>賣超券商</TD><TD>買進</TD><TD>賣出</TD><TD>賣超</TD><TD>佔成交比重</TD></TR>%s'
                '<tr><td colspan=2>合計買超張數</td><td colspan=3>%s</td><td colspan=2>合計賣超張數</td><td colspan=3>%s</td></tr>'
                '<tr><td colspan=2>平均買超成本</td><td colspan=3>%.2f</td><td colspan=2>平均賣超成本</td><td colspan=3>%.2f</td></tr></table></html>'
                % (code, trs, c(9000 * k), c(8000 * k), px * .99, px * 1.01))
    raise RuntimeError("sim: 沒有對應的假資料 " + url)


if __name__ == "__main__":
    chips._get = fake
    import time
    chips.time.sleep = lambda s: None
    for ymd in sys.argv[1:]:
        chips.SOURCES.clear()
        sys.argv = ["chips.py", "--date", ymd]

        class D(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime.strptime(ymd + " 21:40", "%Y%m%d %H:%M").replace(tzinfo=tz)
        chips.dt.datetime = D
        chips.main()
        chips.dt.datetime = dt.datetime
