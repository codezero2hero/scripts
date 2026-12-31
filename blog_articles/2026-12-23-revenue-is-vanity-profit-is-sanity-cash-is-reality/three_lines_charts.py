"""CodeZero2Hero | Revenue Is Vanity, Profit Is Sanity, Cash Is Reality.

Super Micro Computer (SMCI), Python 3.10 or later. Run from this folder.

    python three_lines_charts.py numbers
    python three_lines_charts.py check --facts smci_sec_excerpt.json
    python three_lines_charts.py check     # live, requires SEC_USER_AGENT
    python -m pip install "Pillow>=10.1"
    python three_lines_charts.py --out charts
    python three_lines_charts.py charts --data-cover

For a live check, set SEC_USER_AGENT to your name or organization and a real
contact email in your environment. One request fetches every XBRL concept used here.
No stock-price service, API key or network is needed for offline use.

All financial inputs are USD millions unless otherwise marked. The filings
report thousands, so the third decimal is significant. Round for display only.
Supermicro's fiscal year runs from 1 July to 30 June.
Have fun!
"""

import argparse
import json
import math
import os
import urllib.request
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
CIK = 1375365
SEC_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK:010d}.json"

# Annual income and cash flows, FY2026 10-K, accession 0001375365-26-000022.
# 'cash' always means operating cash flow, never the closing bank balance.
ANNUAL = {
    2024: dict(revenue=14_989.251, profit=1_152.666, cash=-2_485.972, capex=124.279),
    2025: dict(revenue=21_972.042, profit=1_048.854, cash=1_659.524, capex=127.214),
    2026: dict(revenue=39_063.072, profit=2_230.453, cash=-6_809.886, capex=161.999),
}
COST_OF_SALES_2026 = 34_835.821

# The indirect cash flow statement starts with net income. Positive adjustments
# raise operating cash flow relative to earnings. Some noncash items are gains.
NONCASH = {
    "Depreciation and amortization": 53.673,
    "Amortization of right-of-use assets": 36.594,
    "Debt discount and issuance cost amortization": 25.889,
    "Inventory write-down": 188.110,
    "Stock compensation": 412.115,
    "Investment impairment and disposal, net": 0.414,
    "Equity investee loss": 2.482,
    "Unrealized currency loss": 0.976,
    "Deferred income taxes": -95.367,
    "Other noncash income, net": -16.956,
}
OTHER_OPERATING = {
    "Prepaid expenses and other assets": -356.230,
    "Accrued liabilities": 406.200,
    "Income taxes payable": 213.532,
    "Other long-term liabilities": 42.940,
}
# Use the filing's operating adjustments directly. Subtracting two balance
# sheets can give different results because of noncash changes and transfers.
INVENTORY_EFFECT = -8_876.747
BRIDGE = (
    ("Net income", ANNUAL[2026]["profit"]),
    ("Noncash items", sum(NONCASH.values())),
    ("Inventory", INVENTORY_EFFECT),
    ("Receivables", -3_921.872),
    ("Accounts payable", 963.258),
    ("Deferred revenue", 1_880.650),
    ("Other changes", sum(OTHER_OPERATING.values())),
)

# The cash flow statement includes restricted cash. The first balance sheet
# line excludes it. Reconcile each definition with its own opening balance.
CASH_OPEN, CASH_CLOSE = 5_172.301, 7_631.536
UNRESTRICTED = (5_169.911, 7_521.474)
RESTRICTED = (2.390, 110.062)
NET_FINANCING, NET_INVESTING, FX_EFFECT = 9_478.755, -200.279, -9.355
CAME_IN = (
    ("Preferred shares", 4_231.640),
    ("Net new loans", 4_468.808 - 520.510),
    ("Common shares", 1_406.953),
)
# Option exercises are an inflow. Net them against the smaller financing costs.
OTHER_FINANCING = 46.260 - 23.483 - 129.881 - 0.996 - 0.036
# Uses are positive here so verify() can check sources less uses against the change in cash.
WENT_OUT = (
    ("Operations", -ANNUAL[2026]["cash"]),
    ("Net investing", -NET_INVESTING),
    ("Other, net", -(OTHER_FINANCING + FX_EFFECT)),
)
COMMON_SHARES = (594.137, 656.882)  # million shares outstanding at June year ends


class Quarter(NamedTuple):
    """Sales and profit cover three months. Only cash is year to date."""

    end: date
    revenue: float
    profit: float
    ytd_cash: float
    payable: float  # balance at quarter end, not the cash flow adjustment

    @property
    def label(self):
        return f"{('Mar', 'Jun', 'Sep', 'Dec')[self.end.month // 3 - 1]} {self.end.year}"


# 10-Q accessions 0001375365-25-000030, -26-000007, -26-000014, -26-000027.
# June uses the annual filing and the fourth-quarter release (-26-000021).
QUARTERS = (
    Quarter(date(2025, 9, 30), 5_017.790, 168.285, -917.523, 1_279.667),
    Quarter(date(2025, 12, 31), 12_682.491, 400.564, -941.421, 13_753.207),
    Quarter(date(2026, 3, 31), 10_243.014, 483.387, -7_556.847, 3_686.991),
    Quarter(date(2026, 6, 30), 11_119.777, 1_178.217, -6_809.886, 2_247.003),
    Quarter(date(2026, 9, 30), 19_945.832, 1_594.205, -434.021, 2_727.379),
)
OPEN_PAYABLE = 1_281.977

# Note 6, Balance Sheet Components. Each row is a point in time. Keep the
# reported total separately so verify() can catch a transposed component.
# Date: finished goods, work in process, purchased parts/raw materials, total.
INVENTORY = {
    date(2025, 6, 30): (3_465.352, 674.613, 540.410, 4_680.375),
    date(2025, 9, 30): (3_877.754, 1_259.183, 593.065, 5_730.002),
    date(2025, 12, 31): (7_510.625, 2_331.526, 753.297, 10_595.448),
    date(2026, 3, 31): (8_154.074, 1_991.524, 957.778, 11_103.376),
    date(2026, 6, 30): (10_275.998, 1_677.898, 942.053, 12_895.949),
    date(2026, 9, 30): (11_591.231, 2_313.250, 1_149.159, 15_053.640),
}

# Purchase Commitments, in the Commitments and Contingencies note (Note 15 in
# the FY2026 10-K). USD BILLIONS, as rounded by the company. Non-cancelable, mostly due within twelve months, and
# off the balance sheet until the goods or services are received.
COMMITMENTS = {
    date(2025, 6, 30): 1.6, date(2025, 9, 30): 11.6, date(2025, 12, 31): 3.9,
    date(2026, 3, 31): 10.1, date(2026, 6, 30): 34.2, date(2026, 9, 30): 33.3,
}
# Inventory valuation write-downs, cash flow statement, FY2026 10-K.
WRITE_DOWNS = {2025: 232.083, 2026: 188.110}

# As first published, then as restated or audited. 2015 and 2016: original Forms 10-K
# against the restated figures in the fiscal 2017 Form 10-K filed on 17 May
# 2019 (0001375365-19-000039). 2024: unaudited press release of 6 Aug 2024
# against the audited Form 10-K of 25 Feb 2025 (0001375365-25-000004).
CORRECTIONS = {
    2015: dict(revenue=(1_991.155, 1_954.353), profit=(101.863, 92.555), cash=(-44.636, -46.125)),
    2016: dict(revenue=(2_215.573, 2_225.022), profit=(72.021, 72.081), cash=(107.509, 107.987)),
    2024: dict(revenue=(14_942.854, 14_989.251), profit=(1_208.149, 1_152.666), cash=(-2_479.437, -2_485.972)),
}

# Net income and operating cash flow. Use restated FY2015 and FY2016.
# Later comparisons come from the FY2019, FY2020, FY2023 and FY2026 10-Ks.
HISTORY = {
    2015: (92.555, -46.125), 2016: (72.081, 107.987), 2017: (66.854, -96.188), 2018: (46.165, 84.347),
    2019: (71.918, 262.554), 2020: (84.308, -30.334), 2021: (111.865, 122.955), 2022: (285.163, -440.801),
    2023: (639.998, 663.580), 2024: (1_152.666, -2_485.972), 2025: (1_048.854, 1_659.524),
    2026: (2_230.453, -6_809.886),
}

# Days reported by the company for the June 2026 quarter.
DAYS_INVENTORY, DAYS_TO_COLLECT, DAYS_TO_PAY = 119, 59, 29


def growth(new, old):
    """Percentage change, used only with a positive base."""
    if old <= 0:
        raise ValueError("Growth needs a positive starting value.")
    return 100 * (new / old - 1)


def quarterly_cash(quarters=QUARTERS):
    """Remove prior YTD cash within each July-June year, never across years."""
    flows = []
    previous = None
    for q in quarters:
        # A missing quarter would turn a six-month change into a quarterly flow.
        if q.end.month not in (3, 6, 9, 12):
            raise ValueError(f"Invalid fiscal quarter: {q.end}")
        if previous is not None:
            months = 12 * (q.end.year - previous.end.year) + q.end.month - previous.end.month
            if months != 3:
                raise ValueError(f"Missing or out-of-order quarter before {q.end}")
        if q.end.month == 9:
            flows.append(q.ytd_cash)
        elif previous is None:
            raise ValueError("Start with the September quarter to isolate quarterly cash.")
        else:
            flows.append(q.ytd_cash - previous.ytd_cash)
        previous = q
    return flows


def cumulative():
    """Accumulate the flows from FY2015. The starting balance is zero by design."""
    profit = cash = 0.0
    rows = []
    for year, (earnings, operating_cash) in sorted(HISTORY.items()):
        profit += earnings
        cash += operating_cash
        rows.append((year, profit, cash))
    return rows


def inventory_growth():
    """Compare June with June. September belongs to the next fiscal year."""
    opening, closing = INVENTORY[date(2025, 6, 30)], INVENTORY[date(2026, 6, 30)]
    finished = closing[0] - opening[0]
    total = closing[-1] - opening[-1]
    return finished, total, 100 * finished / total


def reconcile(label, actual, expected):
    """Allow floating-point noise, never a discrepancy of one reported $1,000."""
    if not math.isclose(actual, expected, abs_tol=0.0005, rel_tol=0):
        raise ValueError(f"{label}: calculated {actual:,.3f}, expected {expected:,.3f} million")


def verify():
    """Check independent totals before printing, plotting or contacting EDGAR."""
    reconcile("Profit to operating cash", sum(v for _, v in BRIDGE), ANNUAL[2026]["cash"])
    raised = sum(v for _, v in CAME_IN)
    reconcile("Financing", raised + OTHER_FINANCING, NET_FINANCING)
    reconcile("Cash roll-forward", CASH_OPEN + raised - sum(v for _, v in WENT_OUT), CASH_CLOSE)
    for i, total in enumerate((CASH_OPEN, CASH_CLOSE)):
        reconcile("Cash including restrictions", UNRESTRICTED[i] + RESTRICTED[i], total)
    for end, row in INVENTORY.items():
        reconcile(f"Inventory on {end}", sum(row[:3]), row[3])
    if sorted(COMMITMENTS) != sorted(INVENTORY):
        raise ValueError("Inventory and purchase commitments must cover the same dates.")
    reconcile("Fiscal 2026 write-down", NONCASH["Inventory write-down"], WRITE_DOWNS[2026])
    if sorted(HISTORY) != list(range(2015, 2027)):
        raise ValueError("The history must cover every fiscal year from 2015 through 2026.")
    for year, row in ANNUAL.items():
        for key, value in zip(("profit", "cash"), HISTORY[year]):
            reconcile(f"{year} {key}", row[key], value)
    for year, changes in CORRECTIONS.items():
        for key, value in zip(("profit", "cash"), HISTORY[year]):
            reconcile(f"Final {year} {key}", changes[key][1], value)
    reconcile("Final 2024 sales", CORRECTIONS[2024]["revenue"][1], ANNUAL[2024]["revenue"])
    # Do not silently include the first quarter of FY2027 in the FY2026 totals.
    flows = quarterly_cash()
    fy = [(q, flow) for q, flow in zip(QUARTERS, flows) if date(2025, 7, 1) <= q.end <= date(2026, 6, 30)]
    if len(fy) != 4:
        raise ValueError("Four FY2026 quarters required.")
    for key in ("revenue", "profit"):
        reconcile(f"Quarterly {key}", sum(getattr(q, key) for q, _ in fy), ANNUAL[2026][key])
    reconcile("Quarterly cash", sum(flow for _, flow in fy), ANNUAL[2026]["cash"])


def numbers():
    """Print amounts in USD millions unless explicitly labeled."""
    print("THREE YEARS ($ millions)")
    for year, row in ANNUAL.items():
        print(f"  {year}: revenue {row['revenue']:,.1f}  profit {row['profit']:,.1f}  cash {row['cash']:,.1f}"
              f"  after capex {row['cash'] - row['capex']:,.1f}")
    for a, b in ((2024, 2025), (2025, 2026)):
        print(f"  {b} vs {a}: revenue {growth(ANNUAL[b]['revenue'], ANNUAL[a]['revenue']):+.1f}%,"
              f" profit {growth(ANNUAL[b]['profit'], ANNUAL[a]['profit']):+.1f}%")
    three = [sum(r[k] for r in ANNUAL.values()) for k in ("profit", "cash", "capex")]
    print(f"  Three-year sum: profit {three[0]:,.0f}, cash {three[1]:,.0f}, after capex {three[1]-three[2]:,.0f}")

    cost = 100 * COST_OF_SALES_2026 / ANNUAL[2026]["revenue"]
    print(f"\nA $100 SERVER: cost ${cost:.2f}, gross profit ${100-cost:.2f}, "
          f"net profit ${100*ANNUAL[2026]['profit']/ANNUAL[2026]['revenue']:.2f}")
    print(f"  Paid on day {DAYS_TO_PAY}, shipped on day {DAYS_INVENTORY}, collected on day "
          f"{DAYS_INVENTORY+DAYS_TO_COLLECT}: {DAYS_INVENTORY+DAYS_TO_COLLECT-DAYS_TO_PAY} days out of pocket")

    # Round this hypothetical order to cents first: the follow-up order
    # consists of two identical invoices for parts at this unit cost.
    unit_cost = round(cost, 2)
    print(f"  Two more servers cost ${2*unit_cost:.2f}. Total funding needed: ${3*unit_cost:.2f}.")
    print(f"  If booked too early: ${100-unit_cost:.2f} - $100 + ${unit_cost:.2f} = $0 cash effect.")

    print("\nFROM PROFIT TO CASH, FISCAL 2026")
    running = 0
    for label, value in BRIDGE:
        running += value
        print(f"  {label:20} {value:+10,.1f}   running {running:+10,.1f}")

    print("\nWHO PAID, FISCAL 2026")
    for label, value in CAME_IN:
        print(f"  in   {label:26} {value:9,.1f}")
    for label, value in WENT_OUT:
        print(f"  out  {label:26} {value:9,.1f}")
    print(f"  cash {CASH_OPEN:,.1f} to {CASH_CLOSE:,.1f} ({CASH_CLOSE-CASH_OPEN:+,.1f}), "
          f"raised {sum(v for _, v in CAME_IN):,.1f}")

    print("\nQUARTERS")
    before = OPEN_PAYABLE
    for q, cash in zip(QUARTERS, quarterly_cash()):
        label, revenue, profit, payable = q.label, q.revenue, q.profit, q.payable
        print(f"  {label}: revenue {revenue:9,.1f}  profit {profit:8,.1f}  cash {cash:+9,.1f}"
              f"  payables {payable:9,.1f} ({payable-before:+,.0f})")
        before = payable

    print("\nCORRECTIONS (after minus before)")
    for year, lines in CORRECTIONS.items():
        print(f"  {year}: " + "  ".join(f"{k} {b-a:+.1f} ({100*(b-a)/abs(a):+.1f}%)" for k, (a, b) in lines.items()))

    print("\nCUMULATIVE ($ millions)")
    for year, profit, cash in cumulative():
        print(f"  {year}: profit {profit:10,.3f}  cash {cash:10,.3f}")

    # The single-server example ends at gross profit. Annual operating cash
    # per $100 also captures all the other servers and outstanding invoices.
    per_hundred = 100 * ANNUAL[2026]['cash'] / ANNUAL[2026]['revenue']
    print(f"  FY2026 operating cash per $100 sold: {money_plain(round(per_hundred, 2))}")
    for year, profit, cash in cumulative():
        if year in (2023, 2025, 2026):
            print(f"  Through FY{year}: net income {profit:,.3f}, operating cash {cash:,.3f},"
                  f" gap {profit - cash:,.3f}, cash / profit {100 * cash / profit:.1f}%")
    print(f"  FY2026 alone added {ANNUAL[2026]['profit'] - ANNUAL[2026]['cash']:,.3f} to the gap.")
    print(f"  Common shares outstanding: {growth(COMMON_SHARES[1], COMMON_SHARES[0]):+.1f}%")
    print(f"  Net financing: {NET_FINANCING:,.3f}, cash increase incl. restricted: {CASH_CLOSE-CASH_OPEN:,.3f}")
    finished, total, share = inventory_growth()
    print("\nINVENTORY AT PERIOD END ($ millions)")
    for end, (goods, wip, parts, balance) in INVENTORY.items():
        print(f"  {end}: finished {goods:10,.3f}  in process {wip:9,.3f}  parts {parts:9,.3f}  total {balance:10,.3f}")
    print(f"  Finished goods rose {finished:,.3f} of {total:,.3f} in FY2026 ({share:.1f}%).")
    difference = -INVENTORY_EFFECT - total
    transfer_to_ppe = 7.304  # 10-K, supplemental cash flow disclosures
    residual = difference - NONCASH["Inventory write-down"] - transfer_to_ppe
    print(f"  Inventory adjustment magnitude less balance increase: {difference:,.3f}")
    print(f"  Remaining after write-down and transfer to equipment: {residual:,.3f}")
    # That residual numerically matches another current asset in Note 6.
    # The filing does not explicitly identify it as a transfer from inventory.
    print("  Write-downs: " + ", ".join(f"FY{y} {v:,.3f}" for y, v in WRITE_DOWNS.items()))

    print("\nPROMISED PURCHASES ($ billions, off the balance sheet)")
    for end, value in COMMITMENTS.items():
        print(f"  {end}: commitments {value:5.1f}  inventory {INVENTORY[end][-1] / 1000:5.1f}")


# SEC Company Facts contains annual, quarterly and year-to-date observations.
# Separate duration facts (earnings, cash flows, sales) from instant facts
# (inventory). The fiscal-year tag on a comparative can be the filing year.
INVENTORY_TAGS = (
    "InventoryFinishedGoodsNetOfReserves", "InventoryWorkInProcessNetOfReserves",
    "InventoryRawMaterialsAndSuppliesNetOfReserves", "InventoryNet",
)


def comparisons():
    """Yield the concept, period and local figure for each independent check."""
    for year, (profit, cash) in HISTORY.items():
        start, end = f"{year - 1}-07-01", f"{year}-06-30"
        yield "NetIncomeLoss", start, end, profit
        yield "NetCashProvidedByUsedInOperatingActivities", start, end, cash
        if year in ANNUAL:
            yield "RevenueFromContractWithCustomerExcludingAssessedTax", start, end, ANNUAL[year]["revenue"]
    for end, balances in INVENTORY.items():
        for tag, value in zip(INVENTORY_TAGS, balances):
            yield tag, None, end.isoformat(), value
    for year, value in WRITE_DOWNS.items():
        yield "InventoryWriteDown", f"{year - 1}-07-01", f"{year}-06-30", value
    for end, billions in COMMITMENTS.items():
        yield "PurchaseObligation", None, end.isoformat(), billions * 1000


def latest_fact(facts, tag, start, end):
    """Select the latest matching filing, including restated comparative data."""
    entries = facts.get(tag, {}).get("units", {}).get("USD", [])
    forms = ("10-K", "10-K/A") if start else ("10-K", "10-K/A", "10-Q", "10-Q/A")
    matches = (item for item in entries if item.get("form") in forms
               and item.get("start") == start and item.get("end") == end)
    return max(matches, key=lambda item: (item["filed"], item.get("accn", "")), default=None)


def read_facts(path=None):
    """Load a saved JSON file or make one identified request to the SEC."""
    if path:
        with path.open(encoding="utf-8") as source:
            data = json.load(source)
    else:
        agent = os.environ.get("SEC_USER_AGENT", "").strip()
        if "@" not in agent or "example.com" in agent.lower():
            raise ValueError("Set SEC_USER_AGENT to your name and contact email, or use check --facts FILE.")
        request = urllib.request.Request(SEC_URL, headers={"User-Agent": agent, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)
    if int(data["cik"]) != CIK:
        raise ValueError(f"Expected Super Micro Computer, CIK {CIK}.")
    return data["facts"]["us-gaap"]


def check(path=None):
    """Compare actual dollars, flag missing observations and fail on differences."""
    facts = read_facts(path)
    errors = 0
    count = 0
    for tag, start, end, local in comparisons():
        count += 1
        fact = latest_fact(facts, tag, start, end)
        # Convert local millions back to whole dollars. A missing value is
        # different from a reported zero and should never print as zero.
        expected = round(local * 1_000_000)
        if fact is None:
            result = "MISSING"
        elif fact["val"] != expected:
            result = f"DIFFERENT: SEC {fact['val']:,}, local {expected:,} USD"
        else:
            result = "ok"
        errors += result != "ok"
        print(f"{end}  {tag:50}  {result}")
    print(f"{count - errors}/{count} checks passed. Source: {path or SEC_URL}")
    return 1 if errors else 0


# Chart utilities. All coordinates below are in final 1200 x 600 pixels.


W, H, S = 1200, 600, 2                       # final size, drawn at double size
REVENUE, PROFIT, CASH = "#4A9BF0", "#D98A1F", "#1FAF93"
OUT, NEUTRAL, HAZE = "#EA5A6F", "#7F95B8", "#4F62D8"
INK, SOFT, MUTED = "#F4F7FD", "#C3D0E4", "#92A5C2"
GRID, PANEL, TOP, BOTTOM = "#2A3D5C", "#16294A", "#0A1325", "#142744"


def rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def money(value, digits=1, sign=False):
    """$ billions with a proper minus sign."""
    mark = "\u2212" if value < 0 else ("+" if sign else "")
    return f"{mark}${abs(value):.{digits}f}B"


@lru_cache(maxsize=None)
def font(size, weight):
    """Try installed fonts before the scalable Pillow fallback. Cache by size and weight."""
    from PIL import ImageFont
    names = {
        "bold": ("InterDisplay-Bold.otf", "Inter-Bold.otf", "Inter-Bold.ttf", "segoeuib.ttf", "Arial Bold.ttf",
                 "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "semi": ("Inter-SemiBold.otf", "Inter-SemiBold.ttf", "seguisb.ttf", "Arial Bold.ttf", "arialbd.ttf",
                 "DejaVuSans-Bold.ttf"),
        "text": ("Inter-Regular.otf", "Inter-Regular.ttf", "segoeui.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf"),
    }[weight]
    for name in names:
        try:
            return ImageFont.truetype(name, size * S)
        except OSError:
            continue
    return ImageFont.load_default(size=size * S)


class Chart:
    """Coordinates are final pixels, measured from the top left corner."""

    def __init__(self, title="", sub="", source="", glows=((180, 40, REVENUE), (1080, 560, CASH))):
        from PIL import Image, ImageDraw, ImageFilter
        # Draw at double resolution, then downsample once for crisp text and fine lines.
        base = Image.new("RGB", (1, 256))
        for y in range(256):
            base.putpixel((0, y), mix(TOP, BOTTOM, y / 255))
        self.img = base.resize((W * S, H * S), Image.Resampling.BICUBIC)
        # A low-resolution mask is enough for the subtle background lighting.
        light = Image.new("L", (W // 4, H // 4), 0)
        for x, y, color in glows:
            light.paste(0, (0, 0, W // 4, H // 4))
            ImageDraw.Draw(light).ellipse([(x - 230) // 4, (y - 170) // 4, (x + 230) // 4, (y + 170) // 4], fill=46)
            soft = light.filter(ImageFilter.GaussianBlur(34)).resize(self.img.size, Image.Resampling.BICUBIC)
            self.img.paste(Image.new("RGB", self.img.size, rgb(color)), mask=soft)
        self.draw = ImageDraw.Draw(self.img, "RGBA")
        if title:
            self.text(48, 53, title, 32, INK, "bold", limit=1104)
            self.text(48, 94, sub, 17, SOFT, limit=1104)
        self.line([(48, 552), (1152, 552)], GRID, 1)
        self.text(48, 575, source, 13, MUTED, limit=900)
        self.text(1152, 575, "codezero2hero.com", 14, INK, "semi", "r")

    def width(self, msg, size, weight="text"):
        return self.draw.textlength(msg, font=font(size, weight)) / S

    def text(self, x, y, msg, size=16, color=SOFT, weight="text", align="l", limit=None):
        # Fit short captions across platforms without depending on one font family.
        while limit and size > 10 and self.width(msg, size, weight) > limit:
            size -= 1
        self.draw.text((x * S, y * S), msg, font=font(size, weight), fill=color, anchor=align + "m")

    def line(self, points, color=GRID, width=1):
        self.draw.line([(x * S, y * S) for x, y in points], fill=color, width=round(width * S), joint="curve")

    def dash(self, x1, y1, x2, y2, color=SOFT, width=1.5, on=6, off=4):
        length = max(abs(x2 - x1), abs(y2 - y1))
        at = 0
        while at < length:
            end = min(at + on, length)
            self.line([(x1 + (x2 - x1) * at / length, y1 + (y2 - y1) * at / length),
                       (x1 + (x2 - x1) * end / length, y1 + (y2 - y1) * end / length)], color, width)
            at += on + off

    def wash(self, box, color, alpha):
        self.draw.rectangle([v * S for v in box], fill=(*rgb(color), alpha))

    def card(self, x, y, width, height, radius=14, alpha=150):
        self.draw.rounded_rectangle([v * S for v in (x, y, x + width, y + height)], radius * S,
                                    fill=(*rgb(PANEL), alpha), outline=(*rgb("#35507A"), 150), width=S)

    def bar(self, x1, y1, x2, y2, color, end=None, radius=5):
        """Gradient bar. Only the data end is rounded, the baseline stays square."""
        from PIL import Image, ImageDraw
        x1, x2, y1, y2 = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        w, h = max(2, round((x2 - x1) * S)), max(2, round((y2 - y1) * S))
        upright = end in ("top", "bottom", None)
        strip = Image.new("RGB", (1, 64) if upright else (64, 1))
        for i in range(64):
            t = i / 63
            shade = {"top": 1 - t, "bottom": t, "left": 1 - t, "right": t, None: .5}[end]
            strip.putpixel((0, i) if upright else (i, 0), mix(color, "#FFFFFF", .16 * shade))
        mask = Image.new("L", (w, h), 0)
        corners = {"top": (1, 1, 0, 0), "bottom": (0, 0, 1, 1), "left": (1, 0, 0, 1),
                   "right": (0, 1, 1, 0), None: (0, 0, 0, 0)}[end]
        r = max(0, min(radius * S, w // 2 - 2, h // 2 - 2))
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255, corners=tuple(map(bool, corners)))
        self.img.paste(strip.resize((w, h)), (round(x1 * S), round(y1 * S)), mask)

    def dot(self, x, y, color, radius=6):
        for r, c in ((radius + 2.5, mix(TOP, BOTTOM, .5)), (radius, color)):
            self.draw.ellipse([v * S for v in (x - r, y - r, x + r, y + r)], fill=c)

    def glow(self, points, color, width=3):
        """A line with a soft halo."""
        from PIL import Image, ImageDraw, ImageFilter
        halo = Image.new("L", (W, H), 0)
        ImageDraw.Draw(halo).line(points, fill=150, width=9, joint="curve")
        halo = halo.filter(ImageFilter.GaussianBlur(9)).resize(self.img.size, Image.Resampling.BICUBIC)
        self.img.paste(Image.new("RGB", self.img.size, rgb(color)), mask=halo)
        self.line(points, color, width)

    def save(self, out, stem):
        """Export once from the same raster so PNG and WebP have identical layouts."""
        from PIL import Image
        out.mkdir(parents=True, exist_ok=True)
        img = self.img.resize((W, H), Image.Resampling.LANCZOS)
        img.save(out / f"{stem}.png", optimize=True)
        img.save(out / f"{stem}.webp", quality=93, method=6)
        print(f"  {stem}")


def cover(out):
    """Optional numerical alternative. The blog already provides the headline."""
    c = Chart("Supermicro", "Fiscal year ended 30 June 2026  /  USD billions",
              "Super Micro Computer, Inc.  /  Form 10-K  /  Consolidated statements of operations and cash flows")
    row = ANNUAL[2026]
    for i, (name, key, color, note) in enumerate((
            ("Net sales", "revenue", REVENUE, "Revenue recognized"),
            ("Net income", "profit", PROFIT, "Profit after tax"),
            ("Operating cash flow", "cash", CASH, "Cash used by operations"))):
        x = 48 + i * 376
        c.bar(x, 172, x + 316, 179, color)
        c.text(x, 230, name, 24, INK, "bold", limit=320)
        c.text(x, 326, money(row[key] / 1000, 2), 64, color, "bold", limit=330)
        c.text(x, 420, note, 18)
    c.save(out, "00_cover")


def three_stories(out):
    # Bar heights are comparable within a panel. Revenue is much larger than
    # income, so a shared vertical scale would obscure the change in profit.
    c = Chart("Supermicro sold more each year. Cash swung both ways.",
              "Supermicro, fiscal years ending in June, billions of dollars. Each panel has its own scale.",
              "Super Micro Computer, Form 10-K for fiscal 2026")
    panels = (("Revenue", "revenue", REVENUE, "Sales rose 78% in FY2026"),
              ("Net income", "profit", PROFIT, "Profit fell 9%, then rose 113%"),
              ("Cash from operations", "cash", CASH, "Only FY2025 brought cash in"))
    for i, (title, key, color, verdict) in enumerate(panels):
        x = 48 + i * 376
        c.card(x, 126, 352, 408)
        c.bar(x + 24, 150, x + 38, 164, color, None)
        c.text(x + 48, 157, title, 19, INK, "semi")
        c.text(x + 24, 187, verdict, 16, SOFT)
        values = [ANNUAL[y][key] / 1000 for y in (2024, 2025, 2026)]
        zero = 480 if min(values) >= 0 else 282
        scale = (222 if min(values) >= 0 else 178) / max(abs(v) for v in values)
        c.line([(x + 24, zero), (x + 328, zero)], MUTED, 1)
        for k, (year, value) in enumerate(zip((2024, 2025, 2026), values)):
            mid = x + 76 + k * 100
            tip = zero - value * scale
            c.bar(mid - 25, zero, mid + 25, tip, color, "top" if value > 0 else "bottom")
            c.text(mid, tip + (-16 if value > 0 else 17), money(value, 2), 17, INK, "semi", "m")
            c.text(mid, 513, str(year), 15, MUTED, align="m")
    c.save(out, "01_three_stories")


def hundred_dollar_server(out):
    cost = 100 * COST_OF_SALES_2026 / ANNUAL[2026]["revenue"]
    paid = DAYS_INVENTORY + DAYS_TO_COLLECT
    c = Chart(f"A $100 server and {paid - DAYS_TO_PAY} days out of pocket",
              "Illustrative sale. Control passes at shipment. The line tracks cash from this order before overhead, interest and tax.",
              "Fiscal 2026 cost of sales. Days from the June 2026 quarter. A simplified average, before other expenses.",
              glows=((600, 380, OUT), (1080, 160, CASH)))
    # Shipping creates a receivable. Only paying and collecting move the cash line.
    x = lambda day: 112 + day * 5.05
    y = lambda dollars: 226 - dollars * 2.55
    for level in (0, -30, -60, -90):
        c.text(96, y(level), money_plain(level), 15, MUTED, align="r")
        c.line([(112, y(level)), (1152, y(level))], MUTED if level == 0 else GRID)
    c.wash((x(DAYS_TO_PAY), y(0), x(paid), y(-cost)), OUT, 34)
    path = [(x(0), y(0)), (x(DAYS_TO_PAY), y(0)), (x(DAYS_TO_PAY), y(-cost)), (x(paid), y(-cost)),
            (x(paid), y(100 - cost)), (x(202), y(100 - cost))]
    c.glow(path, CASH, 3.5)
    c.dash(x(DAYS_INVENTORY), 158, x(DAYS_INVENTORY), y(-cost), SOFT)
    for day, dollars, color in ((0, 0, NEUTRAL), (DAYS_TO_PAY, -cost, CASH), (paid, 100 - cost, CASH)):
        c.dot(x(day), y(dollars), color)
    c.dot(x(DAYS_INVENTORY), y(-cost), REVENUE)
    c.text(x(0) + 2, 198, "Day 0", 16, INK, "semi")
    c.text(x(0) + 2, 247, "Parts arrive", 15)
    c.text(x(DAYS_TO_PAY) + 14, 404, f"Day {DAYS_TO_PAY}", 16, INK, "semi")
    c.text(x(DAYS_TO_PAY) + 14, 427, f"Supplier is paid ${cost:.2f}", 15)
    c.text(x(DAYS_INVENTORY) - 14, 150, f"Day {DAYS_INVENTORY}: the server ships", 16, INK, "semi", "r")
    c.text(x(DAYS_INVENTORY) - 14, 175, f"Revenue $100, gross profit ${100-cost:.2f}", 15, align="r")
    c.text(x(paid) - 14, 150, f"Day {paid}: the customer pays", 16, INK, "semi", "r")
    c.text(x(paid) - 14, 175, f"Net cash so far +${100-cost:.2f}", 15, align="r")
    middle = (x(DAYS_TO_PAY) + x(paid)) / 2
    c.text(middle - 70, 333, f"{paid - DAYS_TO_PAY} days", 44, INK, "bold", "m")
    c.text(middle - 70, 366, "out of pocket", 17, SOFT, align="m")
    for day in (0, 30, 60, 90, 120, 150, 180):
        c.text(x(day), 492, str(day), 15, MUTED, align="m")
    c.text((112 + 1152) / 2, 524, "Days since the parts arrived", 15, MUTED, align="m")
    c.save(out, "02_hundred_dollar_server")


def minus_if_negative(value):
    return "−" if value < 0 else ""


def money_plain(value):
    return f"{minus_if_negative(value)}${abs(value)}"


def profit_to_cash(out):
    c = Chart("From $2.23B in net income to −$6.81B in operating cash flow",
              "Supermicro, fiscal 2026, billions of dollars. Read it left to right, starting from net income.",
              "Super Micro Computer, Form 10-K for fiscal 2026, consolidated statements of cash flows",
              glows=((180, 180, HAZE), (1050, 460, CASH)))
    y = lambda v: 220 - v * 23.5
    steps = [(label, value / 1000) for label, value in BRIDGE] + [("Cash from operations", ANNUAL[2026]["cash"] / 1000)]
    c.line([(48, y(0)), (1152, y(0))], MUTED, 1)
    c.text(1152, y(0) - 12, "zero", 14, MUTED, align="r")
    running = 0
    for i, (label, value) in enumerate(steps):
        mid = 114 + i * 138
        # Totals start at zero. Intermediate adjustments start at the prior subtotal.
        total = i in (0, len(steps) - 1)
        start, stop = (0, value) if total else (running, running + value)
        color = PROFIT if i == 0 else CASH if total else OUT if value < 0 else NEUTRAL
        c.bar(mid - 36, y(start), mid + 36, y(stop), color, "top" if value > 0 else "bottom")
        up = value > 0
        c.text(mid, y(stop) + (-16 if up else 17), money(value, 2, not total), 17, INK, "semi", "m")
        running = stop
        if i < len(steps) - 1:
            c.line([(mid + 36, y(running)), (mid + 102, y(running))], MUTED, 1)
        for k, part in enumerate(two_lines(label)):
            c.text(mid, 508 + k * 19, part, 15, INK if total else SOFT, "semi" if total else "text", "m")
    c.save(out, "03_profit_to_cash")


def two_lines(label):
    """Balance short waterfall captions across at most two lines."""
    words = label.split()
    if len(words) == 1:
        return [label]
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return [" ".join(words[:cut]), " ".join(words[cut:])]


def supplier_quarter(out):
    # Align a quarter-end balance with the cash flow for that quarter.
    c = Chart("What changed between December and March?",
              "Supermicro, USD billions. Payables are a balance at one date. Cash flow covers the preceding three months.",
              "Super Micro Computer, Forms 10-Q and 10-K. Quarterly cash flow is derived from year-to-date figures.",
              glows=((420, 220, REVENUE), (700, 480, OUT)))
    cash = [v / 1000 for v in quarterly_cash()]
    x = lambda i: 372 + i * 180
    c.wash((x(1) - 84, 122, x(1) + 84, 540), "#FFFFFF", 14)
    c.text(48, 190, "Owed to suppliers", 18, INK, "semi")
    c.text(48, 216, "at the end of the quarter", 15)
    c.text(48, 416, "Cash from operations", 18, INK, "semi")
    c.text(48, 442, "during the quarter", 15)
    c.line([(286, 296), (1152, 296)], MUTED, 1)
    zero = 392
    c.line([(286, zero), (1152, zero)], MUTED, 1)
    for i, (q, flow) in enumerate(zip(QUARTERS, cash)):
        label, payable = q.label, q.payable
        height = payable / 1000 * 9.6
        c.bar(x(i) - 32, 296, x(i) + 32, 296 - height, NEUTRAL, "top")
        c.text(x(i), 296 - height - 15, f"${payable/1000:.1f}B", 17, INK, "semi", "m")
        tip = zero - flow * 17
        if abs(flow) > .05:
            c.bar(x(i) - 32, zero, x(i) + 32, tip, CASH, "top" if flow > 0 else "bottom")
        else:
            c.line([(x(i) - 32, zero), (x(i) + 32, zero)], CASH, 4)
        amount = money(flow, 2) if abs(flow) >= .05 else f"{minus_if_negative(flow)}${abs(flow)*1000:.0f}M"
        c.text(x(i), tip + (-15 if flow > 0 else 18), amount, 17, INK, "semi", "m")
        c.text(x(i), 320, label, 15, SOFT, align="m")
    c.save(out, "05_supplier_quarter")


def corrections(out):
    """Use a common zero and a common dollar scale for all nine revisions."""
    c = Chart("How much did each figure change?",
              "Later figure minus the first published figure, in millions of dollars. Left means lower, right means higher.",
              "Supermicro, FY2017 Form 10-K (Note 19), 6 August 2024 release and FY2024 Form 10-K.",
              glows=((160, 480, HAZE), (1040, 180, REVENUE)))
    labels = (("revenue", "Revenue", REVENUE), ("profit", "Net income", PROFIT),
              ("cash", "Operating cash flow", CASH))
    # Labels in their own column keep a $60,000 change legible at this scale.
    for i, (_, name, color) in enumerate(labels):
        x = (48, 260, 488)[i]
        c.bar(x, 132, x + 17, 149, color)
        c.text(x + 27, 140, name, 17, SOFT, "semi")
    zero, scale = 651, 6.1
    for level in (-60, -30, 0, 30, 60):
        x = zero + level * scale
        c.line([(x, 204), (x, 535)], MUTED if level == 0 else GRID)
        c.text(x, 184, f"{level:+d}" if level else "0", 15, MUTED, align="m")
    for group, (year, lines) in enumerate(CORRECTIONS.items()):
        y = 257 + group * 111
        c.text(48, y - 11, f"FY{year}", 21, INK, "bold")
        c.text(48, y + 15, "Restated in 2019" if year < 2024 else "Release to audited 10-K", 15, SOFT)
        if group:
            c.line([(48, y - 55), (1152, y - 55)])
        for k, (key, _, color) in enumerate(labels):
            before, after = lines[key]
            delta = after - before
            yy = y + (k - 1) * 29
            tip = zero + delta * scale
            if abs(tip - zero) < 1:
                c.line([(tip, yy - 8), (tip, yy + 8)], color, 1)
            else:
                c.bar(zero, yy - 8, tip, yy + 8, color, "right" if delta > 0 else "left", 3)
            sign = "+" if delta > 0 else "−"
            label = f"{sign}${abs(delta):.2f}M" if abs(delta) < 1 else f"{sign}${abs(delta):.1f}M"
            c.text(tip + (10 if delta > 0 else -10), yy, label, 16, INK, "semi",
                   "l" if delta > 0 else "r")
    c.save(out, "06_corrections")


def inventory_mix(out):
    """Stack period-end balances. Compute the FY share from June changes only."""
    finished, change, share = inventory_growth()
    c = Chart(f"Finished goods accounted for {share:.0f}% of the inventory increase",
              f"From June 2025 to June 2026, finished goods rose ${finished/1000:.2f}B and total inventory rose ${change/1000:.2f}B.",
              "Supermicro, Forms 10-K and 10-Q, Note 6. Finished goods include GPUs and racks. USD billions.")
    colors = (REVENUE, PROFIT, CASH)
    for x, name, color in zip((48, 309, 563), ("Finished goods", "Work in process", "Parts and raw materials"), colors):
        c.bar(x, 135, x + 18, 153, color)
        c.text(x + 29, 144, name, 17, INK, "semi")
    c.text(1152, 144, "Total", 17, INK, "semi", "r")
    # Use one linear scale so lengths compare across quarters and categories.
    scale = 858 / max(row[-1] for row in INVENTORY.values())
    for i, (end, amounts) in enumerate(sorted(INVENTORY.items())):
        y = 202 + 57 * i + (14 if i == 5 else 0)
        if i == 5:
            c.dash(48, y - 37, 1152, y - 37, MUTED, 1, 4, 5)
        label = ("Mar", "Jun", "Sep", "Dec")[end.month // 3 - 1]
        c.text(48, y, f"{label} {end.year}", 17, INK, "semi")
        x = 170
        for index, (amount, color) in enumerate(zip(amounts[:3], colors)):
            width = amount * scale
            c.bar(x, y - 18, x + width - 1, y + 18, color, "right" if index == 2 else None)
            if index == 0:
                c.text(x + 13, y, money(amount / 1000, 2), 17, TOP, "bold")
            x += width
        c.text(1152, y, money(amounts[-1] / 1000, 2), 19, INK, "bold", "r")
    c.text(48, 534, "September 2026 is the first quarter of FY2027. It is excluded from the percentage above.", 15)
    c.save(out, "08_inventory_mix")


def purchase_commitments(out):
    """Put stock on hand next to promised purchases. Both are balances at one date."""
    ends = sorted(COMMITMENTS)
    first, peak = COMMITMENTS[date(2025, 6, 30)], COMMITMENTS[date(2026, 6, 30)]
    c = Chart(f"Promised purchases went from ${first}B to ${peak}B in a year",
              "Supermicro at each quarter end, USD billions. Commitments are non-cancelable and off the balance sheet.",
              "Supermicro, Forms 10-K and 10-Q, Purchase Commitments. Includes some non-inventory items.",
              glows=((160, 470, HAZE), (900, 220, OUT)))
    for x, name, color in ((48, "Inventory already in stock", NEUTRAL), (318, "Agreed to buy, not yet received", OUT)):
        c.bar(x, 135, x + 18, 153, color)
        c.text(x + 29, 144, name, 17, INK, "semi")
    zero, scale = 505, 300 / max(COMMITMENTS.values())
    c.line([(48, zero), (1152, zero)], MUTED, 1)
    for i, end in enumerate(ends):
        mid = 140 + i * 184
        for side, value, color in ((-1, INVENTORY[end][-1] / 1000, NEUTRAL), (1, COMMITMENTS[end], OUT)):
            x = mid + side * 35
            tip = zero - value * scale
            c.bar(x - 32, zero, x + 32, tip, color, "top")
            c.text(x, tip - 15, money(value), 17, INK, "semi", "m")
        label = ("Mar", "Jun", "Sep", "Dec")[end.month // 3 - 1]
        c.text(mid, 529, f"{label} {end.year}", 15, SOFT, align="m")
    c.save(out, "09_purchase_commitments")


def twelve_years(out):
    # The zero point is the opening of FY2015, not a reported FY2014 result.
    rows = [(2014, 0, 0)] + cumulative()
    c = Chart("Twelve years of profit, twelve years of cash",
              "Running totals since fiscal 2015, billions of dollars. The fiscal year ends in June.",
              "Super Micro Computer, Forms 10-K. Fiscal 2015 and 2016 as restated.",
              glows=((980, 170, HAZE), (980, 470, CASH)))
    x = lambda year: 116 + (year - 2014) * 65.5
    y = lambda v: 316 - v * 26.5
    for level in (6, 3, 0, -3, -6):
        c.text(98, y(level), money_plain(level) + ("B" if level else ""), 15, MUTED, align="r")
        c.line([(116, y(level)), (902, y(level))], MUTED if level == 0 else GRID)
    for index, color, name, shift in ((1, PROFIT, "Profit reported", 4), (2, CASH, "Cash from operations", -16)):
        points = [(x(r[0]), y(r[index] / 1000)) for r in rows]
        c.glow(points, color, 3.5)
        c.dot(*points[-1], color, 7)
        value = rows[-1][index] / 1000
        c.text(930, points[-1][1] - 16 + shift, money(value, 2, True), 35, INK, "bold")
        c.text(930, points[-1][1] + 17 + shift, name, 17, SOFT)
    for year in range(2014, 2027, 2):
        c.text(x(year), 526, "Start" if year == 2014 else str(year), 15, MUTED, align="m")
    c.save(out, "07_twelve_years")


def charts(out, data_cover=False):
    """Render the eight figures. Keep the optional data cover separate."""
    from PIL import features

    if not features.check("webp"):
        raise RuntimeError("This Pillow build cannot encode WebP. Install a wheel with WebP support.")
    print(f"\nCHARTS in {out}")
    if data_cover:
        cover(out)
    for draw in (three_stories, hundred_dollar_server, profit_to_cash, supplier_quarter,
                 corrections, twelve_years, inventory_mix, purchase_commitments):
        draw(out)


def main(argv=None):
    """Exit 0 on success, 1 on SEC mismatches and 2 for input or I/O errors."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("all", "numbers", "check", "charts"), nargs="?", default="all")
    parser.add_argument("--out", type=Path, default=HERE / "charts", help="chart destination")
    parser.add_argument("--facts", type=Path, help="check a saved SEC Company Facts JSON file offline")
    parser.add_argument("--data-cover", action="store_true", help="also export a title-free numerical cover")
    args = parser.parse_args(argv)
    if args.facts and args.mode != "check":
        parser.error("--facts is used with check")
    if args.data_cover and args.mode not in ("all", "charts"):
        parser.error("--data-cover requires charts or all")
    try:
        verify()
        if args.mode == "check":
            return check(args.facts)
        if args.mode in ("numbers", "all"):
            numbers()
        if args.mode in ("charts", "all"):
            charts(args.out, args.data_cover)
    except ImportError as exc:
        parser.error(f'{exc}. For charts install Pillow: python -m pip install "Pillow>=10.1"')
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
