#!/usr/bin/env python3
"""Reproduce the illustrations for CodeZero2Hero's article on expense ratios.

Python 3.10+ and Matplotlib 3.7+ with Pillow for WebP export:
    python3 -m pip install matplotlib pillow
    python3 expense_ratio_charts_v3.py
    python3 expense_ratio_charts_v3.py --out charts --csv
    python3 expense_ratio_charts_v3.py --check

Your own fee bill (your fee, then the cheaper fund's fee, both in percent):
    python3 expense_ratio_charts_v3.py --bill 0.75 0.07 --start 25000
    python3 expense_ratio_charts_v3.py --bill 0.75 0.07 --start 0 --monthly 300 --years 20

The cover is separate artwork. Charts 1, 2 and 4
are hypothetical scenarios. Chart 3 uses fees and ten-year returns copied from
SEC prospectuses, listed in FUNDS below. There is no price feed or network access.

The model is deliberately annual. The investment earns a gross return on its
opening value, then pays that year's fee on the same opening value. Real fund
expenses generally accrue throughout the year. Do not feed an already net
return into this model, as that would count the expense twice.
Have Fun!
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import astuple, dataclass, fields
from math import isclose, isfinite
from pathlib import Path

# Enter rates as decimals. The first comparison uses a one-percentage-point
# fee gap. The switching example uses a smaller gap of four basis points.
PRINCIPAL = 10_000.0
GROSS = 0.07
LOW_FEE = 0.0007
HIGH_FEE = 0.0107
YEARS = 30
NEW_FEE = 0.0003
SWITCH_COST = 20.0
SWITCH_YEARS = 10
OUTPUT = Path(__file__).resolve().parent / "charts"

# Twelve share classes that track the S&P 500: yearly fee and average yearly
# return over the ten years to 31 December 2025, both in percent. Copied from
# each fund's 2026 SEC prospectus. Returns are before tax and exclude classes
# whose published figure includes an upfront sales charge.
INDEX_10Y = 14.82
FUNDS = [
    ("Fidelity 500 Index", 0.015, 14.81),
    ("Vanguard 500 Index, Admiral", 0.04, 14.78),
    ("SPDR S&P 500 ETF (SPY)", 0.0945, 14.66),
    ("Nationwide S&P 500 Index, R6", 0.18, 14.62),
    ("BNY Mellon Stock Index, Initial", 0.27, 14.52),
    ("Invesco S&P 500 Index, Y", 0.27, 14.48),
    ("Nationwide S&P 500 Index, Institutional Service", 0.43, 14.34),
    ("BNY Mellon Stock Index, Service", 0.52, 14.23),
    ("Nationwide S&P 500 Index, Service", 0.58, 14.17),
    ("Nationwide S&P 500 Index, R", 0.93, 13.82),
    ("Invesco S&P 500 Index, C", 1.23, 13.53),
    ("Rydex S&P 500, C", 2.35, 12.04),
]


@dataclass(frozen=True)
class Year:
    """One year-end observation. Year 0 is immediately after investing."""

    number: int
    balance: float
    cumulative_fees: float
    cumulative_gains: float  # sum of gross gains on each opening balance


def project(principal: float, gross: float, fee: float, years: int) -> list[Year]:
    """Grow a lump sum with no further transactions. Keep full precision."""
    if not all(map(isfinite, (principal, gross, fee))):
        raise ValueError("Principal, gross return and fee must be finite.")
    if principal < 0 or fee < 0 or 1 + gross - fee < 0:
        raise ValueError("Invalid investment amount, fee or net return.")
    if not isinstance(years, int) or years < 0:
        raise ValueError("Supply a non-negative whole number of years.")

    rows = [Year(0, principal, 0.0, 0.0)]
    for n in range(1, years + 1):
        previous = rows[-1]
        opening = previous.balance
        charge = opening * fee
        gain = opening * gross
        rows.append(Year(n, opening + gain - charge,
                         previous.cumulative_fees + charge,
                         previous.cumulative_gains + gain))
    return rows


@dataclass(frozen=True)
class Comparison:
    """A positive gap means the lower-fee investment has a larger balance."""

    year: int
    low_balance: float
    high_balance: float
    extra_fees: float
    forgone_growth: float
    gap: float


def compare(low: list[Year], high: list[Year]) -> list[Comparison]:
    """Split the balance gap into extra cash charged and lost gross gains."""
    if not low or not high or low[0].balance != high[0].balance:
        raise ValueError("Both portfolios must start with the same investment.")
    rows = []
    for a, b in zip(low, high, strict=True):
        if a.number != b.number:
            raise ValueError("The projection years must align.")
        # Each fund has its own fee base. Multiplying the rate gap by just
        # one balance would overstate or understate the actual fee difference.
        rows.append(Comparison(a.number, a.balance, b.balance,
                               b.cumulative_fees - a.cumulative_fees,
                               a.cumulative_gains - b.cumulative_gains,
                               a.balance - b.balance))
    return rows


def switch_deltas(principal: float, gross: float, old_fee: float,
                  new_fee: float, cost: float, years: int) -> list[float]:
    """Switch minus stay, including the return lost on the upfront cost."""
    if not 0 <= cost <= principal:
        raise ValueError("Switching cost must be between zero and principal.")
    keep = project(principal, gross, old_fee, years)
    switch = project(principal - cost, gross, new_fee, years)
    return [s.balance - k.balance for s, k in zip(switch, keep, strict=True)]


def bill(start: float, monthly: float, gross: float, fee: float, years: float) -> float:
    """Final balance with monthly deposits, using the same yearly net return.

    One month grows by the twelfth root of (1 + gross - fee), so a lump sum
    gives exactly the same result as project(). Deposits arrive at month-end.
    """
    if min(start, monthly, fee) < 0 or start + monthly <= 0 or not 0 < years <= 100:
        raise ValueError("Use positive amounts, a fee of 0% or more and up to 100 years.")
    if 1 + gross - fee <= 0:
        raise ValueError("The return after fees must be above -100%.")
    step, balance = (1 + gross - fee) ** (1 / 12), start
    for _ in range(round(years * 12)):
        balance = balance * step + monthly
    return balance


def verify(rows: list[Comparison], deltas: list[float]) -> None:
    """Cross-check the iterative model against independent formulas."""
    def check(actual: float, expected: float) -> None:
        if not isclose(actual, expected, rel_tol=1e-11, abs_tol=1e-8):
            raise ArithmeticError(f"Expected {expected}, calculated {actual}")

    for r in rows:
        check(r.low_balance, PRINCIPAL * (1 + GROSS - LOW_FEE) ** r.year)
        check(r.high_balance, PRINCIPAL * (1 + GROSS - HIGH_FEE) ** r.year)
        check(r.gap, r.extra_fees + r.forgone_growth)
    for n, delta in enumerate(deltas):
        check(delta, (PRINCIPAL - SWITCH_COST) * (1 + GROSS - NEW_FEE) ** n
              - PRINCIPAL * (1 + GROSS - LOW_FEE) ** n)
    # Boundary cases also catch off-by-one errors and misplaced deductions.
    check(project(100, 0.07, 0.01, 0)[0].balance, 100)
    check(project(100, -0.10, 0.01, 1)[-1].balance, 89)
    check(project(100, 0.05, 0, 5)[-1].cumulative_fees, 0)
    check(switch_deltas(100, 0.07, 0.01, 0.01, 0, 5)[-1], 0)
    # The bill calculator must agree with the article's 30-year example.
    check(bill(PRINCIPAL, 0, GROSS, LOW_FEE, YEARS) - bill(PRINCIPAL, 0, GROSS, HIGH_FEE, YEARS), rows[-1].gap)
    # The two claims made about chart 3.
    returns = [ret for _, _, ret in sorted(FUNDS, key=lambda f: f[1])]
    if returns != sorted(returns, reverse=True):
        raise ArithmeticError("A more expensive fund has a higher return.")
    if sum(abs(INDEX_10Y - ret - fee) < 0.0751 for _, fee, ret in FUNDS) != 11:
        raise ArithmeticError("Eleven of twelve should trail the index by about their fee.")


def write_tables(folder: Path, rows: list[Comparison], deltas: list[float]) -> None:
    """CSV amounts retain six decimals so readers can audit the rounding."""
    with (folder / "fee_gap.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(field.name for field in fields(Comparison))
        for row in rows:
            writer.writerow([row.year, *(f"{v:.6f}" for v in astuple(row)[1:])])
    with (folder / "switching.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["year", "switch_minus_stay_eur"])
        writer.writerows((n, f"{v:.6f}") for n, v in enumerate(deltas))
    with (folder / "real_funds.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["share_class", "fee_pct", "ten_year_return_pct", "behind_index_pct"])
        writer.writerows((name, fee, ret, f"{INDEX_10Y - ret:.2f}") for name, fee, ret in FUNDS)


def euros(value: float, digits: int = 0) -> str:
    return f"{'−' if value < 0 else ''}€{abs(value):,.{digits}f}"


# Dark canvas: the blog page is white and a pale chart disappears into it.
# Same look as the accumulating vs. distributing post, on a 1200 x 600 canvas.
PAPER, DARK, INK, SOFT, RULE = "#0B1428", "#0E1930", "#F4F7FB", "#A9B7CB", "#2C3954"
BLUE, ROSE, GOLD = "#5CB3FF", "#FF7D8E", "#FFB454"  # cheaper fund, dearer fund and fees, missed growth


def frame(title, subtitle, note, bounds):
    # Delay graphics imports so --check works with the standard library alone.
    import numpy as np
    from matplotlib import font_manager, rcParams
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.colors import to_rgb
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    known = {f.name for f in font_manager.fontManager.ttflist}
    rcParams["font.family"] = next((f for f in ("Inter", "Helvetica Neue", "Arial") if f in known), "DejaVu Sans")
    rcParams["text.parse_math"] = False  # otherwise two dollar signs turn into a formula

    fig = Figure(figsize=(12, 6), dpi=100, facecolor=PAPER)
    FigureCanvasAgg(fig)
    # Navy gradient, a soft light in two corners and a thin accent line on top.
    yy, xx = np.mgrid[0:1:600j, 0:1:1200j]
    mix = (0.6 * yy + 0.4 * xx)[..., None]
    canvas = (1 - mix) * np.array([9, 16, 34]) / 255 + mix * np.array([22, 34, 60]) / 255
    for color, cx, cy, power in ((BLUE, 0.97, 0.0, 0.17), (ROSE, 0.0, 1.0, 0.13)):
        glow = power * np.exp(-(((xx - cx) / 0.30) ** 2 + ((yy - cy) / 0.55) ** 2))[..., None]
        canvas = canvas * (1 - glow) + np.array(to_rgb(color)) * glow
    ramp = xx[:5, :, None]
    canvas[:5] = (1 - ramp) * np.array(to_rgb(BLUE)) + ramp * np.array(to_rgb(ROSE))
    fig.figimage(canvas, zorder=-10, origin="upper")

    fig.text(.04, .892, title, size=22, weight="bold", color=INK)
    fig.text(.04, .826, subtitle, size=12.5, color=SOFT)
    fig.add_artist(Line2D([.04, .96], [.085, .085], transform=fig.transFigure, color=RULE, lw=1))
    fig.text(.04, .034, note, size=9.6, color=SOFT)
    fig.text(.96, .034, "codezero2hero.com", size=10.5, ha="right", weight="bold", color=INK)
    ax = fig.add_axes(bounds, facecolor="none")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8, labelsize=11, colors=SOFT)
    ax.set_axisbelow(True)
    return fig, ax


def save(fig, folder: Path, stem: str) -> None:
    """Write a 1200 x 600 PNG and a WebP for the page."""
    fig.savefig(folder / f"{stem}.png", dpi=100)
    fig.savefig(folder / f"{stem}.webp", dpi=100, pil_kwargs={"quality": 94, "method": 6})
    fig.clear()


def glow_line(ax, x, y, color) -> None:
    for width, alpha in ((15, .06), (10, .09), (6, .15)):
        ax.plot(x, y, lw=width, color=color, alpha=alpha)
    ax.plot(x, y, lw=3, color=color, solid_capstyle="round")


def growth_chart(folder: Path, rows: list[Comparison]) -> None:
    from matplotlib.ticker import MaxNLocator

    end = rows[-1]
    fig, ax = frame(
        f"A {euros(end.gap)} gap after {end.year} years",
        f"{euros(PRINCIPAL)} invested once at {GROSS:.0%} a year before fees. Both funds earn the same gross return.",
        "Illustration in euros. Fees are based on each year’s opening balance.",
        [.095, .205, .665, .55])
    years = [r.year for r in rows]
    low = [r.low_balance for r in rows]
    high = [r.high_balance for r in rows]
    ax.set(xlim=(0, end.year), ylim=(0, max(low) * 1.10))
    ax.set_xticks(sorted({*range(0, end.year + 1, 5), end.year}))
    ax.set_xlabel("Years invested", color=SOFT, size=11, labelpad=6)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
    ax.yaxis.set_major_formatter(lambda y, _: euros(y))
    ax.grid(axis="y", color=RULE, linewidth=.85)
    ax.fill_between(years, high, low, color=ROSE, alpha=.17, lw=0)
    # Direct labels preserve the mapping even if the image is printed in grey.
    for series, fee, color in [(low, LOW_FEE, BLUE), (high, HIGH_FEE, ROSE)]:
        glow_line(ax, years, series, color)
        ax.scatter(end.year, series[-1], color=color, s=60, clip_on=False, zorder=4)
        for text, dy, size, weight in [(euros(series[-1]), 9, 19, "bold"),
                                       (f"{fee:.2%} a year", -13, 11.5, "normal")]:
            ax.annotate(text, (end.year, series[-1]), xytext=(15, dy),
                        textcoords="offset points", va="center", fontsize=size,
                        color=INK if weight == "bold" else color, weight=weight)
    save(fig, folder, "01_fund_balances")


def cost_chart(folder: Path, rows: list[Comparison]) -> None:
    """Compare cumulative fees and forgone growth on the same euro scale."""
    end = rows[-1]
    fig, ax = frame(
        f"Where did the {euros(end.gap)} go?",
        f"Extra fees and missed growth at {HIGH_FEE:.2%} versus {LOW_FEE:.2%} a year.",
        f"{euros(PRINCIPAL)} initial investment  /  {GROSS:.0%} gross return  /  Cumulative amounts in euros",
        [.105, .125, .735, .575])
    sample = [r for r in rows if r.year and (r.year % 5 == 0 or r is end)]
    ax.set_xlim(0, end.gap)
    ax.set_ylim(len(sample) - .45, -.55)
    ax.set_yticks(range(len(sample)), [f"Year {r.year}" for r in sample])
    ax.set_xticks([])
    for i, r in enumerate(sample):
        ax.barh(i, r.extra_fees, height=.63, color=ROSE,
                label="Extra fees" if i == 0 else None)
        ax.barh(i, r.forgone_growth, height=.63, color=GOLD, left=r.extra_fees,
                label="Missed growth" if i == 0 else None)
        # Segment labels are useful only where there is room for the number.
        for center, value, color in [(r.extra_fees / 2, r.extra_fees, DARK),
                                     (r.extra_fees + r.forgone_growth / 2,
                                      r.forgone_growth, DARK)]:
            if value > .158 * end.gap:
                ax.text(center, i, euros(value), va="center", ha="center",
                        color=color, weight="bold", size=12)
        ax.annotate(euros(r.gap), (r.gap, i), xytext=(10, 0),
                    textcoords="offset points", va="center", fontsize=13.5,
                    color=INK, weight="bold")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), ncol=2, frameon=False,
              borderaxespad=0, handlelength=1.25, fontsize=12, labelcolor=INK)
    save(fig, folder, "02_extra_fees_and_missed_growth")


def funds_chart(folder: Path) -> None:
    """Fee against realised return for real funds that track one index."""
    fig, ax = frame(
        "Twelve S&P 500 share classes, in order of fee and of return",
        "Yearly fee today and average yearly return over the ten years to 31 December 2025, in US dollars",
        "2026 SEC prospectuses, seven fund companies. Before tax. Classes with an upfront sales charge are left out.",
        [.075, .19, .885, .575])
    ax.set(xlim=(-.05, 2.55), ylim=(11.6, 15.4))
    ax.set_xticks([0, .5, 1, 1.5, 2, 2.5], ["0%", "0.5%", "1%", "1.5%", "2%", "2.5%"])
    ax.set_yticks([12, 13, 14, 15], ["12%", "13%", "14%", "15%"])
    ax.set_xlabel("Yearly fee", color=SOFT, size=11, labelpad=4)
    ax.grid(axis="y", color=RULE, linewidth=.85)
    ax.plot([0, 2.5], [INDEX_10Y, INDEX_10Y - 2.5], color=SOFT, lw=1.6, ls=(0, (1.5, 2.5)))
    ax.text(1.86, 13.09, "Dotted line: index return minus the fee", color=SOFT, size=11)
    for _, fee, ret in FUNDS:
        color = BLUE if fee < .3 else GOLD if fee < 1 else ROSE
        ax.scatter(fee, ret, s=560, color=color, alpha=.18, lw=0, zorder=3)
        ax.scatter(fee, ret, s=130, color=color, edgecolor=DARK, lw=1.6, zorder=4)
    for x, y, head, detail, side in [
            (.34, 15.29, "Fidelity, Vanguard, SPY and three more", "0.015% to 0.27%", "left"),
            (1.16, 13.38, "Invesco, class C", "1.23% fee, 13.53% a year", "right"),
            (2.28, 11.98, "Rydex, class C", "2.35% fee, 12.04% a year", "right")]:
        ax.text(x, y, head, color=INK, size=12, weight="bold", ha=side, va="center")
        ax.text(x, y - .19, detail, color=SOFT, size=11, ha=side, va="center")
    ax.annotate("Invesco, class Y: same fund, 0.27%", (.27, 14.48), xytext=(.02, 13.52), color=INK, size=12,
                weight="bold", ha="left", va="center", arrowprops=dict(arrowstyle="-", color=SOFT, lw=1, shrinkB=9))
    save(fig, folder, "03_real_funds")


def switching_chart(folder: Path, deltas: list[float]) -> None:
    """Plot only the net effect of switching so a few euros remain visible."""
    fig, ax = frame(
        f"How long does it take to recover {euros(SWITCH_COST)}?",
        f"Switching from {LOW_FEE:.2%} to {NEW_FEE:.2%} on {euros(PRINCIPAL)}. Each bar is the value of switching minus staying.",
        f"Both funds earn {GROSS:.0%} before fees. The switch costs {euros(SWITCH_COST)} upfront. Taxes excluded.",
        [.045, .20, .915, .56])
    years = range(len(deltas))
    scale = max(map(abs, deltas)) or 1
    ax.set(ylim=(min(0, min(deltas)) - .27 * scale,
                 max(0, max(deltas)) + .29 * scale))
    ax.set_xticks(years)
    ax.set_yticks([])
    ax.set_xlabel("Years since the switch", color=SOFT, size=11, labelpad=6)
    ax.axhline(0, lw=1.2, color=SOFT)
    for n, delta in enumerate(deltas):
        color = BLUE if delta >= 0 else ROSE
        ax.bar(n, delta, width=.63, color=color)
        label = ("+" if delta > 0 else "") + euros(delta, 2)
        ax.annotate(label, (n, delta), xytext=(0, 7 if delta >= 0 else -7),
                    textcoords="offset points", ha="center", weight="bold",
                    va="bottom" if delta >= 0 else "top", fontsize=11.5, color=INK)
    ax.margins(x=.025)
    save(fig, folder, "04_switching_cost")


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproduce the expense-ratio examples.")
    parser.add_argument("--out", type=Path, default=OUTPUT, help="output directory")
    parser.add_argument("--csv", action="store_true", help="also save the raw chart data")
    parser.add_argument("--check", action="store_true", help="check the math without writing files")
    parser.add_argument("--bill", nargs=2, type=float, metavar=("MY_FEE", "CHEAPER_FEE"),
                        help="your own fee bill, fees in percent, e.g. --bill 0.75 0.07")
    parser.add_argument("--start", type=float, default=PRINCIPAL, help="amount invested today")
    parser.add_argument("--monthly", type=float, default=0, help="amount added every month")
    parser.add_argument("--years", type=float, default=YEARS)
    parser.add_argument("--gross", type=float, default=GROSS * 100, help="yearly return before fees, in percent")
    args = parser.parse_args()
    if args.bill:
        try:
            mine, other = (bill(args.start, args.monthly, args.gross / 100, fee / 100, args.years) for fee in args.bill)
        except ValueError as exc:
            parser.error(str(exc))
        print(f"{args.start:,.0f} today and {args.monthly:,.0f} a month for {args.years:g} years at {args.gross:g}% before fees")
        for fee, value in zip(args.bill, (mine, other)):
            print(f"  at {fee:g}%: {value:,.0f}")
        print(f"  difference: {other - mine:,.0f}")
        return
    rows = compare(project(PRINCIPAL, GROSS, LOW_FEE, YEARS),
                   project(PRINCIPAL, GROSS, HIGH_FEE, YEARS))
    deltas = switch_deltas(PRINCIPAL, GROSS, LOW_FEE, NEW_FEE, SWITCH_COST, SWITCH_YEARS)
    verify(rows, deltas)
    print("Year    Lower fee    Higher fee   Extra fees   Lost gains          Gap")
    for r in rows:
        if r.year in (1, 2, YEARS) or r.year % 5 == 0:
            print(f"{r.year:4d}" + "".join(f"{euros(v, 2):>13}" for v in astuple(r)[1:]))
    first = next((r.year for r in rows if r.forgone_growth > r.extra_fees), None)
    ahead = next((n for n, delta in enumerate(deltas) if delta > 0), None)
    print("First year missed gains exceed extra fees:", first)
    print("First year-end ahead after switching:", ahead)
    if args.check:
        print("All calculation checks passed.")
        return

    args.out.mkdir(parents=True, exist_ok=True)
    growth_chart(args.out, rows)
    cost_chart(args.out, rows)
    funds_chart(args.out)
    switching_chart(args.out, deltas)
    if args.csv:
        write_tables(args.out, rows, deltas)
    print("Saved results in", args.out.resolve())


if __name__ == "__main__":
    main()
