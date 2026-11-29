"""
01_sharpe_arithmetic       the market return, the illustrative passive dollar and the
                           illustrative active dollar, before and after costs
02_spiva_every_year        % of active US large-cap funds that lost to the S&P 500,
                           every calendar year 2001-2025 plus H1 2026
03_spiva_by_horizon        the same, measured over 1 to 20 years, with the share
                           of funds that closed or merged along the way
04_fee_drag                $10,000 for 30 years at 7% a year, minus three fee levels
05_what_100_dollars_buys   how much of $100 in an S&P 500 fund sits in the top 10
                           companies, 2015 vs 2025

Each chart is saved as a 1200x600 PNG and WebP in ./charts, next to this script.

Data
----
SPIVA U.S. Scorecard Mid-Year 2026, S&P Dow Jones Indices (data to 30 June 2026):
    https://www.spglobal.com/spdji/en/documents/spiva/spiva-us-mid-year-2026.pdf
    Exhibit 1 (yearly rates), Report 1a (horizons), Report 2 (survivorship).
Morningstar US Fund Fee Study 2026 (asset-weighted expense ratios for 2025).
RBC Wealth Management, "The 'Great Narrowing': S&P 500 concentration" (top-10 weights).

Usage
-----
    pip install "plotly>=6.1.1" "kaleido>=1" pillow
    python index_funds_charts.py

Have fun!
"""

import os
import argparse
from functools import lru_cache
from io import BytesIO

import plotly.graph_objects as go
from PIL import Image, ImageDraw, ImageFilter

# ---------------------------------------------------------------------------
# Output location and canvas
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "charts")


W, H = 1200, 600  # blog maximum image size

# ---------------------------------------------------------------------------
# Colours and typography (same family as the #16 charts)
# ---------------------------------------------------------------------------
INDEX = "#C98420"   # amber: the index / passive money
ACTIVE = "#3D97D6"  # blue: active funds
COST = "#D9645C"    # muted red: money lost to fees
QUIET = "#6B7A90"   # gray: reference bars
INK = "#E8ECF2"     # primary text
INK2 = "#A9B4C4"    # secondary text
MUTED = "#6F7C90"   # tick labels, source line
GRID = "rgba(255,255,255,0.07)"
FONT = "Inter, Helvetica Neue, Arial, sans-serif"

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
# SPIVA Exhibit 1: % of active large-cap US funds underperforming the S&P 500.
SPIVA_YEARS = list(range(2001, 2026)) + ["H1 2026"]
SPIVA_RATE = [65, 68, 75, 69, 49, 68, 45, 56, 48, 66, 82, 63, 55, 87, 65,
              66, 63, 65, 71, 60, 85, 51, 60, 65, 79, 67]

# SPIVA Report 1a (All Large-Cap Funds vs S&P 500) and Report 2 (survivorship),
# periods ending 30 June 2026.
HORIZONS = [1, 3, 5, 10, 15, 20]
UNDERPERF = [78.69, 76.63, 89.32, 83.33, 90.49, 92.61]
SURVIVED = [96.80, 84.25, 88.74, 68.75, 53.01, 36.52]

# Expense ratios for the fee-drag chart.
FEES = [
    ("S&P 500 index ETF (VOO, IVV)", 0.0003, INDEX),
    ("Average active US stock fund, asset-weighted", 0.0058, ACTIVE),
    ("Average active US stock fund, equal-weighted", 0.0100, COST),
]
START, GROSS, YEARS = 10_000, 0.07, 30

# Top-10 weight of the S&P 500 (RBC Wealth Management).
TOP10 = {"2015": 19.0, "2025": 40.7}


# ---------------------------------------------------------------------------
# Shared styling
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def background():
    """Diagonal navy gradient, a soft amber glow top-right, thin amber rule on top."""
    bg = Image.new("RGB", (W, H))
    top, bot = (12, 20, 36), (22, 34, 56)
    px = bg.load()
    for y in range(H):
        for x in range(W):
            t = min(1.0, 0.65 * y / H + 0.35 * x / W)
            px[x, y] = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W * 0.55, -H * 0.6, W * 1.35, H * 0.7), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    amber = Image.new("RGB", (W, H), (201, 132, 32))
    bg = Image.composite(amber, bg, glow.point(lambda p: int(p * 0.35)))
    ImageDraw.Draw(bg).rectangle((0, 0, W, 4), fill=(201, 132, 32))
    return bg


def base_layout(title, subtitle, source):
    """Transparent canvas, two-line title, source bottom-left, credit bottom-right."""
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
        annotations=[
            dict(text=source, x=0, y=-0.155, xref="paper", yref="paper", showarrow=False,
                 xanchor="left", font=dict(size=11, color=MUTED)),
            dict(text="<b>codezero2hero.com</b>", x=1, y=-0.155, xref="paper", yref="paper",
                 showarrow=False, xanchor="right", font=dict(size=12, color=INK2)),
        ],
        showlegend=False,
    )


def pin_footer(lay):
    """Move the source line and credit to fixed pixel positions on the canvas.

    Annotations live in paper coordinates (the plot area), so with wide side
    margins they drift. This converts 55 px from each canvas edge into paper x.
    """
    m = lay["margin"]
    pw = W - m["l"] - m["r"]
    lay["annotations"][0]["x"] = (55 - m["l"]) / pw
    lay["annotations"][1]["x"] = (W - 55 - m["l"]) / pw
    return lay


def row_label(y, text, size=15, color=INK):
    """A label to the left of the plot area at data row y (paper x, so it is never clipped)."""
    return dict(xref="paper", x=0, xshift=-14, y=y, text=text, showarrow=False,
                xanchor="right", font=dict(size=size, color=color))


def save(fig, name):
    """Render transparent, composite onto background(), save PNG + WebP at 1200x600."""
    os.makedirs(OUT, exist_ok=True)
    fig.layout.annotations = pin_footer(fig.layout.to_plotly_json())["annotations"]
    # Explicit PNG format avoids extension inference; use memory instead of a temporary file.
    with Image.open(BytesIO(fig.to_image(format="png", width=W, height=H, scale=1))) as rendered:
        layer = rendered.convert("RGBA")
    img = background().convert("RGBA")
    img.alpha_composite(layer)
    img = img.convert("RGB")
    path = os.path.join(OUT, name)
    img.save(path, optimize=True)
    img.save(path.replace(".png", ".webp"), "WEBP", quality=90, method=6)
    print("saved", path, "+ .webp", img.size)


def grow(fee):
    """Value of START after YEARS at GROSS return minus an annual fee (simple subtraction)."""
    return START * (1 + GROSS - fee) ** YEARS


# ---------------------------------------------------------------------------
# Chart 1: Sharpe's arithmetic
# ---------------------------------------------------------------------------
def chart_sharpe():
    """Three horizontal bars on an illustrative 10% market year.

    The market, the average passive dollar and the average active dollar.
    The red tail on each fund bar is the asset-weighted expense ratio
    (Morningstar 2026: broad index funds 0.09%, active US equity 0.58%).
    Trading costs for both groups are excluded. Fee averages illustrate the model,
    rather than measure the returns of all active and passive investors.
    """
    gross = 10.0
    rows = [  # (label, cost %, colour), listed bottom row first
        ("Average <b>active</b> dollar", 0.58, ACTIVE),
        ("Average <b>passive</b> dollar", 0.09, INDEX),
        ("<b>The market</b> (everyone combined)", 0.00, QUIET),
    ]
    fig = go.Figure()
    lay = base_layout("Same gross return; different costs",
                      "An illustrative year where the market returns 10%, with average 2025 fund fees taken off",
                      "Logic: W. F. Sharpe, \"The Arithmetic of Active Management\" (1991). Fees: Morningstar US Fund Fee Study 2026, asset-weighted")
    ann = list(lay["annotations"])
    for i, (label, cost, col) in enumerate(rows):
        net = gross - cost
        fig.add_trace(go.Bar(y=[i], x=[net], orientation="h", width=0.52,
                             marker=dict(color=col, cornerradius=4)))
        if cost:
            fig.add_trace(go.Bar(y=[i], x=[cost], base=[net], orientation="h", width=0.52,
                                 marker=dict(color=COST, pattern=dict(shape="/", fgcolor="rgba(0,0,0,0.35)"))))
            ann.append(dict(x=gross, y=i, text=f"<b>-{cost:.2f}%</b> fees", showarrow=False,
                            xanchor="left", xshift=10, font=dict(size=13, color=COST)))
        ann += [
            dict(x=0.15, y=i, text=f"<b>{net:.2f}%</b>", showarrow=False, xanchor="left",
                 font=dict(size=18, color="#0d1626")),
            row_label(i, label),
        ]
    ann.append(dict(x=gross + 1.55, y=2, text="gross return before anyone<br>pays anybody",
                    showarrow=False, xanchor="left", align="left", font=dict(size=12, color=INK2)))
    lay["annotations"] = ann
    lay["barmode"] = "overlay"
    lay["margin"] = dict(l=330, r=60, t=118, b=78)
    fig.update_layout(**lay)
    fig.update_xaxes(range=[0, 13.4], showgrid=False, zeroline=False, visible=False)
    fig.update_yaxes(visible=False, range=[-0.6, 2.6])
    save(fig, "01_sharpe_arithmetic.png")


# ---------------------------------------------------------------------------
# Chart 2: SPIVA, every year
# ---------------------------------------------------------------------------
def chart_spiva_years():
    """One bar per year; blue where most funds lost, gray in the 3 years they didn't."""
    labels = [str(y) for y in SPIVA_YEARS]
    cols = [ACTIVE if r >= 50 else QUIET for r in SPIVA_RATE]
    cols[-1] = "rgba(61,151,214,0.55)"  # half-year bar, lighter
    fig = go.Figure(go.Bar(x=list(range(len(labels))), y=SPIVA_RATE,
                           marker=dict(color=cols, cornerradius=3),
                           text=[f"{r}" for r in SPIVA_RATE], textposition="outside",
                           textfont=dict(size=11, color=INK2)))
    lay = base_layout("Most active funds lost to the index in 22 of 25 years",
                      "% of active US large-cap funds that underperformed the S&P 500, each calendar year",
                      "Source: S&P Dow Jones Indices, SPIVA U.S. Scorecard Mid-Year 2026 (spglobal.com/spdji), Exhibit 1")
    lay["shapes"] = [dict(type="line", xref="paper", x0=0, x1=1, y0=50, y1=50,
                          line=dict(color="rgba(255,255,255,0.45)", width=1.5, dash="dot"))]
    lay["annotations"] = list(lay["annotations"]) + [
        dict(x=6, y=51, text="50%", showarrow=False, yanchor="bottom",
             font=dict(size=12, color=INK2)),
        dict(x=13, y=97, text="2014: 87% lost", showarrow=False, font=dict(size=12, color=INK)),
        dict(x=6, y=93, text="Gray: 2005, 2007 and 2009,<br>the only full years most funds won", showarrow=False,
             font=dict(size=12, color=INK2), align="center"),
    ]
    fig.update_layout(**lay)
    fig.update_yaxes(range=[0, 100], ticksuffix="%", gridcolor=GRID, tickfont=dict(color=MUTED),
                     tickvals=[0, 25, 50, 75, 100], zeroline=False)
    fig.update_xaxes(tickvals=list(range(len(labels))),
                     ticktext=[l if (i % 2 == 0 and l != "2025") or l.startswith("H1") else "" for i, l in enumerate(labels)],
                     tickfont=dict(color=MUTED, size=12), showgrid=False, range=[-0.7, len(labels) - 0.3])
    save(fig, "02_spiva_every_year.png")


# ---------------------------------------------------------------------------
# Chart 3: SPIVA by horizon, with survivorship
# ---------------------------------------------------------------------------
def chart_spiva_horizon():
    """Horizontal bars: % underperforming over 1-20 years. Right-hand note: % that closed or merged."""
    labels = [f"{n} year" if n == 1 else f"{n} years" for n in HORIZONS]
    fig = go.Figure(go.Bar(y=list(range(len(HORIZONS))), x=UNDERPERF, orientation="h", width=0.6,
                           marker=dict(color=ACTIVE, cornerradius=4),
                           text=[f"<b>{v:.0f}%</b>" for v in UNDERPERF], textposition="inside",
                           insidetextanchor="end", textfont=dict(size=15, color="#0d1626")))
    lay = base_layout("Most active funds lagged across every measured horizon",
                      "Active US large-cap funds that lost to the S&P 500, periods ending June 2026",
                      "Source: S&P Dow Jones Indices, SPIVA U.S. Scorecard Mid-Year 2026, Reports 1a and 2")
    ann = list(lay["annotations"])
    for i, (lab, s) in enumerate(zip(labels, SURVIVED)):
        ann.append(row_label(i, f"<b>{lab}</b>", size=14))
        gone = 100 - s
        ann.append(dict(xref="paper", x=1, xshift=16, y=i, text=f"{gone:.0f}% closed or merged",
                        showarrow=False, xanchor="left",
                        font=dict(size=13, color=COST if gone > 30 else INK2)))
    ann.append(dict(xref="paper", x=1, xshift=16, y=-0.62, text="<b>Didn't even survive the period</b>",
                    showarrow=False, xanchor="left", yanchor="bottom", font=dict(size=13, color=INK)))
    lay["annotations"] = ann
    lay["margin"] = dict(l=120, r=230, t=118, b=78)
    fig.update_layout(**lay)
    fig.update_xaxes(range=[0, 100], gridcolor=GRID, tickfont=dict(color=MUTED),
                     tickvals=[0, 25, 50, 75, 100], ticktext=["0%", "25%", "50%", "75%", "100%"],
                     zeroline=False)
    fig.update_yaxes(visible=False, range=[len(HORIZONS) - 0.4, -0.75])  # reversed: 1 year on top
    save(fig, "03_spiva_by_horizon.png")


# ---------------------------------------------------------------------------
# Chart 4: fee drag
# ---------------------------------------------------------------------------
def chart_fees():
    """$10,000 compounding for 30 years at 7% minus three expense ratios."""
    fig = go.Figure()
    lay = base_layout("Same market, same 30 years, three different bills",
                      "$10,000 growing at 7% a year before fees, with each fund's yearly fee taken off",
                      "Fees: Vanguard / iShares (0.03%), Morningstar US Fund Fee Study 2026 (0.58% and 1.00%). 7% is an assumption, not a forecast")
    ann = list(lay["annotations"])
    xs = list(range(YEARS + 1))
    for label, fee, col in FEES:
        ys = [START * (1 + GROSS - fee) ** t for t in xs]
        fill = "tozeroy" if fee == FEES[0][1] else None
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col, width=3.5, shape="linear"),
                                 fill=fill, fillcolor="rgba(201,132,32,0.08)"))
        end = ys[-1]
        ann.append(dict(x=YEARS, y=end, text=f"<b>${end:,.0f}</b>  {label} ({fee * 100:.2f}%)",
                        showarrow=False, xanchor="left", xshift=10, font=dict(size=13, color=col)))
    gap = grow(FEES[0][1]) - grow(FEES[2][1])
    ann.append(dict(x=1, y=72000, text=f"The gap after 30 years: <b>${gap:,.0f}</b><br>"
                    "difference in ending wealth, not just fees paid", showarrow=False, align="left",
                    xanchor="left", font=dict(size=14, color=INK)))
    lay["annotations"] = ann
    lay["margin"] = dict(l=80, r=420, t=118, b=78)
    fig.update_layout(**lay)
    fig.update_xaxes(range=[0, YEARS], tickvals=[0, 5, 10, 15, 20, 25, 30],
                     ticktext=["start", "5 yrs", "10 yrs", "15 yrs", "20 yrs", "25 yrs", "30 yrs"],
                     gridcolor=GRID, tickfont=dict(color=MUTED), zeroline=False)
    fig.update_yaxes(range=[0, 82000], tickprefix="$", tickformat=",.0f", gridcolor=GRID,
                     tickfont=dict(color=MUTED), zeroline=False)
    save(fig, "04_fee_drag.png")


# ---------------------------------------------------------------------------
# Chart 5: what $100 in an S&P 500 fund buys
# ---------------------------------------------------------------------------
def chart_concentration():
    """Two stacked bars of $100: top 10 companies vs the other 490, in 2015 and 2025."""
    years = ["2015", "2025"]
    top = [TOP10[y] for y in years]
    rest = [100 - t for t in top]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=[1, 0], x=top, orientation="h", width=0.5,
                         marker=dict(color=INDEX, cornerradius=4)))
    fig.add_trace(go.Bar(y=[1, 0], x=rest, base=top, orientation="h", width=0.5,
                         marker=dict(color="rgba(169,180,196,0.28)", line=dict(color="rgba(169,180,196,0.5)", width=1))))
    lay = base_layout("Where $100 in an S&P 500 fund actually goes",
                      "Share of the index held by its 10 largest companies vs the other ~490",
                      "Source: RBC Wealth Management, \"The Great Narrowing: S&P 500 concentration\", year-end weights")
    lay["barmode"] = "overlay"
    ann = list(lay["annotations"])
    for yi, y in zip([1, 0], years):
        t = TOP10[y]
        ann += [
            row_label(yi, f"<b>{y}</b>", size=20),
            dict(x=t / 2, y=yi, text=f"<b>${t:.0f}</b><br><span style='font-size:12px'>top 10</span>",
                 showarrow=False, font=dict(size=20, color="#0d1626")),
            dict(x=t + (100 - t) / 2, y=yi, text=f"<b>${100 - t:.0f}</b><br><span style='font-size:12px'>"
                 f"the other ~490</span>", showarrow=False, font=dict(size=20, color=INK)),
        ]
    ann.append(dict(x=50, y=-0.62, text="Same index, changing constituents and weights. In ten years the top 10 went from about a fifth of your money to about two fifths.",
                    showarrow=False, font=dict(size=13, color=INK2)))
    lay["annotations"] = ann
    lay["margin"] = dict(l=110, r=50, t=118, b=78)
    fig.update_layout(**lay)
    fig.update_xaxes(visible=False, range=[0, 100])
    fig.update_yaxes(visible=False, range=[-0.85, 1.5])
    save(fig, "05_what_100_dollars_buys.png")


# ---------------------------------------------------------------------------
# Main: print the article's numbers, then draw
# ---------------------------------------------------------------------------
def validate_inputs():
    """Check internal consistency, not accuracy against the external reports."""
    assert len(SPIVA_YEARS) == len(SPIVA_RATE)
    assert len(HORIZONS) == len(UNDERPERF) == len(SURVIVED)
    assert all(0 <= x <= 100 for x in SPIVA_RATE + UNDERPERF + SURVIVED + list(TOP10.values()))
    assert all(0 <= fee < 1 + GROSS for _, fee, _ in FEES)


def main():
    """Print reproducible calculations; optionally skip chart rendering."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--numbers-only", action="store_true", help="Print data without requiring Chrome rendering")
    args = parser.parse_args()
    validate_inputs()
    lost = [y for y, r in zip(SPIVA_YEARS[:-1], SPIVA_RATE[:-1]) if r > 50]
    print(f"Full years with a majority underperforming: {len(lost)} of {len(SPIVA_YEARS) - 1}")
    print("Years most funds won:", [y for y, r in zip(SPIVA_YEARS, SPIVA_RATE) if r < 50])
    for n, u, s in zip(HORIZONS, UNDERPERF, SURVIVED):
        print(f"{n:>2}y: {u:.1f}% underperformed, {100 - s:.1f}% closed or merged")
    print(f"Gross: ${START * (1 + GROSS) ** YEARS:,.0f}")
    for label, fee, _ in FEES:
        print(f"{fee:.2%}: ${grow(fee):,.0f}  ({1 - grow(fee) / grow(FEES[0][1]):.1%} less than 0.03%)")
    if not args.numbers_only:
        chart_sharpe()
        chart_spiva_years()
        chart_spiva_horizon()
        chart_fees()
        chart_concentration()


if __name__ == "__main__":
    main()
