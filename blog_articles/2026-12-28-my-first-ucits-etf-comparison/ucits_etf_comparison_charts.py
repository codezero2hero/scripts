"""
    python ucits_etf_comparison_charts.py --numbers-only
    python -m pip install "Pillow>=10.1"
    python ucits_etf_comparison_charts.py
    python ucits_etf_comparison_charts.py --budget 750 --output-dir charts

All five charts are exported at 1200 x 600 in PNG and lossless WebP. The
optional budget adds a calculation to the report. The article's two example
budgets stay fixed so the illustrations always agree with the text I wrote 
(you can you an LLM to expand this script in whatever you desire too).

Inputs have three distinct jobs:
  * Issuer NAV returns measure tracking against the FTSE All-World Index.
  * IBKR London closing trades describe two listings, not official NAVs.
  * Annual expenses model a hypothetical fee-only difference.

The data, labels and dates belong to this particular comparison. For another
pair, change the input tables, verify share classes, review any corporate
actions and recheck the chart captions. No funds are bought or sold here.
Have fun!
"""

from __future__ import annotations

import argparse
import calendar
import math
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import NamedTuple

# The keys here identify the USD listings in London. The EUR listings of
# these same accumulating classes are VWCE and FWIA respectively on Xetra.
V, F = "VWRA", "FWRA"
ISIN = {V: "IE00BK5BQT80", F: "IE000716YHJ7"}
NAMES = {V: "Vanguard", F: "Invesco"}
XETRA = {V: "VWCE", F: "FWIA"}
INCEPTION = {V: date(2019, 7, 23), F: date(2023, 6, 26)}
AS_OF = date(2026, 12, 21)
START = date(2023, 12, 29)  # Final London session of 2023, before the first full common year.
BUDGETS = (Decimal("500"), Decimal("546"))

# Issuer factsheets dated 30 November 2026. The online PDFs roll forward.
# https://fund-docs.vanguard.com/FTSE_All-World_UCITS_ETF_USD_Accumulating_9679_INT_OFF_ETF_EN.pdf
# https://www.invesco.com/content/dam/invesco/uk/en/product-documents/etf/share-class/factsheet/IE000716YHJ7_factsheet_en-uk.pdf
# Use assets for the ENTIRE fund on both sides, across all its share classes.
ASSETS_USD_M = {V: 90_753.0, F: 5_272.58}
HOLDINGS = {V: 3_571, F: 2_087}
INDEX_STOCKS = 4_196
APPLE_PCT = {V: 5.04465, F: 5.03}  # Vanguard's holdings page has more digits.
# Published calendar-year USD total returns, in percent. Both factsheets
# show the same benchmark returns. Figures already include fund expenses.
NAV = {
    2024: {"index": 17.20, V: 17.19, F: 17.60},
    2025: {"index": 22.62, V: 22.56, F: 22.53},
}
# Vanguard only, same factsheet. Invesco had not launched. Quoted in section 6.
VANGUARD_2022 = {"index": -18.07, V: -18.08}

# Annual ongoing charges, in percent: 0.14 means 14 bp, not 14%.
# The first row marks the START OF THE COMPARISON, not Vanguard's launch.
# Source: Invesco launch terms and Vanguard reductions effective 7 Oct 2025
# and 28 Jul 2026. A fee applies on its effective date until the next change.
FEES = {
    V: [(INCEPTION[F], 0.22), (date(2025, 10, 7), 0.19), (date(2026, 7, 28), 0.14)],
    F: [(INCEPTION[F], 0.15)],
}

# IBKR avg_90d_usd_volume on 21 Dec 2026. Same venue and quotation
# currency for the ratio. This is turnover, not a quoted spread.
LONDON_ADV_USD = {V: 40_676_696, F: 2_353_388}

# IBKR monthly bars. December closes, except the partial final month.
# EUR/USD is US dollars per one euro. None means FWRA was not yet trading.
# Never infer a year-end close from the label of a week spanning New Year.
YEAR_END = {
    #        VWRA (USD)  FWRA (USD)  EUR/USD
    2021: (118.28, None, 1.1377),
    2022: (96.86, None, 1.0699),
    2023: (118.44, 5.8185, 1.104075),
    2024: (139.34, 6.87, 1.035825),
    2025: (170.62, 8.4065, 1.17405),
    2026: (181.68, 8.9615, 1.069775),
}

# IBKR weekly bars in one row per week to prevent parallel lists drifting
# out of alignment. Columns: first trading date, VWRA USD, FWRA USD.
# Values are last trades of the week. The last row is a single Monday.
# Preserve early rows but rebase only once both funds have a year-end close.
WEEKLY = """\
2023-07-03  109.12  5.3160
2023-07-10  112.66  5.5315
2023-07-17  112.90  5.5460
2023-07-24  114.23  5.6030
2023-07-31  112.22  5.5070
2023-08-07  110.46  5.4265
2023-08-14  107.72  5.2900
2023-08-21  108.22  5.3165
2023-08-29  111.36  5.4650
2023-09-04  110.03  5.4100
2023-09-11  110.62  5.4430
2023-09-18  108.12  5.3130
2023-09-25  106.92  5.2635
2023-10-02  105.92  5.2020
2023-10-09  106.84  5.2635
2023-10-16  104.22  5.1485
2023-10-23  102.58  5.0520
2023-10-30  108.10  5.3150
2023-11-06  107.58  5.2890
2023-11-13  111.20  5.4715
2023-11-20  112.46  5.5325
2023-11-27  113.26  5.5690
2023-12-04  113.22  5.5650
2023-12-11  116.54  5.7290
2023-12-18  117.16  5.7570
2023-12-27  118.44  5.8185
2024-01-02  116.68  5.7310
2024-01-08  118.04  5.8010
2024-01-15  117.16  5.7705
2024-01-22  119.67  5.8820
2024-01-29  120.14  5.8960
2024-02-05  121.40  5.9720
2024-02-12  122.48  6.0240
2024-02-19  124.00  6.0960
2024-02-26  124.56  6.1300
2024-03-04  125.98  6.1950
2024-03-11  124.90  6.1890
2024-03-18  127.14  6.2565
2024-03-25  127.74  6.2860
2024-04-02  126.50  6.2200
2024-04-08  125.18  6.1605
2024-04-15  121.89  6.0010
2024-04-22  124.36  6.1285
2024-04-29  125.66  6.1790
2024-05-07  127.80  6.2960
2024-05-13  129.90  6.3985
2024-05-20  129.64  6.3820
2024-05-28  127.46  6.2750
2024-06-03  130.20  6.4060
2024-06-10  130.22  6.4120
2024-06-17  131.04  6.4630
2024-06-24  132.00  6.5035
2024-07-01  133.66  6.5885
2024-07-08  136.08  6.7090
2024-07-15  132.88  6.5450
2024-07-22  131.68  6.4835
2024-07-29  128.24  6.3045
2024-08-05  128.98  6.3460
2024-08-12  133.84  6.5915
2024-08-19  136.64  6.7250
2024-08-27  136.00  6.7020
2024-09-02  131.86  6.4820
2024-09-09  136.02  6.6915
2024-09-16  137.34  6.7580
2024-09-23  140.22  6.9330
2024-09-30  141.66  6.8300
2024-10-07  140.38  6.9080
2024-10-14  140.80  6.9570
2024-10-21  139.56  6.8750
2024-10-28  138.04  6.8210
2024-11-04  141.56  6.9775
2024-11-11  138.62  6.8345
2024-11-18  140.16  6.9085
2024-11-25  141.98  6.9850
2024-12-02  143.78  7.0820
2024-12-09  142.46  7.0155
2024-12-16  139.54  6.8760
2024-12-23  140.10  6.9020
2024-12-30  139.22  6.8515
2025-01-06  136.86  6.7530
2025-01-13  141.14  6.9540
2025-01-20  144.14  7.1060
2025-01-27  144.40  7.1210
2025-02-03  143.42  7.0615
2025-02-10  145.68  7.2130
2025-02-17  145.42  7.1575
2025-02-24  141.26  6.9525
2025-03-03  139.28  6.8685
2025-03-10  138.22  6.8100
2025-03-17  139.04  6.8475
2025-03-24  137.46  6.7780
2025-03-31  127.34  6.3050
2025-04-07  129.24  6.3850
2025-04-14  131.78  6.4990
2025-04-22  136.28  6.7115
2025-04-28  140.76  6.9230
2025-05-06  140.76  6.9300
2025-05-12  145.72  7.1730
2025-05-19  144.18  7.0830
2025-05-27  145.78  7.1880
2025-06-02  148.36  7.3000
2025-06-09  148.74  7.3340
2025-06-16  147.46  7.2540
2025-06-23  152.46  7.5120
2025-06-30  153.48  7.5545
2025-07-07  153.46  7.5485
2025-07-14  154.54  7.6070
2025-07-21  156.54  7.7110
2025-07-28  152.50  7.5230
2025-08-04  156.60  7.7110
2025-08-11  158.70  7.8065
2025-08-18  159.86  7.8700
2025-08-26  158.50  7.8100
2025-09-01  159.16  7.8400
2025-09-08  162.14  7.9900
2025-09-15  163.24  8.0430
2025-09-22  162.72  8.0180
2025-09-29  166.30  8.1880
2025-10-06  163.00  8.0300
2025-10-13  163.62  8.0550
2025-10-20  167.48  8.2430
2025-10-27  167.88  8.2680
2025-11-03  164.10  8.0760
2025-11-10  166.92  8.2240
2025-11-17  161.84  7.9700
2025-11-24  167.92  8.2720
2025-12-01  168.88  8.3200
2025-12-08  168.04  8.2830
2025-12-15  168.92  8.3240
2025-12-22  170.76  8.4140
2025-12-29  170.52  8.3970
2026-01-05  173.22  8.5400
2026-01-12  173.84  8.5720
2026-01-19  173.74  8.5600
2026-01-26  174.70  8.5960
2026-02-02  174.68  8.6000
2026-02-09  175.46  8.6380
2026-02-16  176.60  8.6870
2026-02-23  177.18  8.7350
2026-03-02  170.36  8.3930
2026-03-09  167.82  8.2650
2026-03-16  164.90  8.1270
2026-03-23  162.40  8.0030
2026-03-30  167.08  8.2270
2026-04-07  174.26  8.5820
2026-04-13  181.46  8.9280
2026-04-20  179.82  8.8570
2026-04-27  182.46  8.9910
2026-05-05  186.20  9.1660
2026-05-11  185.28  9.1230
2026-05-18  187.42  9.2360
2026-05-26  190.54  9.3890
2026-06-01  187.36  9.2340
2026-06-08  188.04  9.2600
2026-06-15  189.70  9.3430
2026-06-22  186.64  9.1780
2026-06-29  189.82  9.3430
2026-07-06  190.04  9.3580
2026-07-13  186.98  9.2020
2026-07-20  187.00  9.2060
2026-07-27  187.42  9.2310
2026-08-03  194.64  9.5810
2026-08-10  195.62  9.6290
2026-08-17  194.18  9.5530
2026-08-24  195.52  9.6210
2026-09-01  195.06  9.6000
2026-09-07  193.66  9.5290
2026-09-14  191.66  9.4280
2026-09-21  193.52  9.5230
2026-09-28  192.74  9.4900
2026-10-05  193.50  9.5250
2026-10-12  191.68  9.4480
2026-10-19  189.60  9.3505
2026-10-26  188.54  9.3005
2026-11-02  184.98  9.1390
2026-11-09  187.44  9.2505
2026-11-16  174.96  8.6300
2026-11-23  180.98  8.9380
2026-11-30  183.00  9.0370
2026-12-07  178.04  8.7780
2026-12-14  180.86  8.9205
2026-12-21  181.68  8.9615
"""


class Observation(NamedTuple):
    day: date
    v: float
    f: float


def weekly_closes() -> list[Observation]:
    """Convert week labels to London session dates, not trade timestamps."""
    # The only non-Friday week ends in these completed bars are Good
    # Fridays and Christmas 2025. Other exchange calendars need other dates.
    short_weeks = {
        date(2024, 3, 29): date(2024, 3, 28),
        date(2025, 4, 18): date(2025, 4, 17),
        date(2025, 12, 26): date(2025, 12, 24),
        date(2026, 4, 3): date(2026, 4, 2),
    }
    rows = []
    for line in WEEKLY.splitlines():
        label, v, f = line.split()
        first = date.fromisoformat(label)
        friday = first + timedelta(days=4 - first.weekday())
        close = min(short_weeks.get(friday, friday), AS_OF)
        if first.weekday() > 4 or first > close:
            raise ValueError(f"Invalid first trading date at {label}")
        if rows:
            # Comparing the Mondays handles holiday-shortened weeks and
            # the last, partial observation without a special gap threshold.
            prior = rows[-1].day
            monday = first - timedelta(days=first.weekday())
            previous_monday = prior - timedelta(days=prior.weekday())
            if monday - previous_monday != timedelta(weeks=1):
                raise ValueError(f"Check the weekly date or missing bar at {label}")
        rows.append(Observation(close, float(v), float(f)))
    return rows


def fee_on(fund: str, day: date) -> float:
    """Fail explicitly outside the known date range instead of assuming a fee."""
    if day <= AS_OF:
        for effective, rate in reversed(FEES[fund]):
            if effective <= day:
                return rate
    raise ValueError(f"No {fund} fee in this snapshot for {day}")


def fee_implied_gap(start: date, end: date) -> float:
    """Relative FWRA lead (%) if identical gross portfolios accrue only fees.

    For each interval (start, end], divide the annual charge difference by
    the actual number of days in that calendar year. Integrate in log space,
    then convert back to a wealth ratio. This models continuous accrual.
    It cannot attribute a real return difference to any particular cause.
    """
    if start > end:
        raise ValueError("The fee interval is reversed")
    fee_on(V, start)
    fee_on(F, end)
    log_ratio = 0.0
    day = start + timedelta(days=1)
    while day <= end:
        # Split only on fee changes and year boundaries, including leap years.
        stop = min(end + timedelta(days=1), date(day.year + 1, 1, 1))
        for schedule in FEES.values():
            for effective, _ in schedule:
                if day < effective < stop:
                    stop = effective
        annual = (fee_on(V, day) - fee_on(F, day)) / 100
        log_ratio += annual * (stop - day).days / (366 if calendar.isleap(day.year) else 365)
        day = stop
    return 100 * math.expm1(log_ratio)


def year_returns():
    """Yield year, USD VWRA, EUR-equivalent VWRA and USD FWRA, in percent."""
    for year in sorted(YEAR_END)[1:]:
        v0, f0, x0 = YEAR_END[year - 1]
        v1, f1, x1 = YEAR_END[year]
        usd = 100 * (v1 / v0 - 1)
        # Convert BOTH price levels into euros before measuring the return.
        eur = 100 * ((v1 / x1) / (v0 / x0) - 1)
        fwra = None if f0 is None or f1 is None else 100 * (f1 / f0 - 1)
        yield year, usd, eur, fwra


def gap_series(rows):
    """Return dates, relative wealth gap (%), trailing median and fee model."""
    common = [r for r in rows if r.day >= START]
    base = common[0].f / common[0].v
    # Dividing the two growth factors gives relative ending wealth. In
    # contrast, subtracting them gives a gap in percentage points.
    raw = [100 * ((r.f / r.v) / base - 1) for r in common]
    # A trailing window uses no later prices. Use all observations until
    # nine are available. The final median is distinct from the final trade.
    trend = [median(raw[max(0, i - 8):i + 1]) for i in range(len(raw))]
    days = [r.day for r in common]
    return days, raw, trend, [fee_implied_gap(START, day) for day in days]


def grow(amount: float, gross: float, fee: float, years: int) -> float:
    """Simple annual illustration, using the article's gross-minus-fee convention."""
    return amount * (1 + (gross - fee) / 100) ** years


def whole_shares(budget: Decimal, price: Decimal):
    """Buy the maximum whole units at one price, before any trading costs."""
    if not budget.is_finite() or not price.is_finite() or budget < 0 or price <= 0:
        raise ValueError("Use finite, non-negative cash and a positive price")
    # Keep every quoted decimal. In particular, do not round 8.9615 to 8.96
    # before multiplying by 55 or flooring the number of shares.
    count = int(budget // price)
    invested = count * price
    return count, invested, budget - invested


def closing_price(fund: str) -> Decimal:
    """Obtain the last USD quote without introducing binary rounding into cash."""
    return Decimal(str(YEAR_END[AS_OF.year][{V: 0, F: 1}[fund]]))


def validate(rows):
    """Check assumptions shared by the console report and all five charts."""
    if not rows or rows[-1].day != AS_OF or START not in {r.day for r in rows}:
        raise ValueError("Missing rebasing observation or final weekly bar")
    for row in rows:
        if not all(math.isfinite(x) and x > 0 for x in (row.v, row.f)):
            raise ValueError(f"Invalid weekly close on {row.day}")
    if sorted(YEAR_END) != list(range(min(YEAR_END), AS_OF.year + 1)):
        raise ValueError("Annual observations must be consecutive through the snapshot")
    for year, (v, f, x) in YEAR_END.items():
        if (f is None) != (year < INCEPTION[F].year):
            raise ValueError(f"Check the Invesco observation for {year}")
        if not all(math.isfinite(n) and n > 0 for n in (v, f, x) if n is not None):
            raise ValueError(f"Invalid annual price or FX rate for {year}")
    for row in rows:
        if row.day in (START, AS_OF) and (row.v, row.f) != YEAR_END[row.day.year][:2]:
            raise ValueError(f"Weekly and monthly endpoints disagree for {row.day}")
    for fund, schedule in FEES.items():
        changes = [day for day, _ in schedule]
        if not changes or changes != sorted(set(changes)) or changes[-1] > AS_OF:
            raise ValueError(f"Check effective dates for {fund}")
        if any(not 0 <= rate < 1 for _, rate in schedule):
            raise ValueError(f"Check percent units in {fund} schedule")
        fee_on(fund, START)
    if set(NAV) != set(range(INCEPTION[F].year + 1, AS_OF.year)):
        raise ValueError("Check coverage of the completed common calendar years")
    for year, values in NAV.items():
        if set(values) != {V, F, "index"} or not all(map(math.isfinite, values.values())):
            raise ValueError(f"Missing fund or benchmark return for {year}")


def print_numbers(rows, extra_budget=None):
    """Report each calculation in its original units and label the data source."""
    print("Issuer data | 30 Nov 2026 | all-fund assets, USD")
    for fund in (V, F):
        print(f"  {NAMES[fund]} {ISIN[fund]} | Xetra {XETRA[fund]} | London {fund} | "
              f"${ASSETS_USD_M[fund]/1000:.2f}bn | {HOLDINGS[fund]:,} holdings | "
              f"Apple {APPLE_PCT[fund]:.2f}% | charge {fee_on(fund, AS_OF):.2f}%")
    print(f"  {INDEX_STOCKS:,} benchmark stocks | count difference {HOLDINGS[V]-HOLDINGS[F]:,}"
          f" | asset ratio {ASSETS_USD_M[V]/ASSETS_USD_M[F]:.1f}x")
    print("\nCalendar years | USD NAV returns | tracking = fund minus index (pp)")
    balances = {symbol: 10_000.0 for symbol in (V, F, 'index')}
    for year, ret in NAV.items():
        print(f"  {year}  Index {ret['index']:+.2f}%  ", end="")
        for fund in (V, F):
            print(f"{fund} {ret[fund]:+.2f}% ({ret[fund]-ret['index']:+.2f} pp)  ", end="")
        print(f"FWRA minus VWRA {ret[F]-ret[V]:+.2f} pp")
        for symbol in balances:
            balances[symbol] *= 1 + ret[symbol] / 100
    print("  $10,000 after both years:", ", ".join(f"{k} ${v:,.2f}" for k, v in balances.items()))
    print(f"  2022, Vanguard only: fund {VANGUARD_2022[V]:+.2f}%  index {VANGUARD_2022['index']:+.2f}%")
    print(f"  Invesco minus Vanguard: ${balances[F]-balances[V]:.2f}")

    print(f"\nIBKR | London market prices | {AS_OF.year} through {AS_OF}")
    for y, usd, eur, fwra in year_returns():
        extra = "" if fwra is None else f"  FWRA {fwra:+.2f}%  gap {fwra-usd:+.2f} pp"
        print(f"  {y}  VWRA {usd:+.2f}% in USD  {eur:+.2f}% in EUR{extra}")
    v0, f0, _ = YEAR_END[START.year]
    v1, f1, _ = YEAR_END[AS_OF.year]
    a, b = v1 / v0, f1 / f0
    for year in (2024, 2025):
        price, _, fx = YEAR_END[year]
        print(f"  End {year}: ${price:.2f} / {fx:.6f} dollars per euro = €{price/fx:.2f}")
    print(f"  From {START}: VWRA {(a-1)*100:.2f}%  FWRA {(b-1)*100:.2f}%  "
          f"difference {(b-a)*100:.2f} pp  relative lead {(b/a-1)*100:.2f}%")
    print(f"  $10,000 each becomes ${10000*a:,.2f} and ${10000*b:,.2f}, "
          f"a difference of ${10000*(b-a):.2f}")
    dates, raw, trend, model = gap_series(rows)
    print(f"  {len(rows)} bars, {len(dates)} plotted | min {min(raw):+.2f}% "
          f"on week ending {dates[raw.index(min(raw))]} | max {max(raw):+.2f}%")
    print(f"  Final relative lead {raw[-1]:+.3f}% | trailing median {trend[-1]:+.3f}% "
          f"| fee-only model {model[-1]:+.3f}%")

    print("\nIllustration | $10,000 | 7% gross minus annual charge | 20 years")
    rates = sorted({0.07} | {r for series in FEES.values() for _, r in series})
    values = {r: grow(10_000, 7, r, 20) for r in rates}
    for r, amount in values.items():
        print(f"  {r:.2f}%  ${100*r:.2f} per $10,000 held constant  "
              f"ending value ${amount:,.2f}")
    v_fee, f_fee = (fee_on(k, AS_OF) for k in (V, F))
    print(f"  Vanguard minus Invesco now ${values[v_fee]-values[f_fee]:,.2f} | "
          f"original Invesco advantage ${values[f_fee]-values[FEES[V][0][1]]:,.2f} | "
          f"0.07% vs Vanguard ${values[0.07]-values[v_fee]:,.2f}")
    fee_fraction = abs(f_fee-v_fee) / 100
    print(f"  Annual fee difference on €500 held constant: €{500*fee_fraction:.2f}")
    # Example only. There was no live Xetra quote in this snapshot.
    bid, ask, qty = 99.98, 100.02, 5
    midpoint = (bid + ask) / 2
    print(f"  Example spread: {(ask-bid)/midpoint:.2%} of midpoint | "
          f"buy above midpoint €{qty*(ask-midpoint):.2f} | round trip €{qty*(ask-bid):.2f}")
    if fee_fraction:
        print(f"  €10 switch cost on €10,000, flat fees and balance: "
              f"{10/(10_000*fee_fraction):.1f} years to break even")
    print("\n90-day London turnover | average USD per day")
    for ticker, amount in LONDON_ADV_USD.items():
        print(f"  {ticker} ${amount:,.0f}")
    print(f"  Volume ratio {LONDON_ADV_USD[V]/LONDON_ADV_USD[F]:.1f}x")
    print("\nWhole shares | London last trades | no fees, FX or spread allowance")
    budgets = BUDGETS if extra_budget is None else (*BUDGETS, extra_budget)
    for budget in budgets:
        for ticker in (V, F):
            price = closing_price(ticker)
            qty, cost, cash = whole_shares(budget, price)
            print(f"  ${budget:,.2f}  {qty} {ticker} x ${price}  invested ${cost:,.2f}  "
                  f"cash ${cash:,.2f}")
    # Expected growth forgone on the extra uninvested cash, at the same 7%
    # used in the fee illustration. Simple monthly share, not a forecast.
    idle = [whole_shares(BUDGETS[0], closing_price(t))[2] for t in (V, F)]
    idle_gap = float(idle[0] - idle[1])
    print(f"  ${BUDGETS[0]:,.0f}: {V} leaves ${idle_gap:.2f} more idle | at 7% a year "
          f"${idle_gap*0.07:.2f} | per month ${idle_gap*0.07/12:.2f} | "
          f"annual fee gap on ${BUDGETS[0]:,.0f} ${float(BUDGETS[0])*abs(f_fee-v_fee)/100:.2f}")


# Static graphics. Keep the navy, blue and amber palette of the original.
# Everything is drawn at double resolution and downsampled once. Pillow
# avoids an extra browser process and works on an offline machine.
W, H, SCALE = 1200, 600, 2
BLUE, AMBER = "#61BCFF", "#FFBB5C"
INK, LIGHT, MUTED = "#F5F8FF", "#C7D6E8", "#A2B6D1"
GRID, RULE = "#2D415B", "#647E9B"
COLORS = {V: BLUE, F: AMBER}


@lru_cache(maxsize=None)
def font(size, bold):
    """Prefer a common sans serif on macOS, Linux and Windows, then Pillow's own."""
    from PIL import ImageFont

    for name in (("Arial Bold.ttf", "arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf")
                 if bold else ("Arial.ttf", "arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size * SCALE)
        except OSError:
            continue
    return ImageFont.load_default(size=size * SCALE)


@lru_cache(maxsize=1)
def background():
    """Cache only the empty gradient. Each chart receives an independent copy."""
    from PIL import Image

    base = Image.new("RGB", (W * SCALE, H * SCALE))
    shade = Image.linear_gradient("L").resize(base.size)
    base.paste("#0B172A", (0, 0, *base.size))
    base.paste("#13253C", (0, 0, *base.size), shade)
    return base


class Chart:
    """Small set of drawing helpers using final image coordinates in pixels."""

    def __init__(self, title, subtitle, source):
        from PIL import ImageDraw

        self.image = background().copy()
        self.draw = ImageDraw.Draw(self.image)
        self.rect(0, 0, W, 5, AMBER)
        self.text(50, 53, title, 34, INK, True, width=1100)
        self.text(51, 96, subtitle, 20, LIGHT, width=1100)
        self.line([(50, 543), (1150, 543)], GRID)
        self.text(50, 570, source, 15, MUTED, width=904)
        self.text(1150, 570, "codezero2hero.com", 16, LIGHT, True, "rm", 184)

    def text(self, x, y, label, size=17, color=INK, bold=False, anchor="lm", width=1100):
        # A different available font must not push a label into its neighbour.
        face = font(size, bold)
        while face.getlength(label) > width * SCALE and size > 12:
            size -= 1
            face = font(size, bold)
        point = (round(x * SCALE), round(y * SCALE))
        box = self.draw.textbbox(point, label, font=face, anchor=anchor)
        if (min(box) < 0 or box[2] > W * SCALE or box[3] > H * SCALE
                or face.getlength(label) > width * SCALE):
            raise ValueError(f"Chart label does not fit: {label}")
        self.draw.text(point, label, font=face, fill=color, anchor=anchor)

    def rect(self, left, top, right, bottom, color):
        self.draw.rectangle(tuple(round(i * SCALE) for i in (left, top, right, bottom)), fill=color)

    def dot(self, x, y, radius, color):
        self.draw.ellipse(tuple(round(i * SCALE) for i in
                               (x-radius, y-radius, x+radius, y+radius)), fill=color)

    def line(self, points, color, width=1):
        scaled = [(round(x*SCALE), round(y*SCALE)) for x, y in points]
        self.draw.line(scaled, fill=color, width=round(width*SCALE), joint="curve")

    def save(self, folder, name):
        from PIL import Image

        rgb = self.image.resize((W, H), Image.Resampling.LANCZOS)
        for ext, options in (("png", {"optimize": True}), ("webp", {"lossless": True, "method": 6})):
            path = folder / f"{name}.{ext}"
            rgb.save(path, **options)
            with Image.open(path) as check:
                check.load()
                if check.size != (W, H) or check.convert("RGB").tobytes() != rgb.tobytes():
                    raise RuntimeError(f"Size or lossless export check failed for {path}")
            print(f"  Saved {path}")


def xdate(day, first, left, right):
    """Keep x positions proportional to calendar time, including holidays."""
    return left + (right-left) * (day-first).days / (AS_OF-first).days


def chart_fees(folder):
    c = Chart("Two fee cuts made Vanguard the cheaper fund",
              "Annual charges on the two FTSE All-World ETFs. The gap is now one basis point, or 0.01 percentage points.",
              "Vanguard fee notices and Invesco fund documents  /  26 Jun 2023 to 21 Dec 2026")
    first = FEES[F][0][0]

    def x(day):
        return xdate(day, first, 112, 971)

    def y(rate):
        return 478 - (rate - 0.12) * 2800

    for bp in (12, 14, 16, 18, 20, 22, 24):
        row = y(bp/100)
        c.line([(112, row), (971, row)], GRID)
        c.text(94, row, f"{bp/100:.2f}%", 16, MUTED, anchor="rm")
    for day, label in [(first, "Jun 2023"), (date(2024, 1, 1), "Jan 2024"),
                       (date(2025, 1, 1), "Jan 2025"), (date(2026, 1, 1), "Jan 2026"),
                       (AS_OF, "Dec 2026")]:
        c.line([(x(day), 478), (x(day), 485)], RULE)
        c.text(x(day), 506, label, 17, LIGHT, anchor="mm")
    for fund in (F, V):
        color = COLORS[fund]
        schedule = FEES[fund]
        points = [(x(first), y(schedule[0][1]))]
        for (start, old), (change, new) in zip(schedule, schedule[1:]):
            points.extend([(x(change), y(old)), (x(change), y(new))])
        rate = fee_on(fund, AS_OF)
        points.append((x(AS_OF), y(rate)))
        c.line(points, color, 4)
        c.dot(x(AS_OF), y(rate), 6, color)
        dy = -12 if fund == F else 13
        c.text(993, y(rate)+dy, f"{NAMES[fund]}  {rate:.2f}%", 19, color, True, width=175)
    c.text(135, y(FEES[V][0][1])-24, f"Vanguard  {FEES[V][0][1]:.2f}%", 20, BLUE, True)
    c.text(135, y(FEES[F][0][1])-45, f"Invesco  {FEES[F][0][1]:.2f}%", 20, AMBER, True)
    for i, (day, rate) in enumerate(FEES[V][1:], start=1):
        top = y(FEES[V][i-1][1])
        c.dot(x(day), y(rate), 5, BLUE)
        c.text(x(day)+13, top-16, f"{day.day} {day:%b %Y}", 17, LIGHT, True, width=158)
        c.text(x(day)+13, top+14, f"Cut to {rate:.2f}%", 18, BLUE, True, width=158)
    c.save(folder, "01_fee_steps")


def chart_gap(folder, rows):
    days, raw, trend, model = gap_series(rows)
    c = Chart("How far ahead was Invesco?",
              "Relative value of equal starting investments in FWRA and VWRA. Zero means the two are worth the same.",
              "IBKR weekly London closes in USD  /  29 Dec 2023 to 21 Dec 2026  /  Fee model uses daily accrual")

    def x(day):
        return xdate(day, START, 110, 957)

    def y(pct):
        return 420 - 256 * pct

    # Leave space for a single explicitly labelled off-scale observation.
    # Neither the median nor the report drops or winsorises that price.
    c.dot(115, 144, 4, "#B99570")
    c.text(130, 144, "Weekly prices", 17, LIGHT)
    c.line([(316, 144), (359, 144)], AMBER, 4)
    c.text(372, 144, "Trailing 9-week median", 17, LIGHT)
    for i in range(3):
        c.line([(643+i*16, 144), (652+i*16, 144)], INK, 2)
    c.text(701, 144, "Fees alone", 17, LIGHT)
    for tick in (0.75, 0.50, 0.25, 0):
        c.line([(110, y(tick)), (957, y(tick))], GRID if tick else RULE)
        c.text(94, y(tick), f"{tick:+.2f}%" if tick else "0%", 16, MUTED, anchor="rm")
    for day, label in [(START, "Dec 2023"), (date(2024, 12, 31), "Dec 2024"),
                       (date(2025, 12, 31), "Dec 2025"), (AS_OF, "Dec 2026")]:
        c.line([(x(day), 186), (x(day), 424)], GRID)
        c.text(x(day), 510, label, 17, LIGHT, anchor="mm")
    for day, value in zip(days, raw):
        if value < -0.22:
            px = x(day)
            c.line([(px, 436), (px, 471)], MUTED, 1.5)
            c.line([(px-5, 466), (px, 472), (px+5, 466)], MUTED, 1.5)
            c.text(px+14, 462, f"{value:.2f}%  week ending {day.day} {day:%b %Y} (off scale)", 15, LIGHT)
        elif value > 0.93:
            raise ValueError("Increase the chart range for the new maximum")
        else:
            c.dot(x(day), y(value), 3.4, "#AD8B66")
    c.line([(x(day), y(val)) for day, val in zip(days, trend)], AMBER, 4)
    for i in range(0, len(days)-1, 3):
        j = min(i+2, len(days)-1)
        c.line([(x(days[i]), y(model[i])), (x(days[j]), y(model[j]))], INK, 2)
    # Anchor the label to the actual latest price ratio, not the median.
    for value, label, color in [(raw[-1], "Last close", AMBER), (model[-1], "Fees alone", INK)]:
        c.dot(957, y(value), 5, color)
        c.text(981, y(value)-11, label, 17, LIGHT)
        c.text(981, y(value)+15, f"{value:+.2f}%", 24, color, True)
    c.save(folder, "02_same_index_gap")


def chart_currency(folder):
    c = Chart("The same Vanguard shares, measured in dollars and euros",
              "London closing prices translated at each period end. The euro bars show what the same investment was worth.",
              "IBKR  /  VWRA in USD and EUR/USD midpoints  /  2026 through 21 Dec  /  No conversion costs")
    for base, color, label in [(108, BLUE, "Return in USD"), (349, AMBER, "Return in EUR")]:
        c.rect(base, 137, base+18, 152, color)
        c.text(base+29, 145, label, 18, LIGHT, True)

    def y(value):
        return 359 - 6.05*value

    for tick in (-20, -10, 0, 10, 20):
        left = 209 if tick == -20 else 100  # Keep the negative 2022 label clear.
        c.line([(left, y(tick)), (1140, y(tick))], GRID if tick else RULE, 1 if tick else 2)
        c.text(82, y(tick), f"{tick}%", 16, MUTED, anchor="rm")
    data = list(year_returns())
    for i, (year, usd, eur, _) in enumerate(data):
        center = 100 + (i+0.5)*1040/len(data)
        for val, color, offset in ((usd, BLUE, -39), (eur, AMBER, 39)):
            mid = center + offset
            c.rect(mid-32, min(y(0), y(val)), mid+32, max(y(0), y(val)), color)
            c.text(mid, y(val)+(-17 if val >= 0 else 17), f"{val:+.1f}%", 17, INK, True, "mm", 76)
        label = f"{year} to 21 Dec" if year == AS_OF.year else str(year)
        c.text(center, 514, label, 18, LIGHT, True, "mm", 182)
    c.save(folder, "03_one_fund_two_currencies")


def chart_scorecard(folder):
    """Use the same inputs as the arithmetic. Unsupported trading costs stay open."""
    def tracking(key):
        return "  /  ".join(f"{r[key]-r['index']:+.2f}" for r in NAV.values()) + " pp"

    def summary(key):
        return [
            "FTSE All-World",
            "Accumulating",
            f"{fee_on(key, AS_OF):.2f}% a year",
            tracking(key),
            f"{XETRA[key]} in EUR, unhedged",
            f"${ASSETS_USD_M[key]/1000:.2f}bn  /  {INCEPTION[key].year}",
            "Quote unavailable",
        ]

    c = Chart("Two FTSE All-World ETFs, seven checks",
              "Figures for the accumulating classes. Assets cover all classes in each fund. Dates refer to class inception.",
              "Issuer factsheets, 30 Nov 2026  /  Broker check, 21 Dec 2026  /  pp = percentage points")
    c.text(56, 149, "WHAT I CHECKED", 16, MUTED, True)
    c.text(466, 149, "VANGUARD   /   VWCE", 17, BLUE, True)
    c.text(824, 149, "INVESCO   /   FWIA", 17, AMBER, True)
    labels = ["Index", "Dividends", "Ongoing charge", "Fund less index, 2024 / 2025",
              "Xetra listing and hedging", "Fund size / class launch", "Live Xetra spread"]
    for i, (label, a, b) in enumerate(zip(labels, summary(V), summary(F), strict=True)):
        y = 193 + 51*i
        c.line([(50, y-25), (1150, y-25)], GRID)
        c.text(58, y, f"{i+1:02}", 15, MUTED, True)
        c.text(105, y, label, 19, LIGHT, width=340)
        c.text(466, y, a, 19, BLUE if a != b else INK, True, width=333)
        c.text(824, y, b, 19, AMBER if a != b else INK, True, width=320)
    c.save(folder, "04_scorecard")


def chart_order(folder):
    """The coloured share of each budget is invested. The remainder is still cash."""
    c = Chart("How much of my order would actually get invested?",
              f"Whole shares only, using London closes of ${closing_price(V)} for VWRA and ${closing_price(F)} for FWRA.",
              "Illustration using IBKR prices on 21 Dec 2026  /  No commissions, spread or FX costs  /  No fractional shares")
    c.text(51, 151, "BUDGET", 16, MUTED, True)
    c.text(224, 151, "SHARES", 16, MUTED, True)
    c.text(416, 151, "INVESTED", 16, MUTED, True)
    c.text(1146, 151, "CASH LEFT", 16, MUTED, True, "rm")
    for i, budget in enumerate(BUDGETS):
        top = 174 + i*173
        c.line([(50, top), (1150, top)], GRID)
        c.text(50, top+84, f"${budget:,.0f}", 32, INK, True)
        for j, ticker in enumerate((V, F)):
            n, invested, cash = whole_shares(budget, closing_price(ticker))
            cy = top + 50 + 68*j
            c.text(224, cy, f"{n}  {ticker}", 22, COLORS[ticker], True)
            # Both bars in a pair span the full budget. The grey segment
            # represents unspent money, not a fee or loss.
            c.rect(416, cy-21, 949, cy+21, "#344760")
            c.rect(416, cy-21, 416+533*float(invested/budget), cy+21, COLORS[ticker])
            c.text(432, cy, f"${invested:,.2f}", 20, "#0B172A", True)
            c.text(1146, cy, f"${cash:,.2f}", 25, INK, True, "rm")
    c.save(folder, "05_whole_shares")


def main():
    parser = argparse.ArgumentParser(description="Reproduce the CodeZero2Hero ETF comparison.")
    parser.add_argument("--numbers-only", action="store_true", help="Skip graphics and use only Python's standard library")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent / "charts",
                        help="Directory for PNG and WebP files (default: charts beside this script)")
    parser.add_argument("--budget", type=str, help="Also print whole-share orders for this USD budget, e.g. 750.50")
    args = parser.parse_args()
    extra = None
    if args.budget is not None:
        try:
            extra = Decimal(args.budget)
        except InvalidOperation:
            parser.error("--budget must be a USD amount, for example 750.50")
        if not extra.is_finite() or extra <= 0 or extra.as_tuple().exponent < -2:
            parser.error("Use a positive USD amount with at most two decimal places")
        if extra.adjusted() > 22:
            parser.error("Amount exceeds the precision of the whole-share calculation")
    rows = weekly_closes()
    validate(rows)
    print_numbers(rows, extra)
    if args.numbers_only:
        return
    try:
        from PIL import features
    except ImportError:
        parser.error('To render charts, run python -m pip install "Pillow>=10.1" or use --numbers-only')
    if not features.check("webp"):
        parser.error("This build of Pillow lacks WebP support. Install a Pillow wheel with WebP enabled.")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    chart_fees(args.output_dir)
    chart_gap(args.output_dir, rows)
    chart_currency(args.output_dir)
    chart_scorecard(args.output_dir)
    chart_order(args.output_dir)


if __name__ == "__main__":
    main()
