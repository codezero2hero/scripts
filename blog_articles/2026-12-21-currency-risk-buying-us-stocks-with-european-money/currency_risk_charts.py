"""
Python 3.10+. All observations are embedded. No broker login or network required.

    python currency_risk_charts.py split 17.45 13.34
    python currency_risk_charts.py numbers
    python currency_risk_charts.py check
    python -m pip install "Pillow>=10"
    python currency_risk_charts.py
    python currency_risk_charts.py charts --out ./charts

The default run prints the audit tables and writes four 1200 x 600 PNG/WebP pairs
beside this script in charts/. Only chart export needs Pillow, with WebP support.
Inter is preferred. Arial and DejaVu Sans work too. To choose another font, set
CZH_FONT and CZH_FONT_BOLD to the full paths of two TrueType font files.

Conventions
-----------
EUR/USD is USD per EUR. A positive euro move means the euro strengthened.
Internal returns are fractions (0.10 = 10%). The CLI, TER and SP500_TR use
percentages. Currency translation is multiplicative. A return difference in
percentage points and the ratio of terminal wealth answer different questions.

Sources
-------
IBKR snapshot from 21 Dec 2026: CSPX (USD) and IUSE (EUR), both London
listings, plus EUR/USD midpoints. The FX observation can be later than the
ETF close. The converted series is a valuation, not a series of Xetra fills.
CSPX and IUSE are distinct accumulating ETFs. No additional fees are deducted.
https://www.ishares.com/uk/individual/en/products/253743/ishares-core-s-p-500-ucits-etf-acc-fund
https://www.ishares.com/uk/individual/en/products/251903/IUSE
https://www.slickcharts.com/sp500/returns
https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A
https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.RON.EUR.SP00.A

Weekly bars are labelled by the Friday of their week, even in holiday weeks.
Year-end rows override the weekly proxy on coincident dates. The last bar is
a partial week. Each full-year history row pairs a US index calendar return
with ECB fixings, using 4 Jan as the first available observation for 1999.
Have fun!
"""

from __future__ import annotations

import argparse
import math
import os
import statistics
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Iterable, NamedTuple


class Quote(NamedTuple):
    day: date
    cspx: float       # USD per unhedged share
    iuse: float       # EUR per hedged share
    eurusd: float     # USD per EUR


# Monthly bars supply the two exact year-end prices between weekly observations.
BASE = Quote(date(2024, 12, 31), 628.78, 124.225, 1.035825)
YE25 = Quote(date(2025, 12, 31), 738.53, 142.80, 1.17405)
PRINCIPAL = 10_000

# IBKR weekly bars. Bar 0 is the week starting Monday 23 Dec 2024; bar 104 is the week of 21 Dec 2026.
WEEK0 = date(2024, 12, 23)
LAST_DAY = date(2026, 12, 21)

CSPX_W = [
    632.85, 628.55, 617.18, 637.14, 649.27, 648.42, 641.63, 649.37, 646.87, 625.03, 604.08, 596.81, 600.17, 594.6,
    551.02, 559.21, 562.73, 583.32, 603.43, 602.91, 631.18, 617.96, 627.77, 638.62, 641.13, 637.69, 659.0, 665.63,
    667.43, 671.98, 680.5, 665.16, 680.3, 689.11, 691.73, 689.51, 691.21, 703.79, 708.92, 708.06, 720.73, 708.94,
    706.93, 727.26, 731.75, 711.56, 722.91, 703.55, 732.07, 735.25, 729.9, 731.81, 740.23, 733.52, 744.8, 745.18,
    741.73, 743.28, 739.64, 735.53, 738.81, 737.84, 724.75, 714.33, 703.62, 688.84, 705.91, 734.02, 766.84, 767.47,
    779.81, 794.51, 799.13, 806.07, 816.52, 805.88, 800.54, 806.71, 794.13, 807.86, 813.67, 804.6, 801.86, 800.53,
    835.72, 838.69, 828.03, 836.87, 831.04, 827.49, 822.76, 832.84, 832.99, 841.26, 832.99, 826.43, 820.17, 802.21,
    813.41, 762.4, 786.42, 791.26, 769.57, 789.23, 792.91]

IUSE_W = [
    125.01, 124.0, 121.77, 125.66, 128.02, 127.8, 126.43, 127.92, 127.33, 123.11, 119.08, 117.63, 118.19, 117.16,
    108.58, 110.3, 111.09, 114.8, 118.465, 118.405, 124.12, 121.3, 123.18, 125.2, 125.64, 124.92, 128.94, 130.16,
    130.4, 131.23, 132.87, 129.99, 132.82, 134.265, 134.82, 134.19, 134.64, 136.94, 137.91, 137.66, 140.09, 137.66,
    137.34, 141.18, 142.02, 138.07, 140.21, 136.37, 141.88, 142.45, 141.28, 141.6, 143.14, 141.88, 144.02, 143.94,
    143.28, 143.52, 142.75, 141.91, 142.5, 142.28, 139.55, 137.49, 135.36, 132.32, 135.66, 140.82, 146.81, 147.01,
    149.26, 152.05, 152.94, 154.21, 156.13, 154.16, 152.97, 154.08, 151.56, 154.21, 155.36, 153.56, 153.04, 152.71,
    159.34, 159.72, 157.58, 157.52, 158.14, 157.44, 156.46, 158.54, 158.24, 159.92, 158.22, 156.97, 155.64, 152.1,
    154.23, 145.92, 148.7, 149.82, 145.54, 149.16, 149.93]

EURUSD_W = [
    1.042575, 1.0309, 1.02415, 1.027175, 1.049925, 1.03655, 1.032775, 1.049, 1.045975, 1.03775, 1.083325, 1.08795,
    1.081675, 1.082925, 1.095225, 1.13425, 1.139375, 1.136525, 1.12935, 1.1253, 1.11655, 1.1368, 1.13475, 1.139575,
    1.1547, 1.152325, 1.170975, 1.1775, 1.168875, 1.16225, 1.174225, 1.158525, 1.164, 1.1702, 1.171675, 1.168525,
    1.1716, 1.173525, 1.1749, 1.17035, 1.174225, 1.1618, 1.165375, 1.1629, 1.15365, 1.15675, 1.161975, 1.151475,
    1.1596, 1.1644, 1.174075, 1.170975, 1.17725, 1.172025, 1.1637, 1.159775, 1.18215, 1.184975, 1.181475, 1.186975,
    1.17845, 1.18115, 1.161875, 1.14165, 1.157225, 1.150875, 1.1518, 1.17245, 1.17645, 1.172175, 1.172025, 1.178575,
    1.162625, 1.160225, 1.165975, 1.152175, 1.15685, 1.1471, 1.138375, 1.143575, 1.141525, 1.14395, 1.136825,
    1.152475, 1.1559, 1.156925, 1.16795, 1.1586, 1.161425, 1.15985, 1.148525, 1.139175, 1.12555, 1.119975, 1.123725,
    1.1202, 1.1158, 1.115125, 1.10235, 1.096725, 1.093675, 1.08275, 1.0785, 1.066675, 1.069825]

# S&P 500 calendar-year total return in dollars, percent.
SP500_TR = {
    1999: 21.04, 2000: -9.10, 2001: -11.89, 2002: -22.10, 2003: 28.68, 2004: 10.88, 2005: 4.91, 2006: 15.79,
    2007: 5.49, 2008: -37.00, 2009: 26.46, 2010: 15.06, 2011: 2.11, 2012: 16.00, 2013: 32.39, 2014: 13.69,
    2015: 1.38, 2016: 11.96, 2017: 21.83, 2018: -4.38, 2019: 31.49, 2020: 18.40, 2021: 28.71, 2022: -18.11,
    2023: 26.29, 2024: 25.02, 2025: 17.88}
SP500_TR_2026_YTD = 7.87  # to the close of 18 Dec 2026

# ECB euro reference rate, dollars per euro, last fixing of the year.
ECB_FIRST = 1.1789  # 4 January 1999, the first reference rate published
ECB_YE = {
    1999: 1.0046, 2000: 0.9305, 2001: 0.8813, 2002: 1.0487, 2003: 1.2630, 2004: 1.3621, 2005: 1.1797, 2006: 1.3170,
    2007: 1.4721, 2008: 1.3917, 2009: 1.4406, 2010: 1.3362, 2011: 1.2939, 2012: 1.3194, 2013: 1.3791, 2014: 1.2141,
    2015: 1.0887, 2016: 1.0541, 2017: 1.1993, 2018: 1.1450, 2019: 1.1234, 2020: 1.2271, 2021: 1.1326, 2022: 1.0666,
    2023: 1.1050, 2024: 1.0389, 2025: 1.1750}
ECB_2026_LATEST = 1.0704  # 18 Dec 2026

# RON per EUR, on the same ECB dates as the USD quotes in the index example.
RON_YE = {2024: 4.9743, 2025: 5.0968}
TER = {"CSPX": 0.07, "IUSE": 0.20}
HISTORY_AS_OF = date(2026, 12, 18)
OUT = Path(__file__).resolve().parent / "charts"


def fx_effect(rate_start: float, rate_end: float) -> float:
    """Return on a fixed USD balance measured in EUR, ignoring interest."""
    if not all(math.isfinite(x) and x > 0 for x in (rate_start, rate_end)):
        raise ValueError("Both EUR/USD quotes must be finite and above zero.")
    # A euro buys S dollars, so each dollar is worth 1/S euros.
    return rate_start / rate_end - 1


def split(asset_return: float, rate_start: float, rate_end: float) -> tuple[float, float, float]:
    """Return the USD return, FX return and EUR return as fractions."""
    if not math.isfinite(asset_return) or asset_return < -1:
        raise ValueError("An unleveraged holding cannot lose more than 100%.")
    fx = fx_effect(rate_start, rate_end)
    # The currency move applies to the gain or loss as well as the principal.
    return asset_return, fx, (1 + asset_return) * (1 + fx) - 1


def fund_period(a: Quote, b: Quote) -> dict[str, float]:
    """Compare the two London ETFs over one period, with no external cash flows."""
    if b.day < a.day:
        raise ValueError("The closing date precedes the opening date.")
    usd, fx, eur = split(b.cspx / a.cspx - 1, a.eurusd, b.eurusd)
    hedged = b.iuse / a.iuse - 1
    return dict(usd=usd, fx=fx, eur=eur, hedged=hedged,
                euro_move=b.eurusd / a.eurusd - 1,
                # These are observed performance differences, not hedge invoices.
                hedge_gap=(1 + hedged) / (1 + usd) - 1,
                hedge_vs_eur=hedged - eur, hedge_vs_usd=hedged - usd)


def fund_rows() -> list[Quote]:
    """Align the three series without silently dropping an unmatched observation."""
    if WEEK0.weekday() != 0 or not BASE.day < YE25.day < LAST_DAY:
        raise ValueError("Check the weekly anchor and the three valuation dates.")
    if (LAST_DAY - WEEK0).days // 7 + 1 != len(CSPX_W):
        raise ValueError("Weekly prices and the last observation date disagree.")
    by_day = {}
    for i, (usd, eur, rate) in enumerate(zip(CSPX_W, IUSE_W, EURUSD_W, strict=True)):
        friday = WEEK0 + timedelta(weeks=i, days=4)
        day = min(friday, LAST_DAY)
        if BASE.day < day <= LAST_DAY:
            by_day[day] = Quote(day, usd, eur, rate)
    for row in (BASE, YE25):
        by_day[row.day] = row
    rows = sorted(by_day.values())
    if any(not math.isfinite(v) or v <= 0 for q in rows for v in q[1:]):
        raise ValueError("ETF prices and exchange rates must be positive and finite.")
    return rows


def periods(rows: list[Quote]):
    """All three bar groups share the same anchors as the weekly chart."""
    last = rows[-1]
    return [("2025", fund_period(BASE, YE25)),
            ("2026 to 21 Dec", fund_period(YE25, last)),
            ("Full period", fund_period(BASE, last))]


class Year(NamedTuple):
    year: int
    usd: float
    fx: float
    eur: float
    rate: float
    partial: bool = False


def history(*, include_partial: bool = False) -> list[Year]:
    """Default to completed years. Never annualise or pool the partial 2026 row."""
    years = sorted(SP500_TR)
    if years != list(range(1999, HISTORY_AS_OF.year)) or years != sorted(ECB_YE):
        raise ValueError("Index and FX history need matching, consecutive years.")
    result = []
    prev = ECB_FIRST
    for y in years:
        rate = ECB_YE[y]
        result.append(Year(y, *split(SP500_TR[y] / 100, prev, rate), rate))
        prev = rate
    if include_partial:
        ytd = split(SP500_TR_2026_YTD / 100, prev, ECB_2026_LATEST)
        result.append(Year(HISTORY_AS_OF.year, *ytd, ECB_2026_LATEST, True))
    return result


def compound(returns: Iterable[float]) -> float:
    """Compound sequential returns. This assumes reinvestment and no cash flows."""
    return math.prod(1 + r for r in returns) - 1


def annualised(total: float, years: int) -> float:
    """Geometric annual growth, not the arithmetic mean of yearly returns."""
    return (1 + total) ** (1 / years) - 1


class Window(NamedTuple):
    start: int          # first calendar year included
    end: int            # final calendar year included
    usd: float          # cumulative index return
    fx: float           # relative FX effect on ending wealth
    eur: float          # cumulative converted return


def index_period(start: int, end: int) -> Window:
    """Convert one lump sum at the previous year-end and value it at the end."""
    if start > end or start not in SP500_TR or end not in SP500_TR:
        raise ValueError("Choose consecutive calendar years from the index sample.")
    usd = compound(SP500_TR[y] / 100 for y in range(start, end + 1))
    first = ECB_FIRST if start == 1999 else ECB_YE[start - 1]
    return Window(start, end, *split(usd, first, ECB_YE[end]))


def rolling_decades() -> list[Window]:
    """17 overlapping observations with two true year-end FX quotes each.

    The January 1999 starting approximation is fine for the launch comparison.
    Exclude it here to keep every interval exactly ten Dec-to-Dec years long.
    """
    return [index_period(y - 9, y) for y in sorted(ECB_YE) if y - 10 in ECB_YE]


def ron_return() -> float:
    """Use one ECB snapshot per date. RON per EUR multiplies a EUR balance."""
    eur = index_period(2025, 2025).eur
    return (1 + eur) * RON_YE[2025] / RON_YE[2024] - 1


def switch_example(last: Quote) -> tuple[float, float]:
    """Value the original units before changing funds. No fresh EUR 10,000 deposit."""
    first = fund_period(BASE, YE25)
    following = fund_period(YE25, last)
    balance = PRINCIPAL * (1 + first["eur"])
    return balance * (1 + following["hedged"]), balance * (1 + following["eur"])


def pct(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}%}".replace("-", "−")


def tick_label(value: int) -> str:
    """Axis ticks use the same minus sign as the value labels."""
    return f"{value}%".replace("-", "−")


def print_numbers() -> None:
    """Make it easy to audit the text, tables and chart labels without plotting."""
    rows = fund_rows()
    print("IBKR | Fund prices and FX midpoints | 31 Dec 2024 to 21 Dec 2026")
    for label, p in periods(rows):
        print(f"\n{label}: USD {p['usd']:+.2%}, EUR/USD {p['euro_move']:+.2%}, "
              f"FX {p['fx']:+.2%}, EUR {p['eur']:+.2%}, hedged EUR {p['hedged']:+.2%}")
        print(f"  Simple sum {p['usd'] + p['fx']:+.2%}, interaction {100*p['usd']*p['fx']:+.2f} pp")
        print(f"  IUSE minus EUR {100*p['hedge_vs_eur']:+.2f} pp, "
              f"IUSE minus USD {100*p['hedge_vs_usd']:+.2f} pp, relative gap {p['hedge_gap']:+.2%}")
    shares = PRINCIPAL * BASE.eurusd / BASE.cspx
    print(f"\nEUR {PRINCIPAL:,} buys {shares:.7f} CSPX shares, assuming fractional units.")
    for q in (BASE, YE25, rows[-1]):
        usd = shares * q.cspx
        hedged = PRINCIPAL * q.iuse / BASE.iuse
        print(f"{q.day} | CSPX {q.cspx:.2f} | IUSE {q.iuse:.3f} | EUR/USD {q.eurusd:.6f} "
              f"| USD {usd:,.2f} | EUR {usd/q.eurusd:,.2f} | hedged EUR {hedged:,.2f} "
              f"| hedged lead EUR {hedged-usd/q.eurusd:+,.2f}")
    p25 = fund_period(BASE, YE25)
    print(f"FX on the original amount: EUR {PRINCIPAL*p25['fx']:+,.2f}, "
          f"FX on the gain: EUR {PRINCIPAL*p25['usd']*p25['fx']:+,.2f}.")
    # A hypothetical switch at the two London closes, ignoring spread and taxes.
    switched, stayed = switch_example(rows[-1])
    print(f"CSPX then IUSE: EUR {switched:,.2f}, CSPX throughout: EUR {stayed:,.2f}, "
          f"difference EUR {switched-stayed:+,.2f}.")
    print(f"2025 at unchanged FX: EUR {PRINCIPAL*(1+p25['usd']):,.2f}. "
          f"FX difference: EUR {PRINCIPAL*(p25['eur']-p25['usd']):+,.2f}.")
    print(f"TER difference: {TER['IUSE']-TER['CSPX']:.2f} pp per year.")
    spring = [q for q in rows if q.day < date(2025, 7, 1)]
    for key in ("usd", "eur"):
        low = min(spring, key=lambda q: fund_period(BASE, q)[key])
        p = fund_period(BASE, low)
        print(f"Spring weekly low in {key.upper()} on {low.day}: USD {p['usd']:+.2%}, EUR {p['eur']:+.2%}")
    print("Highest sampled EUR/USD:", max(rows, key=lambda q: q.eurusd))

    full = history()
    print("\nIndex total return and ECB reference rates | no fund expenses")
    print("Year     EUR/USD       USD        FX       EUR    EUR minus USD")
    for h in history(include_partial=True):
        print(f"{h.year}     {h.rate:.4f}  {h.usd:+9.2%} {h.fx:+9.2%} {h.eur:+9.2%} "
              f"{100*(h.eur-h.usd):+10.2f} pp" + ("  to 18 Dec, excluded below" if h.partial else ""))
    usd, fx, eur = ([getattr(h, key) for h in full] for key in ("usd", "fx", "eur"))
    for name, series in (("USD", usd), ("FX", fx), ("EUR", eur)):
        total = compound(series)
        print(f"{name}: {1+total:.5f}x, CAGR {annualised(total,len(series)):.3%}, "
              f"sample standard deviation {statistics.stdev(series):.2%}")
    print(f"Mean absolute FX move {statistics.mean(map(abs, fx)):.2%}, "
          f"stock/FX correlation {statistics.correlation(usd,fx):+.2f}.")
    print("Years with absolute FX effect above 10%:", [h.year for h in full if abs(h.fx) > 0.10])
    print("USD down years:", [h.year for h in full if h.usd < 0],
          "| FX helped in", sum(h.fx > 0 and h.usd < 0 for h in full))
    print(f"2025 index in lei {ron_return():+.2%}. EUR/RON {RON_YE[2024]} to {RON_YE[2025]}.")
    print("\nSelected periods followed by rolling ten-year windows. All returns cumulative.")
    for w in [index_period(2002, 2007), index_period(2008, 2016), *rolling_decades()]:
        print(f"{w.start}-{w.end}: USD {w.usd:+.2%}, FX {w.fx:+.2%}, EUR {w.eur:+.2%} "
              f"| {PRINCIPAL*(1+w.eur):,.2f} EUR from {PRINCIPAL:,}")


def check() -> None:
    """Regression checks for this article. Update the benchmarks if replacing the data."""
    def close(value, expected, tolerance=1e-10):
        if not math.isclose(value, expected, rel_tol=0, abs_tol=tolerance):
            raise ValueError(f"Audit mismatch: {value!r} versus {expected!r}")

    rows = fund_rows()
    if rows[0] != BASE or rows.count(YE25) != 1 or rows[-1].day != LAST_DAY:
        raise ValueError("A fund valuation date is missing or repeated.")
    for row in rows:
        # Calculate the euro value independently from the per-unit euro prices.
        direct = (row.cspx / row.eurusd) / (BASE.cspx / BASE.eurusd) - 1
        close(fund_period(BASE, row)["eur"], direct)
    p, q, total = [v for _, v in periods(rows)]
    for key in ("usd", "eur", "fx", "hedged", "hedge_gap", "euro_move"):
        close(compound([p[key], q[key]]), total[key])
    for value, expected in ((p["eur"], 10362.61), (p["hedged"], 11495.27),
                            (total["eur"], 12209.53), (total["hedged"], 12069.23)):
        close(PRINCIPAL * (1 + value), expected, 0.005)
    close(split(0.10, 1.0, 1.1)[2], 0)
    close(split(-1.0, 1.1, 0.8)[2], -1)
    full = history()
    windows = rolling_decades()
    if len(full) != 27 or len(windows) != 17 or any(h.partial for h in full):
        raise ValueError("Check the sample boundaries.")
    close(compound(h.fx for h in full), ECB_FIRST / ECB_YE[2025] - 1)
    for w in windows:
        close(w.eur, compound(h.eur for h in full if w.start <= h.year <= w.end))
    close(index_period(2002, 2011).eur, -0.09195, 0.00001)
    switched, stayed = switch_example(rows[-1])
    close(switched, 10880.02, 0.005)
    close(stayed - switched, 1329.51, 0.005)
    close(ron_return(), 0.06792714, 1e-8)


# Rendering uses Pillow only. All positions are in final pixels and supersampled
# together, so labels, lines and markers scale by the same amount.
W, H, SCALE = 1200, 600, 3
BG, INK, SOFT = "#101D32", "#F8F9FC", "#B6C7DC"
BLUE, AMBER, SLATE = "#66BFF6", "#FFB652", "#D1D8E6"
GRID, RULE, FAINT = "#293B52", "#667D98", "#95ABC4"
SOURCE = "Interactive Brokers  /  London ETF prices and EUR/USD midpoints  /  31 Dec 2024 to 21 Dec 2026"


@lru_cache(maxsize=None)
def font(size: int, bold: bool):
    """Use a matched pair of local fonts. No network downloads at render time."""
    from PIL import ImageFont

    pair = "Bold" if bold else "Regular"
    custom = os.getenv("CZH_FONT_BOLD" if bold else "CZH_FONT")
    candidates = [
        custom,
        Path.home() / "Library" / "Fonts" / f"Inter_18pt-{pair}.ttf",
        f"Inter-{pair}.ttf",
        "Arial Bold.ttf" if bold else "Arial.ttf",
        "arialbd.ttf" if bold else "arial.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for candidate in filter(None, candidates):
        try:
            return ImageFont.truetype(str(candidate), size * SCALE)
        except OSError:
            continue
    raise RuntimeError("Install Inter, Arial or DejaVu Sans, or set CZH_FONT and CZH_FONT_BOLD.")


class Chart:
    """Small shared drawing helpers for the four fixed-size blog figures."""

    def __init__(self, number, title, subtitle, source):
        from PIL import Image, ImageDraw

        self.image = Image.new("RGB", (W * SCALE, H * SCALE), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.rect(0, 0, W, 5, AMBER)
        self.text(44, 44, title, 30, INK, bold=True, width=1112)
        self.text(44, 82, subtitle, 17, SOFT, width=1112)
        self.line([(44, 551), (1156, 551)], GRID)
        self.text(44, 574, source, 13, FAINT, width=910)
        self.text(1156, 574, f"codezero2hero.com   /   {number:02d}", 13, SOFT, "rm", True)

    def text(self, x, y, value, size=15, color=INK, anchor="lm", bold=False, width=None):
        # Bound longer labels on systems where the fallback typeface is wider.
        face = font(size, bold)
        while width and face.getlength(value) > width * SCALE and size > 10:
            size -= 1
            face = font(size, bold)
        self.draw.text((x*SCALE, y*SCALE), value, font=face, fill=color, anchor=anchor)

    def line(self, points, color=GRID, width=1):
        self.draw.line([(round(x*SCALE), round(y*SCALE)) for x, y in points],
                       fill=color, width=round(width*SCALE), joint="curve")

    def rect(self, left, top, right, bottom, color):
        self.draw.rectangle(tuple(round(i*SCALE) for i in (left, top, right, bottom)), fill=color)

    def dot(self, x, y, color, radius=5):
        self.draw.ellipse(tuple(round(i*SCALE) for i in (x-radius, y-radius, x+radius, y+radius)),
                          fill=color, outline=BG, width=SCALE)

    def key(self, x, y, color, label):
        self.dot(x, y, color, 6)
        self.text(x+13, y, label, 15, SOFT)

    def save(self, out, stem):
        """One raster supplies both formats. Keep labels sharp and the canvas exact."""
        from PIL import Image

        result = self.image.resize((W, H), Image.Resampling.LANCZOS)
        for extension, options in (("png", {"optimize": True}),
                                   ("webp", {"quality": 94, "method": 6})):
            path = out / f"{stem}.{extension}"
            result.save(path, **options)
            with Image.open(path) as test:
                test.load()
                if test.size != (W, H):
                    raise RuntimeError(f"Incorrect export dimensions for {path}")
            print(f"Saved {path}")


def axis(lo, hi, start, end):
    """Linear data-to-pixel mapping. Reverse the pixel endpoints for vertical axes."""
    if hi <= lo:
        raise ValueError("An axis needs a positive data range.")
    return lambda v: start + (v - lo) * (end - start) / (hi - lo)


def chart_two_years(out: Path) -> None:
    """The lower strip uses a separate scale but the same date mapping."""
    rows = fund_rows()
    values = [fund_period(BASE, q) for q in rows]
    c = Chart(1, "The same ETF in dollars and euros",
              "CSPX in two currencies, alongside the separate hedged ETF, IUSE. All three start at 100.", SOURCE)
    left, right = 87, 957
    x = axis(0, (LAST_DAY - BASE.day).days, left, right)
    xs = [x((q.day - BASE.day).days) for q in rows]
    y = axis(78, 136, 390, 115)
    for level in range(80, 131, 10):
        c.line([(left, y(level)), (right, y(level))], RULE if level == 100 else GRID)
        c.text(left-14, y(level), str(level), 14, SOFT, "rm")
    split_x = xs[rows.index(YE25)]
    for pos in range(116, 491, 8):
        c.line([(split_x, pos), (split_x, pos+3)], RULE)
    for day, label in [(BASE.day, "Dec 2024"), (date(2025, 6, 30), "Jun 2025"), (YE25.day, "Dec 2025"),
                       (date(2026, 6, 30), "Jun 2026"), (LAST_DAY, "Dec 2026")]:
        c.text(x((day-BASE.day).days), 521, label, 14, SOFT, "mm")
    # Keep endpoints legible even when the final EUR returns are very similar.
    series = [("usd", BLUE, "CSPX · USD"), ("eur", AMBER, "CSPX · EUR"),
              ("hedged", SLATE, "IUSE · EUR hedged")]
    endpoints = []
    for key, color, name in series:
        ys = [y(100 * (1 + p[key])) for p in values]
        c.line(list(zip(xs, ys)), color, 2 if key == "hedged" else 3)
        endpoints.append((ys[-1], color, name, values[-1][key]))
    for i, (pos, color, label, value) in enumerate(sorted(endpoints)):
        label_y = 132 + 67 * i
        c.line([(right, pos), (right+9, pos), (right+31, label_y), (right+38, label_y)], color, 1.3)
        c.dot(right, pos, color, 3.5)
        c.text(1005, label_y-6, pct(value), 22, color, bold=True)
        c.text(1005, label_y+16, label, 14, SOFT, width=158)
    low = min((i for i, q in enumerate(rows) if q.day < YE25.day), key=lambda i: values[i]["eur"])
    y_low = y((1+values[low]["eur"]) * 100)
    c.dot(xs[low], y_low, AMBER)
    c.line([(xs[low]+6, y_low), (xs[low]+35, y_low)], AMBER)
    c.text(xs[low]+43, y_low, f"{rows[low].day:%d %b %Y}    {pct(values[low]['eur'])} in euros", 14, AMBER, bold=True)
    fx_y = axis(1.0, 1.21, 493, 429)
    c.line([(left, 399), (right, 399)], GRID)
    c.line([(px, fx_y(q.eurusd)) for px, q in zip(xs, rows)], SOFT, 2)
    for idx in (0, max(range(len(rows)), key=lambda j: rows[j].eurusd), len(rows)-1):
        q = rows[idx]
        c.dot(xs[idx], fx_y(q.eurusd), SOFT, 4)
        c.text(xs[idx], fx_y(q.eurusd)-16, f"{q.eurusd:.2f}", 14, INK, "mm", True)
    c.text(1005, 446, "EUR/USD", 17, INK, bold=True)
    c.text(1005, 470, "Dollars per euro", 14, SOFT)
    c.save(out, "01_two_years")


def chart_scorecard(out: Path) -> None:
    """Compare percentage returns. The lower captions compare only the EUR choices."""
    c = Chart(2, "Did the hedge leave me with more euros?",
              "The blue bars give the dollar return for context. Compare the amber and grey bars for the euro result.", SOURCE)
    kinds = [("usd", BLUE, "CSPX in dollars"), ("eur", AMBER, "CSPX in euros"),
             ("hedged", SLATE, "IUSE in euros, hedged")]
    for x, (_, color, label) in zip((91, 312, 532), kinds):
        c.key(x, 123, color, label)
    groups = periods(fund_rows())
    vals = [p[k] for _, p in groups for k, _, _ in kinds]
    bottom = min(0, math.floor(10*min(vals)) / 10)
    top = math.ceil(10*max(vals)) / 10
    y = axis(bottom, top, 437, 162)
    for tick in range(round(10*bottom), round(10*top)+1):
        yy = y(tick/10)
        c.text(72, yy, tick_label(10*tick), 14, SOFT, "rm")
        c.line([(88, yy), (1154, yy)], GRID if tick else RULE)
    for col, (label, p) in enumerate(groups):
        center = 260 + 356*col
        for offset, (key, color, _) in zip((-88, 0, 88), kinds):
            x = center + offset
            yy = y(p[key])
            c.rect(x-37, min(yy, y(0)), x+37, max(yy, y(0)), color)
            number_y = yy + (-17 if p[key] >= 0 else 17)
            c.rect(x-37, number_y-11, x+37, number_y+11, BG)
            c.text(x, number_y, pct(p[key]), 16, INK, "mm", True, width=86)
        c.text(center, 480, label, 18, INK, "mm", True)
        diff = 100 * p["hedge_vs_eur"]
        gap = f"{diff:+.2f} pp".replace("-", "−")
        c.text(center, 511, f"Hedged minus unhedged   {gap}", 14, SOFT, "mm", width=332)
    c.save(out, "02_hedge_scorecard")


def chart_fx_by_year(out: Path) -> None:
    """Show FX alone, not the percentage-point difference in stock returns."""
    years = history()
    c = Chart(3, "What happened to the dollar in euro terms?",
              "Annual change in the euro value of a fixed dollar balance, with no interest or stock returns.",
              "ECB reference rates  /  First observation on 4 Jan 1999, then the last fixing of each year through 2025")
    c.key(88, 125, BLUE, "Dollar strengthened")
    c.key(324, 125, AMBER, "Dollar weakened")
    y = axis(-.20, .20, 473, 164)
    for tick in (-20, -10, 0, 10, 20):
        yy = y(tick / 100)
        c.line([(88, yy), (1156, yy)], RULE if tick == 0 else GRID)
        c.text(74, yy, tick_label(tick), 14, SOFT, "rm")
    step = (1156 - 88) / len(years)
    for i, row in enumerate(years):
        x = 88 + (i+.5) * step
        positive = row.fx >= 0
        yy = y(row.fx)
        color = BLUE if positive else AMBER
        c.rect(x-13, min(yy, y(0)), x+13, max(yy, y(0)), color)
        c.text(x, yy+(-14 if positive else 14), pct(row.fx).removesuffix("%"),
               12, INK, "mm", width=37)
        c.text(x, 497, f"’{row.year % 100:02d}", 13, SOFT, "mm")
    c.text(88, 529, f"EUR/USD    {ECB_FIRST:.4f} in January 1999     /     {years[-1].rate:.4f} at the end of 2025",
           14, SOFT)
    c.save(out, "03_fx_by_year")


def chart_decades(out: Path) -> None:
    """Each horizontal pair compares CAGRs for a single overlapping decade."""
    decades = rolling_decades()
    c = Chart(4, "Ten years can still end in a loss in euros",
              "S&P 500 annualised total returns for each ten-year holding period. Each row moves the start date forward one year.",
              "S&P 500 total returns via Slickcharts and ECB rates  /  Year-end to year-end  /  Overlapping periods")
    x = axis(-.05, .20, 237, 904)
    top, step = 152, 22.8
    c.text(44, 120, "Years held", 14, SOFT, bold=True)
    c.text(1028, 120, "USD", 14, BLUE, "rm", True)
    c.text(1154, 120, "EUR", 14, AMBER, "rm", True)
    for tick in range(-5, 21, 5):
        px = x(tick/100)
        c.text(px, 120, tick_label(tick), 14, SOFT, "mm")
        c.line([(px, 136), (px, 532)], GRID if tick else RULE)
    for i, w in enumerate(decades):
        yy = top + i * step
        usd, eur = annualised(w.usd, 10), annualised(w.eur, 10)
        # Emphasise the two periods when the sign changes after translation.
        flip = usd * eur < 0
        if flip:
            c.rect(31, yy-9, 35, yy+9, AMBER)
        c.text(44, yy, f"{w.start} to {w.end}", 15, INK if flip else SOFT, bold=flip)
        c.line([(x(usd), yy), (x(eur), yy)], SOFT, 2)
        c.dot(x(usd), yy, BLUE, 6)
        c.dot(x(eur), yy, AMBER, 6)
        c.text(1028, yy, pct(usd, 2), 15, BLUE, "rm", flip)
        c.text(1154, yy, pct(eur, 2), 15, AMBER, "rm", flip)
    c.save(out, "04_rolling_decades")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Reproduce the CodeZero2Hero currency-risk examples.")
    commands = parser.add_subparsers(dest="action")
    calc = commands.add_parser("split", help="convert a USD return to a EUR return")
    calc.add_argument("usd_pct", type=float, help="USD return in percent, e.g. 17.45")
    calc.add_argument("euro_pct", type=float, help="change in EUR/USD in percent, e.g. 13.34")
    commands.add_parser("numbers", help="print calculations without drawing charts")
    commands.add_parser("check", help="check the article's fixed reference values")
    charts = commands.add_parser("charts", help="write PNG and WebP files only")
    charts.add_argument("--out", default=OUT, type=Path, help="destination directory")
    args = parser.parse_args(argv)
    if args.action == "split":
        # Normalise the first quote to 1. Only the ratio of the two rates matters.
        if not math.isfinite(args.euro_pct) or args.euro_pct <= -100:
            parser.error("The EUR/USD move must be finite and greater than -100%.")
        try:
            usd, fx, eur = split(args.usd_pct/100, 1, 1 + args.euro_pct/100)
        except ValueError as exc:
            parser.error(str(exc))
        print(f"USD {usd:+.2%} | EUR/USD {args.euro_pct:+.2f}% | FX {fx:+.2%} | EUR {eur:+.2%}")
        return
    if args.action == "check":
        check()
        print("All currency and return checks passed.")
        return
    if args.action in (None, "numbers"):
        print_numbers()
    if args.action in (None, "charts"):
        try:
            from PIL import features
        except ImportError:
            parser.error('For charts install Pillow with: python -m pip install "Pillow>=10"')
        if not features.check("webp"):
            parser.error("Pillow needs WebP support to export both formats.")
        out = getattr(args, "out", OUT).expanduser()
        out.mkdir(exist_ok=True, parents=True)
        for chart in (chart_two_years, chart_scorecard, chart_fx_by_year, chart_decades):
            chart(out)


if __name__ == "__main__":
    main()
