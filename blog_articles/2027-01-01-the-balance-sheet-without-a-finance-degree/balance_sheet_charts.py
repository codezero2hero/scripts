"""
    python balance_sheet_charts.py numbers
    python -m pip install "Pillow>=10.1"
    python balance_sheet_charts.py
    python balance_sheet_charts.py --out ./charts
    python balance_sheet_charts.py deficits

The 'deficits' mode is the only one that needs a network connection. It repeats
the article's count of large SEC filers with negative shareholders' equity.

Inputs are a dated snapshot, not a live feed. The article links the filings
and closing prices. The checks reconcile the transcribed figures and selected
article claims. They cannot establish that the source documents are correct.
This was written to be a helper to my article, if you want to expand it have fun!
"""

import argparse
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from statistics import mean
from typing import NamedTuple

HERE = Path(__file__).resolve().parent

# All filing amounts are USD millions. A quantity of shares is in millions,
# so multiplying it by the price per share also produces USD millions.
# Starbucks FY2026 Form 10-K, pp. 45-49 and Note 11:
# https://www.sec.gov/Archives/edgar/data/829224/000082922426000162/sbux-20260927.htm
# A lease gives Starbucks the right to use property. It does not own the
# landlord's building. The liability is the discounted value of lease payments.
SBUX_OWNS = {
    "Right to use leased property": [7858.9],
    "Property and equipment": [6944.1],
    "Cash and investments": [3679.9, 184.3, 309.5],
    "Inventory": [2243.4],
    # receivables, prepaid, equity stakes, deferred tax, other, intangibles, goodwill
    "Everything else": [1177.5, 386.3, 1784.1, 1611.9, 791.2, 169.6, 1249.2],
}
SBUX_OWES = {
    "Borrowings": [1499.0, 11777.9],
    "Operating lease liabilities": [1344.3, 7792.4],
    "Cards and deferred revenue": [1758.4, 5582.6],
    "Accounts payable": [1868.5],
    # accrued liabilities, payroll, other long-term liabilities
    "Payroll and other liabilities": [2752.3, 891.3, 785.0],
}
SBUX_TOTAL_ASSETS, SBUX_TOTAL_LIABILITIES, SBUX_EQUITY = 28389.9, 36051.7, -7661.8
SBUX_PREVIOUS = dict(assets=32019.7, liabilities=40108.9, equity=-8089.2)  # 28 Sep 2025
SBUX_REVENUE, SBUX_OPERATING_INCOME, SBUX_INTEREST = 37910.6, 3691.1, 531.3
SBUX_OPERATING_CASH, SBUX_CAPEX, SBUX_DIVIDENDS_PAID = 4988.4, 1263.6, 2824.7  # p. 48
# Note 11 includes long-term balances as well as current balances. The $1,758.4m
# line on the face of the statement also includes OTHER current deferred revenue.
# Do not use that broader line as the closing balance of this roll-forward.
CARDS_OPEN, CARDS_DEFERRED, CARDS_RECOGNIZED = 1751.7, 15130.7, 14995.1
CARDS_OTHER, CARDS_DIVESTED, CARDS_CLOSE = -8.9, -199.7, 1678.7
BREAKAGE = 198.2 + 24.0  # company-operated plus licensed, already in CARDS_RECOGNIZED

# Statements of equity, Total column, in the FY2020, FY2023 and FY2026 10-Ks.
# Each report gives three fiscal years. Using non-overlapping windows avoids
# counting a year twice. Earnings and equity include noncontrolling interests.
SBUX_START = 5457.0  # 1 October 2017


class EquityYear(NamedTuple):
    """One fiscal year. Enter buybacks and declared dividends as positive uses."""

    earnings: float
    buybacks: float
    dividends: float
    other: tuple  # signed movements as printed in the statement
    closing: float  # independently reported total, never used to infer 'other'


# Other movements are in this order: adoption of accounting guidance, other
# comprehensive income, stock compensation, options/vesting, new shares sold,
# and noncontrolling interests or miscellaneous items. Zeros mean no such line.
SBUX_YEARS = {
    #       earnings, buybacks, dividends, (adoption, OCI, pay, options, sale, misc), close
    2018: EquityYear(4518.0, 7208.7, 1760.5, (0, -174.7, 253.8, 59.4, 31.8, -0.3), 1175.8),
    2019: EquityYear(3594.6, 10131.5, 1801.6, (495.6, -173.0, 311.3, 264.9, 33.4, -0.5), -6231.0),
    2020: EquityYear(924.7, 1675.0, 1436.8, (17.3, 133.9, 252.1, 169.9, 37.2, 8.3), -7799.4),
    2021: EquityYear(4200.3, 0.0, 2697.2, (-2.2, 511.8, 322.8, 107.0, 42.4, 0), -5314.5),
    2022: EquityYear(3283.4, 4013.0, 2293.5, (0, -610.4, 275.5, -72.5, 46.9, -0.6), -8698.7),
    2023: EquityYear(4124.7, 1004.5, 2474.6, (0, -315.0, 306.4, 28.4, 49.6, -4.1), -7987.8),
    2024: EquityYear(3762.3, 1259.1, 2625.0, (0, 349.4, 312.0, -47.6, 55.3, -1.1), -7441.6),
    2025: EquityYear(1856.7, 0.0, 2785.0, (0, -30.5, 321.9, -63.0, 52.6, -0.3), -8089.2),
    2026: EquityYear(2526.1, 0.0, 2837.9, (0, 372.4, 372.9, -52.6, 46.0, 0.5), -7661.8),
}


# Best Buy quarterly balance sheets: date, merchandise inventories, cash and equivalents.
# The opening year-end and the final pre-holiday quarter both belong on the
# chart, even though neither belongs to a complete autumn-to-year-end pair.
BBY = [
    ("2018-02-03", 5209, 1101), ("2018-05-05", 4964, 1848), ("2018-08-04", 5016, 1865),
    ("2018-11-03", 8168, 1228), ("2019-02-02", 5409, 1980), ("2019-05-04", 5195, 1561),
    ("2019-08-03", 5208, 1289), ("2019-11-02", 7569, 1205), ("2020-02-01", 5174, 2229),
    ("2020-05-02", 3993, 3919), ("2020-08-01", 4136, 5305), ("2020-10-31", 7459, 5136),
    ("2021-01-30", 5612, 5494), ("2021-05-01", 5721, 4278), ("2021-07-31", 6417, 4340),
    ("2021-10-30", 8553, 3465), ("2022-01-29", 5965, 2936), ("2022-04-30", 6258, 640),
    ("2022-07-30", 6043, 840), ("2022-10-29", 7294, 932), ("2023-01-28", 5140, 1874),
    ("2023-04-29", 5219, 1030), ("2023-07-29", 5651, 1093), ("2023-10-28", 7562, 636),
    ("2024-02-03", 4958, 1447), ("2024-05-04", 5225, 1214), ("2024-08-03", 5706, 1387),
    ("2024-11-02", 7806, 643), ("2025-02-01", 5085, 1578), ("2025-05-03", 5194, 1147),
    ("2025-08-02", 5816, 1456), ("2025-11-01", 7993, 923), ("2026-01-31", 5230, 1738),
    ("2026-05-02", 5598, 1749), ("2026-08-01", 6296, 2255), ("2026-10-31", 8904, 1990),
]

# Costco 10-K (30 Aug 2026) and 10-Q (22 Nov 2026).
COSTCO = {
    "2026-08-30": dict(current_assets=46582, current_liabilities=43952, equity=35803, dividend_payable=0),
    "2026-11-22": dict(current_assets=51646, current_liabilities=62138, equity=23866, dividend_payable=13314),
}

# SVB Financial Group 10-K, 31 December 2022, filed 24 February 2023.
SVB = dict(assets=211793, liabilities=195498, equity=16295, htm_book=91321, htm_fair=76169)
# The carrying amount is net of a $6m credit allowance. This is a comparison
# of two values at one date, not the loss on the March sale of other securities.
SVB_SNAPSHOT, SVB_FILING, SVB_CLOSURE = "2022-12-31", "2023-02-24", "2023-03-10"

# Closing prices on 22 Dec 2026 (Stock Analysis, unadjusted Close).
# Shares per cover pages dated 5 Nov (SBUX) and 31 Oct (KHC), so market
# capitalizations are estimates. The September book figures exclude other owners.
# Equity is the part that belongs to common shareholders.
MARKET = {
    "Starbucks": dict(book=-7669.1, shares=1140.1, price=104.72),
    "Kraft Heinz": dict(book=35975.0, shares=1183.828946, price=23.64),
}
KRAFT = dict(assets=72228, goodwill=19649, intangibles=32328)  # 26 Sep 2026
# Goodwill and intangible impairments, 2018 to 2025, then nine months of 2026.
KRAFT_WRITE_DOWNS = [15936, 1899, 3399, 1634, 913, 662, 3669, 9306, 7437]

# Current assets, current liabilities, balance sheet date, Chapter 11 date.
# Deliberately selected historical examples, not a matched sample or a forecast.
# A missing filing date identifies the 2026 comparison group. It says nothing
# about what will happen to that business. Dates are statement dates, not filing dates.
RATIOS = [
    ("RadioShack", 961.9, 362.3, "2014-11-01", "2015-02-05"),
    ("Toys R Us", 3091, 2146, "2017-04-29", "2017-09-18"),
    ("Big Lots", 1076.120, 772.418, "2024-05-04", "2024-09-09"),
    ("Rite Aid", 3649.463, 2772.571, "2023-06-03", "2023-10-15"),
    ("Target", 23120, 23296, "2026-10-31", None),
    ("Costco", COSTCO["2026-11-22"]["current_assets"],
     COSTCO["2026-11-22"]["current_liabilities"], "2026-11-22", None),
    ("Walmart", 101442, 124556, "2026-10-31", None),
    ("Starbucks", 7671.4, 10113.8, "2026-09-27", None),
]


# --------------------------------------------------------------------------
# CALCULATIONS AND CONSISTENCY CHECKS (standard library only)
# --------------------------------------------------------------------------

# Dollars, not millions. These are teaching assumptions, not Starbucks' prices
# or costs. Inventory was already on hand. Ignore Stars, tax and other expenses.
LOAD, DRINK, INGREDIENTS = 25, 5, 2
RADIOSHACK_INVENTORY = 666.4  # back to USD millions


def days(start, end):
    """Count calendar days between ISO dates without counting the first day."""
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def check_equal(label, actual, expected):
    """Expose transcription errors even with python -O, which removes asserts."""
    # The tolerance allows floating-point noise well below the last reported digit.
    if not math.isclose(actual, expected, rel_tol=0, abs_tol=0.000001):
        raise ValueError(f"{label}: calculated {actual:,.6f}, expected {expected:,.6f}")


def nine_years():
    """Sum reported flows, never the year-end balances (which are snapshots)."""
    rows = SBUX_YEARS.values()
    return (math.fsum(r.earnings for r in rows), math.fsum(r.buybacks for r in rows),
            math.fsum(r.dividends for r in rows), math.fsum(math.fsum(r.other) for r in rows))


def holiday_pairs():
    """Match neighboring Best Buy reports across each holiday season."""
    pairs = []
    for before, after in zip(BBY, BBY[1:]):
        # A normal quarter is 13 weeks, sometimes 14. Reject a gap, duplicate or
        # reversed date rather than pairing two unrelated seasons by list index.
        if not 84 <= days(before[0], after[0]) <= 98:
            raise ValueError(f"Check Best Buy dates {before[0]} and {after[0]}")
        if before[0][5:7] in ("10", "11"):
            if after[0][5:7] not in ("01", "02"):
                raise ValueError(f"Missing fiscal year-end after {before[0]}")
            pairs.append((before, after))
    return pairs


def card_example():
    """Return net changes since just before the load, in whole dollars."""
    if not 0 < DRINK <= LOAD or INGREDIENTS < 0:
        raise ValueError("Check card amount, purchase and inventory cost")
    # The sale consumes inventory. There is no second cash receipt on redemption.
    assets = LOAD - INGREDIENTS
    owed = LOAD - DRINK
    equity = DRINK - INGREDIENTS
    check_equal("Card example: assets = liabilities + equity", assets, owed + equity)
    return assets, owed, equity


def check():
    """Reconcile the source tables before reporting any chart calculations."""
    owns = math.fsum(map(sum, SBUX_OWNS.values()))
    owes = math.fsum(map(sum, SBUX_OWES.values()))
    check_equal("Starbucks assets", owns, SBUX_TOTAL_ASSETS)
    check_equal("Starbucks liabilities", owes, SBUX_TOTAL_LIABILITIES)
    check_equal("Starbucks total equity", owns - owes, SBUX_EQUITY)
    check_equal("Prior equity", SBUX_PREVIOUS["assets"] - SBUX_PREVIOUS["liabilities"],
                SBUX_PREVIOUS["equity"])
    check_equal("Starbucks equity excluding other owners", SBUX_EQUITY - 7.3, MARKET["Starbucks"]["book"])
    check_equal("Note 11 closing balance",
                CARDS_OPEN + CARDS_DEFERRED - CARDS_RECOGNIZED + CARDS_OTHER + CARDS_DIVESTED,
                CARDS_CLOSE)
    check_equal("SVB Financial Group total equity", SVB["assets"] - SVB["liabilities"], SVB["equity"])
    gap = SVB["htm_book"] - SVB["htm_fair"]
    check_equal("SVB carrying amount less fair value", gap, 15152)
    check_equal("Best Buy quarter count", len(BBY), 36)
    pairs = holiday_pairs()
    check_equal("Complete holiday seasons", len(pairs), 8)
    if list(SBUX_YEARS) != list(range(2018, 2027)):
        raise ValueError("Expected fiscal years 2018 to 2026 in order")
    opening = SBUX_START
    for year, row in SBUX_YEARS.items():
        closing = opening + row.earnings - row.buybacks - row.dividends + math.fsum(row.other)
        check_equal(f"Starbucks FY{year} closing equity", closing, row.closing)
        opening = row.closing
    check_equal("2025 equity vs balance sheet", SBUX_YEARS[2025].closing, SBUX_PREVIOUS["equity"])
    earned, bought, declared, other = nine_years()
    check_equal("Nine-year change", SBUX_START + earned - bought - declared + other, SBUX_EQUITY)
    for name, assets, liabilities, when, filing in RATIOS:
        date.fromisoformat(when)
        if assets < 0 or liabilities <= 0 or (filing and days(when, filing) <= 0):
            raise ValueError(f"Check current ratio inputs or dates for {name}")

    print("STARBUCKS | 27 Sep 2026 | USD millions unless marked otherwise")
    for group in (SBUX_OWNS, SBUX_OWES):
        for name, parts in group.items():
            print(f"  {name:36} {sum(parts):>10,.1f}")
    print(f"  Assets less liabilities: {owns:,.1f} - {owes:,.1f} = {SBUX_EQUITY:,.1f}")
    print(f"  Liabilities per $1 of assets: ${owes / owns:.2f}")
    print(f"  Sales per day over 52 weeks: ${SBUX_REVENUE / 364:.0f}m")
    print(f"  Operating income / interest expense: {SBUX_OPERATING_INCOME / SBUX_INTEREST:.2f}x")
    last = SBUX_YEARS[2026]
    print(f"  Dividends declared above earnings: {last.dividends - last.earnings:,.1f}")
    print(f"  Operating cash flow {SBUX_OPERATING_CASH:,.1f}, after capital spending "
          f"{SBUX_OPERATING_CASH - SBUX_CAPEX:,.1f}, dividends paid {SBUX_DIVIDENDS_PAID:,.1f}")
    print(f"  Long-term debt due within a year {SBUX_OWES['Borrowings'][0]:,.1f}, "
          f"cash and equivalents {SBUX_OWNS['Cash and investments'][0]:,.1f}")
    print(f"  Cards and Stars: {CARDS_CLOSE:,.1f} closing balance, {CARDS_RECOGNIZED:,.1f} revenue"
          f" including {BREAKAGE:.1f} breakage")
    assets_delta, owed_delta, equity_delta = card_example()
    print(f"  Card example (dollars): ${assets_delta} assets = ${owed_delta} liability"
          f" + ${equity_delta} equity change")

    print("\nSTARBUCKS | statements of equity | USD millions")
    print("  FY      Opening    Earnings    Buybacks   Dividends       Other     Closing")
    opening = SBUX_START
    for year, row in SBUX_YEARS.items():
        print(f"  {year} {opening:11,.1f} {row.earnings:11,.1f} {0 - row.buybacks:11,.1f}"
              f" {-row.dividends:11,.1f} {sum(row.other):11,.1f} {row.closing:11,.1f}")
        opening = row.closing
    print(f"  FY2018-26 earnings {earned:,.1f}, buybacks {bought:,.1f}, dividends declared "
          f"{declared:,.1f}, combined distributions {bought + declared:,.1f}, other {other:+,.1f}")

    # The article gives each holiday season equal weight. The ratio of sums
    # instead gives more weight to years with higher starting inventory.
    drop = mean(1 - after[1] / before[1] for before, after in pairs)
    before, after = pairs[-1]
    print(f"\nBEST BUY | {len(pairs)} seasons | mean inventory drop {drop:.2%}")
    print(f"  {before[0]} to {after[0]} ({days(before[0], after[0])} days): "
          f"inventory {before[1]:,} to {after[1]:,} ({after[1] / before[1] - 1:+.1%}), "
          f"cash {before[2]:,} to {after[2]:,}")
    # Compare the same ending inventory to two different starting dates.
    latest = BBY[-1]
    print(f"  {latest[0]}: {latest[1]:,}, up {latest[1] / after[1] - 1:.1%} from year-end "
          f"and {latest[1] / before[1] - 1:.1%} from the prior autumn")
    print("\nCOSTCO | declared dividends increase liabilities before payment reduces cash")
    for when, row in COSTCO.items():
        print(f"  {when}: equity {row['equity']:,}, dividend payable {row['dividend_payable']:,}, "
              f"current ratio {row['current_assets'] / row['current_liabilities']:.2f}")

    print(f"\nSVB FINANCIAL GROUP | HTM gap {gap:,} vs equity {SVB['equity']:,} "
          f"({gap / SVB['equity']:.1%} for scale, before tax)")
    print(f"  Bank closure: {days(SVB_SNAPSHOT, SVB_CLOSURE)} days after year-end, "
          f"{days(SVB_FILING, SVB_CLOSURE)} days after filing")

    print("\nBOOK AND MARKET | equity attributable to the parent, USD millions")
    for name, m in MARKET.items():
        cap = m["shares"] * m["price"]
        # A negative P/B multiple cannot be read as a discount to book value.
        price_book = f"{cap / m['book']:.2f}x" if m["book"] > 0 else "not meaningful"
        print(f"  {name}: book {m['book']:,.1f}, market {cap:,.1f}, P/B {price_book}")
    intangible = KRAFT["goodwill"] + KRAFT["intangibles"]
    print(f"  Kraft Heinz goodwill plus other intangibles {intangible:,} "
          f"({intangible / KRAFT['assets']:.1%} of assets), cumulative impairments "
          f"{sum(KRAFT_WRITE_DOWNS):,} since 2018")

    print("\nCURRENT RATIOS | current assets / current liabilities")
    for name, assets, liabilities, when, filing in RATIOS:
        note = f", Chapter 11 {days(when, filing)} days later" if filing else ""
        if name == "RadioShack":
            note += f", inventory {RADIOSHACK_INVENTORY / assets:.1%} of current assets"
            note += f", excluding inventory {(assets - RADIOSHACK_INVENTORY) / liabilities:.2f}"
        print(f"  {name:11} {when}  {assets / liabilities:.2f}{note}")
    print("\nAll consistency checks passed.")


# --------------------------------------------------------------------------
# NEGATIVE EQUITY COUNT (network required, standard library only)
# --------------------------------------------------------------------------

# The SEC asks automated tools to identify themselves. Add your email address.
EDGAR_USER_AGENT = "codezero2hero.com balance sheet script"
EDGAR_FRAME = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
LARGE_FILER = 10_000_000_000  # frames report whole dollars, unlike the tables above


def edgar_frame(tag, period):
    """Return one balance sheet item for every filer that reported it, by CIK."""
    import json
    from urllib.request import Request, urlopen
    request = Request(EDGAR_FRAME.format(tag=tag, period=period), headers={"User-Agent": EDGAR_USER_AGENT})
    with urlopen(request, timeout=60) as response:
        return {row["cik"]: row for row in json.load(response)["data"]}


def count_deficits(period="CY2026Q3I"):
    """Count large filers whose shareholders' equity is below zero.

    Companies file late and amend reports, so the result can drift after the
    article's count on 28 December 2026 (34 of 846).
    """
    assets = edgar_frame("Assets", period)
    parent = edgar_frame("StockholdersEquity", period)
    # Use equity including outside interests only when the parent figure is missing.
    total = edgar_frame("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", period)
    equity = {}
    for cik, row in assets.items():
        source = parent.get(cik) or total.get(cik)
        if row["val"] > LARGE_FILER and source:
            equity[cik] = source["val"]
    deficits = sorted((value, assets[cik]["entityName"]) for cik, value in equity.items() if value < 0)
    print(f"{period}: {len(deficits)} of {len(equity)} filers with more than $10bn of assets")
    for value, name in deficits:
        print(f"  {value / 1e9:7.2f}bn  {' '.join(name.split())}")


# --------------------------------------------------------------------------
# DRAWING
# --------------------------------------------------------------------------

W, H, S = 1200, 600, 3  # Draw at three times the size, then shrink once.
AMBER, BLUE, TEAL, ROSE = "#FFB454", "#69B9FF", "#54DDC0", "#FF8995"
INK, LIGHT, MUTED, GRID = "#F5F8FF", "#C6D4E7", "#9CAFC9", "#2B405B"
SITE = "codezero2hero.com"


def rgb(color):
    """Convert #RRGGBB to the integer triple needed for alpha overlays."""
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    """Interpolate between two hex colors for a gradient, using 0 <= t <= 1."""
    return tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


@lru_cache(maxsize=None)
def font(size, weight="regular"):
    """Use Inter when it is installed, then common system fonts."""
    from PIL import ImageFont
    names = {
        "regular": ("Inter-Medium.otf", "Inter-Medium.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf"),
        "bold": ("Inter-Bold.otf", "Inter-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
    }[weight]
    for name in names:
        for folder in ("", "/usr/share/fonts/opentype/inter/",
                       "/System/Library/Fonts/Supplemental/",
                       "/usr/share/fonts/truetype/dejavu/"):
            try:
                return ImageFont.truetype(folder + name, round(size * S))
            except OSError:
                continue
    # Pillow's bundled scalable font expects an integer pixel size.
    return ImageFont.load_default(size=round(size * S))


@lru_cache(maxsize=1)
def backdrop():
    """Navy gradient with two soft glows, so the image stands out on white."""
    from PIL import Image
    small = Image.new("RGB", (300, 150))
    px = small.load()
    for y in range(150):
        for x in range(300):
            t = .6 * x / 299 + .4 * y / 149
            r, g, b = mix("#0A1324", "#152A4B", t)
            teal = max(0, 1 - math.hypot((x - 280) / 130, (y - 5) / 90)) ** 2
            blue = max(0, 1 - math.hypot((x - 10) / 130, (y - 150) / 90)) ** 2
            px[x, y] = (round(r + 12 * blue), round(g + 42 * teal + 24 * blue), round(b + 40 * teal + 52 * blue))
    return small.resize((W * S, H * S), Image.Resampling.BICUBIC)


class Chart:
    """Coordinates are final pixels, measured from the top left."""

    def __init__(self, title, sub, source):
        from PIL import ImageDraw
        self.img = backdrop().copy()
        self.draw = ImageDraw.Draw(self.img, "RGBA")
        self.box(48, 22, 56, 4, TEAL, 2)
        self.text(48, 57, title, 31, INK, "bold", limit=1104)
        self.text(48, 95, sub, 17.5, LIGHT, limit=1104)
        self.line(48, 556, 1152, 556, GRID)
        self.text(48, 577, source, 13.5, MUTED, limit=920)
        self.text(1152, 577, SITE, 15, INK, "bold", "r")

    def text(self, x, y, msg, size=17, color=LIGHT, weight="regular", align="l", limit=None):
        """Fit text in the allotted width even if a different font is installed."""
        while limit and self.draw.textlength(msg, font=font(size, weight)) > limit * S and size > 10:
            size -= .5
        self.draw.text((x * S, y * S), msg, font=font(size, weight), fill=color, anchor=align + "m")

    def line(self, x, y, x2, y2, color=GRID, width=1):
        self.draw.line([v * S for v in (x, y, x2, y2)], color, round(width * S))

    def dashed(self, x, y, x2, y2, color=MUTED, width=1.5, dash=7, gap=6):
        length = math.hypot(x2 - x, y2 - y)
        if length == 0:
            return
        ux, uy, at = (x2 - x) / length, (y2 - y) / length, 0
        while at < length:
            end = min(at + dash, length)
            self.line(x + ux * at, y + uy * at, x + ux * end, y + uy * end, color, width)
            at += dash + gap

    def box(self, x, y, w, h, fill=None, radius=6, outline=None, width=1):
        self.draw.rounded_rectangle([v * S for v in (x, y, x + w, y + h)], radius * S, fill=fill,
                                    outline=outline, width=round(width * S))

    def bar(self, x, y, w, h, color, radius=5, dark=.32, vertical=False):
        """A filled bar that fades from the pure color to a darker shade."""
        from PIL import Image, ImageDraw
        w, h = max(w, 1), max(h, 1)
        size = (round(w * S), round(h * S))
        n = 256
        ramp = Image.new("RGB", (1, n) if vertical else (n, 1))
        for i in range(n):
            t = i / (n - 1)
            ramp.putpixel((0, i) if vertical else (i, 0), mix(color, "#0A1324", dark * (t if vertical else 1 - t)))
        fill = ramp.resize(size, Image.Resampling.BILINEAR)
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1],
                                               min(radius, w / 2, h / 2) * S, fill=255)
        self.img.paste(fill, (round(x * S), round(y * S)), mask)

    def hatch(self, x, y, w, h, color, radius=6):
        """Use stripes for a difference between two values, never a third asset."""
        from PIL import Image, ImageDraw
        size = (round(w * S), round(h * S))
        layer = Image.new("RGBA", size, rgb(color) + (38,))
        pen = ImageDraw.Draw(layer)
        for start in range(-size[1], size[0], 11 * S):
            pen.line([start, size[1], start + size[1], 0], rgb(color) + (120,), 2 * S)
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius * S, fill=255)
        layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", size, 0), mask))
        self.img.paste(layer, (round(x * S), round(y * S)), layer)
        self.box(x, y, w, h, None, radius, color, 1.6)

    def dot(self, x, y, color, radius=6, ring=True):
        if ring:
            r = radius + 2.5
            self.draw.ellipse([v * S for v in (x - r, y - r, x + r, y + r)], "#0F1D35")
        self.draw.ellipse([v * S for v in (x - radius, y - radius, x + radius, y + radius)], color)

    def glow(self, x, y, color, radius):
        for i in range(12, 0, -1):
            r = radius * i / 12
            self.draw.ellipse([v * S for v in (x - r, y - r, x + r, y + r)], rgb(color) + (7,))

    def save(self, out, stem):
        from PIL import Image
        # Render only once so the two formats have identical label positions.
        out.mkdir(parents=True, exist_ok=True)
        img = self.img.resize((W, H), Image.Resampling.LANCZOS)
        img.save(out / f"{stem}.png", optimize=True)
        img.save(out / f"{stem}.webp", quality=93, method=6)
        print(f"Saved {stem}")


def bn(value, digits=1):
    """Format millions as billions, preserving the sign of a deficit."""
    sign = "−" if value < 0 else ""
    return f"{sign}${abs(value) / 1000:.{digits}f}bn"


def own_owe_left(out):
    """Compare gross book amounts on one baseline. The hatch is the deficit."""
    c = Chart("Starbucks has more liabilities than assets",
              "The stripes show how far liabilities exceed recorded assets. Both columns use the same scale.",
              "Starbucks 10-K, 27 September 2026. Small lines are grouped. Groups add up to the reported totals.")
    base, scale = 540, 374 / SBUX_TOTAL_LIABILITIES
    shades = {"own": ("#69B9FF", "#4E9FE8", "#3C87CF", "#2F70B3", "#285E98"),
              "owe": ("#FFB454", "#F09F3C", "#DB8A2C", "#C07622", "#A4641C")}
    for key, groups, x, side in (("own", SBUX_OWNS, 405, "r"), ("owe", SBUX_OWES, 615, "l")):
        y = base
        for (name, parts), shade in zip(groups.items(), shades[key]):
            total = sum(parts)
            h = total * scale
            y -= h
            c.bar(x, y + 1, 180, h - 2, shade, 4, .12)
            mid = y + h / 2
            if side == "r":
                c.line(x - 14, mid, x - 4, mid, MUTED)
                c.text(x - 98, mid, name, 16.5, LIGHT, align="r")
                c.text(x - 22, mid, bn(total), 16.5, INK, "bold", "r")
            else:
                c.line(x + 184, mid, x + 194, mid, MUTED)
                c.text(x + 202, mid, bn(total), 16.5, INK, "bold")
                c.text(x + 278, mid, name, 16.5, LIGHT, limit=260)
        if key == "own":
            top = base - SBUX_TOTAL_LIABILITIES * scale
            c.hatch(x, top, 180, y - top - 3, ROSE)
            c.text(x + 90, (top + y) / 2 - 12, bn(SBUX_EQUITY), 25, INK, "bold", "m")
            c.text(x + 90, (top + y) / 2 + 14, "equity deficit", 15, INK, align="m")
    c.text(495, 146, f"ASSETS {bn(SBUX_TOTAL_ASSETS)}", 17, BLUE, "bold", "m")
    c.text(705, 146, f"LIABILITIES {bn(SBUX_TOTAL_LIABILITIES)}", 17, AMBER, "bold", "m")
    c.save(out, "01_own_owe_left")


def photo(day, data, tilt):
    """A print with a white frame, holding a miniature of the balance sheet."""
    from PIL import Image, ImageDraw
    w, h = 236, 306
    card = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, w * S - 1, h * S - 1], 7 * S, fill="#EDF2FA")
    d.rectangle([14 * S, 14 * S, (w - 14) * S, 236 * S], fill="#10213D")
    # Share a scale across both prints, so different amounts have comparable heights.
    base, scale = 222, 172 / max(SBUX_PREVIOUS["liabilities"], SBUX_TOTAL_LIABILITIES)
    for i, (key, color) in enumerate((("assets", BLUE), ("liabilities", AMBER))):
        x = 40 + 84 * i
        top = base - data[key] * scale
        d.rounded_rectangle([x * S, top * S, (x + 72) * S, base * S], 4 * S, fill=color)
        d.text(((x + 36) * S, (top + 18) * S), f"{data[key]/1000:.1f}", font=font(18, "bold"), fill="#0A1324", anchor="mm")
        d.text(((x + 36) * S, (base - 15) * S), ("owns", "owes")[i], font=font(14.5), fill="#0A1324", anchor="mm")
    d.text((w / 2 * S, 256 * S), day, font=font(17, "bold"), fill="#0F1D35", anchor="mm")
    d.text((w / 2 * S, 282 * S), f"left: {bn(data['equity'], 2)}", font=font(18, "bold"), fill="#B02A42", anchor="mm")
    return card.rotate(tilt, Image.Resampling.BICUBIC, expand=True)


def photo_film_photo(out):
    """Profit is one frame here. The full bridge comes from the equity statement."""
    c = Chart("Starbucks, one year and two balance sheets",
              "The income statement gives us earnings. The statement of equity fills in the rest. USD billions.",
              "Starbucks FY2026 10-K, statement of equity. Other includes stock compensation and currency effects.")
    # The strip runs behind both photographs.
    c.box(230, 190, 740, 246, "#060C18", 8)
    for x in range(244, 960, 27):
        for y in (201, 413):
            c.box(x, y, 14, 12, "#33496A", 3)
    row = SBUX_YEARS[2026]
    net, declared = row.earnings, row.dividends
    # Buybacks were zero in FY2026. Include them in other if inputs are updated.
    rest = math.fsum(row.other) - row.buybacks
    zero = 312
    for i, (name, value, color) in enumerate((("Earned", net, TEAL), ("Dividends declared", -declared, ROSE),
                                              ("Other changes", rest, BLUE))):
        x = 337 + 178 * i
        c.box(x, 226, 170, 174, "#13243F", 5)
        height = abs(value) * .0195
        c.line(x + 20, zero, x + 150, zero, MUTED)
        c.bar(x + 55, zero - height if value > 0 else zero, 60, height, color, 4, .2, True)
        c.text(x + 85, zero - height - 15 if value > 0 else zero - 16,
               f"{'+' if value > 0 else '−'}{abs(value)/1000:.2f}", 21, INK, "bold", "m")
        c.text(x + 85, 387, name, 15.5, LIGHT, align="m")
    for data, day, x, tilt in ((SBUX_PREVIOUS, "28 September 2025", 60, 4),
                               (dict(assets=SBUX_TOTAL_ASSETS, liabilities=SBUX_TOTAL_LIABILITIES,
                                     equity=SBUX_EQUITY), "27 September 2026", 874, -4)):
        card = photo(day, data, tilt)
        c.img.paste(card, (x * S, 146 * S), card)
    c.text(601, 163, f"52 weeks. {bn(SBUX_REVENUE)} of sales.", 20, INK, "bold", "m")
    # Derive the caption from the same unrounded values used to draw the bars.
    equation = f"{SBUX_PREVIOUS['equity'] / 1000:.2f}"
    for item in (net, -declared, rest):
        equation += f" {'+' if item >= 0 else '−'} {abs(item) / 1000:.2f}"
    equation += f" = {row.closing / 1000:.2f}"
    c.text(601, 470, equation.replace("-", "−"), 24, INK, "bold", "m")
    c.text(601, 503, "Opening equity + changes during the year = closing equity", 17, LIGHT, align="m")
    c.save(out, "02_photo_film_photo")


def short_date(iso_date):
    """Use English month names even on systems with a different locale."""
    day = date.fromisoformat(iso_date)
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{day.day} {months[day.month - 1]} {day.year}"


def best_buy(out):
    """Place points by actual date, including 14-week retail quarters."""
    c = Chart("Best Buy takes its annual photograph after Christmas",
              "Inventory at the end of every quarter, in billions of dollars. Amber dots are the annual reports.",
              "Best Buy 10-K and 10-Q balance sheets, February 2018 to October 2026.")
    first, last = (date.fromisoformat(BBY[i][0]).toordinal() for i in (0, -1))
    def x(day):
        return 92 + (date.fromisoformat(day).toordinal() - first) / (last - first) * 960

    def y(value):
        return 508 - value * .0365

    for v in range(0, 10001, 2500):
        c.line(92, y(v), 1052, y(v), GRID)
        c.text(80, y(v), f"${v/1000:g}", 14.5, MUTED, align="r")
    points = [(x(d), y(v)) for d, v, _ in BBY]
    c.draw.polygon([(px * S, py * S) for px, py in points] + [(1052 * S, 508 * S), (92 * S, 508 * S)],
                   fill=rgb(BLUE) + (34,))
    c.draw.line([(px * S, py * S) for px, py in points], BLUE, 3 * S, joint="curve")
    for (d, v, _), (px, py) in zip(BBY, points):
        if d[5:7] in ("01", "02"):
            c.glow(px, py, AMBER, 24)
            c.dot(px, py, AMBER, 7)
        elif d[5:7] in ("10", "11"):
            c.dot(px, py, BLUE, 5.5)
    for year in range(2019, 2027):
        c.text(x(f"{year}-01-01"), 528, str(year), 14.5, MUTED, align="m")
    before, after = holiday_pairs()[-1]
    ax, ay = x(before[0]), y(before[1])
    c.text(ax - 6, ay - 38, short_date(before[0]), 14.5, LIGHT, align="m")
    c.text(ax - 6, ay - 19, bn(before[1]), 18, INK, "bold", "m")
    bx, by = x(after[0]), y(after[1])
    c.text(bx, by + 28, bn(after[1]), 18, AMBER, "bold", "m")
    c.text(bx, by + 47, short_date(after[0]), 14.5, LIGHT, align="m")
    c.text(1066, y(BBY[-1][1]) - 9, bn(BBY[-1][1]), 18, INK, "bold")
    c.text(1066, y(BBY[-1][1]) + 11, short_date(BBY[-1][0]), 14.5, LIGHT)
    c.save(out, "03_best_buy")


def svb(out):
    """Place reported equity under the valuation gap for scale, without netting."""
    gap = SVB["htm_book"] - SVB["htm_fair"]
    proportion = gap / SVB["equity"]
    c = Chart("SVB disclosed the fair value in brackets",
              f"SVB Financial Group, 31 December 2022. The pre-tax gap was {proportion:.0%} of reported equity.",
              "SVB Financial Group 2022 10-K. Held-to-maturity securities, net of allowance. Total equity includes minority interests.")
    left, scale = 250, 890 / SVB["htm_book"]
    def x(value):
        return left + value * scale

    rows = ((190, "Carrying amount", "net amortized cost"), (300, "Fair value", "in brackets on the page"),
            (430, "Total equity", "as reported"))
    for y, head, note in rows:
        c.text(48, y - 11, head, 18, INK, "bold")
        c.text(48, y + 13, note, 15, MUTED)
    c.bar(left, 162, SVB["htm_book"] * scale, 56, BLUE)
    c.text(left + 20, 190, bn(SVB["htm_book"], 3), 25, "#0A1324", "bold")
    c.bar(left, 272, SVB["htm_fair"] * scale, 56, "#4E9FE8")
    c.text(left + 20, 300, bn(SVB["htm_fair"], 3), 25, "#0A1324", "bold")
    c.hatch(x(SVB["htm_fair"]) + 3, 272, gap * scale - 3, 56, ROSE)
    c.text(x(SVB["htm_fair"] + gap / 2), 300, bn(gap, 3), 21, INK, "bold", "m")
    # Shift the equity bar under the gap so their lengths can be compared.
    for edge in (SVB["htm_fair"], SVB["htm_book"]):
        c.dashed(x(edge), 334, x(edge), 398, MUTED, 1.2)
    c.bar(x(SVB["htm_fair"]), 402, SVB["equity"] * scale, 56, TEAL)
    c.text(x(SVB["htm_fair"] + SVB["equity"] / 2), 430, bn(SVB["equity"], 3), 21, "#0A1324", "bold", "m")
    c.text(x(SVB["htm_fair"]) - 18, 430, "Equity shown here for scale", 15, MUTED, align="r")
    elapsed = days(SVB_SNAPSHOT, SVB_CLOSURE)
    c.text(600, 513, f"Regulators closed Silicon Valley Bank {elapsed} days after year-end.",
           20, INK, "bold", "m")
    c.save(out, "04_svb_brackets")


def nine_year_bridge(out):
    """Totals start at zero. Each movement starts where the previous one ended."""
    earned, bought, declared, other = nine_years()
    c = Chart("Starbucks distributed more than it earned",
              "Changes in total equity, 1 October 2017 to 27 September 2026. Dividends are amounts declared. USD billions.",
              "Starbucks 10-Ks, statements of equity. Other: stock pay, share issues, currency and accounting changes.")
    scale = .00705

    def y(value):
        return 392 - value * scale

    for v in range(-10000, 35001, 10000):
        c.line(110, y(v), 1130, y(v), MUTED if v == 0 else GRID, 1.5 if v == 0 else 1)
        c.text(96, y(v), f"{v//1000}".replace("-", "−"), 14.5, MUTED, align="r")
    level, w = 0, 118
    steps = (("Left in 2017", SBUX_START, BLUE, True), ("Earned", earned, TEAL, False),
             ("Buybacks", -bought, AMBER, False), ("Dividends", -declared, AMBER, False),
             ("Other", other, TEAL, False), ("Left in 2026", SBUX_EQUITY, ROSE, True))
    for i, (name, value, color, total) in enumerate(steps):
        x = 145 + 168 * i
        start = 0 if total else level
        end = value if total else level + value
        c.bar(x, y(max(start, end)), w, abs(value) * scale, color, 5, .25, True)
        above = value > 0
        # The closing deficit ends just above the -10 grid line. Drop its label below the line.
        below = 33 if total else 18
        c.text(x + w / 2, y(max(start, end)) - 17 if above else y(min(start, end)) + below,
               f"{'+' if above and not total else ''}{value/1000:.2f}".replace("-", "−"), 22, INK, "bold", "m")
        c.text(x + w / 2, 535, name, 16.5, LIGHT, "bold" if total else "regular", "m")
        if i < len(steps) - 1:
            c.dashed(x + w + 3, y(end), x + 165, y(end), MUTED, 1.2, 5, 5)
        level = end
    c.save(out, "05_where_it_went")


def book_and_market(out):
    """Anchor book and market bars at zero. Negative book equity extends left."""
    c = Chart("What the photograph says and what the market pays",
              "Shareholders' equity next to market value, in billions of dollars.",
              "September 2026 filings. Estimated market caps use reported share counts and 22 Dec 2026 closing prices.")
    zero = 350
    scale = 646 / max(m["shares"] * m["price"] for m in MARKET.values())
    c.line(zero, 140, zero, 536, MUTED, 1.5)
    fraction = (KRAFT["goodwill"] + KRAFT["intangibles"]) / KRAFT["assets"]
    notes = {"Starbucks": "Its home-grown brand has no separate line on the balance sheet.",
             "Kraft Heinz": f"Goodwill and other intangibles account for {fraction:.0%} of assets."}
    for i, (name, m) in enumerate(MARKET.items()):
        top = 136 + 208 * i
        cap = m["shares"] * m["price"]
        c.text(48, top + 43, name, 23, INK, "bold")
        for j, (label, value, color) in enumerate((("Book value", m["book"], AMBER), ("Market cap", cap, BLUE))):
            y = top + 20 + 62 * j
            width = abs(value) * scale
            c.bar(zero if value > 0 else zero - width, y, width, 46, color, 5, .25)
            edge = zero + (width if value > 0 else 0) + 14
            c.text(edge, y + 23, bn(value), 24, INK, "bold")
            c.text(284, y + 24, label, 16, LIGHT, align="r")
        c.text(zero + 14, top + 160, notes[name], 16.5, MUTED)
    c.line(48, 336, 1152, 336, GRID)
    c.save(out, "06_book_and_market")


def current_ratio(out):
    """Show dated examples. The reference line means equal balances, not cash flows."""
    c = Chart("A current ratio above 1 can still leave a retailer short",
              "Current assets divided by current liabilities. Dates show when each balance sheet was taken.",
              "Selected 10-K and 10-Q reports. The groups cover different years and cannot predict bankruptcy.")
    origin, scale = 324, 218
    boundary = origin + scale
    c.text(48, 144, "Before Chapter 11", 17, AMBER, "bold")
    c.text(48, 344, "2026 comparisons", 17, BLUE, "bold")
    c.dashed(boundary, 157, boundary, 533, LIGHT, 1.5)
    c.text(boundary + 12, 144, "1.0 means current assets equal current liabilities", 16, LIGHT)
    for i, (name, assets, liabilities, when, filing) in enumerate(RATIOS):
        ratio, color = assets / liabilities, AMBER if filing else BLUE
        y = 181 + 39 * i + (0 if filing else 42)
        end = origin + ratio * scale
        c.text(48, y, name, 18, INK, "bold")
        c.text(300, y, when, 15, LIGHT, align="r")
        c.bar(origin, y - 12, end - origin, 24, color, 5, .42)
        c.text(end - 10, y, f"{ratio:.2f}", 18, "#0A1324", "bold", "r")
        if filing:
            c.text(end + 14, y, f"filed {days(when, filing)} days later", 16, LIGHT)
        elif name == "Costco":
            owed = COSTCO[when]["dividend_payable"]
            c.text(boundary + 14, y, f"Includes a {bn(owed)} dividend payable", 16, LIGHT)
    c.save(out, "07_current_ratio")


def card_and_coffee(out):
    """Compare the two snapshots with activity on each day, in actual dollars."""
    assets, owed, equity = card_example()
    c = Chart(f"When does a ${LOAD} card top-up become revenue?",
              "A simplified coffee shop. The first three rows track the effect of this card on the balance sheet.",
              "Illustration in dollars. Ingredients were on hand. Other costs, taxes and rewards are omitted.")
    # At both dates, measure changes from the same starting point. Only the
    # final row is activity during one day, like a line on the income statement.
    left, right = 589, 969
    c.box(407, 132, 365, 58, "#1B3952", 9)
    c.box(787, 132, 365, 58, "#1A4350", 9)
    c.text(48, 161, "From the shop's side", 20, LIGHT, "bold")
    c.text(left, 161, f"Sunday  /  Load ${LOAD}", 21, BLUE, "bold", "m")
    c.text(right, 161, f"Monday  /  Spend ${DRINK}", 21, TEAL, "bold", "m")
    rows = (
        ("Cash received to date", f"+${LOAD}", f"+${LOAD}", "no new cash"),
        ("Change in inventory", "$0", f"−${INGREDIENTS}", "ingredients"),
        ("Amount still owed in drinks", f"${LOAD}", f"${owed}", "card balance"),
        ("Revenue that day", "$0", f"${DRINK}", "one coffee"),
    )
    for index, (label, sunday, monday, note) in enumerate(rows):
        y = 223 + 63 * index
        if index == 3:
            c.box(36, y - 29, 1128, 58, (84, 221, 192, 22), 6)
        c.text(48, y, label, 21, TEAL if index == 3 else INK, "bold", limit=350)
        c.text(left, y, sunday, 25, INK, "bold", "m")
        c.text(right - 78, y, monday, 25, INK, "bold", "r")
        c.text(right - 54, y, note, 18, LIGHT)
        if index < 2:
            c.line(48, y + 31, 1152, y + 31)
    c.text(600, 475, "Change since before the top-up, after Monday's coffee", 18, LIGHT, align="m")
    c.text(600, 515, f"+${assets} assets  =  +${owed} liabilities  +  ${equity} increase in equity",
           25, INK, "bold", "m")
    c.save(out, "08_card_and_coffee")


def main():
    """Always validate first. Keep 'numbers' usable on a bare Python install."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", choices=("all", "numbers", "deficits"), default="all",
                        help="all renders eight charts, numbers only checks and prints the calculations, "
                             "deficits counts large SEC filers with negative equity")
    parser.add_argument("--out", type=Path, default=HERE / "charts",
                        help="destination directory for the PNG and WebP files")
    args = parser.parse_args()
    if args.mode == "deficits":
        try:
            count_deficits()
        except OSError as exc:  # URLError and timeouts are both OSError
            parser.error(f"Could not reach EDGAR: {exc}")
        return
    try:
        check()
    except ValueError as exc:
        parser.error(str(exc))
    if args.mode == "numbers":
        return
    try:
        from PIL import features
    except ImportError:
        parser.error('Rendering needs Pillow. Run: python -m pip install "Pillow>=10.1"')
    if not all(features.check(name) for name in ("webp", "freetype2")):
        parser.error("Use a Pillow build that supports WebP and FreeType.")
    if args.out.exists() and not args.out.is_dir():
        parser.error(f"Output path is not a directory: {args.out}")
    charts = (own_owe_left, photo_film_photo, best_buy, svb, nine_year_bridge,
              book_and_market, current_ratio, card_and_coffee)
    print(f"\nRendering {len(charts)} charts in {args.out.resolve()}")
    for draw in charts:
        draw(args.out)


if __name__ == "__main__":
    main()
