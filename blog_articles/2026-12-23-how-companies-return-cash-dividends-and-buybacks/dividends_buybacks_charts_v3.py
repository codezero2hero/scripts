"""
Python 3.10+ and Pillow. No network, browser or API key required.
    python dividends_buybacks_charts_v3.py numbers
    python dividends_buybacks_charts_v3.py
    python dividends_buybacks_charts_v3.py --data dividends_buybacks_data.json

Keep dividends_buybacks_data.json next to this file or use --data PATH.
The default run calculates the study and exports nine PNG/WebP pairs.
Use --out DIR to change the destination. Numbers mode needs no Pillow.
The JSON supplies historical prices, distributions, control aggregates
and EDGAR observations. Supplemental filing data is documented below.

Original JSON contract (amounts in dollars and shares unless noted):
    events: [ticker, date, dividend, prior close, open, SPY gap in percent]
    ordinary: n, mean (percent), lower (fraction)
    returns[ticker]: p0, p1, a0, a1 (adjusted), ttm (dividends), paid (VZ)
    path: [date, VZ close, VZ adjusted, SPY close, SPY adjusted]
    edgar[ticker][fiscal end]: buybacks, dividends, sbc, shares (split-adjusted)
    apple_dps[fiscal end]: annual dividend per split-adjusted share

Source links and dates are in the companion article. The historical snapshot
ends 18 Dec 2026. Do not mix in later observations without updating the text.
"""

import argparse
import json
import math
import statistics as st
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H = 1200, 600
SCALE = 2  # Draw type and diagonal lines at double size, then downsample once.
AMBER, BLUE, TEAL, ROSE = "#FFB454", "#69B9FF", "#54DDC0", "#FF8995"
INK, LIGHT, MUTED, GRID = "#F5F8FF", "#C6D4E7", "#9CAFC9", "#2B405B"
DARK, PANEL = "#0C172A", "#142741"

DOW = {
    "AAPL": "Apple", "AXP": "American Express", "BA": "Boeing", "CAT": "Caterpillar", "CSCO": "Cisco",
    "CVX": "Chevron", "DIS": "Disney", "GE": "General Electric", "GS": "Goldman Sachs", "HD": "Home Depot",
    "IBM": "IBM", "INTC": "Intel", "JNJ": "Johnson & Johnson", "JPM": "JPMorgan Chase", "KO": "Coca-Cola",
    "MCD": "McDonald's", "MMM": "3M", "MRK": "Merck", "MSFT": "Microsoft", "NKE": "Nike", "PFE": "Pfizer",
    "PG": "Procter & Gamble", "TRV": "Travelers", "UNH": "UnitedHealth", "RTX": "RTX", "V": "Visa",
    "VZ": "Verizon", "WMT": "Walmart", "XOM": "Exxon Mobil",
}
TECH = {"AAPL": "Apple", "ORCL": "Oracle", "CSCO": "Cisco", "ADBE": "Adobe", "META": "Meta", "INTC": "Intel",
        "MSFT": "Microsoft", "NVDA": "NVIDIA"}

# Cash flow statements in the 10-Qs for the quarter ended 30 Sep 2026, $ billions, first nine months of the year.
# Meta: accession 0001628280-26-066773. Alphabet: 0001652044-26-000084 (2026 dividends include $0.2bn on preferred).
NINE_MONTHS = {
    "Meta": dict(Buybacks=(26.248, 0.0), Dividends=(3.986, 4.060), Capex=(48.308, 83.055)),
    "Alphabet": dict(Buybacks=(39.810, 0.0), Dividends=(7.513, 8.167), Capex=(63.596, 131.953)),
}

# Each interval includes its lower bound. Keep the final interval open-ended.
# The two means are percentages of the previous close, not dollars.
LIMITS = (0, 0.4, 0.7, 1.0, 1.5, math.inf)
# Regression checks for this specific sample. The values used to draw
# the plots are always recomputed from the JSON, never from this table.
EXPECTED_GROUPS = [(320, .24, -.13), (427, .57, -.49), (257, .82, -.84),
                   (103, 1.18, -1.25), (34, 1.84, -1.66)]

# Verizon investor relations, payments during calendar years 2017 through
# 2026. Integers preserve quarter-cent amounts until after all 40 are added.
VZ_UNITS = [5775] * 3 + [v for v in range(5900, 6776, 125) for _ in range(4)]
VZ_UNITS += [6900] * 2 + [7075] * 3
VZ_PAID = sum(VZ_UNITS) / 10_000

# Apple 2017 and 2026 balance sheets, adjusted for the 2020 split.
# Actual period-end shares (thousands) belong in an ownership calculation.
OUTSTANDING_K = (5_336_166 * 4, 14_532_259)
# Meta 2025 statement of equity, millions of shares. Withholding settles
# employee taxes. It is separate from purchases under the buyback program.
META_FLOW = (("Start of year", 2534), ("Issued", 63), ("Withheld for tax", -27),
             ("Repurchased", -40))
META_END = 2530


def repurchase(price):
    """Return shares retired, remaining stake and value of ten unsold shares."""
    if not math.isfinite(price) or price <= 100 / 90:
        raise ValueError("The company must buy fewer than the other 90 shares.")
    retired = 100 / price
    fraction = 10 / (100 - retired)
    # Cash leaves equity once. Repricing the whole firm at the trade price
    # would erase the distinction between estimated value and market price.
    return retired, fraction, 900 * fraction


def after_withholding(rate):
    """Compound the reinvestable dividend only. Ignore final sale and local tax."""
    if not 0 <= rate <= 1:
        raise ValueError("Use a withholding fraction between 0 and 1.")
    return 10_000 * (1 + .05 + .03 * (1 - rate)) ** 20


def supplementary_numbers(data):
    """Report the worked examples and bring the cash and share counts back together."""
    if len(VZ_UNITS) != 40 or sum(v for _, v in META_FLOW) != META_END:
        raise ValueError("Check dividend history or the share reconciliation.")
    event = next((e for e in data["events"] if e[:2] == ["COST", "2026-11-24"]), None)
    if event is None:
        raise ValueError("Missing Costco special dividend on 2026-11-24")
    _, _, div, prev, opening, market = event
    close = next((r[2] for r in data["costco"] if r[0] == data["end"]), None)
    if close is None:
        raise ValueError("Missing final Costco close")
    print(f"COST move net of SPY: ${opening - prev*(1 + market/100):+.2f}")
    print(f"COST including dividend: at open ${opening+div-prev:+.2f}, at end ${close+div-prev:+.2f}")
    vz = data["returns"]["VZ"]
    # The vendor rounds some payments to three decimals. Use Verizon's
    # published four-decimal payments for the cash-held comparison only.
    print(f"VZ dividends per share: issuer ${VZ_PAID:.3f}, vendor ${vz['paid']:.3f}")
    print(f"VZ price alone: ${10000*vz['p1']/vz['p0']:,.0f}")
    print(f"VZ with cash kept: ${10000*(vz['p1']+VZ_PAID)/vz['p0']:,.0f}")
    print(f"VZ approximate CAGR: {(vz['a1']/vz['a0'])**.1-1:.2%}")
    print(f"Apple stake change: {OUTSTANDING_K[0]/OUTSTANDING_K[1]-1:+.2%}")
    for values, name, _ in apple_series(data):
        print(f"  {name}: {values[-1]/values[0]-1:+.2%}")
    intel = data["edgar"]["INTC"]
    spent = sum(row["buybacks"] for day, row in intel.items() if 2018 <= int(day[:4]) <= 2020)
    print(f"Intel buybacks FY2018-20: ${spent/1e9:.1f}bn")
    print(f"Meta shares: {META_FLOW[0][1]}m to {META_END}m")
    for item in ("Buybacks", "Dividends", "Capex"):
        print(item, [round(sum(d[item][i] for d in NINE_MONTHS.values()), 3) for i in (0, 1)], "$bn")
    for price in (8, 10, 12.50):
        retired, stake, value = repurchase(price)
        print(f"At ${price:.2f}: {retired:g} retired, {stake:.2%} held, value ${value:.2f}")
    for rate in (0, .10, .15, .30):
        print(f"{rate:.0%} withheld: ${after_withholding(rate):,.0f}")


def apple_series(data):
    """Use matching fiscal dates, with the same split basis for every year."""
    facts = data["edgar"]["AAPL"]
    ends = sorted(facts)[-11:]
    return [([data["apple_dps"][d] for d in ends], "Dividend per share", AMBER),
            ([facts[d]["dividends"] for d in ends], "Cash dividends paid", BLUE),
            ([facts[d]["shares"] for d in ends], "Diluted average shares", TEAL)]


# The original script required Chrome for static exports. These drawing
# helpers keep the same navy palette and pixel coordinates with Pillow alone.
@lru_cache(maxsize=None)
def font(size, bold):
    """Try common Windows, macOS and Linux faces, then Pillow's bundled font."""
    from PIL import ImageFont
    names = (("Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")
             if bold else ("Arial.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"))
    for name in names:
        try:
            return ImageFont.truetype(name, size * SCALE)
        except OSError:
            continue
    return ImageFont.load_default(size=size * SCALE)


class Chart:
    """All coordinates are in final pixels and measured from the top left."""

    def __init__(self, title, sub, source):
        from PIL import Image, ImageDraw
        self.img = Image.new("RGB", (W * SCALE, H * SCALE), DARK)
        self.draw = ImageDraw.Draw(self.img)
        self.line(48, 23, 103, 23, TEAL, 4)
        self.text(48, 60, title, 32, INK, True, limit=1104)
        self.text(48, 100, sub, 18, LIGHT, limit=1104)
        self.line(48, 548, 1152, 548)
        self.text(48, 573, source, 14, MUTED, limit=920)
        self.text(1152, 573, "codezero2hero.com", 15, INK, True, "r")

    def text(self, x, y, msg, size=17, color=LIGHT, bold=False, align="l", limit=None):
        # Allow for differences in font metrics across operating systems.
        face = font(size, bold)
        while limit and self.draw.textlength(msg, font=face) > limit * SCALE and size > 10:
            size -= 1
            face = font(size, bold)
        self.draw.text((x * SCALE, y * SCALE), msg, font=face, fill=color, anchor=align + "m")

    def line(self, x, y, end_x, end_y, color=GRID, width=1):
        self.draw.line([v * SCALE for v in (x, y, end_x, end_y)], color, width * SCALE)

    def box(self, x, y, width, height, color=PANEL, radius=4):
        coords = [v * SCALE for v in (x, y, x + width, y + height)]
        self.draw.rounded_rectangle(coords, radius * SCALE, fill=color)

    def dot(self, x, y, color, radius=5):
        self.draw.ellipse([v * SCALE for v in (x-radius, y-radius, x+radius, y+radius)], color)

    def save(self, out, stem):
        from PIL import Image
        out.mkdir(exist_ok=True, parents=True)
        img = self.img.resize((W, H), Image.Resampling.LANCZOS)
        img.save(out / (stem + ".png"), optimize=True)
        img.save(out / (stem + ".webp"), quality=94, method=6)
        print(f"Saved {stem} in {out}")


def two_doors(out):
    c = Chart("What happens to my $100?", "I own the ten bright squares. The company has $100 to distribute.",
              "Illustrative example. The company buys at fair value, with no taxes or fees.")
    panels = [("Before", "100 shares at $10", "$100 in shares", "10.0%", BLUE),
              ("Dividend", "100 shares at $9", "$90 in shares + $10 cash", "10.0%", AMBER),
              ("Buyback", "90 shares at $10", "$100 in shares", "11.1%", TEAL)]
    for i, (head, count, value, stake, col) in enumerate(panels):
        x = 225 + i * 375
        c.text(x, 156, head, 23, col, True, "m")
        c.text(x, 188, count, 17, LIGHT, False, "m")
        for row in range(10):
            for k in range(10):
                # The faded last column shows shares the company retired.
                fill = col if k == 0 else "#305072"
                if i == 2 and k == 9:
                    fill = PANEL
                c.box(x - 103 + k * 21, 220 + row * 21, 17, 17, fill, 2)
        c.text(x, 468, value, 21, INK, True, "m", 348)
        c.text(x, 505, f"I own {stake} of the company", 17, col, False, "m")
    c.save(out, "01_two_doors")


def apple(data, out):
    c = Chart("Apple nearly doubled its dividend per share",
              "Fiscal 2016 to 2026. Each series starts at 100 so the growth rates can be compared.",
              "Apple 10-Ks | Cash includes dividend equivalents. Diluted weighted averages reflect the 2020 split.")
    y = lambda v: 503 - (v - 60) * 2.52
    for level in range(60, 201, 20):
        c.text(80, y(level), str(level), 15, MUTED, False, "r")
        c.line(98, y(level), 850, y(level), MUTED if level == 100 else GRID)
    for values, label, col in apple_series(data):
        points = [(98 + i * 75, y(100 * v / values[0])) for i, v in enumerate(values)]
        for a, b in zip(points, points[1:]):
            c.line(*a, *b, col, 4)
        for p in points:
            c.dot(*p, col)
        end = points[-1][1]
        c.text(880, end - 10, f"{values[-1] / values[0] - 1:+.0%}", 26, col, True)
        c.text(880, end + 19, label, 17, LIGHT)
    for i in range(0, 11, 2):
        c.text(98 + i * 75, 527, str(2016 + i), 15, MUTED, False, "m")
    c.save(out, "05_apple_per_share")


def meta_shares(out):
    c = Chart("Meta bought back 40 million shares. The count fell by 4 million.",
              "The 2025 statement of equity shows how the share count changed. All figures are in millions.",
              "Meta 2025 Form 10-K | Consolidated statements of stockholders’ equity. Figures rounded to millions.")
    # Plot changes around zero. The endpoints are totals, so show them as
    # numbers only instead of putting levels and changes on the same axis.
    for i, (name, number) in enumerate((META_FLOW[0], ("End of year", META_END))):
        x = 52 + i * 870
        c.text(x, 192, name, 18, MUTED)
        c.text(x, 239, f"{number:,}", 42, INK, True)
        c.text(x, 282, "million shares", 17)
    y = lambda v: 321 - v * 1.95
    c.line(265, y(0), 875, y(0), MUTED)
    for i, (label, value) in enumerate(META_FLOW[1:]):
        x, col = 360 + 208 * i, (TEAL, AMBER, BLUE)[i]
        c.box(x - 59, min(y(0), y(value)), 118, abs(value) * 1.95, col)
        c.text(x, y(value) + (-23 if value > 0 else 23), f"{value:+}", 23, col, True, "m")
        c.text(x, 461, label, 17, LIGHT, True, "m")
    c.text(600, 513, "Net issuance of 36 million shares offset 90% of the shares repurchased.", 19, INK, True, "m")
    c.save(out, "09_meta_shares")


def tap_closed(out):
    c = Chart("The buybacks stopped. The dividends kept coming.",
              "First nine months of each year, in billions of US dollars. Each column uses the same scale.",
              "Meta and Alphabet, Q3 2026 Forms 10-Q. Alphabet includes preferred dividends in 2026.")
    for i, key in enumerate(("Buybacks", "Dividends", "Capex")):
        title = "Capital spending" if key == "Capex" else key
        x = 257 + 308 * i
        c.text(x, 155, title, 18, INK, True)
        for j, (name, record) in enumerate(NINE_MONTHS.items()):
            for k, amount in enumerate(record[key]):
                y, col = 215 + 177 * j + 56 * k, (BLUE, TEAL)[k]
                if not i:
                    c.text(48, y, name if not k else "", 20, INK, True)
                    c.text(216, y, str(2025 + k), 16, col, True, "r")
                width = amount * 1.45
                if amount:
                    c.box(x, y - 10, width, 20, col, 2)
                else:
                    c.line(x, y - 10, x, y + 10, col, 2)
                c.text(x + width + 10, y, f"${amount:.1f}" if amount else "$0", 18, col, True)
    c.line(48, 333, 1152, 333)
    c.save(out, "07_tap_closed")


def buyback_price(out):
    """Value ten unsold shares at a fixed business value across three prices."""
    c = Chart("I own more of the company in all three cases",
              "The company spends $100. I keep ten shares. The business has $900 of estimated equity value left.",
              "Illustrative values. Fractional shares allowed. The estimated starting value is $10 per share.")
    c.text(48, 157, "Price paid", 17, MUTED, True)
    c.text(235, 157, "Shares retired", 17, MUTED, True)
    c.text(436, 157, "My stake", 17, MUTED, True)
    c.text(860, 157, "Value of my ten shares", 17, MUTED, True, "m")
    for i, price in enumerate((8, 10, 12.5)):
        retired, stake, value = repurchase(price)
        y, col = 226 + 104 * i, (TEAL, LIGHT, ROSE)[i]
        c.text(48, y, f"${price:.2f}", 26, INK, True)
        c.text(235, y, f"{retired:g}", 23)
        c.text(436, y, f"{stake:.2%}", 23)
        x = 860 + (value - 100) * 55
        c.line(860, y, x, y, col, 7)
        c.dot(x, y, col, 10)
        right = value >= 100
        c.text(x + (21 if right else -21), y, f"${value:.2f}", 23, col, True, "l" if right else "r")
    for y in range(184, 480, 10):
        c.line(860, y, 860, y + 4, MUTED)
    c.text(860, 508, "$100 before the buyback", 17, LIGHT, False, "m")
    c.save(out, "08_buyback_price")


# Study calculations are independent of Pillow. Calling them directly or
# running numbers mode does not start a renderer or write any images.
def events(data):
    """Compute each gap in percentage points. SPY is already in percent."""
    seen, rows = set(), []
    for ticker, day, div, prev, opening, market in data["events"]:
        key = ticker, day
        if key in seen:
            raise ValueError(f"Duplicate event {key}. Combine same-day payouts first.")
        seen.add(key)
        date.fromisoformat(day)
        if min(div, prev, opening) <= 0 or not all(map(math.isfinite, (div, prev, opening, market))):
            raise ValueError(f"Bad event prices for {key}")
        rows.append((ticker, day, 100 * div / prev, 100 * (opening / prev - 1) - market))
    if not rows:
        raise ValueError("No ex-dividend events.")
    return rows


def buckets(rows):
    for lo, hi in zip(LIMITS, LIMITS[1:]):
        group = [r for r in rows if lo <= r[2] < hi]
        if group:  # Skip empty bins in smaller samples instead of averaging an empty list.
            yield len(group), st.mean(r[2] for r in group), st.mean(r[3] for r in group)


def ten(data, ticker):
    """Trailing yield, split-adjusted price change and total return, in percent."""
    r = data["returns"][ticker]
    if min(r[k] for k in ("p0", "p1", "a0", "a1")) <= 0:
        raise ValueError(f"Invalid return endpoints for {ticker}")
    return (ticker, 100 * r["ttm"] / r["p0"], 100 * (r["p1"] / r["p0"] - 1),
            100 * (r["a1"] / r["a0"] - 1))


def tech(data, ticker):
    """Use eleven observations for ten changes, summing only ten cash-flow years."""
    facts = data["edgar"][ticker]
    keys = sorted(facts)[-11:]
    years = [int(k[:4]) for k in keys]
    if len(keys) != 11 or years != list(range(years[0], years[0] + 11)):
        raise ValueError(f"Expected 11 consecutive fiscal year ends for {ticker}")
    first, last = (facts[k]["shares"] for k in (keys[0], keys[-1]))
    if min(first, last) <= 0:
        raise ValueError(f"Invalid diluted count for {ticker}")
    totals = [sum(facts[k][field] for k in keys[1:]) / 1e9
              for field in ("buybacks", "dividends", "sbc")]
    return ticker, 100 * (last / first - 1), *totals


def audit(data, out):
    """Check results against the snapshot. Report differences without forcing a match."""
    rows = events(data)
    md, mm = (st.mean(r[i] for r in rows) for i in (2, 3))
    lower = sum(r[3] < 0 for r in rows) / len(rows)
    if len(rows) != 1141 or {r[0] for r in rows} != set(DOW) | {"COST"}:
        raise ValueError("Expected 1,141 observations for the article’s 30 companies.")
    print(f"Raw file | {len(rows):,} events | dividend {md:.3f}% | gap {mm:+.3f}%")
    print(f"Drop per $1 of dividend: {-100*mm/md:.2f} cents. Below SPY {lower:.2%}.")
    # A positive market-relative move must produce a negative drop ratio.
    # Using abs() would make a rise look like a fall.
    ordinary = data["ordinary"]
    print(f"Controls {ordinary['n']:,}, mean {ordinary['mean']:+.3f}%, below SPY {ordinary['lower']:.2%}")
    groups = list(buckets(rows))
    for n, div, move in groups:
        print(f"  n={n}, dividend {div:.2f}%, net move {move:+.2f}%")
    if [(n, round(d, 2), round(g, 2)) for n, d, g in groups] != EXPECTED_GROUPS:
        print("Warning: group results differ from the article.")
    ranking = sorted((ten(data, t) for t in DOW), key=lambda r: -r[1])
    spy = ten(data, "SPY")
    for ticker, yld, price, total in ranking + [spy] + ([ten(data, "VYM")] if "VYM" in data["returns"] else []):
        print(f"{ticker:5} yield {yld:.2f}%  price {price:+.2f}%  total {total:+.2f}%")
    annual = [(1 + r[3] / 100) ** .1 - 1 for r in ranking]
    corr = st.correlation([r[1] for r in ranking], annual)
    wins = tuple(sum(r[3] > spy[3] for r in group) for group in (ranking[:6], ranking[-6:]))
    print(f"Yield vs annualized total return: {corr:.3f}. Winners: {wins}")
    if wins != (1, 3) or round(corr, 2) != -.15:
        print("Warning: yield results differ from the article.")
    for t in ("VZ", "SPY"):
        actual = 10000 * (1 + ten(data, t)[3] / 100)
        print(f"{t} terminal value ${actual:,.2f}")
    # Recreate the overnight trade in the opening anecdote. Decimal keeps a
    # break-even observation from becoming a tiny win or loss in binary floats.
    pnl = [Decimal(str(o)) + Decimal(str(d)) - Decimal(str(p))
           for _, _, d, p, o, _ in data["events"]]
    print(f"Overnight including dividend: {sum(v>0 for v in pnl)} up, "
          f"{sum(v==0 for v in pnl)} flat, {sum(v<0 for v in pnl)} down")
    # Average size of that trade, and what 15% withholding would take from it.
    trade = st.mean(100 * (o + d - p) / p for _, _, d, p, o, _ in data["events"])
    print(f"Average overnight result: {trade:+.3f}%. After 15% withholding: {trade - .15 * md:+.3f}%")
    companies = sorted((tech(data, t) for t in TECH), key=lambda r: r[1])
    for t, change, purchases, divs, comp in companies:
        ends = sorted(data["edgar"][t])[-11:]
        print(f"{t} ({ends[0]} to {ends[-1]}): diluted {change:+.2f}%, repurchases ${purchases:.2f}bn, "
              f"dividends ${divs:.2f}bn, stock compensation expense ${comp:.2f}bn")
    supplementary_numbers(data)
    if out is not None:
        two_doors(out)
        scatter(rows, groups, out)
        paths(data["path"], out)
        detailed_returns(ranking[:6] + [spy] + ranking[-6:], out)
        apple(data, out)
        detailed_buybacks(companies, out)
        tap_closed(out)
        buyback_price(out)
        meta_shares(out)


def scatter(rows, groups, out):
    """Keep outliers in the means even when they fall beyond the display window."""
    visible = [r for r in rows if r[2] <= 4.25 and -4.6 <= r[3] <= 3.1]
    c = Chart("Ex-dividend mornings, one stock at a time",
              "Dividend as a percentage of the previous close (horizontal) and opening move relative to SPY (vertical).",
              f"Yahoo Finance | {len(rows):,} events. {len(rows)-len(visible)} outside the plot. Amber dots show group averages.")
    x = lambda v: 106 + v * 240
    y = lambda v: 286 - v * 46
    for v in range(-4, 4, 2):
        c.line(x(0), y(v), x(4.25), y(v))
        c.text(90, y(v), f"{v}%", 16, MUTED, False, "r")
    for v in range(5):
        c.text(x(v), 522, f"{v}%", 16, MUTED, False, "m")
    c.line(x(0), y(0), x(4.25), y(-4.25), LIGHT, 2)
    c.text(1140, 149, "White line = full dividend drop", 15, LIGHT, False, "r")
    c.text(1140, 176, "Pink dots = Costco special dividends", 15, ROSE, False, "r")
    for _, _, div, gap in visible:
        c.dot(x(div), y(gap), BLUE, 2.5)
    # Label the four special dividends separately from ordinary Costco events.
    for ticker, day, div, gap in visible:
        if ticker == "COST" and div > 1:
            c.dot(x(div), y(gap), ROSE, 6)
            dx, dy = {"2017": (-10, -23), "2020": (0, 23),
                      "2023": (0, -23), "2026": (30, -22)}.get(day[:4], (0, -20))
            c.text(x(div)+dx, y(gap)+dy, "Costco " + day[:4], 14, ROSE, True, "m")
    for _, div, gap in groups:
        if div <= 4.25 and -4.6 <= gap <= 3.1:
            c.dot(x(div), y(gap), AMBER, 8)
    c.save(out, "02_ex_dividend")


def paths(path, out):
    """Index the three series separately so adjusted and raw prices start equal."""
    dates = [date.fromisoformat(str(r[0])[:10]).toordinal() for r in path]
    if len(dates) < 2 or any(a >= b for a, b in zip(dates, dates[1:])):
        raise ValueError("Expected distinct path dates in increasing order.")
    series = [[10000 * r[i] / path[0][i] for r in path] for i in (1, 2, 4)]
    step = max(5000, math.ceil(max(map(max, series)) / 25000) * 5000)
    c = Chart("What happened to $10,000 over ten years?", "Verizon and SPY, 16 December 2016 to 18 December 2026. All returns are before tax.",
              "Yahoo Finance | Price and adjusted-close series start at $10,000.")
    xs = [110 + 1000 * (d - dates[0]) / (dates[-1] - dates[0]) for d in dates]
    for i in range(6):
        y = 486 - 61 * i
        c.line(110, y, 1110, y)
        c.text(97, y, f"${i*step:,}", 15, MUTED, False, "r")
        day = date.fromordinal(round(dates[0] + i * (dates[-1] - dates[0]) / 5))
        c.text(110 + 200 * i, 518, str(day.year), 15, MUTED, False, "m")
    for k, (values, col, label) in enumerate(zip(series, (LIGHT, AMBER, BLUE),
                                               ("VZ price", "VZ reinvested", "SPY reinvested"))):
        c.text(110 + 340*k, 143, f"{label}  ${values[-1]:,.0f}", 17, col, True)
        pts = [(x, 486 - v * 61 / step) for x, v in zip(xs, values)]
        for a, b in zip(pts, pts[1:]):
            c.line(*a, *b, col, 2)
    c.save(out, "03_verizon_decade")


def detailed_returns(rows, out):
    c = Chart("Starting yield and ten-year returns",
              "Six highest yields, then SPY, then six lowest. White dots show price changes. Blue dots include dividends.",
              "Yahoo Finance | Starting yield uses the preceding 12 months. Return labels include reinvestment.")
    lo, hi = min(0, min(min(r[2:]) for r in rows)), max(0, max(max(r[2:]) for r in rows))
    x = lambda v: 315 + 735 * (v - lo) / max(hi - lo, 1)
    c.text(270, 138, "Yield", 15, MUTED, True, "r")
    c.text(1152, 138, "Total return", 15, MUTED, True, "r")
    c.line(x(0), 149, x(0), 528, MUTED)
    # SPY separates the high- and low-yield cohorts. The dotted reference
    # line makes it possible to count winners without relying on the labels.
    benchmark = next(r[3] for r in rows if r[0] == "SPY")
    for height in range(149, 525, 10):
        c.line(x(benchmark), height, x(benchmark), height+4, MUTED)
    for i, (t, yld, price, total) in enumerate(rows):
        y = 166 + i * 29
        c.text(48, y, DOW.get(t, t), 16, TEAL if t == "SPY" else INK, True, limit=165)
        c.text(270, y, f"{yld:.1f}%", 16, AMBER, False, "r")
        c.line(x(price), y, x(total), y, AMBER, 4)
        c.dot(x(price), y, INK)
        c.dot(x(total), y, BLUE, 7)
        c.text(1152, y, f"{total:+.1f}%", 16, TEAL if t == "SPY" else INK, True, "r")
    c.save(out, "04_yield_vs_total")


def detailed_buybacks(rows, out):
    c = Chart("Buybacks and the change in diluted shares",
              "Ten fiscal years ending between November 2025 and September 2026. Stock pay is compensation expense.",
              "SEC EDGAR | Split-adjusted diluted weighted averages. Dollar columns in billions.")
    extent = max(1, max(abs(r[1]) for r in rows))
    for x, name in ((410, "Share change"), (799, "Buybacks"), (965, "Dividends"), (1152, "Stock pay")):
        c.text(x, 147, name, 16, MUTED, True, "m" if x == 410 else "r")
    c.line(410, 171, 410, 526, MUTED)
    for i, (t, change, *amounts) in enumerate(rows):
        y = 191 + 45 * i
        c.text(48, y, TECH[t], 18, INK, True)
        end = 410 + 165 * change / extent
        c.line(410, y, end, y, TEAL if change < 0 else ROSE, 14)
        c.text(end + (10 if change >= 0 else -10), y, f"{change:+.1f}%", 16, INK, True,
               "l" if change >= 0 else "r")
        for x, amount in zip((799, 965, 1152), amounts):
            c.text(x, y, f"${amount:,.1f}", 17, LIGHT, False, "r")
    c.save(out, "06_buyback_results")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("all", "numbers"), nargs="?", default="all")
    parser.add_argument("--out", type=Path, default=HERE / "charts")
    parser.add_argument("--data", type=Path, default=HERE / "dividends_buybacks_data.json",
                        help="Path to the article dataset")
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if (data["start"], data["end"]) != ("2016-12-16", "2026-12-18"):
            raise ValueError("This edition uses 16 Dec 2016 through 18 Dec 2026.")
        audit(data, args.out if args.mode == "all" else None)
    except ImportError as exc:
        parser.error(f"{exc}. Install Pillow or use numbers mode.")
    except (ValueError, KeyError, TypeError, IndexError, ZeroDivisionError, OSError) as exc:
        parser.error(f"Cannot process {args.data}: {exc}")


if __name__ == "__main__":
    main()
