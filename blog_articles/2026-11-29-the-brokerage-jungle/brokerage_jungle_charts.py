"""
Builds the three charts used in the article and prints the modelled fee totals and crossover calculations.

    01_cost_by_order_size      what one US-stock purchase costs, as a % of the order,
                               under five published fee schedules, from $100 to $50,000
    02_three_investors         the yearly bill for three investing habits under the
                               same five schedules (the ranking flips)
    03_broker_gates            the order I check things in (a diagram, no data)

Fee schedules (checked November to December 2026, see the article's sources)
-----------------------------------------------------------------------
IBKR Ireland, Fixed   EU stocks/ETFs 0.05% of trade value, min EUR 3
                      US stocks USD 0.005 per share, min USD 1
                      automatic currency conversion: 0.03% on the rate, no minimum
DEGIRO (Irish sched.) Core Selection ETF: EUR 1 handling fee, no commission
                      US stocks: EUR 1 commission + EUR 1 handling
                      AutoFX 0.25%
Trading 212 (Cyprus)  no commission, 0.15% FX fee on every conversion
XTB                   no commission up to EUR 100,000 monthly turnover, 0.5% FX
Revolut, Standard     EUR 1 per order, no free trades; eligible ETF investment-plan
                      buys commission-free; no fee on conversions made INSIDE the
                      investment account. Conversions made in the main account
                      before funding count towards the EUR 1,000 monthly allowance
                      (1% above it, 1% at weekends).

What is NOT in these numbers: the bid-ask spread, execution quality, the yearly
connectivity fee at DEGIRO (up to EUR 2.50 per exchange), selling, and dividends.
Revolut's in-account exchange rate carries no listed fee; any margin inside the
rate itself is not published and so is not modelled.
Buys only. Euro fees are converted to dollars at the ECB reference rate of
27 November 2026 (1 EUR = 1.0957 USD).

Usage
-----
    pip install "plotly>=6.1.1" "kaleido>=1" pillow
    plotly_get_chrome  # if Chrome/Chromium is not already installed
    python brokerage_jungle_charts.py
-----
Have Fun!    
"""
import os
import math
import tempfile
from functools import lru_cache

import plotly.graph_objects as go
from plotly.subplots import make_subplots
from PIL import Image, ImageDraw, ImageFilter

# ---------------------------------------------------------------------------
# Output location and canvas
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "charts")


W, H = 1200, 600  # blog maximum image size

# ---------------------------------------------------------------------------
# Colours and typography (same family as the earlier lessons)
# ---------------------------------------------------------------------------
# One colour per fee schedule, the same in both data charts, so the reader can
# watch a schedule change position without re-learning the code. The four were
# checked for colour-blind separation and contrast on the dark background.
AMBER = "#C98420"
BLUE = "#3D97D6"
CORAL = "#D9705A"
VIOLET = "#8E7BD6"
TEAL = "#2FA38F"
INK = "#E8ECF2"     # primary text
INK2 = "#A9B4C4"    # secondary text
MUTED = "#6F7C90"   # axis ticks, source line
GRID = "rgba(255,255,255,0.07)"
FONT = "Inter, Helvetica Neue, Arial, sans-serif"
SOURCE = ("Source: published fee schedules (IBKR Ireland, DEGIRO, Trading 212, XTB, Revolut), checked Nov-Dec 2026. "
          "Buys only, spreads not included")

EURUSD = 1.0957     # ECB euro reference rate, 27 November 2026
SHARE_PRICE = 200   # assumed US share price, only matters for IBKR's per-share fee


# ---------------------------------------------------------------------------
# Fee schedules as functions: cost in dollars of ONE buy order of `usd` dollars
# ---------------------------------------------------------------------------
def ibkr_us(usd):
    """US stock, IBKR Ireland Fixed: $0.005/share (min $1, max 1%) + 0.03% auto conversion."""
    # Estimate share count from the assumed price, allowing fractional quantities.
    # Apply the published minimum first, then the 1% commission cap.
    # FX is a separate cost and is not included in the commission cap.
    commission = min(max(1.0, 0.005 * usd / SHARE_PRICE), 0.01 * usd)
    return commission + 0.0003 * usd


def ibkr_eu_etf(usd):
    """Euro-listed ETF, IBKR Ireland Fixed: 0.05% of trade value, minimum EUR 3. No conversion."""
    return max(3.0 * EURUSD, 0.0005 * usd)


def degiro_us(usd):
    """US stock, DEGIRO: EUR 1 commission + EUR 1 handling + 0.25% AutoFX."""
    return 2.0 * EURUSD + 0.0025 * usd


def degiro_core_etf(usd):
    """Core Selection ETF, DEGIRO: EUR 1 handling fee, no commission, no conversion."""
    return 1.0 * EURUSD


def t212_us(usd):
    """US stock, Trading 212: no commission, 0.15% FX fee."""
    return 0.0015 * usd


def xtb_us(usd):
    """US stock, XTB: no commission (under EUR 100k a month), 0.5% FX."""
    return 0.005 * usd


def revolut_us(usd):
    """US stock, Revolut Standard: EUR 1 per order, conversion inside the investment account at no listed fee."""
    return 1.0 * EURUSD


def revolut_us_main_account_fx(usd, used_allowance_eur=0.0):
    """Same order, but euros converted in the MAIN account first: 1% above the EUR 1,000 monthly allowance."""
    eur = usd / EURUSD
    over = max(0.0, eur - max(0.0, 1000.0 - used_allowance_eur))
    return 1.0 * EURUSD + 0.01 * over * EURUSD


def zero(usd):
    """Euro-listed ETF at a zero-commission broker: no ticket, no conversion."""
    return 0.0


# (label, colour, US-stock function, euro-ETF function)
SCHEDULES = [
    ("IBKR Fixed", AMBER, ibkr_us, ibkr_eu_etf),
    ("Trading 212", BLUE, t212_us, zero),
    ("DEGIRO", VIOLET, degiro_us, degiro_core_etf),
    ("XTB", CORAL, xtb_us, zero),
    ("Revolut Standard", TEAL, revolut_us, zero),  # ETF priced as an eligible investment-plan buy
]


# ---------------------------------------------------------------------------
# Shared styling: background, layout template, export
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def background():
    """Dark navy gradient with a soft amber glow and a thin amber rule on top."""
    bg = Image.new("RGB", (W, H))
    top, bot = (12, 20, 36), (22, 34, 56)
    px = bg.load()
    for y in range(H):
        for x in range(W):
            t = min(1.0, (0.65 * y / H + 0.35 * x / W))
            px[x, y] = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W * 0.55, -H * 0.6, W * 1.35, H * 0.7), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    amber = Image.new("RGB", (W, H), (201, 132, 32))
    bg = Image.composite(amber, bg, glow.point(lambda p: int(p * 0.35)))
    ImageDraw.Draw(bg).rectangle((0, 0, W, 4), fill=(201, 132, 32))
    return bg


def base_layout(title, subtitle, source=SOURCE):
    """Transparent canvas, two-line title, source line and site credit."""
    ann = [dict(text="<b>codezero2hero.com</b>", x=1, y=-0.155, xref="paper", yref="paper",
                showarrow=False, xanchor="right", font=dict(size=12, color=INK2))]
    if source:
        ann.append(dict(text=source, x=0, y=-0.155, xref="paper", yref="paper", showarrow=False,
                        xanchor="left", font=dict(size=11, color=MUTED)))
    return dict(
        width=W, height=H,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, color=INK2, size=14),
        margin=dict(l=70, r=40, t=118, b=78),
        title=dict(
            text=f"<b>{title}</b><br><span style='font-size:15px;color:{INK2}'>{subtitle}</span>",
            x=0.045, xanchor="left", y=0.94, yanchor="top",
            font=dict(family=FONT, size=26, color=INK),
        ),
        annotations=ann,
        showlegend=False,
    )


def save(fig, name):
    """Render at exactly 1200x600, composite over the background, save PNG + WebP."""
    # Export into a temporary directory: a failed render cannot leave a partial
    # intermediate PNG beside the published charts.
    os.makedirs(OUT, exist_ok=True)
    with tempfile.TemporaryDirectory() as workdir:
        tmp = os.path.join(workdir, name)
        fig.write_image(tmp, width=W, height=H, scale=1)
        with Image.open(tmp) as rendered:
            layer = rendered.convert("RGBA")
        # Composite on a fresh copy; the cached background is never mutated.
        img = background().convert("RGBA")
        img.alpha_composite(layer)
        path = os.path.join(OUT, name)
        img = img.convert("RGB")
        img.save(path, optimize=True)
        img.save(path.replace(".png", ".webp"), "WEBP", quality=90, method=6)
    print("saved", path, "+ .webp", img.size)


# ---------------------------------------------------------------------------
# Chart 1: cost of one US-stock purchase as a % of the order, by order size
# ---------------------------------------------------------------------------
def chart_order_size():
    """Four lines on log-log axes: flat percentage fees stay flat, ticket fees fall away."""
    sizes = [100 * (500 ** (i / 200)) for i in range(201)]  # $100 .. $50,000, log-spaced
    fig = go.Figure()
    lay = base_layout("A flat fee hurts small orders. A percentage hurts large ones",
                      "Cost of one US-stock purchase paid for in euros, as a share of the order size. "
                      "Five published fee schedules, both axes logarithmic")
    lay["margin"] = dict(l=70, r=250, t=118, b=78)  # room on the right for line labels
    ann = list(lay["annotations"])
    notes = {
        "IBKR Fixed": "&#36;1 minimum + 0.03% conversion",
        "Trading 212": "no ticket, 0.15% conversion",
        "DEGIRO": "&#36;2.19 ticket + 0.25% conversion",
        "XTB": "no ticket, 0.5% conversion",
        "Revolut Standard": "&#36;1.10 ticket, no listed conversion fee",
    }
    for label, color, us, _ in SCHEDULES:
        ys = [us(s) / s * 100 for s in sizes]
        fig.add_trace(go.Scatter(x=sizes, y=ys, mode="lines", line=dict(color=color, width=3)))
        fig.add_trace(go.Scatter(x=[sizes[-1]], y=[ys[-1]], mode="markers",
                                 marker=dict(size=9, color=color, line=dict(color="#0d1626", width=2))))
        # Nudge the three crowded labels apart; the end-of-line dots stay on the true values.
        nudge = {"XTB": 12, "DEGIRO": 2, "Trading 212": -12}.get(label, 0)
        ann.append(dict(x=1.012, xref="paper", y=_log(ys[-1]), yref="y", showarrow=False, xanchor="left",
                        align="left", yshift=nudge,
                        text=f"<b>{label}</b><br><span style='font-size:12px;color:{INK2}'>{notes[label]}</span>",
                        font=dict(size=14, color=INK)))

    # Where the $1 minimum and the 0.15% fee cost the same: 1 + 0.0003x = 0.0015x
    # This analytic crossover applies only while the $1 minimum binds.
    cross = 1 / (0.0015 - 0.0003)
    ann.append(dict(x=_log(cross), y=_log(0.15), ax=-250, ay=78, showarrow=True, arrowhead=0, arrowwidth=1,
                    arrowcolor="rgba(255,255,255,0.45)", align="left", xanchor="left",
                    text=f"<b>About &#36;{round(cross, -1):,.0f} per order</b><br>IBKR Fixed and Trading 212 cost the same.<br>Below it the percentage wins, above it the ticket",
                    font=dict(size=12, color=INK)))
    fig.add_trace(go.Scatter(x=[cross], y=[0.15], mode="markers",
                             marker=dict(size=11, color=INK, line=dict(color="#0d1626", width=2))))
    lay["annotations"] = ann
    fig.update_layout(**lay)
    fig.update_xaxes(type="log", range=[_log(100), _log(50000)], gridcolor=GRID, tickfont=dict(color=MUTED),
                     tickvals=[100, 300, 1000, 3000, 10000, 50000],
                     ticktext=["$100", "$300", "$1,000", "$3,000", "$10,000", "$50,000"],
                     zeroline=False)
    fig.update_yaxes(type="log", range=[_log(0.0015), _log(3.2)], gridcolor=GRID, tickfont=dict(color=MUTED),
                     tickvals=[0.003, 0.01, 0.03, 0.1, 0.3, 1, 3],
                     ticktext=["0.003%", "0.01%", "0.03%", "0.1%", "0.3%", "1%", "3%"],
                     zeroline=False)
    save(fig, "01_cost_by_order_size.png")
    return cross


def _log(v):
    """Plotly wants log-axis annotation positions as log10 of the value."""
    return math.log10(v)


# ---------------------------------------------------------------------------
# Chart 2: three investors, four schedules
# ---------------------------------------------------------------------------
# (panel title, panel subtitle, number of buys a year, dollars per buy, which function: 2 = US stock, 3 = euro ETF)
INVESTORS = [
    ("The monthly saver", "12 buys of $500, one euro-listed ETF", 12, 500, 3),
    ("The stock picker", "24 buys of $1,000, US stocks", 24, 1000, 2),
    ("The big tickets", "4 buys of $25,000, US stocks", 4, 25000, 2),
]


def yearly_bills():
    """Yearly cost in dollars for each investor under each schedule."""
    # Each scenario assumes a fresh FX conversion for each US-stock buy.
    # The euro ETF scenarios assume no FX and eligible whole-share orders.
    out = {}
    for name, _, n, size, idx in INVESTORS:
        out[name] = [(s[0], s[1], n * s[idx](size)) for s in SCHEDULES]
    return out


def chart_three_investors():
    """Three small panels, bars sorted cheapest first. Colour follows the schedule, not the rank."""
    bills = yearly_bills()
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.09)
    lay = base_layout("The cheapest broker depends on who is asking",
                      "One year of buying under five published fee schedules. "
                      "Bars are sorted cheapest first; each panel has its own scale")
    lay["margin"] = dict(l=40, r=40, t=178, b=78)
    ann = list(lay["annotations"])
    for col, (name, sub, n, size, _) in enumerate(INVESTORS, start=1):
        rows = sorted(bills[name], key=lambda r: r[2], reverse=True)  # plotted bottom-up
        top = max(r[2] for r in rows)
        # Preserve true zero-length bars; labels still show the zero cost.
        fig.add_trace(go.Bar(
            y=[r[0] for r in rows], x=[r[2] for r in rows], orientation="h",
            marker=dict(color=[r[1] for r in rows], cornerradius=4), width=0.56,
            text=[f"<b>&#36;{r[2]:,.0f}</b>" for r in rows], textposition="outside", cliponaxis=False,
            textfont=dict(color=INK, size=15)), row=1, col=col)
        fig.update_xaxes(visible=False, range=[0, top * 1.42], row=1, col=col)
        fig.update_yaxes(tickfont=dict(color=INK, size=13), ticksuffix="  ", showgrid=False, row=1, col=col)
        dom = fig.layout[f"xaxis{'' if col == 1 else col}"].domain
        total = n * size
        ann.append(dict(x=dom[0], y=1.2, xref="paper", yref="paper", showarrow=False, xanchor="left",
                        align="left",
                        text=f"<b>{name}</b><br><span style='font-size:12px;color:{INK2}'>"
                             f"{sub.replace('$', '&#36;')}<br>&#36;{total:,.0f} invested in the year</span>",
                        font=dict(size=16, color=INK)))
    lay["annotations"] = ann
    fig.update_layout(**lay)
    save(fig, "02_three_investors.png")
    return bills


# ---------------------------------------------------------------------------
# Chart 3: the order I check things in (diagram)
# ---------------------------------------------------------------------------
def chart_gates():
    """Five cards left to right. The first four are pass/fail; only the last one is about price."""
    fig = go.Figure()
    lay = base_layout("Four knock-outs first. Price comes last",
                      "The order I check a broker in. Failing any of the first four ends the comparison",
                      source=None)
    lay["margin"] = dict(l=40, r=40, t=118, b=78)
    gates = [
        ("1", "WHO", "The legal entity", "Entity name, regulator,<br>compensation scheme.<br>All three, in writing."),
        ("2", "HOW", "How my assets are held", "Segregated from the firm.<br>Cash treatment clear.<br>Lending terms understood.<br>Whole shares can leave."),
        ("3", "WHAT", "Access my plan needs", "The UCITS ETFs and<br>the markets I'll use.<br>Nothing I won't."),
        ("4", "PAPER", "Tax paperwork", "A yearly report I can<br>file from. Treaty forms<br>handled for dividends."),
        ("5", "COST", "Priced on my pattern", "My real order size and<br>frequency. Currency fees.<br>The cost of leaving."),
    ]
    shapes, ann = [], list(lay["annotations"])
    w, gap = 3.72, 0.35
    for i, (num, tag, head, body) in enumerate(gates):
        x0 = i * (w + gap)
        x1 = x0 + w
        last = i == len(gates) - 1
        col = AMBER if last else BLUE
        shapes.append(dict(type="rect", x0=x0, x1=x1, y0=1.2, y1=3.9, fillcolor=col, opacity=0.2,
                           line=dict(color=col, width=2), layer="below"))
        shapes.append(dict(type="rect", x0=x0, x1=x1, y0=3.52, y1=3.9, fillcolor=col, opacity=0.92,
                           line=dict(width=0)))
        mid = (x0 + x1) / 2
        ann += [
            dict(x=mid, y=3.71, text=f"<b>{num} · {tag}</b>", showarrow=False, font=dict(size=14, color="#0d1626")),
            dict(x=mid, y=3.08, text=f"<b>{head}</b>", showarrow=False, font=dict(size=15, color=INK)),
            dict(x=mid, y=2.2, text=body, showarrow=False, font=dict(size=13, color=INK2)),
            dict(x=mid, y=1.42, text="<b>compare</b>" if last else "pass or stop", showarrow=False,
                 font=dict(size=12, color=INK if last else MUTED)),
        ]
        if not last:  # small connector arrow between cards
            ann.append(dict(x=x1 + gap - 0.04, y=2.55, ax=x1 + 0.04, ay=2.55, xref="x", yref="y", axref="x",
                            ayref="y", showarrow=True, arrowhead=2, arrowsize=1.1, arrowwidth=1.6,
                            arrowcolor="rgba(255,255,255,0.5)", text=""))
    total = 5 * w + 4 * gap
    shapes.append(dict(type="rect", x0=0, x1=total, y0=0.2, y1=0.9, fillcolor="rgba(0,0,0,0)",
                       line=dict(color="rgba(255,255,255,0.3)", width=1.2, dash="dot")))
    ann.append(dict(x=total / 2, y=0.55, showarrow=False, font=dict(size=14, color=INK),
                    text="<b>A broker that fails a gate isn't cheap.</b> "
                         f"<span style='color:{INK2}'>It's a risk with a low price tag.</span>"))
    lay["shapes"], lay["annotations"] = shapes, ann
    fig.update_layout(**lay)
    fig.update_xaxes(visible=False, range=[0, total])
    fig.update_yaxes(visible=False, range=[0, 4])
    save(fig, "03_broker_gates.png")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Numerical regression checks keep the article and charts consistent.
    assert math.isclose(ibkr_us(1000), 1.30)
    assert math.isclose(ibkr_us(50000), 16.25)
    assert math.isclose(ibkr_us(50), 0.515)
    assert math.isclose(ibkr_us(1 / 0.0012), t212_us(1 / 0.0012))
    assert math.isclose(yearly_bills()["The big tickets"][0][2], 34.0)
    assert math.isclose(revolut_us(25000), EURUSD)
    print(f"EUR/USD {EURUSD}: EUR 1 = ${EURUSD:.2f}, EUR 2 = ${2 * EURUSD:.2f}, EUR 3 = ${3 * EURUSD:.2f}")
    print("\nOne US-stock buy, cost in $ and as % of the order")
    for size in (100, 500, 1000, 5000, 25000):
        row = "  ".join(f"{s[0]} ${s[2](size):.2f} ({s[2](size) / size:.2%})" for s in SCHEDULES)
        print(f"  ${size:>6,}: {row}")
    cross = chart_order_size()
    print(f"\nIBKR Fixed vs Trading 212 crossover: ${cross:,.0f}")
    print(f"DEGIRO vs XTB crossover: ${2 * EURUSD / (0.005 - 0.0025):,.0f}")
    print(f"IBKR manual conversion ($2 flat) beats automatic (0.03%) above ${2 / 0.0003:,.0f}")
    bills = chart_three_investors()
    print("\nYearly bills")
    for name, rows in bills.items():
        print(f"  {name}: " + ", ".join(f"{r[0]} ${r[2]:,.2f}" for r in rows))
    main = 4 * revolut_us_main_account_fx(25000)
    print(f"\nRevolut big tickets if converted in the main account (1% above EUR 1,000 a month): ${main:,.0f}")
    print(f"Revolut vs IBKR Fixed crossover: ${(EURUSD - 1) / 0.0003:,.0f}")
    chart_gates()
    gbpusd = EURUSD / 0.83504  # ECB 27 Nov 2026: EUR 1 = GBP 0.83504
    print(f"\nCompensation limits in $: EUR 20,000 = ${20000 * EURUSD:,.0f}, GBP 85,000 = ${85000 * gbpusd:,.0f}, "
          f"EUR 22,000 = ${22000 * EURUSD:,.0f}")
