#!/usr/bin/env python3
"""Rebuild the CodeZero2Hero ETF illustrations and the numbers behind them.

    python3 -m pip install "matplotlib>=3.7" "Pillow>=10"
    python3 acc_vs_dist_charts.py
    python3 acc_vs_dist_charts.py --out preview --years 30 --principal 20000
    python3 acc_vs_dist_charts.py --check

Python 3.10+. No network, API key, or input file is required. The dated
Vanguard observations are included below so a later price update cannot
change the story. The editable euro example is a separate hypothetical model.
Each chart has a PNG, a WebP, and a CSV containing the plotted values.

Have fun!
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import isclose, isfinite
from pathlib import Path

# USD NAVs per share, not the GBP closing prices in Vanguard's next column.
# Both dates must be the same for the two classes. Use unadjusted NAVs only:
# adding a distribution to a total-return series would count it twice.
# https://www.vanguard.co.uk/professional/product/etf/equity/9679/ftse-all-world-ucits-etf-usd-accumulating
# https://www.vanguard.co.uk/professional/product/etf/equity/9505/ftse-all-world-ucits-etf-usd-distributing
D = Decimal
BASE_USD = D("10000")
BEFORE = date(2026, 12, 16)
EX_DATE = date(2026, 12, 17)
PAY_DATE = date(2026, 12, 29)


@dataclass(frozen=True)
class ShareClass:
    """One day of per-unit observations. Income is the amount going ex."""

    name: str
    isin: str
    prior: Decimal
    close: Decimal
    income: Decimal = D("0")

    def moves(self, amount: Decimal = BASE_USD) -> tuple[Decimal, Decimal]:
        """Return the USD movement in the fund and the investor's cash claim."""
        if self.prior <= 0 or self.close <= 0 or self.income < 0 or amount <= 0:
            raise ValueError("Check NAVs, investment amount and income.")
        # Fractional units put both classes on the same initial dollar footing.
        # The holder is entitled to the cash on the ex-date. It may settle later.
        units = amount / self.prior
        cash = units * self.income if self.income else D(0)
        return units * (self.close - self.prior), cash


ACC = ShareClass("Accumulating", "IE00BK5BQT80", D("173.8379"), D("178.2405"))
DIST = ShareClass("Distributing", "IE00B3RBWM25", D("167.9411"), D("171.5980"), D("0.5963"))


def money(value: Decimal) -> str:
    """Round only the displayed result, never the number of units."""
    return f"${value.quantize(D('0.01'), rounding=ROUND_HALF_UP):,.2f}"


def event_rows() -> list[dict]:
    """Build a reproducible bridge from observed NAVs to total return."""
    rows = []
    for fund in (ACC, DIST):
        gain, cash = fund.moves()
        rows.append({
            "class": fund.name, "isin": fund.isin, "prior_date": BEFORE,
            "ex_date": EX_DATE, "payable_date": PAY_DATE if fund.income else "",
            "prior_nav_usd": fund.prior, "closing_nav_usd": fund.close,
            "distribution_usd_per_share": fund.income, "starting_usd": BASE_USD,
            "nav_gain_usd": gain, "income_due_usd": cash, "total_gain_usd": gain + cash,
            "total_return_pct": 100 * (gain + cash) / BASE_USD,
        })
    return rows


@dataclass(frozen=True)
class Balance:
    """Year-end balances in euros. Spent income is no longer an asset."""

    year: int
    reinvested: float
    fund_only: float
    payout: float
    cash_held: float

    @property
    def held_total(self) -> float:
        return self.fund_only + self.cash_held


def simulate(principal: float = 10_000, years: int = 20,
             growth: float = 0.05, yield_rate: float = 0.02) -> list[Balance]:
    """Apply annual price growth and a payout, both based on opening capital.

    The growth rate EXCLUDES distributions. With our baseline inputs a euro
    invested earns 5 cents in NAV growth and 2 cents of income. Multiplying
    1.05 by 1.02 would mistakenly pay a dividend on this year's growth too.
    We assume immediate year-end reinvestment, fractional shares, no costs
    or investor taxes and zero interest on any cash left outside the fund.
    """
    if not all(map(isfinite, (principal, growth, yield_rate))):
        raise ValueError("Model inputs must be finite.")
    if principal <= 0 or not 1 <= years <= 100 or growth <= -1 or yield_rate < 0:
        raise ValueError("Use positive capital, 1 to 100 years, growth > -100% and yield >= 0%.")
    path = [Balance(0, principal, principal, 0.0, 0.0)]
    for year in range(1, years + 1):
        last = path[-1]
        # Holders taking cash keep the same number of units. Both the spender
        # and the saver therefore receive exactly the same annual distribution.
        payout = last.fund_only * yield_rate
        row = Balance(
            year=year,
            reinvested=last.reinvested * (1 + growth + yield_rate),
            fund_only=last.fund_only * (1 + growth),
            payout=payout,
            cash_held=last.cash_held + payout,
        )
        if not (isfinite(row.reinvested) and isfinite(row.held_total)):
            raise ValueError("These assumptions exceed the numeric range.")
        path.append(row)
    return path


@dataclass(frozen=True)
class Taxed:
    """Euros on the screen and after a full sale, for each share class."""

    year: int
    acc_screen: float
    acc_sold: float
    dist_screen: float
    dist_sold: float
    tax_on_payouts: float


def simulate_tax(principal: float = 10_000, years: int = 20, growth: float = 0.05,
                 yield_rate: float = 0.02, tax: float = 0.25) -> list[Taxed]:
    """Same model, in a country that taxes payouts on arrival and gains on sale.

    One flat rate covers both. The distributing investor reinvests what is
    left of each payout, which raises the purchase cost used at the sale.
    """
    if not 0 <= tax < 1:
        raise ValueError("The tax rate must be at least 0% and below 100%.")
    acc = dist = cost = principal
    paid = 0.0
    path = [Taxed(0, acc, acc, dist, dist, paid)]
    for year in range(1, years + 1):
        payout = dist * yield_rate
        acc *= 1 + growth + yield_rate
        dist = dist * (1 + growth) + payout * (1 - tax)
        cost += payout * (1 - tax)
        paid += payout * tax
        path.append(Taxed(year, acc, acc - tax * max(0.0, acc - principal),
                          dist, dist - tax * max(0.0, dist - cost), paid))
    return path


def verify() -> None:
    """Check the sourced example and compare the loop to closed-form results."""
    if not BEFORE < EX_DATE < PAY_DATE:
        raise ValueError("The dates in the Vanguard example are inconsistent.")
    acc, dist = event_rows()
    # Vanguard publishes four decimal places. The two unrounded returns differ
    # very slightly, so test the displayed cents, not exact numerical equality.
    if (money(acc["total_gain_usd"]), money(dist["nav_gain_usd"]),
        money(dist["income_due_usd"]), money(dist["total_gain_usd"])) != (
            "$253.26", "$217.75", "$35.51", "$253.26"):
        raise ValueError("The dated USD example no longer matches the article.")
    for growth, income in ((0.05, 0.02), (0.0, 0.03), (0.03, 0.0), (-0.04, 0.02)):
        for b in simulate(growth=growth, yield_rate=income):
            factor = (1 + growth) ** b.year
            # At zero price growth every payment is identical.
            series = (factor - 1) / growth if growth else b.year
            expected = (10_000 * (1 + growth + income) ** b.year,
                        10_000 * factor, 10_000 * income * series)
            actual = (b.reinvested, b.fund_only, b.cash_held)
            if not all(isclose(a, e, abs_tol=1e-8) for a, e in zip(actual, expected)):
                raise ArithmeticError(f"Cash-flow reconciliation failed in year {b.year}.")
    # With no tax, both classes must match the reinvested line exactly.
    for b, t in zip(simulate(), simulate_tax(tax=0.0)):
        if not (isclose(b.reinvested, t.acc_sold) and isclose(b.reinvested, t.dist_sold)):
            raise ArithmeticError(f"Tax model does not reconcile in year {b.year}.")


def write_csv(path: Path, rows: list[dict]) -> None:
    """Keep inputs and unrounded intermediate results available for inspection."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


# Colour is redundant with the direct labels. Dashed lines distinguish the
# scenarios if the chart is printed in monochrome.
# Dark canvas: the blog page is white and a pale chart disappears into it.
INK, MUTED, LINE = "#F4F7FB", "#A9B7CB", "#2C3954"
TEAL, GOLD, OCHRE = "#4FD6B8", "#FFB454", "#FFB454"
ROSE, DARK, PAPER = "#FF7D8E", "#0E1930", "#0B1428"


def frame(plt, section: str, title: str, subtitle: str, note: str):
    """Use a fixed 1200 x 600 canvas, the blog's maximum image size."""
    import numpy as np
    from matplotlib.colors import to_rgb

    fig = plt.figure(figsize=(12, 6), dpi=100, facecolor=PAPER)
    # Navy gradient with a soft light in two corners and a thin line on top.
    yy, xx = np.mgrid[0:1:600j, 0:1:1200j]
    mix = (0.6 * yy + 0.4 * xx)[..., None]
    canvas = (1 - mix) * np.array([9, 16, 34]) / 255 + mix * np.array([22, 34, 60]) / 255
    for colour, cx, cy, power in ((GOLD, 0.97, 0.0, 0.17), (TEAL, 0.0, 1.0, 0.13)):
        glow = power * np.exp(-(((xx - cx) / 0.30) ** 2 + ((yy - cy) / 0.55) ** 2))[..., None]
        canvas = canvas * (1 - glow) + np.array(to_rgb(colour)) * glow
    ramp = xx[:5, :, None]
    canvas[:5] = (1 - ramp) * np.array(to_rgb(TEAL)) + ramp * np.array(to_rgb(GOLD))
    fig.figimage(canvas, zorder=-10, origin="upper")
    fig.text(0.04, 0.925, section, fontsize=10, weight="bold", color=TEAL)
    fig.text(0.04, 0.838, title, fontsize=22, weight="bold", color=INK)
    fig.text(0.04, 0.775, subtitle, fontsize=12.5, color=MUTED)
    fig.add_artist(plt.Line2D([0.04, 0.96], [0.085, 0.085],
                             transform=fig.transFigure, color=LINE, lw=1))
    fig.text(0.04, 0.034, note, fontsize=9.6, color=MUTED)
    fig.text(0.96, 0.034, "codezero2hero.com", fontsize=10.5, weight="bold", color=INK, ha="right")
    return fig


def event_chart(plt, rows: list[dict]):
    """Stack the income receivable on the NAV gain, using a common zero."""
    fig = frame(plt, "01   /   VANGUARD FTSE ALL-WORLD UCITS ETF",
                "Where did the other $35.51 go?",
                "One-day gain on $10,000 in each share class, 16 to 17 December 2026",
                "Source: Vanguard USD net asset values and distribution history. Before taxes and costs.")
    ax = fig.add_axes((0.04, 0.205, 0.92, 0.50), facecolor="none")
    ax.set_axis_off()
    limit = float(max(row["total_gain_usd"] for row in rows))
    ax.set(xlim=(0, limit * 1.23), ylim=(-0.5, 1.63))
    for y, row in zip((1, 0), rows):
        nav, claim = float(row["nav_gain_usd"]), float(row["income_due_usd"])
        ax.text(0, y + 0.37, row["class"], color=INK, fontsize=15, weight="bold")
        ax.barh(y, nav, height=0.52, color=TEAL)
        ax.text(nav / 2, y, money(row["nav_gain_usd"]) + " in NAV growth",
                color=DARK, ha="center", va="center", weight="bold", fontsize=14)
        if claim:
            ax.barh(y, claim, left=nav, height=0.52, color=GOLD)
            ax.text(nav + claim / 2, y, money(row["income_due_usd"]),
                    color=DARK, ha="center", va="center", weight="bold", fontsize=13)
        ax.text(limit * 1.22, y, money(row["total_gain_usd"]), fontsize=18,
                color=INK, weight="bold", ha="right", va="center")
    ax.text(limit * 1.22, 1.37, "Total gain", fontsize=12, ha="right", color=MUTED)
    fig.text(0.04, 0.135, "Gold shows the payout due on 29 December to investors who held the ETF before it went ex-dividend.",
             fontsize=11.5, color=INK)
    return fig


def model_chart(plt, path: list[Balance], growth: float, income: float):
    """Compare ending assets, including cash whenever the holder kept it."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    last = path[-1]
    fig = frame(plt, "02   /   ILLUSTRATIVE MODEL",
                f"How much is left after {last.year} {'year' if last.year == 1 else 'years'}?",
                f"Starting with €{path[0].reinvested:,.0f} at {growth * 100:g}% annual price growth and a {income * 100:g}% distribution yield",
                "The dotted line shows the fund balance after spending each payout. Idle cash earns 0%. Taxes and fees excluded.")
    ax = fig.add_axes((0.105, 0.20, 0.585, 0.505), facecolor="none")
    years = [r.year for r in path]
    series = [
        ("Reinvested", [r.reinvested for r in path], TEAL, "-"),
        ("ETF + idle cash", [r.held_total for r in path], OCHRE, (0, (6, 3))),
        ("Payouts spent", [r.fund_only for r in path], MUTED, (0, (1.5, 2.5))),
    ]
    peak = max(max(values) for _, values, _, _ in series)
    ax.set(xlim=(0, last.year), ylim=(0, peak * 1.09))
    ax.spines[:].set_visible(False)
    ax.grid(axis="y", color=LINE, lw=0.9)
    ax.tick_params(length=0, labelsize=11, colors=MUTED, pad=8)
    # Include the last year even if it is not a multiple of five.
    ax.set_xticks(sorted({round(last.year * i / 5) for i in range(6)}))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda val, _: f"€{val:,.0f}"))
    ax.set_xlabel("Years invested", color=MUTED, fontsize=11.5, labelpad=6)
    # Give labels their own column. Keep their order even if negative price
    # growth makes cash the best outcome or if two series coincide.
    for index, (label, values, colour, style) in enumerate(series):
        if style == "-":
            for width, alpha in ((15, 0.07), (10, 0.10), (6, 0.16)):
                ax.plot(years, values, lw=width, color=colour, alpha=alpha)
        ax.plot(years, values, lw=3, color=colour, linestyle=style)
        ax.plot(last.year, values[-1], marker="o", ms=6, color=colour, clip_on=False)
        y = 0.655 - index * 0.17
        fig.add_artist(plt.Line2D([0.736, 0.777], [y, y], transform=fig.transFigure,
                                 lw=3, color=colour, ls=style))
        fig.text(0.79, y, label, fontsize=12, color=colour, va="center", weight="bold")
        fig.text(0.79, y - 0.082, f"€{values[-1]:,.0f}", fontsize=18, color=INK, weight="bold")
    return fig


def tax_chart(plt, path: list[Taxed], tax: float):
    """Show how much of the visible lead survives the final tax bill."""
    last = path[-1]
    screen, real = last.acc_screen - last.dist_screen, last.acc_sold - last.dist_sold
    fig = frame(plt, "03   /   ILLUSTRATIVE MODEL",
                f"€{screen:,.0f} ahead on the screen, €{real:,.0f} after the sale",
                f"The same €{path[0].acc_screen:,.0f} after {last.year} years, with {tax:.0%} tax on payouts and on gains",
                "The distributing investor reinvests what is left of each payout. Flat tax rate, no allowances or fees.")
    ax = fig.add_axes((0.04, 0.14, 0.92, 0.57), facecolor="none")
    ax.set_axis_off()
    ax.set(xlim=(0, last.acc_screen), ylim=(-0.62, 1.55))
    for y, name, kept, shown, colour in (
            (1, "Accumulating", last.acc_sold, last.acc_screen, TEAL),
            (0, "Distributing, reinvested", last.dist_sold, last.dist_screen, GOLD)):
        ax.text(0, y + 0.40, name, color=INK, fontsize=14, weight="bold", va="center")
        ax.text(shown, y + 0.40, f"€{shown:,.0f} on the screen", color=MUTED, fontsize=11.5, ha="right", va="center")
        ax.barh(y, kept, height=0.5, color=colour)
        ax.barh(y, shown - kept, left=kept, height=0.5, color=ROSE)
        ax.text(kept / 2, y, f"€{kept:,.0f} left for me", color=DARK, ha="center", va="center", weight="bold", fontsize=15)
        ax.text((kept + shown) / 2, y, f"€{shown - kept:,.0f} tax", color=DARK, ha="center", va="center",
                weight="bold", fontsize=12)
    ax.text(0, -0.47, f"The distributing investor had already paid €{last.tax_on_payouts:,.0f} along the way.",
            color=INK, fontsize=11.5, va="center")
    return fig


def export(plt, fig, stem: Path) -> None:
    """Preserve the canvas dimensions for both the website and the PNG master."""
    try:
        fig.savefig(stem.with_suffix(".png"), dpi=100)
        fig.savefig(stem.with_suffix(".webp"), dpi=100, pil_kwargs={"quality": 94})
    finally:
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "charts")
    parser.add_argument("--principal", type=float, default=10_000, help="Initial euros in the model")
    parser.add_argument("--years", type=int, default=20)
    parser.add_argument("--growth", type=float, default=0.05, help="Price-only growth, e.g. 0.05")
    parser.add_argument("--income", type=float, default=0.02, help="Distribution yield, e.g. 0.02")
    parser.add_argument("--tax", type=float, default=0.25, help="Tax on payouts and gains, e.g. 0.25")
    parser.add_argument("--check", action="store_true", help="Check calculations without plotting")
    args = parser.parse_args()
    verify()
    try:
        path = simulate(args.principal, args.years, args.growth, args.income)
        taxed = simulate_tax(args.principal, args.years, args.growth, args.income, args.tax)
    except ValueError as exc:
        parser.error(str(exc))
    rows, last = event_rows(), path[-1]
    for row in rows:
        print(row["class"], money(row["total_gain_usd"]), f'{row["total_return_pct"]:.6f}%')
    print(f"Year {last.year}: reinvested €{last.reinvested:,.2f}, held €{last.held_total:,.2f}, "
          f"spent (fund left) €{last.fund_only:,.2f}, cumulative payouts €{last.cash_held:,.2f}")
    end = taxed[-1]
    print(f"With {args.tax:.0%} tax: accumulating €{end.acc_screen:,.2f} on screen, €{end.acc_sold:,.2f} sold; "
          f"distributing €{end.dist_screen:,.2f} on screen, €{end.dist_sold:,.2f} sold, "
          f"€{end.tax_on_payouts:,.2f} paid on payouts")
    if args.check:
        return

    # Import plotting dependencies only after the standard-library checks.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    # Use the first font that is installed. DejaVu Sans ships with matplotlib,
    # so asking only for fonts we can find avoids "findfont" warnings.
    installed = {font.name for font in font_manager.fontManager.ttflist}
    family = next((name for name in ("Inter", "Segoe UI", "Helvetica Neue", "Arial")
                   if name in installed), "DejaVu Sans")
    plt.rcParams.update({"font.family": family, "text.parse_math": False})

    args.out.mkdir(exist_ok=True, parents=True)
    actual = args.out / "01_ex_dividend"
    model = args.out / "02_reinvestment"
    after_tax = args.out / "03_after_tax"
    write_csv(actual.with_suffix(".csv"), rows)
    write_csv(model.with_suffix(".csv"), [dict(asdict(b), held_total=b.held_total) for b in path])
    export(plt, event_chart(plt, rows), actual)
    export(plt, model_chart(plt, path, args.growth, args.income), model)
    write_csv(after_tax.with_suffix(".csv"), [asdict(t) for t in taxed])
    export(plt, tax_chart(plt, taxed, args.tax), after_tax)
    print("Charts and CSVs saved to", args.out.resolve())


if __name__ == "__main__":
    main()
