"""
    python3 -m pip install matplotlib pillow
    python3 how_companies_make_money_charts_v3.py            # seven charts, each in PNG and WebP
    python3 how_companies_make_money_charts_v3.py --check    # numbers only, no installs needed
    python3 how_companies_make_money_charts_v3.py --out DIR

The company figures are transcribed from SEC filings. The shoe example is invented.
The separate photographic cover is supplied with the article and is never overwritten.
The accession numbers are in SOURCES, so each one can be looked up. Nothing is
downloaded when the script runs. Amounts are millions of US dollars unless a
comment says otherwise. Ryanair reports in euros and stays in euros.
Have fun!
"""

from __future__ import annotations

import argparse
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "charts"

SOURCES = {
    "McDonald's": "10-K 2025, 0000063908-26-000035",
    "Costco": "10-K FY2026 (30 Aug 2026), 0000909832-26-000093. Older years: FY2020, FY2023 and FY2024 10-Ks",
    "Visa": "10-K FY2026 (30 Sep 2026), 0001403161-26-000134",
    "Uber": "10-K 2025, 0001543151-26-000015",
    "Booking": "10-K 2025, 0001075531-26-000009",
    "Airbnb": "10-K 2025, 0001559720-26-000004",
    "Ryanair": "20-F FY2026 (31 Mar 2026), 0001104659-26-076131",
    "Delta": "10-K 2025, 0000027904-26-000013",
    "HP": "10-K FY2026 (31 Oct 2026), 0000047217-26-000057",
    "Amazon": "10-K 2025, 0001018724-26-000004",
    "Apple": "10-K FY2026 (26 Sep 2026), 0000320193-26-000026",
    "Alphabet": "10-K 2025, 0001652044-26-000018. Third quarter of 2026: 10-Q, 0001652044-26-000084",
    "Meta": "10-K 2025, 0001628280-26-003942",
    "Netflix": "10-K 2025, 0001065280-26-000034",
    "Spotify": "20-F 2025, 0001628280-26-006874",
    "JPMorgan": "10-K 2025, 0001628280-26-008131",
}

# McDonald's 2025. Franchised sales belong to the franchisees and are not revenue.
MCD = dict(rents=10_442, own=9_690, royalties=6_018, initial=88, other=647, revenue=26_885,
           operating=12_393, franchised_sales=129_675, minimum_rent_2026=3_045)

# What customers spent, what the company booked as revenue, and operating profit.
# Costco's base is its own revenue, because the whole basket is Costco's sale.
# Visa's payments volume covers the twelve months to 30 June 2026. The 10-K uses
# that window because service revenue follows the previous quarter's volume.
SPENT = [
    ("Costco", 303_154, 303_154, 11_685),
    ("Uber", 193_454, 52_017, 5_565),
    ("McDonald’s", MCD["franchised_sales"] + MCD["own"], MCD["revenue"], MCD["operating"]),
    ("Booking Holdings", 186_107, 26_917, 8_825),
    ("Airbnb", 91_273, 12_241, 2_544),
    ("Visa", 15_338_000, 45_903, 28_110),
]

# Ryanair, euros per booked passenger, year to 31 March 2026.
RYA = dict(fare=50.66, extras=23.94, total=74.60, cost=63.21)
DELTA = dict(amex=8_200, operating=5_822)

# Costco: fiscal year -> (membership fees, operating income)
COSTCO = {2016: (2_646, 3_672), 2017: (2_853, 4_111), 2018: (3_142, 4_480), 2019: (3_352, 4_737),
          2020: (3_541, 5_435), 2021: (3_877, 6_708), 2022: (4_224, 7_793), 2023: (4_580, 8_114),
          2024: (4_828, 9_285), 2025: (5_323, 10_383), 2026: (5_907, 11_685)}
COSTCO_2026 = dict(sales=297_247, goods=264_279, sga=27_190, fees=5_907, operating=11_685)

# One business inside a bigger one: (label, detail, its sales, all sales, its profit, all profit).
# The profit measure is whatever the company publishes, so rows aren't comparable
# with each other. HP's segment earnings leave out stock pay and restructuring.
PARTS = [
    ("HP", "Printing, fiscal 2026", 16_546, 60_529, 3_078, 4_899),
    ("Amazon", "AWS, 2025", 128_725, 716_924, 45_606, 79_975),
    ("Apple", "Services, fiscal 2026", 123_301, 478_834, 93_943, 233_602),
    ("Alphabet", "Google Cloud, 2025", 58_705, 402_836, 13_910, 129_039),
]
# Google Cloud in the three months to 30 September 2026. Quoted in the text, not in the chart.
CLOUD_Q3 = dict(sales=30_709, all_sales=127_577, profit=11_121, all_profit=40_576)
AMAZON = dict(online=269_287, sellers=172_162, revenue=716_924)
HP = dict(supplies=10_806, printing=16_546, pcs=43_982, pc_profit=1_927)

META = dict(ads=196_175, revenue=200_966, per_person=(12.36, 13.65, 14.46, 16.56))
NETFLIX = dict(revenue=45_183.036, operating=13_326.603)
SPOTIFY = dict(revenue=17_186, operating=2_198, premium=15_350, premium_cost=10_184)  # euros
JPM = dict(net_interest=95_443, revenue=182_447, loan_rate=6.72, deposit_rate=2.37)


# The shop controls the shoes before sale. The marketplace only arranges a sale.
# Dollar amounts here refer to one order, unlike the company totals above.
SHOES = dict(price=100, wholesale=80, commission=20)


def per_hundred(volume, amount):
    """Scale a company total to $100 of its own reference volume."""
    if volume <= 0:
        raise ValueError("Reference volume must be positive")
    return 100 * amount / volume


def validate():
    """Catch transcription errors before exporting. These checks also run under python -O."""
    c = COSTCO_2026
    tests = {
        "McDonald's revenue": sum(MCD[k] for k in ("rents", "own", "royalties", "initial", "other")) == MCD["revenue"],
        "Ryanair per-passenger revenue": round(RYA["fare"] + RYA["extras"], 2) == RYA["total"],
        "Costco income": c["sales"] - c["goods"] - c["sga"] + c["fees"] == c["operating"],
        "Costco series": COSTCO[2026] == (c["fees"], c["operating"]),
        "Costco reference volume": SPENT[0][1:] == (c["sales"] + c["fees"],) * 2 + (c["operating"],),
        "shoe illustration": SHOES["price"] - SHOES["wholesale"] == SHOES["commission"],
        "chart bounds": all(0 <= p <= r <= v and v > 0 for _, v, r, p in SPENT),
        "Costco bars": all(0 < fees <= profit for fees, profit in COSTCO.values()),
    }
    for label, valid in tests.items():
        if not valid:
            raise ValueError(f"Check inputs for {label}")


def check() -> None:
    """Run offline checks and print the ratios behind the article."""
    validate()
    c = COSTCO_2026
    print("Shoe example: retail gross profit and platform fee", SHOES["commission"])
    print("McDonald's")
    print(f"  rents minus sales in its own restaurants: ${MCD['rents'] - MCD['own']:,}m")
    print(f"  2026 minimum rents / 2025 rents: {MCD['minimum_rent_2026'] / MCD['rents']:.1%}")
    print("Per $100 of reference volume")
    for name, spent, revenue, profit in SPENT:
        print(f"  {name:20} revenue ${per_hundred(spent, revenue):6.2f}   operating profit ${per_hundred(spent, profit):5.2f}")
    print(f"Ryanair: fare minus cost {RYA['fare'] - RYA['cost']:+.2f}, profit {RYA['total'] - RYA['cost']:.2f}")
    print(f"Costco 2026: income less fees {c['operating'] - c['fees']:,}m, fees {c['fees']:,}m")
    for year, (fees, profit) in COSTCO.items():
        print(f"  {year}: fees = {fees / profit:.1%} of operating income, rest ${profit - fees:,}m")
    print(f"  fees x{COSTCO[2026][0] / COSTCO[2016][0]:.2f}, rest x"
          f"{(COSTCO[2026][1] - COSTCO[2026][0]) / (COSTCO[2016][1] - COSTCO[2016][0]):.2f}")
    for company, part, s, sales, p, profit in PARTS:
        print(f"{company} {part}: {s / sales:.1%} of sales, {p / profit:.1%} of profit")
    g, a = CLOUD_Q3, AMAZON
    print(f"Google Cloud, Q3 2026: {g['sales'] / g['all_sales']:.1%} of sales, {g['profit'] / g['all_profit']:.1%} of profit")
    print(f"Amazon: online stores {a['online'] / a['revenue']:.1%} of sales, {(a['online'] + a['sellers']) / a['revenue']:.1%} with seller services")
    print(f"HP supplies: {HP['supplies'] / HP['printing']:.1%} of printing revenue")
    print(f"Costco gross margin {1 - c['goods'] / c['sales']:.2%}, operating margin {c['operating'] / (c['sales'] + c['fees']):.2%}")
    print(f"Visa operating margin {SPENT[-1][3] / SPENT[-1][2]:.1%}")
    print(f"Meta: ads {META['ads'] / META['revenue']:.1%}, per daily person ${sum(META['per_person']):.2f}")
    print(f"Netflix {NETFLIX['operating'] / NETFLIX['revenue']:.1%}, Spotify {SPOTIFY['operating'] / SPOTIFY['revenue']:.1%}, "
          f"Spotify Premium costs {SPOTIFY['premium_cost'] / SPOTIFY['premium']:.1%}")
    print(f"JPMorgan net interest income: {JPM['net_interest'] / JPM['revenue']:.1%} of revenue, "
          f"loans earn {JPM['loan_rate']}%, deposits cost {JPM['deposit_rate']}%")


# Dark canvas, because the blog page is white. Same look as the expense-ratio post.
PAPER, DARK, INK, SOFT, RULE = "#0B1428", "#0E1930", "#F4F7FB", "#A9B7CB", "#2C3954"
BLUE, ROSE, GOLD, SLATE = "#5CB3FF", "#FF7D8E", "#FFB454", "#33456A"


def fonts():
    """Choose a readable installed font. Keep currency signs literal."""
    from matplotlib import font_manager, rcParams
    known = {f.name for f in font_manager.fontManager.ttflist}
    rcParams["font.family"] = next((f for f in ("Inter", "Helvetica Neue", "Arial") if f in known), "DejaVu Sans")
    rcParams["text.parse_math"] = False  # otherwise two dollar signs turn into a formula


def backdrop(w=1200, h=600, bar=True):
    """Navy gradient with a soft light in two corners. Returns an RGB array."""
    import numpy as np
    from matplotlib.colors import to_rgb
    yy, xx = np.mgrid[0:1:h * 1j, 0:1:w * 1j]
    mix = (0.6 * yy + 0.4 * xx)[..., None]
    canvas = (1 - mix) * np.array([9, 16, 34]) / 255 + mix * np.array([22, 34, 60]) / 255
    for color, cx, cy, power in ((BLUE, 0.97, 0.0, 0.17), (GOLD, 0.0, 1.0, 0.12)):
        glow = power * np.exp(-(((xx - cx) / 0.30) ** 2 + ((yy - cy) / 0.55) ** 2))[..., None]
        canvas = canvas * (1 - glow) + np.array(to_rgb(color)) * glow
    if bar:
        n = max(1, round(5 * h / 600))
        ramp = xx[:n, :, None]
        canvas[:n] = (1 - ramp) * np.array(to_rgb(BLUE)) + ramp * np.array(to_rgb(GOLD))
    return canvas


def frame(title, subtitle, note):
    """A 1200 x 600 figure whose data coordinates are pixels, origin at top left."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    fonts()
    fig = Figure(figsize=(12, 6), dpi=100, facecolor=PAPER)
    FigureCanvasAgg(fig)
    fig.figimage(backdrop(), zorder=-10, origin="upper")
    ax = fig.add_axes([0, 0, 1, 1], facecolor="none")
    ax.set(xlim=(0, 1200), ylim=(600, 0))
    ax.axis("off")
    ax.text(48, 62, title, size=22, weight="bold", color=INK, va="center")
    ax.text(48, 101, subtitle, size=12.5, color=SOFT, va="center")
    ax.plot([48, 1152], [549, 549], color=RULE, lw=1)
    ax.text(48, 574, note, size=9.6, color=SOFT, va="center")
    ax.text(1152, 574, "codezero2hero.com", size=10.5, ha="right", weight="bold", color=INK, va="center")
    return fig, ax


def box(ax, x, y, w, h, color, radius=6, edge="none", lw=1.0, alpha=1.0, z=2):
    """Draw in pixel coordinates, limiting corner radii for narrow bars."""
    from matplotlib.patches import FancyBboxPatch
    radius = min(radius, w / 2, h / 2)
    ax.add_patch(FancyBboxPatch((x + radius, y + radius), w - 2 * radius, h - 2 * radius,
                                boxstyle=f"round,pad={radius},rounding_size={radius}",
                                fc=color, ec=edge, lw=lw, alpha=alpha, zorder=z))


def save(fig, folder: Path, stem: str) -> None:
    """Use the same canvas for web delivery and the lossless archive."""
    fig.savefig(folder / f"{stem}.png", dpi=100)
    fig.savefig(folder / f"{stem}.webp", dpi=100, pil_kwargs={"quality": 94, "method": 6})
    fig.clear()
    print("Saved", stem)


def glyph(ax, name, cx, cy, ink) -> None:
    """Pictograms for the McDonald's tiles, about 100 px wide."""
    from matplotlib.patches import Polygon, Wedge
    style = dict(fc=ink, ec="none", alpha=.24, zorder=3)
    if name == "Rent":
        ax.add_patch(Polygon([(cx - 56, cy - 6), (cx, cy - 54), (cx + 56, cy - 6)], **style))
        for x, y, w, h in ((-42, 0, 28, 44), (-14, 0, 28, 14), (14, 0, 28, 44)):
            ax.add_patch(Polygon([(cx + x, cy + y), (cx + x + w, cy + y), (cx + x + w, cy + y + h), (cx + x, cy + y + h)], **style))
    elif name == "Food":
        import numpy as np
        t = np.linspace(np.pi, 2 * np.pi, 60)
        ax.add_patch(Polygon(np.c_[cx + 52 * np.cos(t), cy - 10 + 40 * np.sin(t)], **style))
        for y, h, half in ((-3, 9, 56), (13, 14, 50)):
            box(ax, cx - half, cy + y, 2 * half, h, ink, 5, alpha=.24, z=3)
        box(ax, cx - 52, cy + 34, 104, 17, ink, 8, alpha=.24, z=3)
    else:
        ax.add_patch(Wedge((cx, cy), 50, 0, 360, width=9, **style))
        ax.text(cx, cy, "R", size=38, weight="bold", color=ink, alpha=.24, ha="center", va="center", zorder=3)


def rent_chart(folder: Path) -> None:
    """Allocate width in proportion to reported revenue, excluding tile gaps."""
    fig, ax = frame("McDonald’s took in more from rent than from its own food sales",
                    "Where the $26.9 billion of revenue came from in 2025. Width shows the amount.",
                    "McDonald’s 2025 Form 10-K. Food sold by franchisees ($129.7bn) is their revenue, not McDonald’s.")
    small = MCD["initial"] + MCD["other"]
    parts = [(MCD["rents"], "Rent", "paid by franchisees", GOLD, DARK),
             (MCD["own"], "Food", "sold in the restaurants\nMcDonald’s runs itself", BLUE, DARK),
             (MCD["royalties"], "Royalties", "for the name\nand the system", SLATE, INK),
             (small, "", "", "#50628A", INK)]
    x, gap = 48, 4
    usable = 1104 - gap * (len(parts) - 1)
    for amount, head, detail, color, ink in parts:
        w = usable * amount / MCD["revenue"]
        box(ax, x, 150, w, 330, color, 8)
        if head:
            glyph(ax, head, x + w - 78, 414, ink)
            ax.text(x + 24, 200, f"${amount / 1000:.1f}bn", size=30, weight="bold", color=ink, va="center")
            ax.text(x + 24, 246, head, size=16, weight="bold", color=ink, va="center")
            ax.text(x + 24, 268, detail, size=12.5, color=ink, va="top", linespacing=1.45)
        x += w + gap
    ax.text(1152, 510, f"Technology and brand fees, initial fees: ${small / 1000:.1f}bn", size=12, color=SOFT, ha="right", va="center")
    save(fig, folder, "01_mcdonalds_rent")


def shoe_chart(folder: Path) -> None:
    """Three bars on one $100 scale, so the two $20 pieces line up."""
    fig, ax = frame("One pair of shoes, two ways to record the sale",
                    "I pay $100 and the brand gets $80 either way. Only the retailer buys the shoes first.",
                    "Illustration only. Both businesses still have bills to pay, including wages and payment processing.")
    price, cost, fee = (SHOES[k] for k in ("price", "wholesale", "commission"))
    x0, full, gap = 250, 902, 4
    cut = x0 + full * cost / price  # where the brand's share ends
    ax.plot([48, 1152], [346, 346], color=RULE, lw=1)
    for y, role, detail in ((225, "Retailer", "buys the shoes,\nthen sells them"),
                            (411, "Marketplace", "arranges\nsomebody else’s sale")):
        ax.text(48, y - 22, role, size=17, weight="bold", color=INK, va="center")
        ax.text(48, y - 2, detail, size=12, color=SOFT, va="top", linespacing=1.45)

    def bar(x, y, w, color, amount, label, ink, dashed=False):
        box(ax, x, y, w, 76, "none" if dashed else color, 8)
        if dashed:  # outlined, because this money never enters the marketplace's revenue
            from matplotlib.patches import FancyBboxPatch
            ax.add_patch(FancyBboxPatch((x + 9, y + 9), w - 18, 58, boxstyle="round,pad=8,rounding_size=8",
                                        fc="none", ec=SOFT, lw=1.4, ls=(0, (4, 3)), zorder=3))
        ax.text(x + 22, y + 28, amount, size=20, weight="bold", color=ink, va="center", zorder=5)
        ax.text(x + 22, y + 55, label, size=12, color=ink, va="center", zorder=5)

    bar(x0, 146, full, BLUE, f"${price}", "revenue", DARK)
    bar(x0, 238, cut - x0 - gap, SLATE, f"${cost}", "cost of the shoes, paid to the brand", INK)
    bar(cut, 238, x0 + full - cut, GOLD, f"${price - cost}", "gross profit", DARK)
    bar(x0, 378, cut - x0 - gap, SLATE, f"${price - fee}", "passed on to the brand, never counted as revenue", INK, dashed=True)
    bar(cut, 378, x0 + full - cut, BLUE, f"${fee}", "revenue", DARK)
    ax.text(1152, 490, "The same $20. One is what’s left of the sale, the other is all the marketplace counts.",
            size=12.5, color=SOFT, ha="right", va="center")
    save(fig, folder, "07_shoe_sale")


def hundred_chart(folder: Path) -> None:
    """Overlay profit on revenue using the same denominator for both."""
    fig, ax = frame("Revenue and operating profit per $100 of activity",
                    "Annual ratios. Each company uses a different base, so these figures can’t tell you the fee on one purchase.",
                    "Bases: Costco revenue, platform bookings, McDonald’s system sales and Visa payments volume (to June 2026).")
    x0, full = 250, 600
    for color, label, x in ((GOLD, "Operating profit", 250), (BLUE, "Costs", 408), (SLATE, "Outside revenue", 492)):
        box(ax, x, 135, 14, 14, color, 3)
        ax.text(x + 22, 142, label, size=11.5, color=INK, va="center")
    ax.text(985, 142, "Revenue", size=11.5, color=SOFT, ha="right", va="center")
    ax.text(1152, 142, "Operating profit", size=11.5, color=SOFT, ha="right", va="center")
    for i, (name, spent, revenue, profit) in enumerate(SPENT):
        y, r, p = 172 + 61 * i, per_hundred(spent, revenue), per_hundred(spent, profit)
        ax.text(48, y + 19, name, size=14, weight="bold", color=INK, va="center")
        box(ax, x0, y, full, 38, SLATE, 5, alpha=.75)
        box(ax, x0, y, full * r / 100, 38, BLUE, 5, z=3)
        box(ax, x0, y, full * p / 100, 38, GOLD, 5, z=4)
        ax.text(985, y + 19, f"${r:.2f}", size=16, color=INK, ha="right", va="center")
        ax.text(1152, y + 19, f"${p:.2f}", size=19, weight="bold", color=INK, ha="right", va="center")
    save(fig, folder, "02_hundred_dollars")


def ryanair_chart(folder: Path) -> None:
    """Align both bars to show the gap between fare and total cost."""
    fig, ax = frame("Ryanair’s average fare doesn’t cover the average cost",
                    "Euros per booked passenger, year to 31 March 2026",
                    "Ryanair 2026 Form 20-F. The fare includes baggage fares. Excess baggage charges count as extras.")
    x0, scale = 48, 1104 / RYA["total"]
    fare, cost = RYA["fare"] * scale, RYA["cost"] * scale
    ax.text(x0, 162, "What the passenger pays", size=13.5, color=SOFT, va="center")
    box(ax, x0, 184, fare - 2, 108, BLUE, 8)
    box(ax, x0 + fare + 2, 184, 1104 - fare - 2, 108, GOLD, 8)
    ax.text(x0 + 24, 224, f"€{RYA['fare']:.2f}", size=27, weight="bold", color=DARK, va="center")
    ax.text(x0 + 24, 263, "Fare", size=13.5, color=DARK, va="center")
    ax.text(x0 + fare + 26, 224, f"€{RYA['extras']:.2f}", size=27, weight="bold", color=DARK, va="center")
    ax.text(x0 + fare + 26, 263, "Priority boarding, seats, car hire", size=12, color=DARK, va="center")
    ax.text(x0, 356, "Where it goes", size=13.5, color=SOFT, va="center")
    box(ax, x0, 378, cost - 2, 108, SLATE, 8)
    box(ax, x0 + cost + 2, 378, 1104 - cost - 2, 108, INK, 8)
    ax.text(x0 + 24, 418, f"€{RYA['cost']:.2f}", size=27, weight="bold", color=INK, va="center")
    ax.text(x0 + 24, 457, "Fuel, crew, airports, aircraft and everything else", size=13.5, color=INK, va="center")
    ax.text(x0 + cost + 22, 418, f"€{RYA['total'] - RYA['cost']:.2f}", size=22, weight="bold", color=DARK, va="center")
    ax.text(x0 + cost + 22, 457, "Operating profit", size=12, color=DARK, va="center")
    # The stretch between the end of the fare and the end of the costs.
    ax.plot([x0 + fare, x0 + fare], [296, 376], color=INK, lw=1.4, ls=(0, (3, 3)))
    ax.plot([x0 + cost, x0 + cost], [330, 376], color=INK, lw=1.4, ls=(0, (3, 3)))
    ax.annotate("", (x0 + cost, 336), (x0 + fare, 336), arrowprops=dict(arrowstyle="<->", color=INK, lw=1.4, shrinkA=0, shrinkB=0))
    ax.text(x0 + (fare + cost) / 2, 316, f"€{RYA['cost'] - RYA['fare']:.2f} short", size=12.5, weight="bold", color=INK, ha="center", va="center")
    save(fig, folder, "03_ryanair_passenger")


def costco_chart(folder: Path) -> None:
    """Use the residual only as arithmetic, never as a segment profit."""
    fig, ax = frame("Costco’s fees went from 72% to 51% of operating income",
                    "Each bar shows operating income in $ billions. Gold shows the size of membership revenue for comparison.",
                    "Costco Forms 10-K. Fees are revenue. Costco does not disclose separate membership profits.")
    for color, label, x in ((GOLD, "Membership fees", 48), (BLUE, "Operating income less fees", 218)):
        box(ax, x, 135, 14, 14, color, 3)
        ax.text(x + 22, 142, label, size=11.5, color=INK, va="center")
    base, scale, step, w = 478, 24.6, 94, 58
    x0 = 101
    ax.plot([48, 1152], [base + 1, base + 1], color=SOFT, lw=1.2)
    for i, (year, (fees, profit)) in enumerate(COSTCO.items()):
        x, f, r = x0 + step * i, fees / 1000 * scale, (profit - fees) / 1000 * scale
        box(ax, x, base - f, w, f, GOLD, 4)
        box(ax, x, base - f - r - 2, w, r, BLUE, 4)
        ax.text(x + w / 2, base - f - r - 20, f"{fees / profit:.0%}", size=13, weight="bold", color=INK, ha="center", va="center")
        ax.text(x + w / 2, base + 22, str(year), size=11.5, color=SOFT, ha="center", va="center")
        if year in (2016, 2026):
            ax.text(x + w / 2, base - f / 2, f"${fees / 1000:.1f}", size=12.5, weight="bold", color=DARK, ha="center", va="center", zorder=5)
            ax.text(x + w / 2, base - f - 2 - r / 2, f"${(profit - fees) / 1000:.1f}", size=12.5, weight="bold", color=DARK, ha="center", va="center", zorder=5)
    ax.text(48, 526, "Percentages show membership fees as a share of operating income.", size=11.5, color=SOFT, va="center")
    save(fig, folder, "04_costco_split")


def parts_chart(folder: Path) -> None:
    """Compare two shares within each row. Profit definitions differ across rows."""
    fig, ax = frame("Where sales and profit differ",
                    "One business inside each company, as a share of total sales and of total profit",
                    "Forms 10-K. Profit means segment earnings at HP, operating income at Amazon and Alphabet, gross margin at Apple.")
    x = lambda share: 330 + 1040 * share
    for color, label, px in ((BLUE, "Share of sales", 330), (GOLD, "Share of profit", 480)):
        ax.scatter(px + 7, 142, s=95, color=color, zorder=4)
        ax.text(px + 24, 142, label, size=11.5, color=INK, va="center")
    for share in (0, .2, .4, .6):
        ax.plot([x(share)] * 2, [172, 498], color=RULE, lw=1)
        ax.text(x(share), 520, f"{share:.0%}", size=11.5, color=SOFT, ha="center", va="center")
    for i, (company, part, s, sales, p, profit) in enumerate(PARTS):
        y, a, b = 212 + 82 * i, s / sales, p / profit
        ax.text(48, y - 11, company, size=15.5, weight="bold", color=INK, va="center")
        ax.text(48, y + 14, part, size=12.5, color=SOFT, va="center")
        ax.plot([x(a), x(b)], [y, y], color=INK, lw=5, alpha=.28, zorder=2, solid_capstyle="round")
        for share, color, side in ((a, BLUE, -1 if a < b else 1), (b, GOLD, 1 if b > a else -1)):
            ax.scatter(x(share), y, s=620, color=color, alpha=.17, lw=0, zorder=3)
            ax.scatter(x(share), y, s=190, color=color, edgecolor=DARK, lw=1.8, zorder=4)
            ax.text(x(share) + side * 24, y, f"{share:.0%}", size=15, weight="bold", color=INK,
                    ha="left" if side > 0 else "right", va="center", zorder=5)
    save(fig, folder, "05_sales_vs_profit")


def map_chart(folder: Path) -> None:
    """A missing label sends the reader to the next question."""
    fig, ax = frame("What do I call this business?",
                    "Pick one source of revenue. Follow the blue arrows until you reach a gold label, then try another source.",
                    "Common patterns only. For a service such as a haircut, the customer simply pays per visit.")
    columns = [
        ("1", "Who pays the company?", [
            ("Advertisers", "Sells attention", "Meta, Google"),
            ("Borrowers", "Earns on money", "JPMorgan"),
            ("Customers", None, None)]),
        ("2", "Whose sale is it?", [
            ("Somebody else’s", "Transaction fee", "Airbnb, Booking"),
            ("Its own sale", None, None)]),
        ("3", "What did the money buy?", [
            ("Goods it made or bought in", "Sells at a markup", "Costco, iPhone"),
            ("A refill or replacement cartridge", "Sells the refills", "HP ink"),
            ("Ongoing access for a regular fee", "Subscription", "Netflix, Spotify"),
            ("Use of space or equipment", "Rents it out", "McDonald’s, AWS")])]
    w, gap, top, cell = 344, 36, 192, 82
    for c, (number, question, answers) in enumerate(columns):
        x = 48 + c * (w + gap)
        ax.scatter(x + 15, 155, s=520, color=BLUE, zorder=3)
        ax.text(x + 15, 155.5, number, size=13, weight="bold", color=DARK, ha="center", va="center", zorder=4)
        ax.text(x + 40, 155, question, size=14.5, weight="bold", color=INK, va="center")
        for i, (answer, label, who) in enumerate(answers):
            y = top + i * (cell + 6)
            last = label is None
            box(ax, x, y, w, cell, "#1A2948", 8, edge=BLUE if last else "#2F4166", lw=1.6 if last else 1)
            if last:
                ax.text(x + 18, y + cell / 2, answer, size=13.5, weight="bold", color=INK, va="center")
                ax.text(x + w - 18, y + cell / 2, f"go to {c + 2}", size=12.5, color=SOFT, ha="right", va="center")
                continue
            ax.text(x + 18, y + 21, answer, size=12, color=SOFT, va="center")
            box(ax, x + 16, y + 39, 156, 29, GOLD, 6, z=3)
            ax.text(x + 94, y + 53.5, label, size=11.5, weight="bold", color=DARK, ha="center", va="center", zorder=4)
            ax.text(x + 186, y + 53.5, who, size=11, color=INK, va="center")
        if c < 2:  # arrow from the "go to" cell to the next question
            y = top + (len(answers) - 1) * (cell + 6) + cell / 2
            ax.annotate("", (x + w + gap - 4, y), (x + w + 3, y),
                        arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2.2, mutation_scale=16, shrinkA=0, shrinkB=0))
    save(fig, folder, "06_three_questions")


def main() -> None:
    """Delay plotting imports so --check works with the standard library alone."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="print the arithmetic without drawing anything")
    parser.add_argument("--out", type=Path, default=OUTPUT, help="where to save the images")
    args = parser.parse_args()
    check()
    if args.check:
        return
    args.out.mkdir(parents=True, exist_ok=True)
    for draw in (rent_chart, shoe_chart, hundred_chart, ryanair_chart, costco_chart, parts_chart, map_chart):
        draw(args.out)


if __name__ == "__main__":
    main()
