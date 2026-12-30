"""
Run with Python 3.10 or later. No network access or API keys are needed.

    python income_statement_charts_v3.py numbers
    python -m pip install "Pillow>=10.1"
    python income_statement_charts_v3.py
    python income_statement_charts_v3.py --out path/to/charts

The default run checks the figures, prints the calculations and writes eight
1200 x 600 PNG/WebP pairs under charts/ beside this script. The numbers command
uses only the standard library.

Source data are a fixed transcription, not a live feed. NVIDIA's FY2026 covers
27 January 2025 through 25 January 2026. Units are USD millions, shares in
millions and earnings per share (EPS) in USD. Keep the two share counts distinct.

FY2024 to FY2026: 10-K, pp. 51, 53-55 and Notes 3 and 4
https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm
FY2022 and FY2023: annual columns in the fiscal 2023 results
https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-fourth-quarter-and-fiscal-2023
FY2026: non-GAAP reconciliation as originally published on 25 February 2026
https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-fourth-quarter-and-fiscal-2026
Have fun!
"""

import argparse
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H = 1200, 600
SCALE = 2  # Draw at double size, then downsample once for clean edges.

AMBER, BLUE, TEAL, ROSE = "#FFB454", "#69B9FF", "#54DDC0", "#FF8995"
INK, LIGHT, MUTED, GRID = "#F5F8FF", "#C6D4E7", "#9CAFC9", "#2B405B"
DARK, DEEP, PANEL, TRACK = "#0B1528", "#12233F", "#16294A", "#22385C"

# The income statement presents cost, R&D, SG&A and tax as positive amounts.
# Subtract them once. Interest expense already carries a minus sign, so ADD
# that signed number when computing total other income. Keep the published
# subtotals as independent checks on the components.
IS = {
    "FY2026": dict(revenue=215_938, cost=62_475, gross=153_463, rnd=18_497, sga=4_579, opex=23_076,
                   op=130_387, int_inc=2_300, int_exp=-259, other=9_022, other_total=11_063,
                   pretax=141_450, tax=21_383, net=120_067,
                   eps_basic=4.93, eps_diluted=4.90, sh_basic=24_359, sh_diluted=24_514),
    "FY2025": dict(revenue=130_497, cost=32_639, gross=97_858, rnd=12_914, sga=3_491, opex=16_405,
                   op=81_453, int_inc=1_786, int_exp=-247, other=1_034, other_total=2_573,
                   pretax=84_026, tax=11_146, net=72_880,
                   eps_basic=2.97, eps_diluted=2.94, sh_basic=24_555, sh_diluted=24_804),
    "FY2024": dict(revenue=60_922, cost=16_621, gross=44_301, rnd=8_675, sga=2_654, opex=11_329,
                   op=32_972, int_inc=866, int_exp=-257, other=237, other_total=846,
                   pretax=33_818, tax=4_058, net=29_760,
                   eps_basic=1.21, eps_diluted=1.19, sh_basic=24_690, sh_diluted=24_940),
}

# Older years for the margin history only: revenue, gross profit, operating income, net income.
HISTORY = {
    "FY2022": (26_914, 17_475, 10_041, 9_752),
    "FY2023": (26_974, 15_356, 4_224, 4_368),
}

# Note 3 splits the expense across three rows of the income statement.
# These entries are already included in those rows. Never deduct them twice.
SBC = {
    "Cost of revenue": (261, "cost"),
    "Research and development": (4_676, "rnd"),
    "Sales, general and admin.": (1_449, "sga"),
}
SBC_TOTAL = 6_386
DILUTIVE_AWARDS = {"FY2026": 155, "FY2025": 249, "FY2024": 250}  # Note 4
H20_CHARGE = 4_500  # Rounded gross charge from Item 7, not the net annual provision.

# The cash flow statement supplies the signs. Working-capital changes exclude
# acquisitions, so subtracting successive balance sheets may give a different
# amount. The six smaller lines below are grouped only for display in chart 07.
OTHER_CASH = {
    "Deferred income taxes": -1_424,
    "Other": -287,
    "Prepaid expenses and other assets": 577,
    "Accounts payable": 3_096,
    "Accrued and other current liabilities": 5_257,
    "Other long-term liabilities": 1_844,
}
CASH = {
    "net": 120_067,
    "sbc": 6_386,
    "da": 2_843,  # Depreciation and amortization
    "gains": -8_918,  # Net equity gains removed from operating cash flow
    "receivables": -15_399,
    "inventories": -11_324,
    "operating_cash": 102_718,
    "taxes_paid": 20_288,  # Supplemental disclosure, not another adjustment
}

# These are the original FY2026 release figures. NVIDIA changed its treatment
# of stock-based compensation in adjusted earnings beginning in FY2027.
ADJUSTED = dict(op_change=6_913, op=137_300, equity_change=-8_918, other=16,
                tax_effect=-1_129, tax_law=48, net=116_997)

# Order in the SEC filing, starting with the latest year.
CURRENT, PRIOR = "FY2026", "FY2025"


def margin(year, key):
    """Dollars of this line per $100 of sales. Keep full precision until display."""
    row = IS[year]
    return 100 * row[key] / row["revenue"]


def growth(key, new=CURRENT, old=PRIOR):
    """Percentage change in a line with a positive prior-year base."""
    base = IS[old][key]
    if base <= 0:
        raise ValueError(f"{key} has no positive base for growth in {old}")
    return 100 * (IS[new][key] / base - 1)


def margin_history():
    """Build the five-year series in chronological order for chart 06."""
    rows = {year: tuple(100 * v / sales for v in profits)
            for year, (sales, *profits) in HISTORY.items()}
    for year in sorted(IS):
        rows[year] = tuple(margin(year, key) for key in ("gross", "op", "net"))
    return rows


def margin_changes():
    """Explain the change in net profit per $100 of sales in chart 08.

    Net margin = gross margin - operating expense ratio + other income ratio
                 - tax expense as a share of sales.
    A lower expense ratio therefore contributes a POSITIVE amount. Use sales
    as the denominator even for tax. The effective tax rate uses pretax income.
    """
    for label, key, sign in (
        ("Gross profit", "gross", 1),
        ("Operating expenses", "opex", -1),
        ("Total other income, net", "other_total", 1),
        ("Income tax expense", "tax", -1),
    ):
        yield label, sign * (margin(CURRENT, key) - margin(PRIOR, key))


def cash_adjustments():
    """Amounts added to net income, in millions. The last row is a real sum."""
    return (
        ("Stock-based compensation", CASH["sbc"]),
        ("Depreciation and amortization", CASH["da"]),
        ("Net gains on equity investments", CASH["gains"]),
        ("Increase in receivables", CASH["receivables"]),
        ("Increase in inventories", CASH["inventories"]),
        ("Six other adjustments, net", sum(OTHER_CASH.values())),
    )


def require_equal(label, actual, expected):
    """Keep checks active under python -O and identify the failed calculation."""
    if actual != expected:
        raise ValueError(f"{label}: calculated {actual}, expected {expected}")


def check():
    """Reconcile the reported subtotals, share counts, cash flow and chart inputs."""
    for year, d in IS.items():
        def verify(key, value):
            require_equal(f"{year} {key}", value, d[key])

        verify("gross", d["revenue"] - d["cost"])
        verify("opex", d["rnd"] + d["sga"])
        verify("op", d["gross"] - d["opex"])
        verify("other_total", d["int_inc"] + d["int_exp"] + d["other"])
        verify("pretax", d["op"] + d["other_total"])
        verify("net", d["pretax"] - d["tax"])
        verify("sh_diluted", d["sh_basic"] + DILUTIVE_AWARDS[year])

        # Dollars in millions divided by shares in millions gives dollars/share.
        # Compare cents, without allowing an error larger than half a cent.
        for kind in ("basic", "diluted"):
            exact = Decimal(d["net"]) / Decimal(d[f"sh_{kind}"])
            eps = exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            require_equal(f"{year} {kind} EPS", eps, Decimal(str(d[f"eps_{kind}"])))

    d = IS[CURRENT]
    require_equal("Note 3", sum(amount for amount, _ in SBC.values()), SBC_TOTAL)
    require_equal("Cash flow stock pay", CASH["sbc"], SBC_TOTAL)
    require_equal("Cash flow opening figure", CASH["net"], d["net"])
    require_equal("Cash from operations", d["net"] + sum(v for _, v in cash_adjustments()),
                  CASH["operating_cash"])

    # Check the two GAAP-to-adjusted reconciliations independently. The entire
    # "other income, net" row is not a proxy for the net gain on investments.
    a = ADJUSTED
    require_equal("Equity gains across reports", a["equity_change"], CASH["gains"])
    require_equal("Adjusted operating income", d["op"] + a["op_change"], a["op"])
    require_equal("Adjusted net income", d["net"] + a["op_change"] + a["equity_change"]
                  + a["other"] + a["tax_effect"] + a["tax_law"], a["net"])

    # Only the ratios use floating point. Their individual display roundings
    # must not enter this check or the geometry of the bars.
    end = margin(PRIOR, "net") + sum(v for _, v in margin_changes())
    if not isclose(end, margin(CURRENT, "net"), rel_tol=0, abs_tol=1e-10):
        raise ValueError("The changes in profit per $100 do not reconcile")


def numbers():
    """Print the working behind the article, even with no graphics libraries."""
    check()
    d = IS[CURRENT]
    costs = d["cost"] + d["opex"] + d["tax"]
    print("Checks passed. Amounts in USD millions unless otherwise stated.")
    print(f"Revenue to profit: {d['revenue']:,} - {costs:,} + {d['other_total']:,} = {d['net']:,}")
    print(f"Gap between revenue and profit: {d['revenue'] - d['net']:,}")
    print(f"Gross charge for H20 / revenue: {100 * H20_CHARGE / d['revenue']:.2f} points")
    benchmark = d["revenue"] * IS[PRIOR]["gross"] / IS[PRIOR]["revenue"]
    print(f"Gross profit gap at the prior margin: {benchmark - d['gross']:,.1f}")

    print("\nPer $100 of sales (USD), then year-over-year growth in reported dollars")
    print(f"{'Line':<16}{'FY2024':>10}{'FY2025':>10}{'FY2026':>10}{'Growth':>11}")
    for key in ("revenue", "cost", "gross", "rnd", "sga", "opex", "op", "other_total",
                "pretax", "tax", "net"):
        amounts = "".join(f"{margin(year, key):10.2f}" for year in sorted(IS))
        print(f"{key:<16}{amounts}{growth(key):+10.1f}%")

    print("\nWhy net profit per $100 changed (USD)")
    for label, delta in margin_changes():
        print(f"  {label:<28}{delta:+.2f}")
    print(f"  Net change: {margin(CURRENT, 'net') - margin(PRIOR, 'net'):+.2f}")
    # Subtracting two rounded table cells can differ from these by one cent.
    for label, key in (("Operating income", "op"), ("Income before tax", "pretax")):
        print(f"  {label + ' per $100':<28}{margin(CURRENT, key) - margin(PRIOR, key):+.2f}")
    print("\nGAAP margins: gross, operating, net")
    for year, values in margin_history().items():
        print(f"  {year}", "   ".join(f"{p:.1f}%" for p in values))

    print("\nTax rate and total other income, each divided by pretax income")
    for year, v in IS.items():
        print(f"  {year} tax {100 * v['tax'] / v['pretax']:.1f}%   "
              f"total other income {100 * v['other_total'] / v['pretax']:.1f}%")
    print(f"  Tax expense {d['tax']:,} vs cash taxes paid, net {CASH['taxes_paid']:,}")
    # Apply the company-wide rate only for a rough EPS sensitivity. NVIDIA's
    # actual tax treatment of individual investments may differ.
    gain_eps = -CASH["gains"] * (1 - d["tax"] / d["pretax"]) / d["sh_diluted"]
    print(f"  Estimated equity gain per diluted share at the average tax rate: ${gain_eps:.2f}")
    print(f"  Other income, net {d['other']:,} includes net equity gains of {-CASH['gains']:,}")
    print(f"  Total other income, net (including interest) {d['other_total']:,}")

    print("\nStock-based compensation in Note 3")
    for label, (amount, key) in SBC.items():
        print(f"  {label}: {amount:,} / {d[key]:,} = {100 * amount / d[key]:.1f}%")
    print(f"  Total {SBC_TOTAL:,} = {100 * SBC_TOTAL / d['op']:.1f}% of operating income")
    print(f"  Adjusted operating income {ADJUSTED['op']:,}, adjusted net income {ADJUSTED['net']:,}")

    print("\nEarnings per share")
    for kind in ("basic", "diluted"):
        count = d[f"sh_{kind}"]
        print(f"  {kind}: {d['net']:,} / {count:,} = ${d['net'] / count:.2f}")
    print(f"  At the FY2025 diluted share count: ${d['net'] / IS[PRIOR]['sh_diluted']:.2f}")
    print(f"  Diluted EPS {growth('eps_diluted'):+.1f}%, diluted shares {growth('sh_diluted'):+.1f}%")

    print(f"\nFrom net income of {d['net']:,} to operating cash")
    for label, amount in cash_adjustments():
        print(f"  {label:<36}{amount:+9,}")
    print(f"  Operating cash {CASH['operating_cash']:,} = "
          f"{100 * CASH['operating_cash'] / d['net']:.1f}% of profit")


# Drawing helpers. Import Pillow only on the rendering path so numbers mode
# remains usable on a machine with just Python installed.

@lru_cache(maxsize=None)
def font(size, bold):
    """Inter if present, then common system faces, then Pillow's bundled font."""
    from PIL import ImageFont
    names = (("Inter-Bold.otf", "Inter-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf",
              "LiberationSans-Bold.ttf") if bold else
             ("Inter-Regular.otf", "Inter-Regular.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf",
              "LiberationSans-Regular.ttf"))
    for name in names:
        try:
            return ImageFont.truetype(name, size * SCALE)
        except OSError:
            continue
    return ImageFont.load_default(size=size * SCALE)


def rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def blend(a, b, t):
    """Mix two hex colours. t=0 returns a, t=1 returns b."""
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(rgb(a), rgb(b)))


class Chart:
    """Draw at double resolution using final-pixel coordinates from the top left."""

    def __init__(self, title, sub, source, glow=BLUE):
        from PIL import Image, ImageDraw
        size = (W * SCALE, H * SCALE)
        # Navy gradient, darker at the top, so the figure never sits flat on a white page.
        ramp = Image.linear_gradient("L").resize(size)
        self.img = Image.composite(Image.new("RGB", size, DEEP), Image.new("RGB", size, DARK), ramp)
        # A soft pool of light behind the top-right corner.
        halo = Image.radial_gradient("L").point(lambda v: max(0, 255 - v * 2) * 0.16)
        halo = halo.resize((1500 * SCALE, 1100 * SCALE))
        self.img.paste(Image.new("RGB", halo.size, glow), (520 * SCALE, -520 * SCALE), halo)
        self.draw = ImageDraw.Draw(self.img, "RGBA")
        self.gbox(48, 20, 58, 5, TEAL, BLUE, 3, across=True)
        self.text(48, 60, title, 30, INK, True, limit=1104)
        self.text(48, 98, sub, 17, LIGHT, limit=1104)
        self.line(48, 548, 1152, 548)
        self.text(48, 573, source, 14, MUTED, limit=900)
        self.text(1152, 573, "codezero2hero.com", 15, INK, True, "r")

    def text(self, x, y, msg, size=16, color=LIGHT, bold=False, align="l", limit=None):
        """Place one label and shrink it if a different local font needs more room."""
        face = font(size, bold)
        while limit and self.draw.textlength(msg, font=face) > limit * SCALE and size > 10:
            size -= 1
            face = font(size, bold)
        position = (x * SCALE, y * SCALE)
        anchor = align + "m"
        x1, y1, x2, y2 = self.draw.textbbox(position, msg, font=face, anchor=anchor)
        if min(x1, y1) < 0 or x2 > W * SCALE or y2 > H * SCALE:
            raise ValueError(f"Text outside the chart: {msg}")
        self.draw.text(position, msg, font=face, fill=color, anchor=anchor)

    def line(self, x, y, end_x, end_y, color=GRID, width=1):
        self.draw.line([v * SCALE for v in (x, y, end_x, end_y)], color, round(width * SCALE))

    def dashes(self, x, y, end_x, end_y, color=MUTED, step=9, on=4):
        """Dotted guide. Works for horizontal and vertical lines."""
        if x == end_x:
            for pos in range(int(min(y, end_y)), int(max(y, end_y)), step):
                self.line(x, pos, x, pos + on, color)
        else:
            for pos in range(int(min(x, end_x)), int(max(x, end_x)), step):
                self.line(pos, y, pos + on, y, color)

    def box(self, x, y, width, height, color=PANEL, radius=4, outline=None):
        coords = [v * SCALE for v in (x, y, x + width, y + height)]
        self.draw.rounded_rectangle(coords, radius * SCALE, fill=color, outline=outline,
                                    width=SCALE if outline else 0)

    def gbox(self, x, y, width, height, start, end, radius=5, across=False):
        """Rounded bar with a two-colour gradient. Falls back to a flat bar when tiny."""
        from PIL import Image, ImageDraw
        w, h = max(1, round(width * SCALE)), max(1, round(height * SCALE))
        if w < 3 * SCALE or h < 3 * SCALE:
            return self.box(x, y, width, height, start, 1)
        ramp = Image.linear_gradient("L")
        ramp = (ramp.rotate(90) if across else ramp).resize((w, h))
        patch = Image.composite(Image.new("RGB", (w, h), end), Image.new("RGB", (w, h), start), ramp)
        mask = Image.new("L", (w, h), 0)
        r = min(radius * SCALE, w // 2, h // 2)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
        self.img.paste(patch, (round(x * SCALE), round(y * SCALE)), mask)

    def bar(self, x, y, width, height, color, radius=5, across=False):
        """A bar that fades slightly along its length, which reads as depth."""
        if across:
            self.gbox(x, y, width, height, blend(color, DARK, .30), color, radius, True)
        else:
            self.gbox(x, y, width, height, color, blend(color, DARK, .38), radius)

    def dot(self, x, y, color, radius=5, ring=None):
        if ring:
            self.draw.ellipse([v * SCALE for v in (x - radius - 3, y - radius - 3,
                                                   x + radius + 3, y + radius + 3)], ring)
        self.draw.ellipse([v * SCALE for v in (x - radius, y - radius, x + radius, y + radius)], color)

    def save(self, out, stem):
        from PIL import Image
        # Export both formats from the same raster. The site uses the WebP copy.
        out.mkdir(exist_ok=True, parents=True)
        img = self.img.resize((W, H), Image.Resampling.LANCZOS)
        img.save(out / (stem + ".png"), optimize=True)
        img.save(out / (stem + ".webp"), lossless=True, method=6)
        for ext in (".png", ".webp"):
            with Image.open(out / (stem + ext)) as saved:
                saved.load()
                require_equal(stem + ext, saved.size, (W, H))
        print(f"Saved {stem} as PNG and WebP in {out}")


def money(v):
    """Statement style: thousands separators, negatives in parentheses."""
    return f"({abs(v):,})" if v < 0 else f"{v:,}"


def statement_map(out):
    """Highlight the four profit figures and indent each subtotal's inputs."""
    c = Chart("NVIDIA's income statement, line by line",
              "The 14 lines from revenue to net income. USD millions, with diluted earnings per share shown separately.",
              "NVIDIA FY2026 Form 10-K, p. 51. Parentheses indicate a negative amount. Explanations are mine.")
    rows = [("Revenue", "revenue", BLUE, 0, "Sales earned during the year"),
            ("Cost of revenue", "cost", ROSE, 0, "Cost of sales, including write-downs"),
            ("Gross profit", "gross", TEAL, 1, "Revenue less cost of revenue"),
            ("Research and development", "rnd", ROSE, 0, "Developing products and technology"),
            ("Sales, general and administrative", "sga", ROSE, 0, "Selling and running the company"),
            ("Total operating expenses", "opex", ROSE, 0, "The two lines above, added"),
            ("Operating income", "op", TEAL, 1, "Profit from the business itself"),
            ("Interest income", "int_inc", AMBER, 0, "Interest earned on cash and bonds"),
            ("Interest expense", "int_exp", AMBER, 0, "Interest incurred on borrowings"),
            ("Other income, net", "other", AMBER, 0, "Mostly gains on investments"),
            ("Total other income, net", "other_total", AMBER, 0, "The three lines above, added"),
            ("Income before income tax", "pretax", TEAL, 1, "Operating profit plus total other income"),
            ("Income tax expense", "tax", ROSE, 0, "Current and deferred tax expense"),
            ("Net income", "net", TEAL, 1, "The bottom line"),
            ("Diluted earnings per share", "eps_diluted", BLUE, 0, "Net income per diluted share")]
    cols = ((496, CURRENT), (629, PRIOR), (762, "FY2024"))
    for x, year in cols:
        c.text(x, 131, year, 14, INK if year == "FY2026" else MUTED, True, "r")
    c.text(76, 131, "Line in the filing", 15, MUTED, True)
    c.text(805, 131, "What it means", 15, MUTED, True)
    y = 157
    for i, (name, key, col, total, note) in enumerate(rows):
        if i == len(rows) - 1:
            y += 7
            c.line(48, y - 16, 1152, y - 16)
        if total:
            c.box(40, y - 12, 1120, 24, "#1B3357", 5)
            c.gbox(40, y - 12, 4, 24, TEAL, BLUE, 2)
        c.dot(60, y, col, 4)
        indent = 14 if key in ("rnd", "sga", "int_inc", "int_exp", "other") else 0
        c.text(76 + indent, y, name, 16, INK if total else LIGHT, bool(total), limit=302)
        for x, year in cols:
            v = IS[year][key]
            label = f"${v:.2f}" if key == "eps_diluted" else money(v)
            c.text(x, y, label, 17, INK if year == "FY2026" else MUTED, bool(total) and year == "FY2026", "r")
        c.text(805, y, note, 16, col if total else LIGHT, limit=346)
        y += 25
    c.save(out, "01_statement_map")


def hundred_dollars(out):
    """Connect successive changes to the prior level, resetting at each total."""
    p_net = margin(CURRENT, "net")
    c = Chart(f"How $100 of NVIDIA revenue became ${p_net:.2f} of profit",
              "Fiscal 2026. Green bars show profit at each stage. The floating bars show what changed.",
              "NVIDIA FY2026 Form 10-K, p. 51. Amounts per $100 of revenue, rounded to the nearest cent.",
              TEAL)

    def p(key):
        return margin(CURRENT, key)

    steps = [("Revenue", "", 100.0, "total", BLUE), ("Cost of", "revenue", -p("cost"), "flow", ROSE),
             ("Gross", "profit", p("gross"), "total", TEAL), ("R&D", "", -p("rnd"), "flow", ROSE),
             ("SG&A", "", -p("sga"), "flow", ROSE), ("Operating", "income", p("op"), "total", TEAL),
             ("Total other", "income, net", p("other_total"), "flow", AMBER),
             ("Pretax", "income", p("pretax"), "total", TEAL), ("Tax", "", -p("tax"), "flow", ROSE),
             ("Net", "income", p("net"), "total", TEAL)]

    def y(v):
        return 478 - v * 3.0

    for level in (0, 25, 50, 75, 100):
        c.line(60, y(level), 1150, y(level), GRID)
        c.text(52, y(level), f"${level}", 13, MUTED, False, "r")
    running, prev_edge = 0.0, None
    for i, (top, bottom, value, kind, col) in enumerate(steps):
        x = 78 + i * 108
        # Expenses float down from the previous result. Profit bars start at zero.
        if kind == "total":
            lo, hi, running = 0, value, value
        else:
            lo, hi = sorted((running, running + value))
            running += value
        if prev_edge is not None:
            c.dashes(prev_edge[0], prev_edge[1], x, prev_edge[1], MUTED, 7, 3)
        last = i == len(steps) - 1
        if last:
            c.box(x - 7, y(hi) - 36, 94, 478 - y(hi) + 43, "#1B3357", 8)
        c.bar(x, y(hi), 80, max(2, y(lo) - y(hi)), col, 6)
        sign = "" if kind == "total" else ("+" if value > 0 else "-")
        amount = "$100" if i == 0 else f"{sign}${abs(value):.2f}"
        c.text(x + 40, y(hi) - 17, amount, 20 if kind == "total" else 18,
               INK if kind == "total" else col, True, "m")
        c.text(x + 40, 499, top, 16, INK if kind == "total" else LIGHT, kind == "total", "m", 100)
        if bottom:
            c.text(x + 40, 517, bottom, 16, INK if kind == "total" else LIGHT, kind == "total", "m", 100)
        prev_edge = (x + 80, y(running))
    c.save(out, "02_hundred_dollars")


def stock_pay(out):
    """Use a separate denominator for each line, including cost of revenue."""
    d = IS[CURRENT]
    c = Chart("Stock awards account for a quarter of NVIDIA's R&D expense",
              "Fiscal 2026. Each full bar represents one expense line. Gold shows the share attributed to stock awards.",
              "NVIDIA FY2026 Form 10-K, Note 3 on stock-based compensation. Percentages are my calculation.",
              AMBER)
    for i, (name, (amount, key)) in enumerate(SBC.items()):
        y = 205 + i * 96
        share = amount / d[key]
        c.text(48, y - 12, name, 18, INK, True, limit=265)
        c.text(48, y + 13, f"${d[key]:,}m in total", 15, MUTED)
        c.box(330, y - 17, 560, 34, TRACK, 8)
        c.bar(330, y - 17, 560 * share, 34, AMBER, 3, True)
        c.text(915, y - 12, f"{100 * share:.1f}%", 26, AMBER, True)
        c.text(915, y + 15, f"${amount:,}m in stock", 15, LIGHT)
    c.box(48, 468, 1104, 54, "#1B3357", 10)
    c.text(600, 495, f"The three amounts total ${SBC_TOTAL:,}m, equal to "
                     f"{100 * SBC_TOTAL / d['op']:.1f}% of operating income. "
                     "Each is already included in expenses.", 17, INK, True, "m", 1070)
    c.save(out, "03_stock_pay")


def below_the_line(out):
    """Show the similarly named row and subtotal without stacking them twice."""
    c = Chart("What separates operating profit from pretax profit?",
              "NVIDIA, USD millions. Add the first three rows to get the fourth. Parentheses mean subtract.",
              "NVIDIA FY2026 Form 10-K, pp. 51 and 55. Equity gains are also shown in the cash flow statement.",
              AMBER)
    # Same order as the filing and chart 01: the newest year sits on the left.
    columns = ((638, CURRENT), (886, PRIOR), (1133, "FY2024"))
    for x, year in columns:
        c.text(x, 157, year, 18, INK if year == CURRENT else MUTED, True, "r")
    c.text(65, 157, "Below operating income", 18, MUTED, True)
    lines = (("Interest income", "int_inc"), ("Interest expense", "int_exp"),
             ("Other income, net", "other"), ("Total other income, net", "other_total"))
    for i, (name, key) in enumerate(lines):
        y = 206 + 55 * i
        total = key == "other_total"
        if total:
            c.box(48, y - 25, 1104, 50, PANEL)
        else:
            c.line(48, y - 27, 1152, y - 27)
        color = TEAL if total else AMBER if key == "other" else INK
        c.text(65, y, name, 22, color, total or key == "other")
        for x, year in columns:
            c.text(x, y, money(IS[year][key]), 24, color, total or year == CURRENT, "r")

    # The equity gain is a component of "other", not a fourth source of income.
    gain = -CASH["gains"]
    other = IS[CURRENT]["other"]
    c.text(65, 440, f"Of the ${other:,}m in other income, ${gain:,}m came from net equity gains.",
           23, AMBER, True, limit=1070)
    c.text(65, 482, f"That leaves ${other - gain:,}m in other items, net. Interest appears on its own two lines.",
           19, LIGHT, limit=1070)
    c.save(out, "04_below_the_line")


def growth_by_line(out):
    """Compare like-for-like annual changes, with sales growth as the benchmark."""
    base = growth("revenue")
    c = Chart(f"NVIDIA sales grew {base:.1f}%. Which lines grew faster?",
              "Fiscal 2025 to 2026. Gold bars grew faster than revenue. Blue bars grew more slowly.",
              f"NVIDIA FY2026 Form 10-K, p. 51. Total other income, net ({growth('other_total'):+.0f}%) "
              "is outside this scale.", AMBER)
    rows = (("Revenue", "revenue"), ("Cost of revenue", "cost"), ("Gross profit", "gross"),
            ("Research and development", "rnd"), ("Sales, general and admin.", "sga"),
            ("Total operating expenses", "opex"), ("Operating income", "op"),
            ("Income before tax", "pretax"), ("Income tax expense", "tax"),
            ("Net income", "net"), ("Diluted EPS", "eps_diluted"))
    x0, px = 350, 7.65
    ref = x0 + base * px
    for level in (0, 25, 50, 75, 100):
        x = x0 + level * px
        c.line(x, 156, x, 524)
        c.text(x, 136, f"{level}%", 15, MUTED, False, "m")
    c.dashes(ref, 153, ref, 524, LIGHT, 7, 4)
    for i, (name, key) in enumerate(rows):
        y = 169 + i * 34
        value = growth(key)
        color = INK if key == "revenue" else (AMBER if value > base else BLUE)
        c.text(48, y, name, 18, INK, key in ("revenue", "net"), limit=282)
        c.bar(x0, y - 12, value * px, 24, color, 3, True)
        c.text(x0 + value * px - 9, y, f"+{value:.1f}%", 17, DARK, True, "r")
    c.save(out, "05_growth_by_line")


def margins(out):
    """Use a shared y-scale in three panels so close series never hide each other."""
    rows = margin_history()
    c = Chart("Five years of NVIDIA profit margins",
              "Each panel shows profit as a percentage of sales, using the same scale. The shaded year is FY2023.",
              "NVIDIA FY2026 Form 10-K and FY2023 full-year results. GAAP figures for all five years.", TEAL)
    panels = (("Gross margin", BLUE), ("Operating margin", TEAL), ("Net margin", AMBER))

    def y(percent):
        return 468 - percent * 3.2

    for k, (name, color) in enumerate(panels):
        left = 89 + k * 372
        xs = [left + 14 + i * 67 for i in range(len(rows))]
        c.text(left + 148, 157, name, 22, color, True, "m")
        c.box(xs[1] - 25, y(80) - 7, 50, y(0) - y(80) + 12, PANEL, 5)
        for level in range(0, 81, 20):
            c.line(left - 2, y(level), left + 298, y(level))
            c.text(left - 8, y(level), f"{level}%", 13, MUTED, False, "r")
        points = [(x, y(row[k])) for x, row in zip(xs, rows.values())]
        for start, end in zip(points, points[1:]):
            c.line(*start, *end, color, 3)
        for (x, height), (year, row) in zip(points, rows.items()):
            c.dot(x, height, color, 5, DARK)
            # At the FY2023 trough the two rising sides would cross a label
            # placed above the point. Keep the label under the trough instead.
            offset = 21 if year == "FY2023" else -20
            c.text(x, height + offset, f"{row[k]:.1f}%", 16, INK, True, "m", 62)
            c.text(x, 498, year[2:], 15, INK if year == "FY2023" else LIGHT,
                   year == "FY2023", "m")
    c.save(out, "06_margins_five_years")


def profit_to_cash(out):
    """Reconcile profit to reported operating cash with signed cash flow entries."""
    c = Chart("How NVIDIA got from profit to operating cash flow",
              "Fiscal 2026, USD millions. The middle column shows each adjustment. The right column keeps a running total.",
              "NVIDIA FY2026 Form 10-K, p. 55. The six remaining adjustments are listed separately in the code.", ROSE)
    c.text(48, 143, "Cash flow statement", 16, MUTED, True)
    c.text(750, 143, "Adjustment", 16, MUTED, True, "r")
    c.text(1130, 143, "Running total", 16, MUTED, True, "r")
    running = CASH["net"]
    c.box(40, 165, 1120, 46, PANEL)
    c.text(56, 188, "Net income", 21, INK, True)
    c.text(1130, 188, f"${running:,}", 23, INK, True, "r")
    adjustments = cash_adjustments()
    for i, (name, amount) in enumerate(adjustments):
        y = 237 + 41 * i
        running += amount
        color = TEAL if amount > 0 else ROSE
        c.text(56, y, name, 19, LIGHT)
        c.text(750, y, f"{amount:+,}", 21, color, True, "r")
        c.text(1130, y, f"{running:,}", 20, LIGHT, False, "r")
        if i < len(adjustments) - 1:
            c.line(56, y + 20, 1130, y + 20)
    c.box(40, 472, 1120, 54, "#1B3357")
    c.text(56, 499, "Cash from operations", 22, TEAL, True)
    c.text(750, 499, f"{running - CASH['net']:+,} net", 19, LIGHT, True, "r")
    c.text(1130, 499, f"${running:,}", 24, TEAL, True, "r")
    c.save(out, "07_profit_to_cash")


def margin_bridge(out):
    """Show signed contributions and the implied running profit per $100.

    Start with last year's net margin, then substitute one current-year ratio
    at a time. The running totals are intermediate calculations, not reported
    earnings. The zero line is shared by all four contribution bars.
    """
    start = margin(PRIOR, "net")
    finish = margin(CURRENT, "net")
    c = Chart(f"Why profit per $100 slipped just ${start - finish:.2f}",
              "NVIDIA, fiscal 2025 to 2026. Each bar shows how one change affected net profit per $100 of revenue.",
              "NVIDIA FY2026 Form 10-K, p. 51. Calculated from unrounded ratios and displayed to the nearest cent.",
              TEAL)
    zero, px = 720, 75
    c.box(40, 135, 1120, 50, PANEL)
    c.text(57, 160, "FY2025 net profit per $100", 21, INK, True)
    c.text(1134, 160, f"${start:.2f}", 25, INK, True, "r")
    c.text(57, 217, "Change per $100 of sales", 16, MUTED, True)
    c.text(zero, 217, "$0", 16, MUTED, True, "m")
    c.text(1134, 217, "Running profit", 16, MUTED, True, "r")
    c.line(zero, 234, zero, 449, LIGHT)
    running = start
    for i, (label, delta) in enumerate(margin_changes()):
        running += delta
        y = 259 + i * 54
        color, sign = (TEAL, "+") if delta >= 0 else (ROSE, "-")
        edge = zero + delta * px
        # A decrease in costs is a positive contribution to profit.
        is_cost = label in ("Operating expenses", "Income tax expense")
        rising = delta < 0 if is_cost else delta > 0
        direction = "Higher" if rising else "Lower"
        c.text(57, y, f"{direction} {label.lower()}", 19, INK, True, limit=272)
        c.bar(min(zero, edge), y - 14, abs(delta) * px, 28, color, 4, True)
        x, align = (edge + 12, "l") if delta >= 0 else (edge - 12, "r")
        c.text(x, y, f"{sign}${abs(delta):.2f}", 20, color, True, align)
        c.text(1134, y, f"${running:.2f}", 20, LIGHT, False, "r")
    c.box(40, 473, 1120, 52, "#1B3357")
    c.text(57, 499, "FY2026 net profit per $100", 22, INK, True)
    c.text(1134, 499, f"${finish:.2f}", 25, TEAL, True, "r")
    c.save(out, "08_net_margin_bridge")


def main():
    """Check all figures before writing files. Allow an offline, text-only run."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("all", "numbers"), nargs="?", default="all",
                        help="all writes charts, numbers only prints the calculations")
    parser.add_argument("--out", type=Path, default=HERE / "charts",
                        help="output directory for the eight pairs of images")
    args = parser.parse_args()
    numbers()
    if args.mode == "numbers":
        return

    # Check WebP support before producing any PNGs to avoid half a delivery.
    try:
        from PIL import features
    except ImportError:
        parser.error('Install Pillow with python -m pip install "Pillow>=10.1" or run numbers.')
    if not features.check("webp"):
        parser.error("This build of Pillow needs WebP support. Use numbers for a text-only run.")

    for draw in (statement_map, hundred_dollars, stock_pay, below_the_line, growth_by_line,
                 margins, profit_to_cash, margin_bridge):
        draw(args.out.expanduser())


if __name__ == "__main__":
    main()
