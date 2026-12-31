"""CodeZero2Hero | The Cash Flow Statement Without Getting Lost.

    python cash_flow_study_v3.py --email you@example.com
    python cash_flow_study_v3.py --offline
    python cash_flow_study_v3.py --offline --strict-periods

Python 3.10+, standard library only. Supply a real address for SEC requests.
A first run downloads roughly 1 GB. Only the SEC frames and sub.txt files
needed here are cached. Use --refresh to replace cached inputs, or --offline
to forbid network access. Results go to cash_flow_study_v3.json.

Default mode preserves the article's sample rules, including the treatment
of zero. The stricter sensitivity test also checks start dates, matches
revenue to the same period and requires consecutive periods at follow-up.
It writes a separate file and can produce different counts.

A calendar frame is the SEC's closest annual observation for each filer.
These are revised historical data, not a point-in-time investment backtest.
"""

import argparse
import csv
import io
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
CACHE = HERE / "sec_cache"
FIRST, LAST = 2013, 2025
MIN_REVENUE = 50_000_000
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}.json"
DATASETS = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{q}.zip"
# Keep the original quarterly sample for comparability. The last nonempty
# code encountered for a CIK applies to its full history. Missing codes are
# excluded. This is a fixed industry screen, not a historical SIC database.
QUARTERS = (
    "2015q2",
    "2017q2",
    "2019q2",
    "2021q2",
    "2023q2",
    "2024q2",
    "2025q2",
    "2026q1",
    "2026q2",
    "2026q3",
)
PROFIT = ("NetIncomeLoss", "ProfitLoss")
CASH = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)
# Upper bounds are exclusive. The legacy JSON key "over 10%" includes 10%.
MARGINS = (("under 2%", 0.02), ("2% to 5%", 0.05), ("5% to 10%", 0.10), ("over 10%", float("inf")))
REVENUE = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
)


class Fact(NamedTuple):
    value: int | float
    start: str
    end: str


class Observation(NamedTuple):
    income: int | float
    cash: int | float
    revenue: int | float
    start: str
    end: str


def atomic_write(path, payload):
    """Replace a complete file in one operation so an interruption leaves no partial cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


class Source:
    """Keep downloads separate from the sample and follow-up calculations."""

    def __init__(self, cache=CACHE, email=None, offline=False, refresh=False):
        self.cache, self.email = cache, email
        self.offline, self.refresh = offline, refresh

    def download(self, url):
        if self.offline:
            raise FileNotFoundError(f"Missing cached input for {url}. Run once with --email.")
        request = urllib.request.Request(
            url, headers={"User-Agent": f"CodeZero2Hero cash flow study {self.email}"}
        )
        # The SEC limits automated access across clients. This single process
        # makes at most five requests per second, including failed attempts.
        for attempt in range(4):
            time.sleep(0.2)
            try:
                with urllib.request.urlopen(request, timeout=300) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise
                delay = error.headers.get("Retry-After", "") if error.headers else ""
                time.sleep(int(delay) if delay.isdigit() else 2 ** (attempt + 1))
            except (urllib.error.URLError, TimeoutError):
                if attempt == 3:
                    raise
                time.sleep(2 ** (attempt + 1))

    def frame(self, tag, year):
        """Read a single concept. A malformed cache must never become an empty sample."""
        path = self.cache / f"{tag}_{year}.json"
        cached = path.is_file() and not self.refresh
        if cached:
            raw = path.read_bytes()
        else:
            try:
                raw = self.download(FRAMES.format(tag=tag, year=year))
            except urllib.error.HTTPError as error:
                # The SEC returns 404 for some optional concept/year pairs.
                # A missing primary series, in contrast, must stop the run.
                if error.code != 404 or tag in (PROFIT[0], CASH[0]):
                    raise
                raw = b'{"data":[]}'
        try:
            payload = json.loads(raw)
            rows = payload["data"]
            if not isinstance(rows, list) or (not rows and tag in (PROFIT[0], CASH[0])):
                raise ValueError("Missing or empty primary series")
            if payload.get("tag", tag) != tag or payload.get("ccp", f"CY{year}") != f"CY{year}":
                raise ValueError("Wrong concept or calendar period")
            facts = {}
            for row in rows:
                value = row["val"]
                if type(value) not in (int, float):
                    raise ValueError("Expected a numeric USD fact")
                # Accept old cache files without start dates in the original mode only.
                facts[int(row["cik"])] = Fact(value, row.get("start", ""), row["end"])
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"Invalid SEC input at {path}. Try --refresh. {error}") from error
        if not cached:
            atomic_write(path, raw)
        return facts

    def industries(self):
        """Read only sub.txt from each quarterly dataset. CIK identifies a filer."""
        codes = {}
        for quarter in QUARTERS:
            path = self.cache / f"sub_{quarter}.txt"
            cached = path.is_file() and not self.refresh
            if cached:
                raw = path.read_bytes()
            else:
                with zipfile.ZipFile(io.BytesIO(self.download(DATASETS.format(q=quarter)))) as z:
                    raw = z.read("sub.txt")
            table = csv.DictReader(
                io.StringIO(raw.decode("utf-8-sig", errors="replace")),
                delimiter="\t",
                quoting=csv.QUOTE_NONE,
            )
            if not {"sic", "cik"}.issubset(table.fieldnames or []):
                raise ValueError(f"Invalid SEC submission header in {path}. Try --refresh.")
            before = len(codes)
            seen = 0
            for row in table:
                if row["sic"].strip():
                    codes[int(row["cik"])] = int(row["sic"])
                    seen += 1
            if not seen:
                raise ValueError(f"Empty industry file: {path}")
            if not cached:
                atomic_write(path, raw)
            print(f"{quarter}: {len(codes) - before:,} additional filers with industry codes")
        return codes


def first_available(source, tags, year):
    """Use the first available concept for each filer, independently each year."""
    result = {}
    for tag in tags:
        for cik, fact in source.frame(tag, year).items():
            result.setdefault(cik, fact)
    return result


def companies(source, year, codes, strict=False):
    """Keep matched income and cash facts before applying the size screen.

    The $50m floor applies only in the starting year. Requiring it again
    would drop companies whose sales shrank just when we want to follow them.
    """
    profit = first_available(source, PROFIT, year)
    cash = first_available(source, CASH, year)
    revenue = {}
    for tag in REVENUE:
        for cik, fact in source.frame(tag, year).items():
            if strict and (cik not in profit or fact[1:] != profit[cik][1:]):
                continue
            # The revenue tags overlap. Never add them together.
            revenue[cik] = max(revenue.get(cik, 0), fact.value)
    if not revenue:
        raise ValueError(f"No revenue facts in {year}. Check the SEC cache.")
    kept = {}
    for cik in profit.keys() & cash.keys():
        sic = codes.get(cik)
        p, c = profit[cik], cash[cik]
        if sic is None or 6000 <= sic <= 6999 or p.end != c.end:
            continue
        if strict and (not p.start or p.start != c.start):
            continue
        kept[cik] = Observation(p.value, c.value, revenue.get(cik, 0), p.start, p.end)
    return kept


def groups():
    # The pair is [matched company-years, nonpositive next-year incomes].
    # Historical keys are preserved so charts accept the original snapshot.
    return {"burned": [0, 0], "collected": [0, 0]}


def summarize(panel, strict=False):
    """Compute rates from pooled counts, not an average of annual percentages."""
    years = sorted(panel)
    if not years or years != list(range(years[0], years[-1] + 1)):
        raise ValueError("Supply consecutive calendar frames.")
    result = {"min_revenue": MIN_REVENUE, "years": {}, "next_year": {}}
    pooled = groups()
    by_margin = {label: groups() for label, _ in MARGINS}
    for year in years:
        big = {cik: r for cik, r in panel[year].items() if r.revenue >= MIN_REVENUE}
        if not big:
            raise ValueError(f"No qualifying companies in {year}. Check input coverage.")
        made = {cik: r for cik, r in big.items() if r.income > 0}
        # In the original study, "loss" includes break-even. A positive OCF
        # in this cross-section must be strictly positive, not zero.
        rest = [r for r in big.values() if r.income <= 0]
        result["years"][str(year)] = {
            "companies": len(big),
            "profit": len(made),
            "profit_cash_out": sum(r.cash < 0 for r in made.values()),
            # The ordinary case: operations brought in more than net income.
            "profit_cash_above": sum(r.cash > r.income for r in made.values()),
            "loss": len(rest),
            "loss_cash_in": sum(r.cash > 0 for r in rest),
        }
        if year == years[-1]:
            continue
        yearly = groups()
        for cik, row in made.items():
            later = panel[year + 1].get(cik)
            if later is None:
                continue  # Disappearing from this sample is not a recorded loss.
            if strict and (date.fromisoformat(later.start) - date.fromisoformat(row.end)).days != 1:
                continue
            key = "burned" if row.cash < 0 else "collected"  # col. includes zero
            band = next(label for label, top in MARGINS if row.income / row.revenue < top)
            for target in (yearly, pooled, by_margin[band]):
                target[key][0] += 1
                target[key][1] += int(later.income <= 0)
        result["next_year"][str(year)] = yearly
    result.update(pooled=pooled, by_margin=by_margin)
    if strict:
        result["matching"] = "Matching income, cash and base revenue periods, consecutive follow-up dates"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", help="Real contact address for the SEC")
    parser.add_argument("--cache", type=Path, default=CACHE)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--offline", action="store_true", help="Use only a complete local SEC cache")
    choice.add_argument("--refresh", action="store_true", help="Download new copies of all inputs")
    parser.add_argument(
        "--strict-periods", action="store_true", help="Run the separate date-matching sensitivity test"
    )
    args = parser.parse_args()
    if not args.offline and (not args.email or "@" not in args.email):
        parser.error("Pass --email with a contact address, or --offline for a populated cache.")
    source = Source(args.cache, args.email, args.offline, args.refresh)
    output = HERE / ("cash_flow_study_strict_v3.json" if args.strict_periods else "cash_flow_study_v3.json")
    try:
        codes = source.industries()
        panel = {}
        for year in range(FIRST, LAST + 1):
            panel[year] = companies(source, year, codes, args.strict_periods)
            print(f"{year}: {len(panel[year]):,} matched filers before the revenue screen")
        result = summarize(panel, args.strict_periods)
        atomic_write(output, (json.dumps(result, indent=2) + "\n").encode())
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Study stopped before writing results: {error}\n")
    y = result["years"][str(LAST)]
    print(
        f"{LAST}: {y['companies']:,} filers. Negative OCF for {y['profit_cash_out']:,} "
        f"of {y['profit']:,} profitable filers. Positive OCF for {y['loss_cash_in']:,} "
        f"of {y['loss']:,} with nonpositive income. OCF above net income for "
        f"{y['profit_cash_above']:,} of {y['profit']:,} profitable filers."
    )
    for key, (n, k) in result["pooled"].items():
        label = "OCF < 0" if key == "burned" else "OCF >= 0"
        rate = f"{k / n:.1%}" if n else "no matches"
        print(f"{label}: {k:,} of {n:,} broke even or lost money a year later ({rate})")
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
