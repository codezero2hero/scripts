"""
Rebuilds dividends_buybacks_data.json from Yahoo Finance and SEC EDGAR.
You can do the same with:
python dividends_buybacks_charts_v3.py --data dividends_buybacks_data.json
but I considered a dedicated script for furture use, would be good.
The charts and the article read the snapshot, so you only need this if you want fresher numbers.
    pip install requests
    python fetch_data.py

Have fun!
"""
import calendar
import datetime as dt
import json
import os
import statistics
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(HERE, "dividends_buybacks_data.json")
START, END = dt.date(2016, 12, 16), dt.date(2026, 12, 18)

# Dow members on 16 Dec 2016. DuPont is out: merged into DowDuPont in 2017, then split three ways.
DOW_2016 = {
    "AAPL": "Apple", "AXP": "American Express", "BA": "Boeing", "CAT": "Caterpillar", "CSCO": "Cisco",
    "CVX": "Chevron", "DIS": "Disney", "GE": "General Electric", "GS": "Goldman Sachs", "HD": "Home Depot",
    "IBM": "IBM", "INTC": "Intel", "JNJ": "Johnson & Johnson", "JPM": "JPMorgan Chase", "KO": "Coca-Cola",
    "MCD": "McDonald's", "MMM": "3M", "MRK": "Merck", "MSFT": "Microsoft", "NKE": "Nike", "PFE": "Pfizer",
    "PG": "Procter & Gamble", "TRV": "Travelers", "UNH": "UnitedHealth", "RTX": "RTX", "V": "Visa",
    "VZ": "Verizon", "WMT": "Walmart", "XOM": "Exxon Mobil",
}
BUYBACK_SET = {
    "AAPL": ("Apple", 320193), "ORCL": ("Oracle", 1341439), "CSCO": ("Cisco", 858877), "ADBE": ("Adobe", 796343),
    "META": ("Meta", 1326801), "INTC": ("Intel", 50863), "MSFT": ("Microsoft", 789019), "NVDA": ("NVIDIA", 1045810),
}
TAGS = {
    "buybacks": ["PaymentsForRepurchaseOfCommonStock", "PaymentsForRepurchaseOfEquity"],
    "dividends": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
}


def get(url, ua):
    for _ in range(4):
        r = requests.get(url, headers={"User-Agent": ua}, timeout=25)
        if r.status_code == 200:
            time.sleep(0.25)
            return r.json()
        if r.status_code == 404:
            return None
        time.sleep(2)
    raise RuntimeError(f"{r.status_code} {url}")


def yahoo(t):
    ts = lambda d: calendar.timegm(d.timetuple())
    j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?period1={ts(dt.date(2015, 9, 1))}"
            f"&period2={ts(END + dt.timedelta(days=1))}&interval=1d&events=div%2Csplit", "Mozilla/5.0")
    res = j["chart"]["result"][0]
    q, adj = res["indicators"]["quote"][0], res["indicators"]["adjclose"][0]["adjclose"]
    day = lambda s: dt.datetime.fromtimestamp(s, dt.timezone.utc).date()
    ev = res.get("events", {})
    return dict(
        rows=[(day(s), q["open"][i], q["close"][i], adj[i]) for i, s in enumerate(res["timestamp"])
              if q["close"][i] is not None],
        divs=sorted((day(v["date"]), v["amount"]) for v in ev.get("dividends", {}).values()),
        splits=sorted((day(v["date"]), v["numerator"] / v["denominator"]) for v in ev.get("splits", {}).values()))


def facts(cik, tags, unit, lo, hi, forms):
    """{period end: (value, filed)} for facts covering lo..hi days. The latest filing wins."""
    out = {}
    for tag in tags:
        j = get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{tag}.json",
                "codezero2hero.com research script")
        for f in (j or {}).get("units", {}).get(unit, []):
            if f.get("form") not in forms or "start" not in f:
                continue
            s, e = dt.date.fromisoformat(f["start"]), dt.date.fromisoformat(f["end"])
            if lo <= (e - s).days <= hi and (e not in out or f["filed"] > out[e][1]):
                out[e] = (f["val"], f["filed"])
    return out


def main():
    px = {t: yahoo(t) for t in list(DOW_2016) + ["COST", "SPY", "VYM", "ORCL", "ADBE", "META", "NVDA"]}
    spy = {r[0]: r for r in px["SPY"]["rows"]}

    # every ex-dividend morning, and every ordinary morning as a control
    events, ordinary = [], []
    for t in list(DOW_2016) + ["COST"]:
        rows, ex = px[t]["rows"], dict(px[t]["divs"])
        for prev, cur in zip(rows, rows[1:]):
            d = cur[0]
            if not START < d <= END or d not in spy or prev[0] not in spy:
                continue
            mkt = spy[d][1] / spy[prev[0]][2] - 1
            if d in ex:
                events.append([t, d.isoformat(), ex[d], round(prev[2], 4), round(cur[1], 4), round(mkt * 100, 5)])
            else:
                ordinary.append((cur[1] / prev[2] - 1 - mkt) * 100)

    at = lambda t, d: [r for r in px[t]["rows"] if r[0] <= d][-1]
    returns = {}
    for t in list(DOW_2016) + ["COST", "SPY", "VYM"]:
        a, b, dv = at(t, START), at(t, END), px[t]["divs"]
        returns[t] = dict(p0=a[2], p1=b[2], a0=a[3], a1=b[3],
                          ttm=sum(x for d, x in dv if START.replace(year=2015) < d < START),
                          paid=sum(x for d, x in dv if START < d <= END), n=sum(START < d <= END for d, _ in dv))

    # weekly path of Verizon and the S&P 500 for the growth-of-$10,000 chart
    path = []
    vz, sp = px["VZ"]["rows"], {r[0]: r for r in px["SPY"]["rows"]}
    vz = [r for r in vz if START <= r[0] <= END]
    for i, r in enumerate(vz):
        if i % 5 == 0 or r is vz[-1]:
            s = sp[r[0]]
            path.append([r[0].isoformat()] + [round(x, 4) for x in (r[2], r[3], s[2], s[3])])

    edgar = {}
    for t, (_, cik) in BUYBACK_SET.items():
        sh = facts(cik, ["WeightedAverageNumberOfDilutedSharesOutstanding"], "shares", 350, 380, ("10-K", "10-K/A"))
        usd = {k: facts(cik, tg, "USD", 350, 380, ("10-K", "10-K/A")) for k, tg in TAGS.items()}
        last = max(sh)
        first = min(sh, key=lambda e: abs((last - e).days - 3652))
        yrs = {}
        for e in sorted(sh):
            if first <= e <= last:
                k = 1.0
                for d, ratio in px[t]["splits"]:  # XBRL share counts are as filed, so apply later splits
                    if d > dt.date.fromisoformat(sh[e][1]) and ratio >= 1.5 and abs(ratio - round(ratio)) < 1e-9:
                        k *= ratio
                yrs[e.isoformat()] = dict(shares=sh[e][0] * k, **{n: (usd[n].get(e) or (0,))[0] for n in TAGS})
        edgar[t] = yrs

    # year-to-date buybacks from 10-Qs and 10-Ks, for the companies that switched them off
    ytd = {}
    for t, cik in {"META": 1326801, "GOOGL": 1652044, "MSFT": 789019, "AAPL": 320193}.items():
        rows = []
        for tag in TAGS["buybacks"] + TAGS["dividends"]:
            j = get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{tag}.json",
                    "codezero2hero.com research script")
            for f in (j or {}).get("units", {}).get("USD", []):
                if f.get("end", "") >= "2024-12-31" and "start" in f:
                    rows.append([tag, f["start"], f["end"], f["val"], f["form"], f["filed"], f["accn"]])
        ytd[t] = rows

    intc = [r[2] for r in px["INTC"]["rows"] if dt.date(2018, 1, 1) <= r[0] <= dt.date(2020, 12, 31)]
    dps = lambda a, b: sum(x for d, x in px["AAPL"]["divs"] if a < d <= b)
    fy = [dt.date.fromisoformat(e) for e in edgar["AAPL"]]
    apple_dps = {b.isoformat(): round(dps(a, b), 5)
                 for a, b in zip([dt.date(2015, 9, 26)] + fy[:-1], fy)}
    json.dump(dict(start=START.isoformat(), end=END.isoformat(), events=events,
                   ordinary=dict(n=len(ordinary), mean=statistics.mean(ordinary),
                                 lower=sum(o < 0 for o in ordinary) / len(ordinary)),
                   returns=returns, path=path, edgar=edgar, ytd=ytd, apple_dps=apple_dps,
                   intel_close=dict(mean=statistics.mean(intc), low=min(intc), high=max(intc)),
                   costco=[[r[0].isoformat(), r[1], r[2]] for r in px["COST"]["rows"] if r[0] >= dt.date(2026, 11, 9)]),
              open(SNAPSHOT, "w"), separators=(",", ":"))
    print("wrote", SNAPSHOT, os.path.getsize(SNAPSHOT) // 1024, "KB")


if __name__ == "__main__":
    main()
