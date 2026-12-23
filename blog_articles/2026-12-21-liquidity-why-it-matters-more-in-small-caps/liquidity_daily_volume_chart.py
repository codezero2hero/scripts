#!/usr/bin/env python3
"""
How uneven one stock's trading days are compared with another's.

    05_daily_volume    Apple on top, Airgain below. Each bar is one day's dollar
                       volume as a multiple of that stock's own average day.
                       Both panels share one scale.

    python3 liquidity_daily_volume_chart.py numbers       # calculations only
    python3 liquidity_daily_volume_chart.py               # numbers + PNG and WebP in ./charts
    python3 liquidity_daily_volume_chart.py chart --out charts --order 5000

Only the chart needs third-party packages:

    python3 -m pip install "matplotlib>=3.7" "Pillow>=10"

Interpretation
--------------
The data is embedded, pulled with an LLM  on the moment the article was written. No downloads,
broker credentials or live connection ( if you want that, you can enrich it yourself).
The bars are Interactive Brokers daily bars for regular trading hours, pulled on
23 December 2026: 62 sessions from 25 September to 22 December 2026. Dollar volume
is shares times the closing price, so it is an estimate, not a sum of trades.

IBKR filters its historical bars. For Airgain the 62-day mean of these bars
($200,744) matches the feed's 90-day average ($200,598). For Apple the bars carry
only about half of the feed's $15.1 billion. That is why the chart shows each day
as a multiple of the stock's OWN average in these bars, and never Apple in dollars.

"$10,000 as a share of the day" divides an order size by one day's estimated
dollar volume. It says how large the order is next to that day's trading. It does
not say how long a fill would take or what it would cost.

Source and field notes:
https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations
"""

from __future__ import annotations

import argparse
from pathlib import Path
from statistics import mean, median

OUT = Path(__file__).resolve().parent / "charts"
W, H, DPI = 1200, 600, 100
ORDER_USD = 10_000  # the order size used in the article
BIG_SHARE = 0.10  # "a big slice of the day": the order is over 10% of that day's volume
FEED_ADV_USD = {"AAPL": 15_121_303_556, "AIRG": 200_598}  # feed's 90-day average, 21 Dec 2026

# 1. Inputs: 62 regular sessions, the same dates for both stocks.
DATES = [
    "2026-09-25", "2026-09-28", "2026-09-29", "2026-09-30", "2026-10-01", "2026-10-02", "2026-10-05",
    "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09", "2026-10-12", "2026-10-13", "2026-10-14",
    "2026-10-15", "2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23",
    "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02", "2026-11-03",
    "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12",
    "2026-11-13", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23",
    "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03",
    "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14",
    "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"]

AIRG_SHARES = [
    20822, 15676, 22450, 114436, 236705, 86172, 108318, 35087, 27366, 65498, 30218, 22290, 48205, 52360, 85852,
    21560, 25944, 24212, 27574, 22361, 16090, 26591, 41598, 35417, 63721, 19469, 22009, 19553, 51027, 67956,
    43413, 57119, 38142, 220947, 170831, 135155, 50230, 46347, 36684, 84166, 106912, 77698, 19659, 51670, 35055,
    52674, 12535, 15066, 21760, 46921, 25072, 46111, 25514, 46064, 23162, 11678, 4592, 72026, 12525, 62953,
    25879, 17916]

AIRG_CLOSE = [
    5.14, 5.15, 5.2, 4.96, 4.25, 4.61, 4.2, 4.21, 4.12, 3.98, 4.04, 4.06, 4.22, 4.05, 4.19, 4.05, 4, 4, 4.07,
    4.02, 4.05, 4.03, 4.11, 4.16, 4.18, 4.185, 4.12, 4.21, 4.23, 3.99, 4.04, 4.31, 4.12, 3.85, 3.71, 3.97, 3.95,
    3.77, 3.76, 3.66, 3.43, 3.42, 3.38, 3.56, 3.51, 3.65, 3.65, 3.83, 3.92, 3.75, 3.53, 3.33, 3.42, 3.34, 3.41,
    3.41, 3.35, 3.16, 3.18, 3.32, 3.28, 3.24]

AAPL_SHARES = [
    16876049, 18472052, 22001141, 26694210, 20045376, 16313030, 17361453, 14812156, 19045952, 20127156,
    24303988, 15876109, 25229059, 30055831, 21556378, 34469995, 17804621, 18732928, 18443902, 25168159,
    19821586, 20668205, 18355210, 16587235, 21270222, 33676914, 33396171, 36353828, 56798780, 47800537,
    23119835, 23865962, 16753340, 20347899, 18989448, 21486729, 19308257, 19678461, 16322441, 22874023,
    37704398, 27912227, 21753640, 29339025, 12371239, 25346972, 18989416, 16353313, 18309601, 16211956,
    17485316, 18989599, 15636738, 21170464, 17606334, 28372023, 22566341, 29401237, 32504650, 38579299,
    19869295, 13994471]

AAPL_CLOSE = [
    341.07, 338.4, 329.4, 333.02, 330.32, 333.69, 332.89, 333.63, 336.67, 340.42, 336.64, 340.97, 341.27,
    342.96, 342, 343.46, 342.94, 339.5, 343.99, 348.22, 347.73, 343.91, 347.1, 343.83, 348.91, 344.63, 338.32,
    331.9, 349.51, 344.17, 342.37, 350.69, 348.51, 355.63, 354.88, 356.27, 352.78, 351.91, 352.45, 349.21,
    342.56, 349.08, 354.07, 355.58, 358.54, 354, 351.19, 350.95, 346.85, 345.87, 349.46, 354.05, 352.27, 341.43,
    338.65, 332.67, 327.68, 326.57, 328.73, 337.76, 342.01, 341.54]

SERIES = {
    # ticker: (name, shares per day, closing prices)
    "AAPL": ("Apple", AAPL_SHARES, AAPL_CLOSE),
    "AIRG": ("Airgain", AIRG_SHARES, AIRG_CLOSE),
}


# 2. Calculations.
def dollar_volume(ticker):
    """Estimated dollars traded each day: shares in the bar times that day's close."""
    _, shares, close = SERIES[ticker]
    # strict=True stops zip() from silently dropping a day if the lists differ in length.
    return [n * px for n, px in zip(shares, close, strict=True)]


def multiples(ticker):
    """Each day as a multiple of the stock's own average day (1.0 = an average day)."""
    values = dollar_volume(ticker)
    avg = mean(values)
    return [v / avg for v in values]


def order_share(ticker, order=ORDER_USD):
    """The order as a fraction of each day's estimated dollar volume."""
    return [order / v for v in dollar_volume(ticker)]


def validate():
    """Fail before drawing if an edit left the tables inconsistent."""
    if len(set(DATES)) != len(DATES) or DATES != sorted(DATES):
        raise ValueError("DATES must be unique and in order.")
    for ticker, (_, shares, close) in SERIES.items():
        if not (len(shares) == len(close) == len(DATES)):
            raise ValueError(f"{ticker}: every date needs one share count and one close.")
        if min(shares) <= 0 or min(close) <= 0:
            raise ValueError(f"{ticker}: shares and closes must be positive.")


# 3. Formatting and the printed numbers. These need only the standard library.
def usd(value):
    if value >= 1e9:
        return f"${value / 1e9:,.1f}bn"
    if value >= 1e6:
        return f"${value / 1e6:,.2f}m"
    return f"${value:,.0f}"


def day_label(iso):
    """'2026-12-15' -> '15 Dec'."""
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{int(iso[8:10])} {months[int(iso[5:7]) - 1]}"


def print_numbers(order=ORDER_USD):
    print(f"IBKR daily bars | {len(DATES)} sessions | {day_label(DATES[0])} to {day_label(DATES[-1])} 2026")
    for ticker, (name, _, _) in SERIES.items():
        dv, mult, share = dollar_volume(ticker), multiples(ticker), order_share(ticker, order)
        avg = mean(dv)
        lo, hi = dv.index(min(dv)), dv.index(max(dv))
        print(f"\n{ticker} {name}")
        print(f"  Average day {usd(avg)}, median day {usd(median(dv))}, "
              f"{sum(v < avg for v in dv)} of {len(dv)} days below the average")
        print(f"  Quietest {day_label(DATES[lo])}: {usd(dv[lo])} = {mult[lo]:.2f}x the average")
        print(f"  Busiest  {day_label(DATES[hi])}: {usd(dv[hi])} = {mult[hi]:.2f}x the average")
        print(f"  Busiest day is {dv[hi] / dv[lo]:.1f} times the quietest")
        print(f"  Bars carry {avg / FEED_ADV_USD[ticker]:.0%} of the feed's 90-day average")
        print(f"  ${order:,} as a share of the day: average-day basis {order / avg:.4%}, "
              f"median day {order / median(dv):.4%}, quietest day {max(share):.4%}")
        print(f"  Days on which ${order:,} is over {BIG_SHARE:.0%} of the volume: "
              f"{sum(s > BIG_SHARE for s in share)} of {len(share)}")


# 4. Chart. Same look as the other four charts in the article.
NAVY, GRID, RULE = "#0D192B", "#26374C", "#344A61"
INK, SUB = "#F2F6FB", "#B6C7DB"
BLUE, AMBER = "#61B9F5", "#FFB65C"
AMBER_DIM = "#8C6535"


def chart(out, order=ORDER_USD):
    """Two stacked panels on ONE scale. The plotting imports stay local on purpose."""
    try:
        import matplotlib as mpl
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from matplotlib.lines import Line2D
        from PIL import Image, features
    except ImportError as exc:
        raise SystemExit('Install with: python3 -m pip install "matplotlib>=3.7" "Pillow>=10"') from exc
    if not features.check("webp"):
        raise SystemExit("Pillow needs WebP support to export the blog image.")

    airg_dv, airg_share = dollar_volume("AIRG"), order_share("AIRG", order)
    worst = max(airg_share)
    big_days = sum(s > BIG_SHARE for s in airg_share)
    top = max(max(multiples(t)) for t in SERIES) * 1.10  # shared y-limit for both panels
    x = list(range(len(DATES)))
    # One tick at the first session of each month.
    month_ticks = [i for i, d in enumerate(DATES) if i == 0 or d[5:7] != DATES[i - 1][5:7]]

    with mpl.rc_context({"text.parse_math": False, "text.usetex": False, "font.family": "DejaVu Sans",
                         "savefig.bbox": None, "figure.autolayout": False,
                         "figure.constrained_layout.use": False}):
        fig = Figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor=NAVY)
        FigureCanvasAgg(fig)
        fig.add_artist(Line2D([0, 1], [0.997, 0.997], transform=fig.transFigure, color=AMBER, linewidth=3))
        fig.add_artist(Line2D([0.038, 0.962], [0.087, 0.087], transform=fig.transFigure, color=RULE,
                              linewidth=0.8))
        fig.text(0.038, 0.895, f"On Airgain's quietest day, ${order:,} was {worst:.0%} of the trading",
                 size=20, weight="bold", color=INK)
        fig.text(0.038, 0.839, "Each bar is one day's dollar volume as a multiple of that stock's own average day. "
                               "Both panels use the same scale.", size=11.2, color=SUB)
        fig.text(0.038, 0.034, f"IBKR daily bars  ·  {day_label(DATES[0])} to {day_label(DATES[-1])} 2026  ·  "
                               "Shares × close, filtered trades. Order size next to volume, not a fill time.",
                 size=9.4, color=SUB)
        fig.text(0.962, 0.034, "codezero2hero.com", ha="right", size=10, weight="bold", color=INK)

        # Equal panel heights matter: with one shared scale, bar heights compare across panels.
        panels = (("AAPL", [0.075, 0.505, 0.805, 0.235]), ("AIRG", [0.075, 0.165, 0.805, 0.235]))
        for ticker, bounds in panels:
            name = SERIES[ticker][0]
            dv, mult, share = dollar_volume(ticker), multiples(ticker), order_share(ticker, order)
            ax = fig.add_axes(bounds, facecolor=NAVY)
            for spine in ax.spines.values():
                spine.set_visible(False)
            ax.tick_params(which="both", colors=SUB, labelsize=10, length=0, pad=6)
            ax.set_axisbelow(True)
            ax.set(xlim=(-0.8, len(x) - 0.2), ylim=(0, top))
            ax.set_yticks(range(0, int(top) + 1), [f"{k}×" if k else "0" for k in range(0, int(top) + 1)])
            ax.grid(axis="y", color=GRID, lw=0.9)
            if ticker == "AIRG":
                # Bright bars: days on which the order is a big slice of everything that traded.
                colors = [AMBER if s > BIG_SHARE else AMBER_DIM for s in share]
                ax.set_xticks(month_ticks, [day_label(DATES[i]) for i in month_ticks])
            else:
                colors = BLUE
                ax.set_xticks([])
            ax.bar(x, mult, width=0.72, color=colors, linewidth=0)
            ax.axhline(1, color=INK, lw=1.1, linestyle=(0, (4, 3)), alpha=0.9)
            ax.text(len(x) + 0.3, 1.0, "average day", ha="left", va="center", size=9.6, color=INK,
                    clip_on=False)

            lo, hi = dv.index(min(dv)), dv.index(max(dv))
            color = BLUE if ticker == "AAPL" else AMBER
            # Header line above the panel, so no text sits on top of the bars.
            head_y = bounds[1] + bounds[3] + 0.022
            fig.text(bounds[0], head_y, f"{ticker}  {name}", size=12.5, weight="bold", color=color)
            fig.text(bounds[0] + 0.135, head_y, f"Quietest day {mult[lo]:.2f}×  ·  busiest {mult[hi]:.1f}×  ·  "
                                                f"the busiest day was {dv[hi] / dv[lo]:.1f} times the quietest",
                     size=10.6, color=INK)
            if ticker == "AIRG":
                ax.text(0.995, 0.70, f"Bright bars, {big_days} of {len(DATES)} days:\n"
                                     f"${order:,} is more than {BIG_SHARE:.0%} of that day's volume",
                        transform=ax.transAxes, ha="right", va="center", size=10.4, color=INK,
                        linespacing=1.45)
                ax.annotate(f"{day_label(DATES[lo])}: {usd(dv[lo])} traded", (lo, mult[lo]),
                            xytext=(-14, 31), textcoords="offset points", ha="right", va="center",
                            size=9.8, color=INK,
                            arrowprops=dict(arrowstyle="-", color=SUB, lw=0.9, shrinkB=2))
                ax.annotate(f"{day_label(DATES[hi])}: {usd(dv[hi])}", (hi, mult[hi]),
                            xytext=(12, -2), textcoords="offset points", ha="left", va="top",
                            size=9.8, color=INK)

        out.mkdir(parents=True, exist_ok=True)
        png, webp = out / "05_daily_volume.png", out / "05_daily_volume.webp"
        fig.savefig(png, dpi=DPI, facecolor=NAVY)
    with Image.open(png) as image:
        if image.size != (W, H):
            raise RuntimeError(f"Unexpected size for {png}: {image.size}")
        image.convert("RGB").save(webp, format="WEBP", lossless=True, method=6)
    print(f"Saved {png} and {webp}")


# 5. Command line.
def positive_dollars(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use a whole dollar amount, e.g. 10000.") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("The order size must be positive.")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="Daily volume chart for the CodeZero2Hero liquidity article.")
    commands = parser.add_subparsers(dest="command")
    for name, text in (("numbers", "Print the calculations only."), ("chart", "Export the PNG and WebP.")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--order", type=positive_dollars, default=ORDER_USD, metavar="USD",
                         help=f"Order size to compare with each day (default {ORDER_USD})")
        if name == "chart":
            sub.add_argument("--out", type=Path, default=OUT, help="Destination directory")
    args = parser.parse_args(argv)
    order = getattr(args, "order", ORDER_USD)
    validate()
    if args.command in (None, "numbers"):
        print_numbers(order)
    if args.command in (None, "chart"):
        chart(getattr(args, "out", OUT), order)


if __name__ == "__main__":
    main()
