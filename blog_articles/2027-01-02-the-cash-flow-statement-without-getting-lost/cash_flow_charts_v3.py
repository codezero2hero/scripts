"""CodeZero2Hero | The Cash Flow Statement Without Getting Lost.

    python cash_flow_charts_v3.py numbers
    python cash_flow_charts_v3.py charts --out charts
    python cash_flow_charts_v3.py check SMCI --email you@example.com
    python cash_flow_charts_v3.py check SMCI --facts path/to/CIK0001375365.json

Python 3.10+. Only the chart command needs third-party packages:
    python -m pip install "matplotlib>=3.7" "Pillow>=9.1" numpy

The first two commands use cash_flow_study_v3.json beside this script, which
cash_flow_study_v3.py rebuilds. Use --study to point at another run.
The live check requires your own contact address in the SEC User-Agent.
The offline check accepts an unmodified US GAAP SEC companyfacts response.
The editorial cover is a separate asset. It is never overwritten by charts.
Have fun!
"""

import argparse
import json
import math
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / "cash_flow_study_v3.json"

# Unless noted, inputs below are in millions of US dollars. SMCI reports
# thousands, so a value like 2,230,453 in the filing becomes 2230.453 here.
# ---------------------------------------------------------------- filings
# Super Micro Computer, Form 10-K for the year ended June 30, 2026.
SMCI = {
    "start": 5172.301,
    "operating": -6809.886,
    "investing": -200.279,
    "financing": 9478.755,
    "currency": -9.355,
    "end": 7631.536,
}
SMCI_LINES = {
    "profit": 2230.453,
    # In filing order, excluding the zero extinguishment line. A negative
    # adjustment removes noncash income already included in net income.
    "non_cash": [
        53.673,  # Depreciation and amortization
        36.594,  # Right-of-use asset amortization
        25.889,  # Debt discounts and issuance costs
        188.110,  # Inventory write-downs
        412.115,  # Stock-based compensation
        0.414,  # Impairments and gains on investment sales, net
        2.482,  # Share of equity investees' losses
        0.976,  # Unrealized currency loss
        -95.367,  # Deferred income taxes
        -16.956,  # Other noncash income, net
    ],
    # These are signed cash-flow adjustments, not closing balances.
    "receivables": -3921.872,
    "inventories": -8876.747,
    "deferred_revenue": 1880.650,
    "payables": 963.258,
    # Prepaid expenses, accrued liabilities, income taxes, other long-term.
    "other": [-356.230, 406.200, 213.532, 42.940],
}
# Source: consolidated cash flow statements in the FY2019, FY2020, FY2023
# and FY2026 10-Ks linked in the article. Sum first and round only for display.
SMCI_YEARS = {
    2017: (66.854, -96.188),
    2018: (46.165, 84.347),
    2019: (71.918, 262.554),
    2020: (84.308, -30.334),
    2021: (111.865, 122.955),
    2022: (285.163, -440.801),
    2023: (639.998, 663.580),
    2024: (1152.666, -2485.972),
    2025: (1048.854, 1659.524),
    2026: (SMCI_LINES["profit"], SMCI["operating"]),
}
# Operating, investing, financing. Kraft Heinz and Netflix: 2025.
# Amazon: twelve months to September 30, 2026. Supermicro: fiscal 2026.
SECTIONS = {
    "Kraft Heinz": ("2025", (4462, -1833, -1251)),
    "Netflix": ("2025", (10149, 1042, -10346)),
    "Amazon": ("12 months to Sep 2026", (168300, -304344, 124139)),
    "Supermicro": ("Fiscal 2026", (SMCI["operating"], SMCI["investing"], SMCI["financing"])),
}
KRAFT = {"profit": -5848, "impairments": 9306, "operating": 4462}
AMAZON = {"operating": 168300, "purchases": 215192, "proceeds": 4535}
SNOWFLAKE = {"profit": -1329.035, "operating": 1221.942, "stock_pay": 1599.547}  # Year to January 31, 2026.
BEYOND = {"profit": 219.0, "debt_gain": 548.7, "operating": -144.9}  # 2025.
# WorldCom, Form 10-K405 for 2001, and the transfers announced on June 25, 2002.
WORLDCOM = {"operating": 7994, "capex": 7886, "transfers": 3055}
# Supermicro, Form 10-Q for the three months to September 30, 2026. Each pair
# is the balance on June 30 and September 30. The last three are cash flow lines.
QUARTER = {
    "days": 92,
    "sales": 19945.832,
    "cost_of_sales": 17404.789,
    "inventories": (12895.949, 15053.640),
    "receivables": (6125.414, 9685.158),
    "payables": (2247.003, 2727.379),
    "cash_lines": {"inventories": -2477.392, "receivables": -3559.839, "payables": 473.879},
}
STARBUCKS = {"profit": 2526.1, "depreciation": 1595.0, "operating": 4988.4}  # Year to September 27, 2026.
JPMORGAN = {"profit": 57048, "operating": -147782}  # 2025.
# The T-shirt stall: buy ten at $10, sell six at $20, get paid next month.
SHIRTS = {"bought": 10, "cost": 10, "sold": 6, "price": 20}


def shirts():
    """Return profit, ending inventory, unpaid invoice and month-one cash in dollars."""
    s = SHIRTS
    profit = s["sold"] * (s["price"] - s["cost"])
    inventory = (s["bought"] - s["sold"]) * s["cost"]
    owed = s["sold"] * s["price"]
    return profit, inventory, owed, profit - inventory - owed


def require(condition, message):
    """Raise even under python -O, which would disable ordinary assert statements."""
    if not condition:
        raise ValueError(message)


def study(path=SNAPSHOT):
    """Check that the chart inputs, pooled totals and margin buckets agree."""
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data["min_revenue"] == 50_000_000, "The charts assume a $50m revenue floor.")
    expected = {str(year) for year in range(2013, 2026)}
    require(set(data["years"]) == expected, "Expected 2013 through 2025.")
    require(set(data["next_year"]) == expected - {"2025"}, "Missing or unexpected cohort year.")
    for year, row in data["years"].items():
        require(all(type(v) is int and v >= 0 for v in row.values()), f"Invalid counts for {year}")
        require(row["profit"] + row["loss"] == row["companies"], f"Wrong total in {year}")
        require(
            row["profit_cash_out"] <= row["profit"] and row["loss_cash_in"] <= row["loss"],
            f"Impossible subgroup in {year}",
        )
        require(
            row["profit_cash_above"] <= row["profit"] - row["profit_cash_out"],
            f"Cash above profit is miscounted in {year}. Rebuild with cash_flow_study_v3.py.",
        )
    require(
        min(data["years"]["2025"][k] for k in ("profit", "loss")) > 0,
        "The dot chart requires both income groups.",
    )
    require(
        set(data["by_margin"]) == {"under 2%", "2% to 5%", "5% to 10%", "over 10%"},
        "Expected the four original net margin buckets.",
    )
    for key in ("burned", "collected"):
        for section in ("next_year", "by_margin"):
            total = events = 0
            for label, group in data[section].items():
                n, k = group[key]
                require(
                    type(n) is int and type(k) is int and 0 <= k <= n and n > 0,
                    f"Invalid or empty group: {label}, {key}",
                )
                if section == "next_year":
                    row = data["years"][label]
                    eligible = row["profit_cash_out"]
                    if key == "collected":
                        eligible = row["profit"] - eligible
                    require(n <= eligible, f"Too many follow-ups in {label}, {key}")
                total += n
                events += k
            require([total, events] == data["pooled"][key], f"Totals disagree: {section}, {key}")
    return data


def verify():
    """Reconcile both SMCI statements and the independent T-shirt cash ledger."""
    s, lines = SMCI, SMCI_LINES
    change = sum(s[k] for k in ("operating", "investing", "financing", "currency"))
    bridge = sum(sum(x) if isinstance(x, list) else x for x in lines.values())
    # One unit in the last reported decimal is $1,000. Both totals should match exactly.
    require(
        math.isclose(s["start"] + change, s["end"], abs_tol=0.0001, rel_tol=0),
        "Cash sections do not reconcile to closing cash.",
    )
    require(
        math.isclose(bridge, s["operating"], abs_tol=0.0001, rel_tol=0),
        "Income adjustments do not reconcile to operating cash flow.",
    )
    profit, inventory, invoice, cash = shirts()
    require(cash == -SHIRTS["cost"] * SHIRTS["bought"], "T-shirt purchase mismatch.")
    require(cash + invoice == profit - inventory, "T-shirt collection mismatch.")


def numbers(data):
    """Report the arithmetic behind the article, using the supplied study snapshot."""
    s, lines = SMCI, SMCI_LINES
    print("US dollars in millions except the T-shirt example and study counts.")
    print(f"Supermicro: cash {s['start']:,.3f} to {s['end']:,.3f}, change {s['end'] - s['start']:+,.3f}")
    print(f"  Hypothetical closing cash excluding net financing: {s['end'] - s['financing']:,.3f}")
    print(f"  Noncash items {sum(lines['non_cash']):+,.3f}, other {sum(lines['other']):+,.3f}")
    for span in (5, 10):
        picked = list(SMCI_YEARS.values())[-span:]
        print(
            f"  Last {span} years: profit {sum(p for p, _ in picked):,.3f}, "
            f"operating cash {sum(c for _, c in picked):,.3f}"
        )
    prior_nine = sum(cash for _, cash in list(SMCI_YEARS.values())[:-1])
    print(f"  FY2017-FY2025 operating cash {prior_nine:,.3f}, FY2026 {s['operating']:,.3f}")
    print(f"  FY2026 gap between income and operating cash {lines['profit'] - s['operating']:,.3f}")
    # The CFO's ratios use average balances and the days in the quarter.
    q = QUARTER
    per_day = q["cost_of_sales"] / q["days"]
    days = [sum(q[k]) / 2 / base for k, base in (
        ("inventories", per_day), ("receivables", q["sales"] / q["days"]), ("payables", per_day))]
    print("Sept 2026 quarter: {:.0f} days of inventory, {:.0f} to collect, {:.0f} to pay suppliers".format(*days))
    print(f"  Paying 16 days sooner is worth {16 * per_day:,.0f}. Cash flow lines: {q['cash_lines']}")
    print(f"Starbucks: {STARBUCKS}. JPMorgan: {JPMORGAN}")
    profit, inventory, invoice, cash = shirts()
    print(
        f"T-shirts: profit ${profit}, stock ${inventory}, invoice ${invoice}, "
        f"cash in month 1 -${abs(cash)}, cumulative cash ${cash + invoice}"
    )
    print(f"Kraft Heinz: {KRAFT}")
    a = AMAZON
    net = a["purchases"] - a["proceeds"]
    print(f"Amazon: net capital spending {net:,}, free cash flow {a['operating'] - net:,}")
    print(
        f"Snowflake: OCF less stock pay (sensitivity only) {SNOWFLAKE['operating'] - SNOWFLAKE['stock_pay']:,.3f}"
    )
    print(f"Beyond Meat: {BEYOND}")
    # Reversing this ONE classification affects both terms equally. This
    # illustration is not a reconstruction of the later restated accounts.
    w = WORLDCOM
    for move in (0, w["transfers"]):
        ocf, capex = w["operating"] - move, w["capex"] - move
        print(f"WorldCom: after moving {move:,}, {ocf:,} less {capex:,} = {ocf - capex:,}")
    y = data["years"]["2025"]
    print(
        f"2025: {y['companies']:,} filers. Negative OCF for {y['profit_cash_out']} of "
        f"{y['profit']:,} profitable filers ({y['profit_cash_out'] / y['profit']:.1%}). "
        f"Positive OCF for {y['loss_cash_in']} of {y['loss']} with income <= 0 "
        f"({y['loss_cash_in'] / y['loss']:.1%}). OCF above net income for {y['profit_cash_above']:,} "
        f"profitable filers ({y['profit_cash_above'] / y['profit']:.1%})."
    )
    for key, (n, k) in data["pooled"].items():
        group = "OCF < 0" if key == "burned" else "OCF >= 0"
        eligible = sum(
            row["profit_cash_out"] if key == "burned" else row["profit"] - row["profit_cash_out"]
            for year, row in data["years"].items()
            if year in data["next_year"]
        )
        print(
            f"  {group}: next income <= 0 in {k:,} of {n:,} ({k / n:.1%}). "
            f"Unmatched: {eligible - n:,} of {eligible:,} ({1 - n / eligible:.1%})."
        )
    higher = 0
    for section in ("next_year", "by_margin"):
        for label, group in data[section].items():
            (n, k), (m, j) = group["burned"], group["collected"]
            if section == "next_year":
                higher += k / n > j / m
            print(f"  {label.replace('over 10%', '10% or more')}: {k / n:.1%} vs {j / m:.1%}")
    print(f"Years with a higher rate in the negative OCF group: {higher}/{len(data['next_year'])}")


# ------------------------------------------------------------ one company
PROFIT_TAGS = ("NetIncomeLoss", "ProfitLoss")
CASH_TAGS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)


def sec_json(url, email):
    """Identify the reader to EDGAR and back off on temporary service errors."""
    request = urllib.request.Request(url, headers={"User-Agent": f"CodeZero2Hero cash flow check {email}"})
    for attempt in range(4):
        time.sleep(0.2 * 2**attempt)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            delay = error.headers.get("Retry-After", "") if error.headers else ""
            time.sleep(int(delay) if delay.isdigit() else 2 ** (attempt + 1))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise


def annual(facts, tags):
    """Index USD annual facts by BOTH dates, using fallback tags per period.

    A comparable figure can recur in later annual filings. For the same
    concept and period, keep the newest one, including amendments. A fallback
    must never wipe out years already found under a preferred concept.
    """
    found = {}
    forms = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
    for tag in tags:
        rows = facts.get(tag, {}).get("units", {}).get("USD", [])
        for row in sorted(rows, key=lambda r: r.get("filed", ""), reverse=True):
            if not row.get("start") or row.get("form") not in forms:
                continue
            start, end = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
            if 350 <= (end - start).days + 1 <= 380:
                found.setdefault((start, end), (row["val"], tag))
    return found


def check(ticker, email=None, facts_path=None):
    """Pair complete reporting periods, then total up to five of them in dollars."""
    ticker = ticker.upper()
    if facts_path:
        payload = json.loads(facts_path.read_text(encoding="utf-8"))
        # Companyfacts does not carry a ticker. Show the real entity name
        # rather than silently labelling an arbitrary local file as this ticker.
        ticker = payload.get("entityName") or f"CIK {payload.get('cik', 'unknown')}"
    else:
        lookup = sec_json("https://www.sec.gov/files/company_tickers.json", email)
        ciks = {v["ticker"].upper(): int(v["cik_str"]) for v in lookup.values()}
        if ticker not in ciks:
            raise ValueError(f"{ticker} is absent from the SEC ticker list.")
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{ciks[ticker]:010d}.json"
        payload = sec_json(url, email)
    facts = payload["facts"].get("us-gaap", {})
    profit, cash = annual(facts, PROFIT_TAGS), annual(facts, CASH_TAGS)
    periods = sorted(profit.keys() & cash.keys(), key=lambda p: p[1])[-5:]
    require(periods, "No matching annual USD periods under US GAAP.")
    require(len({p[1] for p in periods}) == len(periods), "Ambiguous reporting dates. Check the filing.")
    if len(periods) < 5:
        print(f"Only {len(periods)} matching annual period(s) available.")
    for before, after in zip(periods, periods[1:]):
        if (after[0] - before[1]).days != 1:
            raise ValueError("Periods have a gap or overlap. Review the annual filings before adding them.")
    if any(profit[p][1] != PROFIT_TAGS[0] or cash[p][1] != CASH_TAGS[0] for p in periods):
        print("Fallback tags used. Check the scope of profit and cash in the filings.")
        for p in periods:
            if profit[p][1] != PROFIT_TAGS[0] or cash[p][1] != CASH_TAGS[0]:
                print(f"  {p[1]}: {profit[p][1]}, {cash[p][1]}")
    print(f"{ticker}, millions of dollars")
    print(f"{'Year ended':<14}{'Net income':>14}{'Operating cash':>18}")
    for p in periods:
        print(f"{str(p[1]):<14}{profit[p][0] / 1e6:>14,.0f}{cash[p][0] / 1e6:>18,.0f}")
    print(
        f"{'Total':<14}{sum(profit[p][0] for p in periods) / 1e6:>14,.0f}"
        f"{sum(cash[p][0] for p in periods) / 1e6:>18,.0f}"
    )


# ----------------------------------------------------------------- charts
W, H = 1200, 600
OPERATING, INVESTING, FINANCING = "#1baf7a", "#c98500", "#9085e9"
PROFIT, ROSE, BLUE = "#b7c4da", "#e8606f", "#3987e5"
INK, LIGHT, MUTED, GRID = "#F4F7FB", "#B9C6DA", "#8496B0", "#2A3B58"
MINUS = "\u2212"


def money(value, digits=2, plus=False):
    """Billions from millions, with a real minus sign."""
    sign = MINUS if value < 0 else "+" if plus else ""
    return f"{sign}${abs(value) / 1000:,.{digits}f}bn"


class Canvas:
    """A 1200 x 600 drawing surface measured in pixels from the top left."""

    def __init__(self, title, subtitle, source, glow=OPERATING):
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        from matplotlib import colors

        family = "DejaVu Sans"  # Bundled with Matplotlib for consistent text widths.
        plt.rcParams.update({"font.family": family, "text.parse_math": False})
        self.np, self.rgb = np, colors.to_rgb
        # Render at 2x and downsample once. Using a full-figure axis keeps
        # the 1200 by 600 layout identical across standard display settings.
        self.fig = plt.figure(figsize=(12, 6), dpi=200)
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set(xlim=(0, W), ylim=(H, 0))
        self.ax.axis("off")
        # Navy gradient plus one soft light in the top right corner.
        yy, xx = np.mgrid[0:H:2, 0:W:2]
        mix = ((xx / W) * 0.45 + (yy / H) * 0.55)[..., None]
        base = (1 - mix) * np.array(self.rgb("#0A1226")) + mix * np.array(self.rgb("#182744"))
        light = np.exp(-(((xx - 1080) / 420) ** 2 + ((yy + 20) / 260) ** 2))[..., None] * 0.20
        self.ax.imshow(
            np.clip(base * (1 - light) + np.array(self.rgb(glow)) * light, 0, 1),
            extent=(0, W, H, 0),
            aspect="auto",
            zorder=0,
            interpolation="bilinear",
        )
        if title:
            self.bar(48, 30, 104, 35, glow, radius=2.5, halo=False)
            self.text(48, 66, title, 27, INK, "bold")
            self.text(48, 101, subtitle, 15.5, LIGHT)
            self.text(48, 577, source, 12, MUTED)
        self.text(1152, 577, "codezero2hero.com", 13, LIGHT, "bold", "right")

    def text(self, x, y, message, size=15, color=LIGHT, weight="normal", align="left", z=6, alpha=1):
        """Centre the capitals on y, so words with and without a g share a baseline."""
        for i, row in enumerate(message.split("\n")):
            # 72 pt / 100 final pixels per inch = 0.72 pt per final pixel.
            self.ax.text(
                x,
                y + 0.36 * size + i * 1.5 * size,
                row,
                fontsize=size * 0.72,
                color=color,
                fontweight=weight,
                ha=align,
                va="baseline",
                zorder=z,
                alpha=alpha,
            )

    def line(self, x0, y0, x1, y1, color=GRID, width=1, z=2, dash=None, alpha=1):
        self.ax.plot(
            [x0, x1],
            [y0, y1],
            color=color,
            lw=width * 0.6,
            zorder=z,
            alpha=alpha,
            linestyle=(0, dash) if dash else "-",
            solid_capstyle="round",
        )

    def bar(self, x0, y0, x1, y1, color, radius=5, halo=True, z=4, fade="y"):
        """A rounded bar with a light-to-dark gradient and a faint halo."""
        from matplotlib.patches import FancyBboxPatch

        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        wide, tall = max(x1 - x0, 1.5), max(y1 - y0, 1.5)
        radius = min(radius, wide / 2, tall / 2)

        def shape(pad, **style):
            return FancyBboxPatch(
                (x0 - pad, y0 - pad),
                wide + 2 * pad,
                tall + 2 * pad,
                boxstyle=f"round,pad=0,rounding_size={radius + pad}",
                linewidth=0,
                **style,
            )

        if halo:
            for pad, alpha in ((10, 0.04), (6, 0.05), (3, 0.07)):
                self.ax.add_patch(shape(pad, facecolor=color, alpha=alpha, zorder=z - 1))
        rgb = self.np.array(self.rgb(color))
        ramp = self.np.linspace(0.20, -0.16, 64)[:, None]
        tint = self.np.where(ramp > 0, rgb + (1 - rgb) * ramp, rgb * (1 + ramp))
        strip = tint[:, None, :] if fade == "y" else tint[None, ::-1, :]
        clip = shape(0, facecolor="none", zorder=z)
        self.ax.add_patch(clip)
        image = self.ax.imshow(
            strip, extent=(x0, x0 + wide, y0 + tall, y0), aspect="auto", zorder=z, interpolation="bilinear"
        )
        image.set_clip_path(clip)
        self.ax.set(xlim=(0, W), ylim=(H, 0))

    def panel(self, x0, y0, x1, y1):
        from matplotlib.patches import FancyBboxPatch

        self.ax.add_patch(
            FancyBboxPatch(
                (x0, y0),
                x1 - x0,
                y1 - y0,
                boxstyle="round,pad=0,rounding_size=14",
                facecolor="#FFFFFF",
                alpha=0.045,
                linewidth=0,
                zorder=1,
            )
        )

    def dots(self, xs, ys, color, size, z=4, alpha=1):
        self.ax.scatter(xs, ys, s=(size * 0.6) ** 2, color=color, linewidths=0, zorder=z, alpha=alpha)

    def save(self, folder, name):
        import matplotlib.pyplot as plt
        from PIL import Image

        folder.mkdir(parents=True, exist_ok=True)
        self.fig.canvas.draw()
        image = Image.fromarray(self.np.asarray(self.fig.canvas.buffer_rgba())).convert("RGB")
        image = image.resize((W, H), Image.Resampling.LANCZOS)
        image.save(folder / f"{name}.png", optimize=True)
        image.save(folder / f"{name}.webp", quality=93, method=6)
        plt.close(self.fig)
        print(f"Saved {name}")


def chart_bank_balance(out):
    c = Canvas(
        "Supermicro used $6.81bn in operations. Cash still rose.",
        "Fiscal year ended June 30, 2026. The bars group cash flows by activity, in billions of US dollars.",
        "Supermicro FY2026 10-K, pp. 63-64. Includes restricted cash. Currency movements reduced cash by $9.4m.",
        FINANCING,
    )

    def y(v):
        return 402 - v / 1000 * 32.5

    s, steps = SMCI, []
    level = s["start"]
    steps.append(("Cash at the start", 0, level, BLUE, money(level)))
    for key, label, color in (
        ("operating", "Operating", OPERATING),
        ("investing", "Investing", INVESTING),
        ("financing", "Financing", FINANCING),
    ):
        steps.append((label, level, level + s[key], color, money(s[key], plus=True)))
        level += s[key]
    steps.append(("Cash at the end", 0, s["end"], BLUE, money(s["end"])))
    c.line(48, y(0), 1152, y(0), MUTED, 1.2)
    c.text(1152, y(0) + 15, "zero", 12, MUTED, align="right")
    for i, (label, a, b, color, tag) in enumerate(steps):
        x = 150 + i * 212
        c.bar(x - 56, y(a), x + 56, y(b), color)
        if i < 4:
            edge = y(b) if i else y(s["start"])
            c.line(x + 60, edge, x + 152, edge, LIGHT, 1.2, dash=(3, 3), alpha=0.7)
        above = y(max(a, b)) - 20
        c.text(x, above, tag, 21, INK, "bold", "center")
        if i in (1, 3):
            c.text(
                x,
                y((a + b) / 2),
                "\u2193" if b < a else "\u2191",
                40,
                "#FFFFFF",
                "bold",
                "center",
                alpha=0.55,
            )
        c.text(x, 535, label, 16, LIGHT, "bold", "center")
    # Ordering the flows by section is not a timeline of the bank account.
    gap = s["end"] - s["financing"]
    c.text(574, y(gap) + 23, f"{money(gap)} without financing", 15, LIGHT, align="center")
    c.save(out, "01_bank_balance")


def chart_bridge(out):
    c = Canvas(
        "How a $2.2 billion profit became a $6.8 billion outflow",
        "Every step between net income and operating cash flow at Supermicro, fiscal 2026. Billions of US dollars.",
        "Super Micro Computer, Form 10-K 2026. Small lines grouped by the author.",
        ROSE,
    )
    n = SMCI_LINES
    rows = [
        ("Profit", "Net income", n["profit"]),
        ("Net noncash adjustments", "Stock pay, write-downs, depreciation", sum(n["non_cash"])),
        ("More owed by customers", "Accounts receivable", n["receivables"]),
        ("Inventory build", "Inventories", n["inventories"]),
        ("Billed or paid in advance", "Deferred revenue", n["deferred_revenue"]),
        ("More owed to suppliers", "Accounts payable", n["payables"]),
        ("Everything else", "Taxes, accruals, prepaid costs", sum(n["other"])),
    ]

    def x(v):
        return 860 + v / 1000 * 45

    c.line(x(0), 128, x(0), 548, MUTED, 1.2)
    level = 0
    for i, (plain, filing, value) in enumerate(rows):
        y = 152 + i * 51
        color = PROFIT if i == 0 else OPERATING if value > 0 else ROSE
        c.text(48, y - 9, plain, 16.5, INK, "bold")
        c.text(48, y + 12, filing, 12.5, MUTED)
        c.bar(x(level), y - 14, x(level + value), y + 14, color, fade="x", halo=False)
        level += value
        if i < 6:
            c.line(x(level), y + 16, x(level), y + 35, LIGHT, 1.1, dash=(2, 2), alpha=0.7)
        right = x(max(level, level - value))
        left = x(min(level, level - value))
        if value < 0:
            c.text(left - 12, y, money(value), 17, INK, "bold", "right")
        else:
            c.text(right + 12, y, money(value, plus=i > 0), 17, INK, "bold")
    y = 152 + 7 * 51
    c.line(48, y - 26, 1152, y - 26, GRID, 1)
    c.text(48, y, "Operating cash flow", 18, INK, "bold")
    # Green adds and red subtracts in this chart, so a negative total is red.
    c.bar(x(0), y - 15, x(level), y + 15, ROSE if level < 0 else OPERATING, fade="x")
    c.text(x(level) - 12, y, money(level), 21, INK, "bold", "right")
    c.save(out, "02_profit_to_cash")


def chart_ten_years(out):
    c = Canvas(
        "Ten years of profit, five with operating outflows",
        "Supermicro's net income and operating cash flow, fiscal 2017 to 2026. Billions of US dollars.",
        "Super Micro Computer, Forms 10-K, through SEC EDGAR.",
        OPERATING,
    )

    def y(v):
        return 252 - v / 1000 * 38

    for v in (2000, 0, -2000, -4000, -6000):
        c.line(92, y(v), 1152, y(v), MUTED if v == 0 else GRID, 1.2 if v == 0 else 1)
        c.text(
            80, y(v), f"{MINUS if v < 0 else ''}${abs(v) // 1000}" if v else "0", 13, MUTED, align="right"
        )
    for i, (year, (profit, cash)) in enumerate(SMCI_YEARS.items()):
        x = 148 + i * 105
        c.bar(x - 33, y(0), x - 2, y(profit), PROFIT, radius=3, halo=False)
        c.bar(x + 2, y(0), x + 33, y(cash), OPERATING, radius=3, halo=abs(cash) > 1000)
        # A fixed baseline keeps the year labels clear of the largest outflow.
        c.text(x, 549, str(year), 14, INK if cash < 0 else LIGHT, "bold", "center")
    c.text(1075, y(2230) - 15, "$2.23", 15, INK, "bold", "center")
    c.text(1110, y(-6810) + 14, f"{MINUS}$6.81", 15, INK, "bold", "center")
    c.text(900, y(-2486) + 16, f"{MINUS}$2.49", 15, INK, "bold", "center")
    c.text(1005, y(1660) - 14, "$1.66", 15, INK, "bold", "center")
    picked = list(SMCI_YEARS.values())
    c.panel(118, 330, 640, 496)
    c.text(144, 354, "Added up over the ten years", 14, MUTED)
    for k, (label, color, total) in enumerate(
        (
            ("Net income", PROFIT, sum(p for p, _ in picked)),
            ("Operating cash flow", OPERATING, sum(q for _, q in picked)),
        )
    ):
        top = 390 + 57 * k
        c.bar(144, top - 9, 162, top + 9, color, radius=3, halo=False)
        c.text(174, top, label, 16, LIGHT)
        c.text(616, top, money(total, plus=True), 29, INK, "bold", "right")
    c.save(out, "03_ten_years")


def chart_crowd(out, data):
    y25 = data["years"]["2025"]
    sample = "Strict date matching" if "matching" in data else "SEC XBRL frames"
    c = Canvas(
        "When profit and operating cash flow disagree",
        f"One dot for each of {y25['companies']:,} SEC filers with at least $50 million in revenue in the 2025 sample.",
        f"{sample}. Excludes SIC 6000-6999 and unknown industry codes. Each dot represents one filer.",
        OPERATING,
    )

    def crowd(x0, columns, total, lit, color):
        # Fill rows from the left. Reduce spacing for larger updated samples.
        pitch = min(9.9, 300 / max(1, math.ceil(total / columns) - 1))
        xs, ys = [], []
        for k in range(total):
            xs.append(x0 + (k % columns) * pitch)
            ys.append(222 + (k // columns) * pitch)
        c.dots(xs[lit:], ys[lit:], "#4A5F82", 5.6, alpha=0.75)
        c.dots(xs[:lit], ys[:lit], color, 13, z=3, alpha=0.16)
        c.dots(xs[:lit], ys[:lit], color, 7.2, z=5)

    for x0, columns, total, lit, color, head, tail in (
        (54, 55, y25["profit"], y25["profit_cash_out"], ROSE, "made a profit", "used cash in operations"),
        (
            684,
            47,
            y25["loss"],
            y25["loss_cash_in"],
            OPERATING,
            "broke even or lost money",
            "had positive operating cash flow",
        ),
    ):
        c.text(x0 - 6, 143, f"{total:,} {head}", 17, LIGHT)
        c.dots([x0 + 2], [180], color, 14)
        c.text(x0 + 18, 180, f"{lit:,} {tail} ({lit / total:.1%})", 17, INK, "bold")
        crowd(x0, columns, total, lit, color)
    c.save(out, "04_profit_and_cash")


def chart_next_year(out, data):
    sample = "Strict date matching" if "matching" in data else "SEC XBRL frames"
    c = Canvas(
        "How often did a profit disappear the following year?",
        "Share of profitable filers that broke even or lost money the next year. The horizontal axis shows the starting year.",
        f"{sample}. Pooled rates count each matched company-year once. A company can appear in several years.",
        ROSE,
    )
    years = sorted(map(int, data["next_year"]))

    def x(year):
        return 100 + (year - years[0]) * 72

    # Scale the vertical axis if refreshed rates exceed the original 50%.
    peak = max(k / n for pair in data["next_year"].values() for n, k in pair.values())
    ticks = max(5, math.ceil(peak * 10))

    def y(rate):
        return 520 - rate * 3700 / ticks

    for level in (i / 10 for i in range(ticks + 1)):
        c.line(100, y(level), 892, y(level), GRID, 1)
        c.text(86, y(level), f"{level:.0%}", 13, MUTED, align="right")
    for year in years:
        c.text(x(year), 543, str(year), 13, MUTED, align="center")
    for key, color, label in (
        ("burned", ROSE, "Operating cash flow < 0"),
        ("collected", OPERATING, "Operating cash flow ≥ 0"),
    ):
        rates = [data["next_year"][str(k)][key] for k in years]
        rates = [b / a for a, b in rates]
        for width, alpha in ((14, 0.06), (8, 0.10)):
            c.ax.plot(
                [x(k) for k in years],
                [y(r) for r in rates],
                color=color,
                lw=width * 0.6,
                alpha=alpha,
                zorder=3,
            )
        c.ax.plot([x(k) for k in years], [y(r) for r in rates], color=color, lw=2.8 * 0.6, zorder=4)
        c.dots([x(k) for k in years], [y(r) for r in rates], "#14213C", 13, z=5)
        c.dots([x(k) for k in years], [y(r) for r in rates], color, 9, z=6)
        n, losses = data["pooled"][key]
        top = 205 if key == "burned" else 396
        c.panel(916, top - 48, 1152, top + 84)
        c.bar(940, top - 31, 944, top + 67, color, radius=2, halo=False)
        c.text(960, top - 24, label, 13, LIGHT)
        c.text(960, top + 16, f"{losses / n:.1%}", 42, INK, "bold")
        c.text(960, top + 58, f"{losses:,} of {n:,}", 13.5, MUTED)
    c.save(out, "05_year_after")


def chart_sections(out):
    c = Canvas(
        "Four companies, three numbers each",
        "Net cash from each section, in billions of US dollars. Bars are scaled within each company.",
        "Company filings. Amazon covers the twelve months to September 30, 2026.",
        INVESTING,
    )
    notes = {
        "Kraft Heinz": "Cash covered investment\nand dividends",
        "Netflix": "Buybacks used\n$9.13bn",
        "Amazon": "Customers and lenders\nfund the spending",
        "Supermicro": "Financing more than\ncovered the outflows",
    }
    # Different businesses can be several orders of magnitude apart.
    # Within each panel use one scale and preserve the common zero line.
    for i, (name, (period, values)) in enumerate(SECTIONS.items()):
        x0 = 48 + i * 280
        c.panel(x0, 128, x0 + 264, 548)
        c.text(x0 + 132, 154, name, 19, INK, "bold", "center")
        c.text(x0 + 132, 178, period, 12.5, MUTED, align="center")
        scale = 100 / max(abs(v) for v in values)
        c.line(x0 + 18, 328, x0 + 246, 328, MUTED, 1.2)
        for k, (value, color, label) in enumerate(
            zip(values, (OPERATING, INVESTING, FINANCING), ("Operating", "Investing", "Financing"))
        ):
            x = x0 + 52 + k * 80
            c.bar(x - 24, 328, x + 24, 328 - value * scale, color, radius=4)
            digits = 0 if abs(value) > 100000 else 1
            tag = f"{MINUS if value < 0 else '+'}{abs(value) / 1000:,.{digits}f}"
            c.text(x, 328 - value * scale + (-15 if value > 0 else 16), tag, 16, INK, "bold", "center")
            c.text(x, 468, label, 12, LIGHT, align="center")
        c.text(x0 + 132, 505, notes[name], 14, LIGHT, align="center")
    c.save(out, "06_three_sections")


def chart_worldcom(out):
    from matplotlib.patches import FancyBboxPatch

    c = Canvas(
        "WorldCom moved $3.055bn between sections",
        "2001, in billions of US dollars. The second row reverses only the line costs, ignoring taxes and other corrections.",
        "WorldCom 2001 Form 10-K405 and June 25, 2002 announcement. Simplified illustration.",
        ROSE,
    )
    w = WORLDCOM
    rows = [
        ("As reported", w["operating"], w["capex"], False),
        (
            "With the transfers\nput back",
            w["operating"] - w["transfers"],
            w["capex"] - w["transfers"],
            True,
        ),
    ]
    for x, label in ((262, "Operating cash flow"), (632, "Capital spending")):
        c.text(x, 148, label, 16, LIGHT, "bold")
    c.text(1152, 148, "OCF less capex", 16, LIGHT, "bold", "right")
    for i, (label, cash, capex, ghost) in enumerate(rows):
        y = 238 + i * 175
        c.text(48, y - (13 if ghost else 0), label, 18, INK, "bold")
        for x, value, color in ((262, cash, OPERATING), (632, capex, INVESTING)):
            width = value / 1000 * 29
            c.bar(x, y - 34, x + width, y + 34, color, radius=6, fade="x")
            c.text(x + 16, y, f"${value / 1000:.3f}bn", 19, "#07101F", "bold")
            if ghost:
                extra = w["transfers"] / 1000 * 29
                c.ax.add_patch(
                    FancyBboxPatch(
                        (x + width + 4, y - 33),
                        extra - 6,
                        66,
                        boxstyle="round,pad=0,rounding_size=6",
                        facecolor=ROSE,
                        alpha=0.22,
                        edgecolor=ROSE,
                        linewidth=0.8,
                        linestyle=(0, (3, 2)),
                        zorder=3,
                    )
                )
                c.text(x + width + extra / 2 + 1, y, "$3.055bn", 14, INK, "bold", "center")
        c.text(1152, y, f"${(cash - capex) / 1000:.3f}bn", 28, INK, "bold", "right")
    c.line(48, 325, 1152, 325, GRID, 1)
    c.text(
        262,
        497,
        "Each dollar moved out of operating expenses also inflated capital spending by one dollar.",
        15.5,
        LIGHT,
    )
    c.save(out, "07_worldcom")


def chart_shirts(out):
    """Show the invoice once as revenue and once, a month later, as cash."""
    profit, inventory, invoice, cash = shirts()
    c = Canvas(
        "When the café pays, how much profit do I make?",
        "I pay for ten shirts today. The café takes six and pays the invoice next month. All amounts in US dollars.",
        "Illustrative example. No other transactions, taxes or expenses. The remaining four shirts are valued at cost.",
        OPERATING,
    )
    # Both months use a common zero and a common dollar scale. The summary
    # underneath distinguishes a period flow from the value still in stock.
    scale = 200 / max(abs(cash), invoice, profit)
    for x, label, earnings, flow in (
        (48, "Month 1    /    I deliver the shirts", profit, cash),
        (612, "Month 2    /    The café pays", 0, invoice),
    ):
        c.panel(x, 137, x + 540, 401)
        c.text(x + 24, 166, label, 19, INK, "bold")
        zero = x + 264
        c.line(zero, 201, zero, 358, MUTED, 1.3)
        c.text(zero, 375, "$0", 14, MUTED, align="center")
        for y, value, title in ((243, earnings, "Profit"), (327, flow, "Operating cash flow")):
            c.text(x + 24, y - 31, title, 15, LIGHT)
            shade = PROFIT if title == "Profit" else ROSE if value < 0 else OPERATING
            if value:
                c.bar(zero, y - 17, zero + value * scale, y + 17, shade, halo=False, fade="x")
            else:
                c.dots([zero], [y], PROFIT, 10)
            tag = f"{MINUS if value < 0 else '+' if value > 0 else ''}${abs(value)}"
            if value:
                c.text(zero + value * scale / 2, y, tag, 18, "#091429", "bold", "center")
            else:
                c.text(zero + 18, y, tag, 18, INK, "bold")
    c.text(48, 439, "After both months", 17, LIGHT, "bold")
    for x, value, label in (
        (48, profit, "profit"),
        (425, cash + invoice, "net cash received"),
        (821, inventory, "still in the box"),
    ):
        c.text(x, 492, f"${value}", 35, INK, "bold")
        c.text(x + 99, 492, label, 18, LIGHT)
    c.save(out, "08_t_shirts")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("numbers", "charts", "check"), nargs="?", default="numbers")
    parser.add_argument("ticker", nargs="?", help="Ticker for check, for example SMCI")
    parser.add_argument("--email", help="Real contact email for the SEC")
    parser.add_argument("--facts", type=Path, help="Local companyfacts JSON for an offline check")
    parser.add_argument("--out", type=Path, default=HERE / "charts")
    parser.add_argument("--study", type=Path, default=SNAPSHOT, help="Study JSON to validate and use")
    args = parser.parse_args()
    try:
        if args.mode == "check":
            if not args.facts and (not args.ticker or not args.email or "@" not in args.email):
                parser.error("try: check SMCI --email you@example.com or check --facts companyfacts.json")
            check(args.ticker or "", args.email, args.facts)
            return
        if args.ticker or args.email or args.facts:
            parser.error("Ticker, --email and --facts apply to check only.")
        data = study(args.study)
        verify()
        if "matching" in data:
            print("Sensitivity run. These figures can differ from the original article.")
        if args.mode == "numbers":
            numbers(data)
            return
        # Keep the original seven image filenames for existing CloudFront links.
        for draw in (chart_bank_balance, chart_bridge, chart_ten_years):
            draw(args.out)
        chart_crowd(args.out, data)
        chart_next_year(args.out, data)
        for draw in (chart_sections, chart_worldcom, chart_shirts):
            draw(args.out)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        parser.exit(1, f"Could not finish {args.mode}: {exc}\n")


if __name__ == "__main__":
    main()
