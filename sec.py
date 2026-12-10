# Company financials from the SEC (the US stock-market regulator), for the
# Stocks page. Free, official and with no API key: every US-listed company
# files its accounts with the SEC, which publishes them as JSON.
#
#   1. https://www.sec.gov/files/company_tickers_exchange.json
#      every ticker, with the company's SEC number (its "CIK") and exchange.
#   2. https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json
#      every figure the company has ever reported (Apple, here): revenue,
#      profit, assets... each tagged with a standard name such as
#      "NetIncomeLoss", the period it covers and the filing it came from.
#
# SEC rules for automated use: say who you are in a User-Agent header
# (an app name and a contact email), and make at most 10 requests a second.
# Setting (in .env and on Render):
#   SEC_USER_AGENT   e.g. "FlaskHelloShop/1.0 you@example.com"

import json
import os
import re
import time
from datetime import date

import urllib3

TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
http = urllib3.PoolManager()

# The figures we show. Companies don't all use the same name for the same
# thing (and some changed names over the years), so each figure has a
# list of names, tried in order: the first one with a value wins.
METRICS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueGoodsNet"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted",
            "EarningsPerShareBasic"],
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
}
# Figures for a whole year (revenue...) vs. at one moment (assets...).
DURATION_METRICS = {"revenue", "operating_income", "net_income", "eps"}
YEARS = 5

TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")   # AAPL, BRK-B


class SECError(Exception):
    """The SEC couldn't be asked, or didn't have what we asked for."""


def user_agent():
    agent = os.environ.get("SEC_USER_AGENT", "").strip()
    if not agent:
        raise SECError("SEC_USER_AGENT is not set (the SEC asks every app "
                       "for a name and contact email).")
    return agent


def get_json(url):
    try:
        response = http.request("GET", url, timeout=20.0, retries=False,
                                headers={"User-Agent": user_agent(),
                                         "Accept-Encoding": "gzip, deflate"})
    except urllib3.exceptions.HTTPError as error:
        raise SECError(f"couldn't reach the SEC ({error})") from error
    if response.status == 404:
        raise SECError("the SEC has no financial data for this company")
    if response.status == 403 and b"Rate Threshold" in response.data:
        # The SEC blocks an internet address for about 10 minutes after
        # too many requests (on shared hosting, other apps' requests can
        # count too). Waiting is the only fix: retrying extends the block.
        raise SECError("the SEC is limiting requests from this server just "
                       "now; please try again in about 10 minutes")
    if response.status != 200:
        raise SECError(f"the SEC answered {response.status}")
    return json.loads(response.data)


# The ticker list (about 10,000 companies, ~1 MB) changes rarely, so it is
# downloaded once and kept in memory for a day.
_tickers = {"loaded_at": 0.0, "companies": []}


def all_companies():
    """[{"cik": 320193, "name": "Apple Inc.", "ticker": "AAPL",
    "exchange": "Nasdaq"}, ...]"""
    if time.time() - _tickers["loaded_at"] > 24 * 3600 or not _tickers["companies"]:
        data = get_json(TICKERS_URL)
        # The file is a table: {"fields": ["cik", "name", ...], "data": [[...]]}
        fields = data["fields"]
        _tickers["companies"] = [dict(zip(fields, row)) for row in data["data"]]
        _tickers["loaded_at"] = time.time()
    return _tickers["companies"]


def find_company(ticker):
    """The company with exactly this ticker, or None."""
    ticker = ticker.upper()
    return next((c for c in all_companies() if c["ticker"] == ticker), None)


def search_companies(words, limit=20):
    """Companies whose ticker or name contains the words, exact tickers first."""
    words = words.strip().upper()
    if not words:
        return []
    exact = [c for c in all_companies() if c["ticker"] == words]
    others = [c for c in all_companies()
              if c["ticker"] != words and (words in c["ticker"] or words in c["name"].upper())]
    # Shorter tickers first (MSFT before MSFTX), then by name.
    others.sort(key=lambda c: (not c["ticker"].startswith(words), len(c["ticker"]), c["name"]))
    return (exact + others)[:limit]


def yearly_values(facts, names, is_duration):
    """{fiscal year end date: value} from the yearly reports (10-K).

    Each figure appears in several filings (a 10-K also repeats last
    year's numbers), so for each year-end the most recently filed value
    is kept, as companies sometimes correct earlier numbers.
    """
    found = {}
    for name in names:
        concept = facts.get("us-gaap", {}).get(name)
        if not concept:
            continue
        # Money is in "USD"; earnings per share in "USD/shares".
        for unit in ("USD", "USD/shares"):
            for entry in concept.get("units", {}).get(unit, []):
                if entry.get("form") not in ("10-K", "10-K/A") or entry.get("fp") != "FY":
                    continue
                end = entry.get("end")
                if is_duration:
                    # A whole year: about 365 days from start to end
                    # (not a single quarter repeated in the yearly report).
                    start = entry.get("start")
                    if not start:
                        continue
                    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
                    if not 340 <= days <= 380:
                        continue
                if end in found and found[end][0] == name and found[end][1] >= entry["filed"]:
                    continue
                if end in found and found[end][0] != name:
                    continue        # an earlier (preferred) name already has it
                found[end] = (name, entry["filed"], entry["val"])
    return {end: value for end, (_, _, value) in found.items()}


def company_financials(company):
    """Download a company's reported figures and boil them down to the last
    few years: what the Stocks page shows, and what we save.

    Returns {"name": ..., "years": [{"end": "2025-09-27", "revenue": ...,
    ...}, ...] (oldest first), "shares": ..., "shares_date": ...}."""
    data = get_json(FACTS_URL.format(cik=int(company["cik"])))
    facts = data.get("facts", {})

    per_metric = {metric: yearly_values(facts, names, metric in DURATION_METRICS)
                  for metric, names in METRICS.items()}
    # The years are the year-ends of revenue or profit figures.
    ends = sorted(set(per_metric["revenue"]) | set(per_metric["net_income"]))[-YEARS:]
    years = [{"end": end, **{metric: values.get(end) for metric, values in per_metric.items()}}
             for end in ends]

    # The latest number of shares, from the cover page of the filings.
    shares, shares_date = None, None
    for entry in (facts.get("dei", {}).get("EntityCommonStockSharesOutstanding", {})
                  .get("units", {}).get("shares", [])):
        if shares_date is None or entry["end"] > shares_date:
            shares, shares_date = entry["val"], entry["end"]

    return {"name": data.get("entityName") or company["name"],
            "years": years, "shares": shares, "shares_date": shares_date}
