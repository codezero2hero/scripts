#!/usr/bin/env python3
"""
Run with Python 3.10 or later. No downloads or API keys are needed at run time.

    python3 three_statements_charts.v2.py --check
    python3 three_statements_charts.v2.py --check --unpaid 700
    python3 -m pip install "matplotlib>=3.7" "Pillow>=9.3"
    python3 three_statements_charts.v2.py --out charts
    python3 three_statements_charts.v2.py --unpaid 700 --out cafe_charts

The default run writes 1200 x 600 PNGs and lossless WebPs. 
Use --check needs only the standard library.
Use a fresh --out for experiments.

The stand is fictional and starts with no assets, liabilities or equity.
Inputs are whole US dollars. Coca-Cola's reported amounts are USD millions.
Have fun!
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, fields, replace
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "charts"
Amount = int | Decimal


@dataclass(frozen=True)
class Summer:
    """Edit these ten events to run a different first summer."""

    savings: int = 500           # 1. Owner contribution, never revenue.
    loan: int = 300              # 2. Principal is still outstanding on 31 August.
    equipment: int = 400         # 3. Table, cooler and juicer, paid for in June.
    life: int = 4                #    Summers of use, with no residual value.
    purchases: int = 600         # 4. All supplies bought, including unused stock.
    payable: int = 50            #    Portion of purchases due to the grocer.
    cups: int = 750              # 5. All cups delivered, even those sold on credit.
    price: int = 2               #    Dollars per cup.
    unpaid: int = 100            #    Sales still to be collected, assumed collectible.
    used: int = 500              # 6. Cost of supplies in the cups sold.
    helper: int = 150            # 7. Cash wage for help selling at the stand.
    permit: int = 100            # 8. This summer's permit and signs.
    interest: int = 15           # 9. Paid interest is operating cash in this model.
    draw: int = 200              # 10. Owner withdrawal, separate from wages.

    @property
    def sales(self) -> int:
        return self.cups * self.price

    def validate(self) -> None:
        """Reject impossible amounts before any charts or margins are calculated."""
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative whole number")
        if self.life == 0:
            raise ValueError("Equipment life must be at least one summer")
        if self.unpaid > self.sales:
            raise ValueError("Unpaid sales cannot exceed sales")
        if self.payable > self.purchases:
            raise ValueError("The grocer cannot be owed more than purchases")
        if self.used > self.purchases:
            raise ValueError("With no opening inventory, use cannot exceed purchases")


# Use the definitions in the filing to check three years of cash movements
# and changes in retained earnings. For dividends
# we need the equity statement, which differs by $1m from cash paid in 2023.
# https://www.sec.gov/Archives/edgar/data/21344/000162828026010047/ko-20251231.htm
# See printed pages 61, 63, 64 and 65, plus MD&A under Operating Activities.
@dataclass(frozen=True)
class CompanyYear:
    year: int
    net_income: int
    operations: int
    investing: int
    financing: int
    fx: int
    change: int
    opening: int               # Includes restricted cash and equivalents.
    closing: int
    unrestricted: int          # Cash and equivalents on the balance sheet.
    restricted: int
    parent_profit: int         # Earnings attributable to Coca-Cola shareowners.
    dividends: int             # Positive amount deducted from retained earnings.
    retained_open: int
    retained_close: int


KO = (
    CompanyYear(
        year=2023, net_income=10_703, operations=11_599, investing=-3_349,
        financing=-8_310, fx=-73, change=-133, opening=9_825, closing=9_692,
        unrestricted=9_366, restricted=326, parent_profit=10_714,
        dividends=7_951, retained_open=71_019, retained_close=73_782,
    ),
    CompanyYear(
        year=2024, net_income=10_649, operations=6_805, investing=2_524,
        financing=-6_910, fx=-623, change=1_796, opening=9_692, closing=11_488,
        unrestricted=10_828, restricted=660, parent_profit=10_631,
        dividends=8_359, retained_open=73_782, retained_close=76_054,
    ),
    CompanyYear(
        year=2025, net_income=13_137, operations=7_408, investing=-67,
        financing=-8_140, fx=321, change=-478, opening=11_488, closing=11_010,
        unrestricted=10_270, restricted=740, parent_profit=13_107,
        dividends=8_779, retained_open=76_054, retained_close=80_382,
    ),
)
KO_REVENUE_2025 = 47_941
KO_GROSS_PROFIT_2025 = 29_544
# Note 18 gives the final payment. MD&A identifies the part classified as
# financing. The balance is the operating outflow, rounded to $6.1bn in MD&A.
FAIRLIFE_OPERATING = 6_173 - 104


@dataclass(frozen=True)
class Statements:
    """Signed rows are shared by the console report, the checks and the charts."""

    events: Summer
    income: dict[str, Amount]
    flows: dict[str, Amount]
    assets: dict[str, Amount]
    liabilities: dict[str, Amount]
    equity: dict[str, Amount]


def build(e: Summer = Summer()) -> Statements:
    """Apply accrual accounting first, then reconcile profit to cash."""
    e.validate()
    # Only one season's use belongs in profit. Round to cents, so changing
    # equipment life to three summers still gives an exact balance sheet.
    wear = (Decimal(e.equipment) / e.life).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    gross = e.sales - e.used
    operating_profit = gross - e.helper - e.permit - wear
    profit = operating_profit - e.interest  # No income tax or owner wage assumed.
    income = {
        "Sales": e.sales,
        "Supplies used": -e.used,
        "Gross profit": gross,
        "Helper": -e.helper,
        "Permit and signs": -e.permit,
        "Depreciation": -wear,
        "Operating profit": operating_profit,
        "Interest": -e.interest,
        "Net income": profit,
    }

    # The indirect method uses CHANGES in working capital. Here opening
    # balances are zero, so the changes equal the closing balances. In year
    # two we would subtract opening receivables, inventory and payables first.
    stock = e.purchases - e.used
    operations = profit + wear - e.unpaid - stock + e.payable
    investing = -e.equipment
    financing = e.savings + e.loan - e.draw
    change = operations + investing + financing
    opening = 0
    closing = opening + change
    if closing < 0:
        raise ValueError(
            f"Cash shortfall of {money(-closing)}. Collect more sales, reduce the draw "
            "or add financing. This cash box has no overdraft."
        )
    flows = {
        "Net income": profit,
        "Add back depreciation": wear,
        "Increase in receivables": -e.unpaid,
        "Increase in inventory": -stock,
        "Increase in payables": e.payable,
        "Operating cash flow": operations,
        "Equipment purchase": investing,
        "Investing cash flow": investing,
        "Owner contribution": e.savings,
        "Loan proceeds": e.loan,
        "Owner withdrawal": -e.draw,
        "Financing cash flow": financing,
        "Change in cash": change,
        "Opening cash": opening,
        "Closing cash": closing,
    }

    # A draw reduces equity. It never reduces the income the stand earned.
    assets = {"Cash": closing, "Receivables": e.unpaid, "Inventory": stock,
              "Equipment, net": e.equipment - wear}
    liabilities = {"Grocer": e.payable, "Loan": e.loan}
    equity = {"Owner contribution": e.savings, "Profit less draw": profit - e.draw}
    return Statements(e, income, flows, assets, liabilities, equity)


def check(actual: Amount, expected: Amount, label: str) -> None:
    """An explicit check still runs when Python is invoked with -O."""
    if actual != expected:
        raise ArithmeticError(f"{label}: expected {expected}, calculated {actual}")


def verify(s: Statements) -> None:
    """Count actual receipts and payments independently of the indirect method."""
    e, inc, cf = s.events, s.income, s.flows
    collected = e.sales - e.unpaid
    paid = e.purchases - e.payable + e.helper + e.permit + e.interest
    cash_in = e.savings + e.loan + collected
    cash_out = e.equipment + paid + e.draw
    check(cf["Operating cash flow"], collected - paid, "Direct operating cash flow")
    check(cf["Investing cash flow"], -e.equipment, "Investing cash flow")
    check(cf["Financing cash flow"], e.savings + e.loan - e.draw, "Financing cash flow")
    check(cf["Net income"], inc["Net income"], "Income to cash flow")
    check(cf["Change in cash"], cash_in - cash_out, "Cash receipts less payments")
    check(cf["Closing cash"], cf["Opening cash"] + cf["Change in cash"], "Cash box")
    check(s.assets["Cash"], cf["Closing cash"], "Cash to balance sheet")
    check(s.equity["Profit less draw"], inc["Net income"] - e.draw, "Profit to equity")
    check(sum(s.assets.values()), sum(s.liabilities.values()) + sum(s.equity.values()),
          "Assets = liabilities + equity")


def verify_company() -> None:
    """Tie three years of reported cash and equity to the filing."""
    for k in KO:
        check(k.operations + k.investing + k.financing + k.fx, k.change, f"{k.year} cash change")
        check(k.opening + k.change, k.closing, f"{k.year} closing cash")
        check(k.unrestricted + k.restricted, k.closing, f"{k.year} cash reconciliation")
        check(k.retained_open + k.parent_profit - k.dividends, k.retained_close,
              f"{k.year} reinvested earnings")
    for a, b in zip(KO, KO[1:]):
        check(a.closing, b.opening, f"{b.year} opening cash")
        check(a.retained_close, b.retained_open, f"{b.year} opening reinvested earnings")

    # Rebuild the 2025 totals from the reported components, not two copies of
    # the same total. The $30m belongs to noncontrolling interests.
    k = KO[-1]
    check(k.parent_profit + 30, k.net_income, "2025 consolidated income")
    liabilities = 21_281 + 42_119 + 4_735 + 2_406
    check(liabilities + 34_275, 104_816, "2025 liabilities plus equity")
    # Depreciation, stock pay, deferred tax, equity income net of dividends,
    # FX adjustments, net gains, other charges and other items (10-K, p. 64).
    adjustments = 1_050 + 279 + 517 - 1_038 + 191 - 713 + 1_052 + 141
    # Note 21 lists receivables, inventory, other assets, payables and
    # accrued expenses, income taxes payable and other noncurrent liabilities.
    changes = 334 - 154 - 388 - 6_612 - 558 + 170
    check(changes, -7_208, "2025 changes in operating assets and liabilities")
    check(k.net_income + adjustments + changes, k.operations, "2025 operating cash")


def money(value: Amount, *, signed: bool = False) -> str:
    """Show cents only if needed. Use a typographic minus on negative labels."""
    prefix = "−" if value < 0 else "+" if signed and value > 0 else ""
    digits = 0 if value == int(value) else 2
    return f"{prefix}${abs(value):,.{digits}f}"


def report(s: Statements) -> None:
    """Print the same subtotals as the article, even with no plotting packages."""
    def block(title: str, rows: dict[str, Amount]) -> None:
        print(f"\n{title}")
        for name, value in rows.items():
            print(f"  {name:<30}{money(value):>13}")

    block("INCOME STATEMENT  |  June to August", s.income)
    block("CASH FLOW STATEMENT  |  June to August", s.flows)
    block("ASSETS  |  31 August", s.assets | {"Total assets": sum(s.assets.values())})
    owed, mine = sum(s.liabilities.values()), sum(s.equity.values())
    block("LIABILITIES AND EQUITY  |  31 August",
          s.liabilities | {"Total liabilities": owed} | s.equity |
          {"Total equity": mine, "Total liabilities and equity": owed + mine})
    cf = s.flows
    print(f"\nCash after equipment purchases: {money(cf['Operating cash flow'] + cf['Investing cash flow'])}")
    if s.events.sales:
        print(f"Stand gross margin {s.income['Gross profit'] / s.events.sales:.1%}, "
              f"net margin {s.income['Net income'] / s.events.sales:.1%}")
    k = KO[-1]
    print(f"Coca-Cola 2025 gross margin {KO_GROSS_PROFIT_2025 / KO_REVENUE_2025:.1%}, "
          f"consolidated net margin {k.net_income / KO_REVENUE_2025:.1%}")
    print(f"2025 change in cash including restricted balances: {money(k.change)} million")
    print(f"2025 change in cash and equivalents alone: {money(k.unrestricted - KO[-2].unrestricted)} million")


# Keep chart colours consistent across the article. The words, markers and
# explicit signs carry the same information for readers who cannot see colour.
PAPER, DARK, INK, SOFT, RULE = "#0B1428", "#0E1930", "#F4F7FB", "#B6C5DA", "#33435F"
BLUE, ROSE, GOLD, PALE = "#68C1FF", "#FF8D95", "#FFCA61", "#DCE6F6"


def frame(title: str, subtitle: str, note: str, bounds):
    """Draw the shared background, caption, axes and CodeZero2Hero credit."""
    # Delay graphics imports so --check works with the standard library alone.
    import numpy as np
    from matplotlib import rcParams
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.colors import to_rgb
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    # Use the bundled font for consistent spacing on macOS, Linux and Windows.
    rcParams["font.family"] = "DejaVu Sans"
    rcParams["text.parse_math"] = False  # otherwise two dollar signs turn into a formula

    fig = Figure(figsize=(12, 6), dpi=100, facecolor=PAPER)
    FigureCanvasAgg(fig)
    # Navy gradient, a soft light in two corners and a thin accent line on top.
    yy, xx = np.mgrid[0:1:600j, 0:1:1200j]
    mix = (0.6 * yy + 0.4 * xx)[..., None]
    canvas = (1 - mix) * np.array([9, 16, 34]) / 255 + mix * np.array([22, 34, 60]) / 255
    for color, cx, cy, power in ((BLUE, 0.97, 0.0, 0.17), (GOLD, 0.0, 1.0, 0.10)):
        glow = power * np.exp(-(((xx - cx) / 0.30) ** 2 + ((yy - cy) / 0.55) ** 2))[..., None]
        canvas = canvas * (1 - glow) + np.array(to_rgb(color)) * glow
    ramp = xx[:5, :, None]
    canvas[:5] = (1 - ramp) * np.array(to_rgb(GOLD)) + ramp * np.array(to_rgb(BLUE))
    fig.figimage(canvas, zorder=-10, origin="upper")

    fig.text(.04, .892, title, size=21, weight="bold", color=INK)
    fig.text(.04, .826, subtitle, size=12, color=SOFT)
    fig.add_artist(Line2D([.04, .96], [.085, .085], transform=fig.transFigure, color=RULE, lw=1))
    fig.text(.04, .034, note, size=9.8, color=SOFT)
    fig.text(.96, .034, "codezero2hero.com", size=10, ha="right", weight="bold", color=INK)
    ax = fig.add_axes(bounds, facecolor="none")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8, labelsize=10.6, colors=SOFT)
    ax.set_axisbelow(True)
    return fig, ax


def save(fig, folder: Path, stem: str) -> None:
    """Keep the original canvas size. Lossless WebP preserves the small labels."""
    fig.savefig(folder / f"{stem}.png", dpi=100)
    fig.savefig(folder / f"{stem}.webp", dpi=100,
                pil_kwargs={"lossless": True, "method": 6})
    fig.clear()


def waterfall(ax, steps: list[tuple[str, Amount, str | None]]) -> None:
    """A colour marks a subtotal. None means a signed change in the running sum."""
    level = 0
    levels = [0]
    width = 0.62
    for i, (label, amount, total_colour) in enumerate(steps):
        if total_colour:
            if i:
                check(level, amount, f"Waterfall subtotal {label}")
            start, level = 0, amount
            colour = total_colour
        else:
            start, level = level, level + amount
            colour = BLUE if amount >= 0 else ROSE

        # Do the accounting in exact units. Convert only drawing coordinates
        # to floats. A negative subtotal extends downwards from the zero line.
        low, high = sorted((float(start), float(level)))
        levels.append(float(level))
        ax.bar(i, high - low, bottom=low, width=width, color=colour, zorder=3)
        below = high <= 0 and low < 0
        ax.annotate(money(amount, signed=not total_colour), (i, low if below else high),
                    xytext=(0, -7 if below else 7), textcoords="offset points",
                    ha="center", va="top" if below else "bottom", color=INK,
                    fontsize=12 if total_colour else 11, weight="bold")
        if i + 1 < len(steps):
            ax.plot([i + width / 2, i + 1 - width / 2], [float(level)] * 2,
                    color=SOFT, lw=1, alpha=.7, zorder=2)

    # The café's operating cash flow goes below zero. Leave space for
    # labels above and below the extremes, even in a loss.
    lower, upper = min(levels), max(levels)
    span = max(upper - lower, 1)
    ax.set_ylim(lower - (.17 if lower < 0 else 0) * span, upper + .18 * span)
    ax.set_xlim(-.58, len(steps) - .42)
    ax.set_xticks(range(len(steps)), [step[0] for step in steps])
    ax.set_yticks([])
    ax.axhline(0, color=SOFT, lw=1.1, zorder=2)


def income_chart(folder: Path, s: Statements) -> None:
    """Show the two intermediate profit figures as well as the bottom line."""
    inc, e = s.income, s.events
    fig, ax = frame(
        f"From {money(e.sales)} in sales to {money(inc['Net income'])} in net income",
        f"Income statement   /   June to August      •      {e.cups:,} cups at {money(e.price)} each",
        f"Equipment cost {money(e.equipment)}. This summer’s depreciation is {money(-inc['Depreciation'])}.",
        [.04, .215, .92, .54])
    waterfall(ax, [
        ("Sales", inc["Sales"], BLUE),
        ("Supplies\nused", inc["Supplies used"], None),
        ("Gross\nprofit", inc["Gross profit"], PALE),
        ("Helper", inc["Helper"], None),
        ("Permit\nand signs", inc["Permit and signs"], None),
        ("Depreciation", inc["Depreciation"], None),
        ("Operating\nprofit", inc["Operating profit"], PALE),
        ("Interest", inc["Interest"], None),
        ("Net\nincome", inc["Net income"], GOLD),
    ])
    save(fig, folder, "01_income_statement")


def balance_chart(folder: Path, s: Statements) -> None:
    """Use equal-width totals and separate labels so small amounts stay legible."""
    total = sum(s.assets.values())
    owed, mine = sum(s.liabilities.values()), sum(s.equity.values())
    fig, ax = frame(
        f"Assets of {money(total)} on 31 August",
        "Balance sheet   /   The stand’s assets on the left and the claims on those assets on the right",
        f"Liabilities of {money(owed)} plus owner’s equity of {money(mine)} equal {money(total)}.",
        [0, 0, 1, 1])
    ax.set(xlim=(0, 1200), ylim=(0, 600))
    ax.set_axis_off()

    # Each column has four lines. Separate numerals from the segments so a
    # zero receivable, small payable or loss never leaves a cramped label.
    assets = list(s.assets.items())
    claims = list(s.liabilities.items()) + list(s.equity.items())
    columns = [
        (48, "ASSETS", assets, [BLUE, "#84DED1", "#B1D7FF", "#8999E5"]),
        (632, "LIABILITIES & EQUITY", claims, [ROSE, "#FBB3A2", GOLD, "#FFDF9C"]),
    ]
    for x, title, rows, colours in columns:
        ax.text(x, 444, title, color=SOFT, weight="bold", size=12)
        ax.text(x + 518, 444, money(total), ha="right", color=INK, size=17, weight="bold")
        # A negative equity component has no meaningful positive share.
        # In that case the statement remains valid, so show the itemised
        # figures without a misleading stacked bar.
        if total and all(value >= 0 for _, value in rows):
            left = x
            for (_, value), colour in zip(rows, colours):
                width = 520 * float(value / total)
                if width:
                    ax.barh(389, width, left=left, height=48, color=colour, edgecolor=DARK, lw=1.2)
                left += width
        else:
            ax.plot([x, x + 520], [389, 389], color=RULE)
        for i, ((label, value), colour) in enumerate(zip(rows, colours)):
            y = 321 - i * 57
            ax.scatter(x + 8, y, marker="s", s=95, color=colour)
            ax.text(x + 30, y, label, size=14, color=INK, va="center")
            ax.text(x + 518, y, money(value), size=14, color=INK,
                    ha="right", va="center", weight="bold")
            ax.plot([x, x + 520], [y - 28, y - 28], color=RULE, lw=.8)
    ax.text(600, 389, "=", va="center", ha="center", size=25, color=INK)
    save(fig, folder, "02_balance_sheet")


def cash_chart(folder: Path, s: Statements) -> None:
    """Start with profit. Distinguish adjustments from actual inflows."""
    cf = s.flows
    fig, ax = frame(
        f"Net income of {money(cf['Net income'])} and {money(cf['Closing cash'])} in the cash box",
        "Cash flow statement   /   June to August      •      Opening cash was $0",
        "Adding back depreciation reverses an expense. The cash payment for equipment appears under investing.",
        [.033, .215, .934, .46])
    ax.tick_params(labelsize=9.8)
    waterfall(ax, [
        ("Net\nincome", cf["Net income"], GOLD),
        ("Add back\ndepreciation", cf["Add back depreciation"], None),
        ("Unpaid\nsales", cf["Increase in receivables"], None),
        ("Unused\nsupplies", cf["Increase in inventory"], None),
        ("Owed to\ngrocer", cf["Increase in payables"], None),
        ("Operating\ncash flow", cf["Operating cash flow"], PALE),
        ("Bought\nequipment", cf["Equipment purchase"], None),
        ("My\nsavings", cf["Owner contribution"], None),
        ("Loan from\nmy sister", cf["Loan proceeds"], None),
        ("Owner\ndraw", cf["Owner withdrawal"], None),
        ("Closing\ncash", cf["Closing cash"], BLUE),
    ])
    # The headings stay fixed above the plot even if the dollar scale changes.
    for a, b, label in [(0, 5, "OPERATING"), (6, 6, "INVESTING"), (7, 9, "FINANCING")]:
        trans = ax.get_xaxis_transform()
        ax.plot([a - .4, b + .4], [1.035] * 2, transform=trans, color=RULE, lw=1.5, clip_on=False)
        ax.text((a + b) / 2, 1.07, label, ha="center", color=SOFT,
                weight="bold", size=10, transform=trans)
    save(fig, folder, "03_cash_flow_statement")


def links_chart(folder: Path, s: Statements) -> None:
    """Trace profit, closing cash and the retained part of profit between reports."""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    inc, cf = s.income, s.flows
    profit, cash = inc["Net income"], cf["Closing cash"]
    kept = s.equity["Profit less draw"]
    fig, ax = frame(
        "How the three statements fit together",
        "Gold follows profit into operating cash flow and equity. Blue follows closing cash to the balance sheet.",
        "The stand starts with an empty cash box. In a later year, add the change in cash to the opening balance.",
        [0, 0, 1, 1])
    ax.set(xlim=(0, 1200), ylim=(0, 600))
    ax.set_axis_off()
    costs = inc["Helper"] + inc["Permit and signs"] + inc["Interest"]
    adjustments = cf["Operating cash flow"] - profit
    cards = [
        (50, "INCOME STATEMENT", "June to August", [
            ("Sales", money(inc["Sales"]), None),
            ("Supplies used", money(inc["Supplies used"]), None),
            ("Other cash costs", money(costs), None),
            ("Depreciation", money(inc["Depreciation"]), None),
            ("Profit", money(profit), GOLD)]),
        (435, "CASH FLOW STATEMENT", "June to August", [
            ("Profit", money(profit), GOLD),
            ("Net adjustments", money(adjustments, signed=True), None),
            ("Investing", money(cf["Investing cash flow"], signed=True), None),
            ("Financing", money(cf["Financing cash flow"], signed=True), None),
            ("Closing cash", money(cash), BLUE)]),
        (820, "BALANCE SHEET", "31 August", [
            ("Cash", money(cash), BLUE),
            ("Other assets", money(sum(s.assets.values()) - cash), None),
            ("Liabilities", money(sum(s.liabilities.values())), None),
            ("My contribution", money(s.events.savings), None),
            ("Profit less draw", money(kept), GOLD)]),
    ]
    width, top, bottom, first, gap = 330, 462, 138, 360, 46
    spots = {}
    for x, name, period, rows in cards:
        ax.add_patch(FancyBboxPatch((x, bottom), width, top - bottom, boxstyle="round,pad=0,rounding_size=14",
                                    fc=DARK, ec=RULE, lw=1.4, alpha=.93, zorder=2))
        ax.text(x + 22, top - 30, name, color=INK, size=12, weight="bold", va="center", zorder=3)
        ax.text(x + 22, top - 55, period, color=SOFT, size=11, va="center", zorder=3)
        ax.plot([x + 22, x + width - 22], [top - 74] * 2, color=RULE, lw=1, zorder=3)
        # The last row of each card sits on the same line, so the cards read as a set.
        offset = 5 - len(rows)
        for n, (label, value, color) in enumerate(rows):
            y = first - (n + offset) * gap
            if color:
                ax.add_patch(FancyBboxPatch((x + 12, y - 17), width - 24, 34, boxstyle="round,pad=0,rounding_size=9",
                                            fc=color, ec="none", alpha=.20, zorder=3))
                ax.add_patch(FancyBboxPatch((x + 12, y - 17), width - 24, 34, boxstyle="round,pad=0,rounding_size=9",
                                            fc="none", ec=color, lw=1.5, zorder=3))
                spots[name, label] = (x + 12, x + width - 12, y)
            ax.text(x + 26, y, label, color=INK, size=11, va="center", weight="bold" if color else "normal", zorder=4)
            ax.text(x + width - 26, y, value, color=INK, size=12 if color else 11, va="center", ha="right",
                    weight="bold" if color else "normal", zorder=4)

    def badge(x: float, y: float, number: int, color: str) -> None:
        ax.scatter(x, y, s=330, color=color, edgecolor=DARK, lw=2, zorder=7)
        ax.text(x, y - .5, str(number), color=DARK, size=11, weight="bold", ha="center", va="center", zorder=8)

    for number, a, z, color in [(1, ("INCOME STATEMENT", "Profit"), ("CASH FLOW STATEMENT", "Profit"), GOLD),
                                (2, ("CASH FLOW STATEMENT", "Closing cash"), ("BALANCE SHEET", "Cash"), BLUE)]:
        (_, x1, y1), (x2, _, y2) = spots[a], spots[z]
        ax.add_patch(FancyArrowPatch((x1 + 3, y1), (x2 - 4, y2), connectionstyle="arc3,rad=-0.1",
                                     arrowstyle="-|>,head_length=7,head_width=4.5", color=color, lw=2.4, zorder=6))
        badge((x1 + x2) / 2 - 9, (y1 + y2) / 2, number, color)
    # Link 3 runs underneath: profit, less what I withdrew, is what stays in the business.
    (l1, r1, y1), (l2, r2, y2) = spots["INCOME STATEMENT", "Profit"], spots["BALANCE SHEET", "Profit less draw"]
    xa, xz, low = (l1 + r1) / 2, (l2 + r2) / 2, 104
    ax.plot([xa, xa, xz, xz], [y1 - 19, low, low, y2 - 30], color=GOLD, lw=2.4, zorder=6,
            solid_joinstyle="round", solid_capstyle="round")
    ax.add_patch(FancyArrowPatch((xz, y2 - 34), (xz, y2 - 18), arrowstyle="-|>,head_length=7,head_width=4.5",
                                 color=GOLD, lw=2.4, zorder=6))
    equation = f"{money(profit)} profit  −  {money(s.events.draw)} draw  =  {money(kept)} retained"
    ax.text(600, low, equation, color=INK, size=11.5, weight="bold", ha="center",
            va="center", zorder=7, bbox=dict(boxstyle="round,pad=0.5", fc=DARK, ec=GOLD, lw=1.3))
    badge(320, low, 3, GOLD)
    save(fig, folder, "04_how_the_statements_connect")


def coca_cola_chart(folder: Path) -> None:
    """Plot reported results only. The payments are context, never extra bars."""
    fig, ax = frame(
        "Coca-Cola’s profit and operating cash flow",
        "Consolidated results   /   US dollars in billions",
        "Source  •  The Coca-Cola Company, 2025 Form 10-K, pp. 61 and 64, and the discussion of operating activities.",
        [.053, .265, .894, .46])
    ax.set(xlim=(-.55, len(KO) - .45), ylim=(0, 15))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.axhline(0, color=SOFT, lw=1)
    # Keep the dollar labels to one decimal in the chart. The article's
    # source table gives the exact reported values in millions.
    for i, k in enumerate(KO):
        for dx, value, colour in [(-.165, k.net_income, GOLD), (.165, k.operations, BLUE)]:
            billions = value / 1000
            ax.bar(i + dx, billions, width=.29, color=colour)
            ax.text(i + dx, billions + .35, f"${billions:.1f}", ha="center",
                    va="bottom", weight="bold", color=INK, size=13.5)
        ax.text(i, -.06, str(k.year), transform=ax.get_xaxis_transform(),
                ha="center", va="top", color=INK, size=13, weight="bold")
    for x, label, colour in [(.61, "Net income", GOLD), (.76, "Operating cash flow", BLUE)]:
        fig.text(x, .824, "■", color=colour, size=14)
        fig.text(x + .022, .826, label, color=INK, size=11.5)
    details = ["Operating cash exceeded profit", "$6.0bn IRS deposit",
               f"${FAIRLIFE_OPERATING / 1000:.1f}bn fairlife outflow"]
    for x, detail in enumerate(details):
        ax.text(x, -.185, detail, transform=ax.get_xaxis_transform(), ha="center",
                va="top", color=SOFT, size=11)
    save(fig, folder, "05_coca_cola_profit_and_cash")


def compare(e: Summer) -> tuple[Statements, Statements]:
    """Hold sales, costs and financing fixed. Change only collections.

    For a smaller stand, cap the two examples at the amount that can remain
    unpaid without exceeding sales or creating a negative cash box.
    """
    fully_paid = build(replace(e, unpaid=0))
    limit = min(e.sales, int(fully_paid.assets["Cash"]))
    low = build(replace(e, unpaid=min(100, limit // 2)))
    high = build(replace(e, unpaid=min(700, limit)))
    verify(low)
    verify(high)
    difference = high.events.unpaid - low.events.unpaid
    check(low.income["Net income"], high.income["Net income"], "Profit is unchanged")
    check(low.flows["Operating cash flow"] - high.flows["Operating cash flow"],
          difference, "Delayed collections reduce operating cash")
    check(low.assets["Cash"] - high.assets["Cash"], difference, "Cash becomes receivables")
    check(sum(low.assets.values()), sum(high.assets.values()), "Asset totals stay equal")
    return low, high


def collections_chart(folder: Path, low: Statements, high: Statements) -> None:
    """Pair the same three measures on a common scale across the two summers."""
    fig, ax = frame(
        "What if customers take longer to pay?",
        f"Same {money(low.events.sales)} in sales. Only the amount still unpaid on 31 August changes.",
        "Each dollar still owed by a customer replaces a dollar of cash with a dollar of receivables.",
        [.254, .18, .66, .48])
    labels = ["Net income", "Operating cash flow", "Closing cash"]
    series = [
        [s.income["Net income"], s.flows["Operating cash flow"], s.assets["Cash"]]
        for s in (low, high)
    ]
    values = [float(v) for row in series for v in row]
    span = max(max(values + [0]) - min(values + [0]), 1)
    ax.set_xlim(min(values + [0]) - .12 * span, max(values + [0]) + .12 * span)
    ax.set_ylim(-.5, 2.5)
    ax.set_yticks([])
    ax.set_xticks([])
    ax.axvline(0, color=SOFT, lw=1.4, zorder=1)
    for i, name in enumerate(labels):
        ax.text(-.018, 2 - i, name, ha="right", va="center", size=13, color=INK,
                transform=ax.get_yaxis_transform(), weight="bold")
    for group, (case, amounts, colour) in enumerate(zip((low, high), series, (BLUE, GOLD))):
        x = .32 + group * .28
        fig.text(x, .724, "■", color=colour, size=16)
        fig.text(x + .024, .727, f"{money(case.events.unpaid)} unpaid", color=INK, size=12, weight="bold")
        for i, amount in enumerate(amounts):
            y = 2 - i + (.17 if group == 0 else -.17)
            ax.barh(y, float(amount), height=.265, color=colour)
            # Label losses outside the bar, to the left of the shared zero.
            negative = amount < 0
            ax.annotate(money(amount), (float(amount), y), xytext=(-7 if negative else 7, 0),
                        textcoords="offset points", ha="right" if negative else "left",
                        va="center", color=INK, size=12.5, weight="bold")
    save(fig, folder, "06_unpaid_sales")


def main() -> None:
    parser = argparse.ArgumentParser(description="Three statements from one lemonade stand.")
    parser.add_argument("--out", type=Path, default=OUTPUT, help="directory for PNG and WebP files")
    parser.add_argument("--check", action="store_true", help="print and verify without drawing")
    parser.add_argument("--unpaid", type=int, default=Summer().unpaid, metavar="USD",
                        help="sales still owed by customers, in whole dollars (default %(default)s)")
    args = parser.parse_args()
    try:
        s = build(Summer(unpaid=args.unpaid))
        verify(s)
        verify_company()
        low, high = compare(s.events)
    except ValueError as exc:
        parser.error(str(exc))
    report(s)
    print("\nCOLLECTIONS TEST  |  Same sales and expenses")
    for case in (low, high):
        print(f"  {money(case.events.unpaid)} unpaid: profit {money(case.income['Net income'])}, "
              f"operating cash {money(case.flows['Operating cash flow'])}, "
              f"closing cash {money(case.assets['Cash'])}")
    print("\nStand and Coca-Cola reconciliations passed.")
    if args.check:
        return

    # Import the plotting stack only after the no-dependency path is complete.
    try:
        from matplotlib import rc_context
        from PIL import features
    except ImportError:
        parser.error("For charts, install matplotlib and Pillow or use --check")
    if not features.check("webp"):
        parser.error("This Pillow build needs WebP support to export the charts")
    args.out.mkdir(parents=True, exist_ok=True)
    with rc_context({"savefig.bbox": None}):
        income_chart(args.out, s)
        balance_chart(args.out, s)
        cash_chart(args.out, s)
        links_chart(args.out, s)
        coca_cola_chart(args.out)
        collections_chart(args.out, low, high)
    print("Saved six PNG and six WebP charts in", args.out.resolve())


if __name__ == "__main__":
    main()
