#!/usr/bin/env python3
"""
Interpretation
--------------
The eleven stocks and SPY were hand-picked. The three observations per symbol
are quoted prices. They do not establish an NBBO or a
typical execution price. A 90-day turnover equivalent is not a fill time.

The Clearfield exercise freezes five source rows from a separate request.
There are no synchronized, venue-level quote times. Some rows may be stale
or overlap. Treating the rows as distinct is an assumption of this example.
The model ignores commissions, FX, market response and undisplayed liquidity.
A price limit simply excludes rows beyond the limit. No shares are invented
once the data runs out. No order was placed.

Sources and field definitions:
https://www.interactivebrokers.com/en/pricing/market-data-pricing.php
https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations
https://www.sec.gov/Archives/edgar/data/796505/000117184326007524/clfd20260930_10k.htm
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from statistics import mean, median
from typing import NamedTuple

OUT = Path(__file__).resolve().parent / "charts"
W, H, DPI = 1200, 600, 100
SESSION_SECONDS = 6 * 3600 + 30 * 60  # A full 09:30 to 16:00 US session.
ORDER = 600
COMPARISON_USD = 5_000
TURNOVER_USD = 10_000
CLFD_OUTSTANDING = 13_518_850  # 6 Nov 2026, FY2026 Form 10-K cover page.

# 1. Inputs. Keep the 12-symbol sample separate from the later CLFD request.
# Times are SPY last-trade timestamps for the batches, not per-quote timestamps.
BATCH_TIMES = ("13:54:40", "13:59:25", "14:03:28")
# Each row holds (name, comparison group, [(bid USD, shares, ask USD, shares), ...]).
# "big" and "small" preserve the original comparison groups. They indicate
# higher and lower turnover in this sample, not market-cap classifications.
SNAPSHOTS = {
    "SPY":  ("S&P 500 ETF", "big",   [(730.65, 100, 730.68, 85), (730.61, 125, 730.63, 136), (730.17, 40, 730.20, 120)]),
    "AAPL": ("Apple", "big",         [(341.22, 40, 341.27, 1), (341.06, 6, 341.10, 192), (341.17, 40, 341.22, 246)]),
    "MSFT": ("Microsoft", "big",     [(459.88, 9, 459.94, 15), (459.44, 140, 459.52, 108), (459.73, 21, 459.83, 42)]),
    "ANET": ("Arista Networks", "big", [(231.11, 18, 231.19, 97), (230.88, 32, 231.07, 12), (230.45, 1, 230.59, 21)]),
    "UFPT": ("UFP Technologies", "small", [(324.61, 40, 326.61, 2), (324.62, 43, 326.61, 2), (325.62, 46, 326.79, 2)]),
    "DGII": ("Digi International", "small", [(62.49, 152, 62.63, 222), (62.58, 120, 62.94, 200), (62.58, 5, 62.94, 200)]),
    "CLFD": ("Clearfield", "small",  [(27.29, 1, 27.65, 14), (27.25, 1, 27.57, 100), (27.20, 2, 27.57, 100)]),
    "AVNW": ("Aviat Networks", "small", [(19.04, 22, 19.13, 8), (18.96, 5, 19.10, 2), (18.92, 2, 19.10, 2)]),
    "SNDL": ("SNDL Inc.", "small",   [(1.25, 3658, 1.26, 7515), (1.25, 4408, 1.26, 7815), (1.25, 4808, 1.26, 8466)]),
    "KVHI": ("KVH Industries", "small", [(8.31, 81, 8.39, 8), (8.18, 100, 8.38, 100), (8.29, 173, 8.42, 31)]),
    "IDN":  ("Intellicheck", "small", [(1.64, 1220, 1.68, 300), (1.64, 1220, 1.68, 300), (1.65, 131, 1.68, 300)]),
    "AIRG": ("Airgain", "small",     [(3.23, 100, 3.30, 4000), (3.23, 100, 3.30, 4000), (3.22, 100, 3.30, 4000)]),
}

# Average daily dollar volume, previous 90 days (feed field avg_90d_usd_volume).
ADV_USD = {
    "SPY": 37_840_264_665, "AAPL": 15_121_303_556, "MSFT": 12_101_136_449, "ANET": 1_696_412_559,
    "UFPT": 33_331_902, "DGII": 27_110_037, "CLFD": 3_773_842, "AVNW": 2_943_704,
    "SNDL": 1_649_208, "KVHI": 1_136_727, "IDN": 475_663, "AIRG": 200_598,
}

# One-minute bars, 09:30 to 13:55 (266 minutes). Shares in each minute that appeared in this filtered series.
TAPE = {
    "CLFD": dict(first_bar="09:56", bar_sizes=[800, 100, 100, 200, 700, 1245, 100, 649], running=19_167),
    "AIRG": dict(first_bar="09:30", bar_sizes=[5993, 100, 300, 100, 200, 424, 100, 100, 200, 300, 200, 200, 100, 100, 342],
                 running=17_123),
}
TAPE_MINUTES = 266
AAPL_SHARES_BY_1354 = 16_353_828  # running volume at 13:54:40
SECONDS_BY_1354 = 4 * 3600 + 24 * 60 + 40

# Clearfield daily bars, 23 Sep to 18 Dec 2026 (62 sessions): shares and closing price.
CLFD_DAILY_SHARES = [
    18379, 76288, 26756, 23226, 84654, 49402, 56748, 45208, 39617, 24814, 48206, 75475, 65270, 69422, 46502, 78754,
    37402, 26228, 51450, 56358, 59319, 97816, 34596, 41231, 47695, 41241, 48328, 45908, 44875, 42610, 70581, 95770,
    69145, 68152, 52762, 138117, 113967, 36415, 39919, 28657, 97387, 34726, 92081, 69505, 89345, 80003, 20441, 77583,
    104245, 97304, 56702, 19554, 57255, 71198, 148668, 41036, 39732, 43378, 115699, 41851, 63886, 64904]
CLFD_DAILY_CLOSE = [
    31.07, 30.53, 31.07, 30.66, 30.46, 31.14, 32.17, 33.48, 33.16, 33.74, 32.9, 33.14, 34.01, 33.14, 32.55, 30.13,
    29.99, 29.47, 30.6, 29.31, 29.16, 27.5, 27.7, 28.85, 30.64, 31.95, 33.26, 32.03, 31.82, 32.6, 32.88, 28.72,
    28.63, 30.55, 30.19, 30.59, 31.27, 29.67, 28.64, 28.61, 29.76, 28.48, 25.35, 26.99, 26.07, 26.82, 28.19, 28.84,
    30.79, 30.84, 31.07, 29.79, 27.18, 27.15, 28.92, 26.33, 26.49, 25.28, 24.89, 26.2, 26.87, 27.81]


# One request at 14:04:09 ET. Each source contributes just its top quote.
# The combined stream is NOT another exchange. It can include Cboe quotes.
# Earlier requests marked some venue rows delayed. See the caveat above.
# Columns: source, bid in cents, shares bid, ask in cents, shares offered.
# Use integer cents so cash differences and limit comparisons are exact.
CLFD_QUOTES = (
    ("IBKR stream", 2721, 4, 2757, 100),
    ("Nasdaq", 2730, 210, 2768, 300),
    ("NYSE Arca", 2730, 100, 2775, 125),
    ("Cboe BZX", 2720, 138, 2778, 123),
    ("NYSE", 2681, 200, 2840, 200),
)


# 2. Calculations. Monetary quantities in the sweep engine are in cents.
#    Daily dollar volumes and the three-snapshot panel are expressed in USD.
def spread_pct(bid, ask):
    """Return a fraction of the midpoint. Format 0.01 as 1% at display time."""
    if not 0 < bid <= ask:
        raise ValueError(f"Expected 0 < bid <= ask, received {bid} and {ask}")
    return 2 * (ask - bid) / (ask + bid)


def spreads(ticker):
    """Measure each bid/ask pair first, then take the median of those spreads."""
    return [spread_pct(b, a) for b, _, a, _ in SNAPSHOTS[ticker][2]]


def seconds_to_trade(ticker, usd=TURNOVER_USD):
    """Turnover equivalent at a constant pace, with no prediction of waiting time."""
    return SESSION_SECONDS * usd / ADV_USD[ticker]


def daily_values():
    """Filtered bars times close approximate turnover. They do not give trade VWAP."""
    # strict=True prevents zip() from silently dropping a value if an edit
    # leaves the two series different lengths.
    return [shares * close for shares, close in
            zip(CLFD_DAILY_SHARES, CLFD_DAILY_CLOSE, strict=True)]


class Level(NamedTuple):
    price: int
    shares: int
    source: str


def levels(side):
    """Group equal prices, retaining their labels, and put the best price first."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    groups = {}
    for source, bid, nb, ask, na in CLFD_QUOTES:
        if not (0 < bid <= ask and nb > 0 and na > 0):
            raise ValueError(f"Invalid quote from {source}")
        price, size = (ask, na) if side == "buy" else (bid, nb)
        groups.setdefault(price, []).append((size, source))
    # A buy consumes the lowest asks first. A sale consumes the highest bids.
    return tuple(
        Level(px, sum(n for n, _ in groups[px]), " + ".join(s for _, s in groups[px]))
        for px in sorted(groups, reverse=side == "sell")
    )


ASKS, BIDS = levels("buy"), levels("sell")
ASK, BID = ASKS[0].price, BIDS[0].price


@dataclass(frozen=True)
class Result:
    """One side of the exercise. A fill is (price in cents, shares matched)."""
    requested: int
    fills: tuple[tuple[int, int], ...]

    @property
    def matched(self):
        return sum(n for _, n in self.fills)

    @property
    def left(self):
        return self.requested - self.matched

    @property
    def cash(self):
        return sum(px * n for px, n in self.fills)

    @property
    def average(self):
        """Dollar average on matched shares only, undefined for an empty result."""
        return Decimal(self.cash) / (100 * self.matched) if self.matched else None


def sweep(side, qty, limit=None):
    """Match against static quotes. A limit, if set, is an inclusive price in cents."""
    if type(qty) is not int or qty <= 0:
        raise ValueError("Enter a positive whole number of shares.")
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError("A limit must be a positive number of cents.")
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    fills = []
    remaining = qty
    for px, available, _ in (ASKS if side == "buy" else BIDS):
        # The levels are sorted. Once a limit fails all subsequent prices fail.
        if limit is not None and (px > limit if side == "buy" else px < limit):
            break
        take = min(remaining, available)
        fills.append((px, take))
        remaining -= take
        if not remaining:
            break
    return Result(qty, tuple(fills))


class Costs(NamedTuple):
    spread: int
    buy_extra: int
    sell_shortfall: int

    @property
    def total(self):
        return sum(self)


def breakdown(buy, sell):
    """Decompose equal, complete trades without counting the spread twice."""
    if buy.left or sell.left or buy.matched != sell.matched:
        raise ValueError("A round trip needs equal, fully matched quantities.")
    n = buy.matched
    # The reference trade buys everything at the best ask and sells at the
    # best bid. Price concessions beyond each of those levels are incremental.
    parts = Costs((ASK - BID) * n, buy.cash - ASK * n, BID * n - sell.cash)
    if parts.total != buy.cash - sell.cash:
        raise ArithmeticError("Round-trip components do not reconcile.")
    return parts


def validate():
    """Fail before rendering if the source arrays or article examples disagree."""
    if SNAPSHOTS.keys() != ADV_USD.keys():
        raise ValueError("Every quoted symbol needs one daily dollar volume.")
    for symbol, (_, _, quotes) in SNAPSHOTS.items():
        if len(quotes) != len(BATCH_TIMES) or ADV_USD[symbol] <= 0:
            raise ValueError(f"Check quote count and daily volume for {symbol}")
        for bid, nb, ask, na in quotes:
            spread_pct(bid, ask)
            if min(nb, na) < 0:
                raise ValueError(f"Negative size for {symbol}")
    series = daily_values()
    if not series or min(series) <= 0:
        raise ValueError("Daily values must be positive.")
    if ASK < BID:
        raise ValueError("The reconstructed rows cross. Inspect the timestamps.")
    # Check BOTH sides. The snapshot contains more offers than bids.
    breakdown(sweep("buy", ORDER), sweep("sell", ORDER))


# 3. Formatting and command-line calculations. These work without plotting libraries.
def money(cents):
    return f"${cents / 100:,.2f}"


def pct(fraction):
    return f"{fraction:.3%}" if fraction < 0.001 else f"{fraction:.2%}"


def vol_label(value):
    if value >= 1e9:
        return f"${value / 1e9:,.1f}bn"
    if value >= 1e6:
        return f"${value / 1e6:,.2f}m"
    return f"${value / 1e3:,.0f}k"


def human_time(seconds):
    if seconds < 0.1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 1:
        return f"{seconds:.2f} s"
    minutes, secs = divmod(round(seconds), 60)
    if minutes:
        return f"{minutes} min {secs:02d} s" if secs else f"{minutes} min"
    return f"{secs} s"


def print_sweep(qty, buy_limit=None, sell_limit=None):
    """Treat the sale as an independent test, never a sale of unbought shares."""
    print(f"\nCLFD | {qty:,} shares | two independent, frozen-quote scenarios")
    buy = sweep("buy", qty, buy_limit)
    sell = sweep("sell", qty, sell_limit)
    for name, result, bound in (("BUY", buy, buy_limit), ("SELL", sell, sell_limit)):
        cap = f"limit {money(bound)}" if bound is not None else "no limit"
        fills = ", ".join(f"{n} at {money(px)}" for px, n in result.fills)
        print(f"  {name} ({cap}) | {fills or 'no eligible shares'}")
        print(f"  Matched {result.matched:,}, unmatched {result.left:,}, cash {money(result.cash)}")
        if result.average is not None:
            print(f"  Average ${result.average:.4f}")
    if buy.left or sell.left:
        print("  No full round trip priced. Unmatched shares have no assumed price.")
        return
    costs = breakdown(buy, sell)
    print(f"  Spread {money(costs.spread)} + buy premium {money(costs.buy_extra)} "
          f"+ sell shortfall {money(costs.sell_shortfall)} = {money(costs.total)} "
          f"({costs.total / buy.cash:.2%} of purchase cost)")
    print(f"  Above best ask {costs.buy_extra / (qty * ASK):.2%}, "
          f"above midpoint ${(buy.cash - qty * (BID + ASK) / 2) / 100:,.3f}, "
          f"share of daily turnover {buy.cash / 100 / ADV_USD['CLFD']:.2%}")


def print_numbers():
    """Print the observations and derived numbers used for the article."""
    print("IBKR | 21 Dec 2026 | New York | " + ", ".join(BATCH_TIMES))
    print("Median and range are percentages of midpoint. $5k column assumes full size.")
    for symbol, (name, _, quotes) in SNAPSHOTS.items():
        s = spreads(symbol)
        v = ADV_USD[symbol]
        widths = "/".join(str(round((a - b) * 100)) for b, _, a, _ in quotes)
        print(f"{symbol:5} {name:19} ${v:>14,}  {median(s):7.4%}  "
              f"{min(s):.4%} to {max(s):.4%}  {widths:10} cents  "
              f"${median(s)*COMPARISON_USD:6.2f}  "
              f"$5k/ADV {COMPARISON_USD/v:.6%}  $10k equivalent {human_time(seconds_to_trade(symbol))}")
    b, nb, a, na = SNAPSHOTS["AIRG"][2][0]
    count = TURNOVER_USD * 100 // round(a * 100)
    print(f"\nAIRG first quote: bid ${b * nb:,.2f}, ask ${a * na:,.2f}. "
          f"{count:,} shares at ${a:.2f} cost ${count * a:,.2f}.")
    for t in ("SPY", "AAPL"):
        print(f"{t} daily volume / AIRG daily volume = {ADV_USD[t]/ADV_USD['AIRG']:,.0f}x")
    print(f"\nCLFD | 14:04:09 | {money(BID)} bid, {money(ASK)} ask, "
          f"${(BID+ASK)/200:.3f} midpoint, {spread_pct(BID, ASK):.3%} spread")
    print(f"Illustrative equity value at midpoint: ${CLFD_OUTSTANDING*(BID+ASK)/200:,.0f}")
    for title, book in (("Asks", ASKS), ("Bids", BIDS)):
        print(f"{title} | {sum(row.shares for row in book)} shares")
        for px, n, source in book:
            print(f"  {money(px)} x {n:3}  {source}")
    for qty in (181, 300, 452, ORDER):
        print_sweep(qty)
    for side, limit in (("buy", 2768), ("sell", 2720)):
        result = sweep(side, ORDER, limit)
        print(f"{side} limit {money(limit)} | matched {result.matched}, "
              f"left {result.left}, cash {money(result.cash)}")
    print("\nFiltered minute bars and a separate running volume at 13:54:40")
    for t, d in TAPE.items():
        bars = d["bar_sizes"]
        print(f"{t} first bar {d['first_bar']}, {len(bars)}/{TAPE_MINUTES} bars, "
              f"{sum(bars):,} shares in bars, {d['running']:,} running "
              f"({d['running']/SECONDS_BY_1354:.2f} shares/s)")
    print(f"AAPL running {AAPL_SHARES_BY_1354:,} shares "
          f"({AAPL_SHARES_BY_1354/SECONDS_BY_1354:,.1f} shares/s)")
    dv = daily_values()
    avg = mean(dv)
    print(f"CLFD | {len(dv)} filtered sessions | mean ${avg:,.0f}, median ${median(dv):,.0f}, "
          f"below mean {sum(x < avg for x in dv)}, "
          f"range ${min(dv):,.0f} to ${max(dv):,.0f} ({max(dv)/min(dv):.1f}x)")
    print(f"At 2% cost per round trip, six trips leave ${10_000 * 0.98**6:,.2f} of $10,000.")


# 4. Static chart export. Matplotlib's Agg canvas renders directly to a file.
#    The plotting imports stay local so "numbers" and "sweep" need only Python.
NAVY, GRID, RULE = "#0D192B", "#26374C", "#344A61"
INK, SUB = "#F2F6FB", "#B6C7DB"
BLUE, AMBER, TEAL = "#61B9F5", "#FFB65C", "#54D1BA"
BID_DIM, ASK_DIM = "#29577B", "#765633"
DATE = "21 Dec 2026"


def frame(title, subtitle, note):
    """Fixed canvas with consistent headline, source and signature on all charts."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.lines import Line2D

    fig = Figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor=NAVY)
    FigureCanvasAgg(fig)
    fig.add_artist(Line2D([0, 1], [0.997, 0.997], transform=fig.transFigure,
                          color=AMBER, linewidth=3))
    fig.add_artist(Line2D([0.038, 0.962], [0.087, 0.087], transform=fig.transFigure,
                          color=RULE, linewidth=0.8))
    # Figure coordinates are fractions. Font sizes are points at the fixed DPI.
    fig.text(0.038, 0.895, title, size=20, weight="bold", color=INK)
    fig.text(0.038, 0.839, subtitle, size=11.2, color=SUB)
    fig.text(0.038, 0.034, note, size=9.4, color=SUB)
    fig.text(0.962, 0.034, "codezero2hero.com", ha="right", size=10,
             weight="bold", color=INK)
    return fig


def axes(fig, bounds):
    ax = fig.add_axes(bounds, facecolor=NAVY)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(which="both", colors=SUB, labelsize=10, length=0, pad=8)
    ax.set_axisbelow(True)
    return ax


def save(fig, out, stem):
    """Use a fixed frame. bbox_inches='tight' would change the published size."""
    from PIL import Image

    # Render once, then encode the same pixels as a lossless WebP for crisp text.
    png = out / f"{stem}.png"
    webp = out / f"{stem}.webp"
    fig.savefig(png, dpi=DPI, facecolor=NAVY)
    with Image.open(png) as chart:
        if chart.size != (W, H):
            raise RuntimeError(f"Unexpected size for {png}: {chart.size}")
        chart.convert("RGB").save(webp, format="WEBP", lossless=True, method=6)
    with Image.open(webp) as check:
        check.load()
        if check.size != (W, H):
            raise RuntimeError(f"Unexpected size for {webp}: {check.size}")
    fig.clear()
    print(f"Saved {png} and {webp}")


def color_for(ticker):
    return BLUE if SNAPSHOTS[ticker][1] == "big" else AMBER


def chart_ladder(out):
    """Spread versus dollar turnover. Whiskers cover the three observations only."""
    fig = frame(
        "The less active stocks showed wider spreads",
        "Each dot shows the median quoted spread. The vertical line spans three readings. Both axes use log scales.",
        f"IBKR  ·  {DATE}  ·  11 stocks and one ETF  ·  Quoted spreads can differ from the national best prices.",
    )
    ax = axes(fig, [0.090, 0.212, 0.862, 0.571])
    ax.set(xscale="log", yscale="log", xlim=(1.15e5, 7.5e10), ylim=(0.0016, 5))
    ax.set_xticks([2e5, 1e6, 1e7, 1e8, 1e9, 1e10, 5e10],
                  ["$200k", "$1m", "$10m", "$100m", "$1bn", "$10bn", "$50bn"])
    ticks = [0.003, 0.01, 0.03, 0.1, 0.3, 1, 3]
    ax.set_yticks(ticks, [f"{v:g}%" for v in ticks])
    ax.grid(which="major", color=GRID, lw=0.9)
    ax.set_xlabel("Average daily dollar volume over 90 days", size=10.4, color=SUB, labelpad=10)
    # Offsets in points keep close neighbours legible in this fixed sample.
    # An unlisted symbol gets a default label. Recheck collisions if you add one.
    offsets = {
        "AIRG": (-7, -13), "IDN": (9, 9), "KVHI": (9, 7), "SNDL": (-9, -9),
        "CLFD": (9, -1), "AVNW": (9, -6), "DGII": (-9, -9), "UFPT": (9, 8),
        "ANET": (10, 0), "MSFT": (-10, 11), "AAPL": (-10, -12), "SPY": (-9, -1),
    }
    for ticker, x in ADV_USD.items():
        s = spreads(ticker)
        y, c = 100 * median(s), color_for(ticker)
        ax.vlines(x, 100 * min(s), 100 * max(s), color=c, linewidth=2)
        ax.scatter(x, y, s=90, c=c, edgecolors=NAVY, linewidths=1.2, zorder=3)
        dx, dy = offsets.get(ticker, (9, 0))
        ax.annotate(f"{ticker}  {pct(median(s))}", (x, y), xytext=(dx, dy),
                    textcoords="offset points", ha="left" if dx > 0 else "right",
                    va="center", size=10, weight="bold", color=INK)
    for i, (color, caption) in enumerate(((AMBER, "8 lower-volume stocks"),
                                          (BLUE, "3 higher-volume stocks and SPY"))):
        y = 0.91 - i * 0.09
        ax.scatter([0.65], [y], s=55, color=color, transform=ax.transAxes)
        ax.text(0.67, y, caption, transform=ax.transAxes, va="center", color=SUB, size=10.5)
    save(fig, out, "01_liquidity_ladder")


def chart_time(out):
    """Time is just a rescaling of turnover. Use dots because log axes have no zero."""
    fig = frame(
        f"How much trading does ${TURNOVER_USD:,} represent?",
        "Assume a steady pace over 6½ hours. Compare 15 milliseconds of trading in Apple with over 19 minutes in Airgain.",
        f"IBKR  ·  {DATE}  ·  Average daily dollar volume over 90 days. Actual orders can fill faster, slower or only in part.",
    )
    rows = sorted(SNAPSHOTS, key=seconds_to_trade)
    ax = axes(fig, [0.225, 0.166, 0.615, 0.573])
    ax.set(xscale="log", xlim=(0.003, 14000), ylim=(-0.55, len(rows) - 0.45))
    ax.set_xticks([0.01, 0.1, 1, 10, 60, 600], ["10 ms", "0.1 s", "1 s", "10 s", "1 min", "10 min"])
    ax.set_yticks([])
    ax.grid(axis="x", color=GRID)
    # Use x in axes fractions and y in row coordinates for the text columns.
    trans = ax.get_yaxis_transform()
    for x, label, align in ((-0.303, "TICKER", "left"), (-0.219, "NAME", "left"),
                            (0, "EQUIVALENT TIME AT THE AVERAGE PACE  ·  LOG SCALE", "left"),
                            (1.19, "USD PER DAY", "right")):
        ax.text(x, len(rows) - 0.05, label, transform=trans, ha=align, color=SUB,
                weight="bold", size=9.2)
    for y, t in enumerate(reversed(rows)):
        sec, c = seconds_to_trade(t), color_for(t)
        ax.hlines(y, 0.003, sec, color=c, lw=1.8, alpha=0.45)
        ax.scatter(sec, y, s=72, c=c, edgecolor=NAVY, linewidth=1.2, zorder=3)
        ax.annotate(human_time(sec), (sec, y), (10, 0), textcoords="offset points",
                    va="center", size=10.3, color=INK, weight="bold")
        ax.text(-0.303, y, t, transform=trans, color=c, weight="bold", va="center", size=10.2)
        ax.text(-0.219, y, SNAPSHOTS[t][0], transform=trans, color=INK, va="center", size=10.2)
        ax.text(1.19, y, vol_label(ADV_USD[t]), transform=trans, ha="right",
                color=INK, va="center", size=10.2)
    save(fig, out, "02_time_to_trade")


def chart_sweep(out):
    """Recreate the earlier sweep diagram with both sides of the CLFD example."""
    buy, sell = sweep("buy", ORDER), sweep("sell", ORDER)
    costs = breakdown(buy, sell)
    fig = frame(
        f"My screen showed {ASKS[0].shares} Clearfield shares at {money(ASK)}",
        f"CLFD  ·  {DATE} at 14:04 ET  ·  Bright bars show the shares used in separate {ORDER}-share buy and sell simulations.",
        "IBKR  ·  Top quotes from five sources, possibly delayed or overlapping. The orders are hypothetical.",
    )
    # Each row represents a quoted level. Bar length encodes shares, not dollars.
    # The spread row separates the cheapest ask from the highest bid.
    ax = axes(fig, [0.040, 0.143, 0.61, 0.611])
    ax.set_axis_off()
    book = list(reversed(ASKS)) + [None] + list(BIDS)
    scale = max(row.shares for row in ASKS + BIDS)
    ax.set(xlim=(0, 1), ylim=(len(book) - 0.42, -0.58))
    for x, label in ((0, "PRICE"), (0.117, "SHARES"), (0.48, "USED / SHOWN"), (0.665, "SOURCE")):
        ax.text(x, -0.96, label, color=SUB, size=9.1, weight="bold")
    for i, row in enumerate(book):
        if row is None:
            ax.hlines(i, 0, 0.099, colors=RULE)
            ax.hlines(i, 0.51, 0.975, colors=RULE)
            ax.text(0.117, i, f"Quoted gap   {money(ASK - BID)}  /  {pct(spread_pct(BID, ASK))}",
                    va="center", weight="bold", size=10.5, color=SUB)
            continue
        is_ask = i < len(ASKS)
        bright, dim = (AMBER, ASK_DIM) if is_ask else (BLUE, BID_DIM)
        used = dict(buy.fills if is_ask else sell.fills).get(row.price, 0)
        ax.text(0, i, money(row.price), color=bright, size=11, weight="bold", va="center")
        for size, color in ((row.shares, dim), (used, bright)):
            ax.barh(i, 0.332 * size / scale, height=0.56, left=0.117, color=color)
        ax.text(0.48, i, f"{used} / {row.shares}", va="center", color=INK, size=10.6)
        ax.text(0.665, i, row.source, va="center", color=SUB, size=10.3)

    # Align the summary with the ask and bid sections, without hiding any level.
    for y, result, color, label, detail in (
        (0.734, buy, AMBER, "BUY AT THE ASKS", f"{money(costs.buy_extra)} above the best ask"),
        (0.411, sell, BLUE, "SELL INTO THE BIDS", f"{money(costs.sell_shortfall)} below the best bid"),
    ):
        fig.text(0.687, y, label, color=color, weight="bold", size=10.5)
        fig.text(0.687, y - 0.080, money(result.cash), color=INK, size=22, weight="bold")
        fig.text(0.687, y - 0.134, f"${result.average:.2f} per share on average", color=INK, size=11.3)
        fig.text(0.687, y - 0.187, detail, color=SUB, size=10.8)
    save(fig, out, "03_real_sweep")


def chart_costs(out):
    """Price every complete size through ORDER and stack incremental costs in USD."""
    rows = [Costs(0, 0, 0)]
    for qty in range(1, ORDER + 1):
        rows.append(breakdown(sweep("buy", qty), sweep("sell", qty)))
    last = rows[-1]
    fig = frame(
        f"Where the {money(last.total)} round trip comes from",
        "Clearfield  ·  A simulated purchase and immediate sale at each size, holding the same quotes fixed.",
        f"IBKR  ·  {DATE}  ·  Reconstructed quotes may overlap or differ in age. Excludes fees, FX and any change in the book.",
    )
    ax = axes(fig, [0.088, 0.21, 0.565, 0.557])
    colors = (TEAL, AMBER, BLUE)
    # The spread applies to every share. Extra costs begin only when the size
    # at the best price on that side runs out. Each layer is a dollar amount.
    x = list(range(ORDER + 1))
    layers = [[r[k] / 100 for r in rows] for k in range(3)]
    ax.stackplot(x, *layers, colors=colors, linewidth=0)
    ax.plot(x, [r.total / 100 for r in rows], color=INK, lw=1.6)
    ax.set(xlim=(0, ORDER), ylim=(0, last.total / 100 * 1.07))
    ax.yaxis.set_major_formatter(lambda y, pos: f"${y:,.0f}")
    ax.grid(axis="y", color=GRID)
    ax.set_xlabel("Shares bought and sold", color=SUB, labelpad=9, size=10.8)
    # Mark the first share that needs the final bid, not the entire position.
    boundary = sum(level.shares for level in BIDS[:-1])
    if 0 < boundary < ORDER:
        ax.axvline(boundary, color=INK, alpha=0.85, linestyle=(0, (3, 3)), lw=1.2)
        ax.scatter(boundary, rows[boundary].total / 100, color=INK, s=40, zorder=4)
        ax.text(boundary - ORDER * 0.033, last.total / 100 * 0.91,
                f"Share {boundary + 1} sells at {money(BIDS[-1].price)}\n"
                f"in this simulation", ha="right", va="top", size=11, color=INK)
    fig.text(0.708, 0.729, f"AT {ORDER:,} SHARES", color=SUB, size=10.4, weight="bold")
    for i, (label, amount, color) in enumerate(zip(
            ("Spread", "Above best ask", "Below best bid"), last, colors, strict=True)):
        y = 0.637 - i * 0.085
        fig.text(0.707, y, label, color=color, size=11.3, weight="bold")
        fig.text(0.959, y, money(amount), ha="right", color=INK, size=12, weight="bold")
    fig.text(0.707, 0.342, "Total", color=INK, weight="bold", size=13.5)
    fig.text(0.959, 0.342, money(last.total), color=INK, weight="bold", ha="right", size=14)
    buy = sweep("buy", ORDER)
    fig.text(0.707, 0.261, f"{last.total / buy.cash:.2%} of the purchase cost",
             color=SUB, size=11)
    save(fig, out, "04_round_trip_cost")


def charts(out):
    """Pin style inside a context so a user's matplotlibrc cannot change the size."""
    try:
        import matplotlib as mpl
        from PIL import features
    except ImportError as exc:
        raise SystemExit('Install charts with: python3 -m pip install "matplotlib>=3.7" "Pillow>=10"') from exc
    if not features.check("webp"):
        raise SystemExit("Pillow needs WebP support to export the blog images.")
    out.mkdir(parents=True, exist_ok=True)
    # Dollar signs are literal currencies. Disable math parsing in chart labels.
    with mpl.rc_context({"text.parse_math": False, "text.usetex": False,
                         "font.family": "DejaVu Sans", "savefig.bbox": None,
                         "figure.autolayout": False, "figure.constrained_layout.use": False}):
        for draw in (chart_ladder, chart_time, chart_sweep, chart_costs):
            draw(out)


# 5. CLI input validation. Reject impossible quantities or sub-cent prices
#    before doing any work, including where a limit would produce no match.
def positive_quantity(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use a positive whole share count.") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("Use a positive whole share count.")
    return number


def price_cents(value):
    """Parse a dollar limit exactly, without silently rounding a fraction of a cent."""
    # Treat a limit as ordinary dollar text (for example 27, 27.5, or 27.50).
    if not re.fullmatch(r"(?:[0-9]+(?:[.][0-9]{0,2})?|[.][0-9]{1,2})", value):
        raise argparse.ArgumentTypeError("Use a dollar price in whole cents, e.g. 27.68.")
    dollars, _, fraction = value.partition(".")
    cents = int(dollars or "0") * 100 + int(fraction.ljust(2, "0"))
    if cents <= 0:
        raise argparse.ArgumentTypeError("The limit price must be positive.")
    return cents


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reproduce the CodeZero2Hero liquidity examples.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("numbers", help="Print calculations only. No chart packages needed.")
    render = commands.add_parser("charts", help="Export four PNG and WebP chart pairs.")
    render.add_argument("--out", type=Path, default=OUT, help="Destination directory")
    walk = commands.add_parser("sweep", help="Simulate two independent Clearfield orders.")
    walk.add_argument("shares", type=positive_quantity)
    walk.add_argument("--buy-limit", type=price_cents, metavar="USD", help="Maximum purchase price")
    walk.add_argument("--sell-limit", type=price_cents, metavar="USD", help="Minimum sale price")
    args = parser.parse_args(argv)
    validate()
    if args.command == "sweep":
        print_sweep(args.shares, args.buy_limit, args.sell_limit)
        return
    if args.command in (None, "numbers"):
        print_numbers()
    if args.command in (None, "charts"):
        charts(getattr(args, "out", OUT))


if __name__ == "__main__":
    main()
