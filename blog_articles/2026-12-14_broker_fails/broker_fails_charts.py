"""
Generate four 1200 x 600 PNG and WebP illustrations and print the worked
example used in the article. The historical cases are illustrative milestones,
not a statistical sample. The compensation figures are statutory maximums,
not guarantees of coverage or a prediction of insolvency outcomes.

Install: python -m pip install matplotlib pillow
Run:     python broker_fails_charts.py

Output: ./charts/ beside this script.
Sources and assumptions: see the article's "Behind the scenes" section.
FX rates are the supplied historical inputs, not a live currency quote.
Have fun!
"""

from pathlib import Path
from datetime import date

import matplotlib
matplotlib.use("Agg")  # Headless rendering: works on servers without a GUI.
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter
from PIL import Image

# Shared output settings. Inches multiplied by DPI give exact pixel dimensions.
OUT = Path(__file__).resolve().parent / "charts"
WIDTH, HEIGHT, DPI = 1200, 600, 100
EURUSD, GBPUSD = 1.0969, 1.3097  # Supplied 27 November 2026 rates.
ACCOUNT = 80_000
EU_CAP = 20_000 * EURUSD
COVERAGE = 0.90
SHARES_MISSING = (0, .05, .25, .50, 1)

# Preserve the dark navy, blue and amber style of the original chart series.
BG, PANEL = "#101c30", "#192a42"
BLUE, AMBER, GRAY = "#3D97D6", "#E0A14A", "#78879D"
INK, SECONDARY, MUTED = "#F0F3F8", "#BCC7D6", "#9EACC0"
GRID = "#304159"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.parse_math": False,
                     "text.color": INK, "axes.labelcolor": SECONDARY,
                     "xtick.color": SECONDARY, "ytick.color": SECONDARY})


def canvas(title, subtitle, source, rect=(.07, .16, .86, .59)):
    """Create a common figure, plot region, title and source footer."""
    fig = plt.figure(figsize=(WIDTH / DPI, HEIGHT / DPI), dpi=DPI,
                     facecolor=BG)
    fig.add_artist(Rectangle((0, .992), 1, .008, transform=fig.transFigure,
                             facecolor=AMBER, edgecolor="none"))
    fig.text(.045, .92, title, size=22, weight="bold")
    fig.text(.045, .86, subtitle, size=11, color=SECONDARY)
    fig.text(.045, .045, source, size=8, color=MUTED)
    fig.text(.955, .045, "codezero2hero.com", ha="right", size=9,
             color=SECONDARY, weight="bold")
    ax = fig.add_axes(rect, facecolor=BG)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(length=0)
    return fig, ax


def save(fig, name):
    """Write a PNG and an optimized WebP; close figures to release memory."""
    OUT.mkdir(parents=True, exist_ok=True)
    png = OUT / f"{name}.png"
    fig.savefig(png, dpi=DPI, facecolor=BG)
    plt.close(fig)
    with Image.open(png) as image:
        if image.size != (WIDTH, HEIGHT):
            raise RuntimeError(f"Unexpected image size: {image.size}")
        image.convert("RGB").save(OUT / f"{name}.webp", quality=90, method=6)
    print(f"Saved {name}: {WIDTH} x {HEIGHT} PNG + WebP")


def chart_wall():
    """Diagram of the intended legal separation, not a guarantee of recovery."""
    fig, ax = canvas(
        "Your assets are not normally the broker's assets",
        "Segregation is the first line of defence; compensation is a conditional backup.",
        "Conceptual diagram. Actual custody arrangements and insolvency rules vary.",
        (.045, .14, .91, .65))
    ax.set(xlim=(0, 20), ylim=(0, 5))
    ax.axis("off")

    # Cards share the same geometry; their colours distinguish firm/client assets.
    for left, color, heading in [(0.15, GRAY, "BROKER'S OWN ESTATE"),
                                 (10.85, BLUE, "CLIENT ASSETS")]:
        ax.add_patch(Rectangle((left, 1.15), 9, 3.65, facecolor=PANEL,
                               edgecolor=color, linewidth=1.6))
        ax.add_patch(Rectangle((left, 4.25), 9, .55, facecolor=color))
        ax.text(left + 4.5, 4.52, heading, ha="center", va="center",
                color=BG, weight="bold", size=12)
    ax.text(4.65, 3.6, "Firm cash, proprietary positions", ha="center",
            size=13, weight="bold")
    ax.text(4.65, 2.85, "Available to meet the firm's own liabilities", ha="center",
            size=10, color=SECONDARY)
    ax.text(4.65, 1.65, "Ordinary creditors claim against the estate", ha="center",
            size=10, color=AMBER, weight="bold")
    ax.text(15.35, 3.6, "Securities and eligible client money", ha="center",
            size=13, weight="bold")
    ax.text(15.35, 2.85, "Custody and client-money records identify entitlements",
            ha="center", size=9.5, color=SECONDARY)
    ax.text(15.35, 1.65, "Intended to be returned or transferred", ha="center",
            size=10, color=BLUE, weight="bold")
    # Dashed barrier represents the legal separation rather than a physical vault.
    ax.plot([10, 10], [1.15, 4.8], color=AMBER, lw=2, ls="--")
    ax.text(10, 3, "SEGREGATION", rotation=90, ha="center", va="center",
            color=AMBER, weight="bold", size=10,
            bbox=dict(facecolor=BG, edgecolor="none", pad=3))
    ax.add_patch(Rectangle((.15, .12), 19.7, .72, facecolor=PANEL,
                           edgecolor=AMBER, linestyle="--"))
    ax.text(10, .48, "Residual risks: inaccurate records  |  lending and collateral  |  applicable wind-down costs",
            ha="center", va="center", size=11)
    save(fig, "01_segregation_wall")


def years_between(start, end):
    """Convert elapsed calendar days into approximate decimal years."""
    return (end - start).days / 365.2425


def chart_waits():
    """Show dated recovery milestones, not the wait experienced by all clients."""
    # The dates mark different events. Phoenix is a historical snapshot, not
    # a statement that claims remain outstanding today.
    cases = [
        ("Beaufort Securities", date(2018, 3, 1), date(2019, 1, 28),
         "11 months", "16,100 of 17,500 compensated; most assets returned", BLUE),
        ("MF Global", date(2011, 10, 31), date(2014, 4, 4),
         "2.4 years", "Final distribution began; $6.7bn total returned", BLUE),
        ("Lehman Brothers Inc.", date(2008, 9, 19), date(2013, 6, 7),
         "4.7 years", "Final securities distribution began; most transferred much earlier", BLUE),
        ("Phoenix Kapitaldienst", date(2005, 3, 14), date(2011, 9, 20),
         "6.5 years", "Historical court milestone; compensation still disputed at that date", AMBER),
    ]
    fig, ax = canvas("Recovery can take months or years",
                     "Elapsed time to different recovery milestones, not average client waiting times.",
                     "Sources: SIPC, FSCS, BaFin and LTO (2011). Dates and caveats in article.",
                     (.25, .15, .68, .64))
    ax.set_xlim(0, 8.15)
    ax.set_ylim(-.6, 3.55)
    ax.set_xticks(range(0, 9, 2))
    ax.set_xticklabels([f"{i} yr" if i else "0" for i in range(0, 9, 2)])
    ax.set_yticks([])
    ax.grid(axis="x", color=GRID, linewidth=.7)
    ax.set_axisbelow(True)
    for i, (name, start, end, label, note, color) in enumerate(cases):
        y = len(cases) - 1 - i
        elapsed = years_between(start, end)
        ax.barh(y, elapsed, height=.28, color=color, zorder=3)
        ax.text(-.18, y, name, ha="right", va="center", weight="bold",
                size=11, clip_on=False)
        ax.text(elapsed + .12, y, label, va="center", weight="bold", size=11)
        ax.text(.03, y - .35, note, va="center", color=SECONDARY, size=9)
    save(fig, "02_how_long_customers_waited")


def chart_caps():
    """Compare maximum securities coverage in USD, not total account insurance."""
    # Cash sublimits and payout percentages matter but cannot be represented
    # by the bar length. The EU minimum is a reference, not a separate scheme.
    rows = [
        ("US | SIPC", 500_000, "$500k; cash sublimit $250k"),
        ("UK | FSCS", 85_000 * GBPUSD, "£85k"),
        ("Hungary | BEVA", 100_000 * EURUSD, "€100k; tiered payout"),
        ("France | FGDR", 70_000 * EURUSD, "€70k securities; cash separate"),
        ("Ireland | ICCL", EU_CAP, "€20k; 90% of eligible loss"),
        ("Germany | EdW", EU_CAP, "€20k; 90% of eligible loss"),
        ("Romania | FCI", EU_CAP, "€20k equivalent; 100% of eligible loss"),
        ("EU legal floor", EU_CAP, "€20k; reference only"),
    ]
    fig, ax = canvas("Same type of failure, different safety nets",
                     "Maximum securities compensation for eligible claims; converted to USD for comparison.",
                     f"Sources: SIPC, FSCS, BEVA, FGDR, ICCL, EdW, FCI, EC. FX inputs: EUR/USD {EURUSD}, GBP/USD {GBPUSD} (27 Nov 2026).",
                     (.23, .15, .70, .65))
    ax.set_xlim(0, 610_000)
    ax.set_ylim(-.6, len(rows)-.4)
    ax.set_yticks([])
    ax.set_xticks(range(0, 501_000, 100_000))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"${value/1000:.0f}k"))
    ax.grid(axis="x", color=GRID, linewidth=.7)
    ax.set_axisbelow(True)
    for i, (name, amount, native) in enumerate(rows):
        y = len(rows)-1-i
        color = GRAY if name == "EU legal floor" else (AMBER if amount == EU_CAP else BLUE)
        ax.barh(y, amount, height=.52, color=color, zorder=3)
        ax.text(-9_000, y, name, ha="right", va="center",
                weight="bold", clip_on=False)
        if name.startswith("US"):
            ax.text(250_000, y, native, ha="center", va="center",
                    color=BG, weight="bold")
        else:
            ax.text(amount+8_000, y, f"${amount:,.0f}  |  {native}",
                    va="center", size=9.5)
    save(fig, "03_compensation_caps")


def compensation(missing, cap=EU_CAP, coverage=COVERAGE):
    """Return the hypothetical payout for an eligible shortfall.

    This is the Irish-style formula, not a universal EU compensation rule.
    """
    if missing < 0 or cap < 0 or not 0 <= coverage <= 1:
        raise ValueError("Non-negative amounts and coverage between 0 and 1 required.")
    return min(missing * coverage, cap)


def scenarios(account=ACCOUNT):
    """Single data source for both the chart and the printed worked example."""
    if account <= 0:
        raise ValueError("Account must be positive.")
    for fraction in SHARES_MISSING:
        missing = account * fraction
        returned = account - missing
        paid = compensation(missing)
        residual = missing - paid
        # The components must always reconcile to the original account value.
        assert abs(returned + paid + residual - account) < 1e-8
        yield fraction, returned, missing, paid, residual


def chart_shortfall(account=ACCOUNT):
    """Stack intact assets, hypothetical compensation and the residual shortfall."""
    fig, ax = canvas(
        f"What happens to a ${account:,.0f} ETF portfolio?",
        "Illustrative 90% compensation rule, capped at €20,000; assumes eligible claims.",
        "Model: no market changes, costs or later recoveries. FX input: EUR/USD 1.0969. Not a forecast.",
        (.17, .18, .69, .58))
    ax.set_xlim(0, account)
    ax.set_ylim(-.6, 4.7)
    ax.set_yticks([])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"${value/1000:.0f}k"))
    ax.grid(axis="x", color=GRID, linewidth=.7)
    ax.set_axisbelow(True)
    for i, (fraction, returned, missing, paid, residual) in enumerate(scenarios(account)):
        y = 4-i
        left = 0
        # Each segment is a mutually exclusive part of the same original account.
        for value, color in [(returned, BLUE), (paid, GRAY), (residual, AMBER)]:
            if value:
                ax.barh(y, value, left=left, height=.58, color=color, zorder=3)
                # Labels inside very narrow bars would be unreadable.
                if value >= account * .115:
                    ax.text(left+value/2, y, f"${value:,.0f}", ha="center",
                            va="center", color=BG, weight="bold", size=10)
            left += value
        ax.text(-account*.02, y, f"{fraction:.0%} missing", ha="right",
                va="center", weight="bold", clip_on=False)
        ax.text(account*1.025, y, f"${residual:,.0f} short", va="center",
                color=AMBER if residual else SECONDARY, size=10, clip_on=False)
    # Figure-level legend remains visible without reducing plotting area.
    for x, color, label in [(.18, BLUE, "Assets returned"), (.40, GRAY, "Compensation"),
                             (.61, AMBER, "Residual shortfall")]:
        fig.add_artist(Rectangle((x, .115), .016, .025, transform=fig.transFigure,
                                 facecolor=color, edgecolor="none"))
        fig.text(x+.023, .116, label, color=SECONDARY, size=10)
    save(fig, "04_shortfall_breakdown")


def worked_example(account=ACCOUNT):
    """Print reproducible figures for the article table; round only for display."""
    print(f"Account: ${account:,.0f}; cap: ${EU_CAP:,.0f}")
    print(f"Cap binds above ${EU_CAP / COVERAGE:,.0f} of eligible shortfall.")
    for fraction, returned, missing, paid, residual in scenarios(account):
        print(f"{fraction:>4.0%} missing | returned ${returned:>7,.0f} | "
              f"missing ${missing:>7,.0f} | compensation ${paid:>7,.0f} | "
              f"residual ${residual:>7,.0f}")


def main():
    """Run all exports explicitly; importing this module does not write files."""
    worked_example()
    chart_wall()
    chart_waits()
    chart_caps()
    chart_shortfall()


if __name__ == "__main__":
    main()
