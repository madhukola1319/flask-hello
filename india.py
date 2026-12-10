# Company financials and share prices for Indian stocks (NSE and BSE), for
# the India stocks page. They come from Yahoo Finance, through the yfinance
# library (pip install yfinance).
#
# Symbols are Yahoo's: the NSE ticker plus ".NS" (RELIANCE.NS, TCS.NS), or
# plus ".BO" for the BSE (RELIANCE.BO).
#
# Good to know: yfinance is UNOFFICIAL. Yahoo doesn't support it and could
# change or block it at any time, and Yahoo sometimes limits requests from
# cloud servers (like Render). So the page saves what it gets in the
# database, and shows the saved copy when Yahoo can't be reached.
#
# yfinance brings pandas with it (about 80 MB of memory), so it's imported
# only when an India stocks page is first opened, not when the app starts.

import math
import re

SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}\.(NS|BO)$")   # TCS.NS, M&M.NS
EXCHANGES = {"NS": "NSE", "BO": "BSE"}
YEARS = 5

# The figures we show, and the rows of Yahoo's tables they come from. As
# with the SEC, companies don't all use the same row: the first row with a
# value wins. (Indian companies usually have "Operating Revenue" rather than
# "Total Revenue"; banks have no "Operating Income" at all.)
ROWS = {
    "revenue": ("income", ["Total Revenue", "Operating Revenue"]),
    "operating_income": ("income", ["Operating Income"]),
    "net_income": ("income", ["Net Income", "Net Income Common Stockholders"]),
    "eps": ("income", ["Diluted EPS", "Basic EPS"]),
    "assets": ("balance", ["Total Assets"]),
    "liabilities": ("balance", ["Total Liabilities Net Minority Interest"]),
    "equity": ("balance", ["Stockholders Equity"]),
    "cash": ("balance", ["Cash And Cash Equivalents",
                         "Cash Cash Equivalents And Short Term Investments"]),
    "shares": ("balance", ["Ordinary Shares Number", "Share Issued"]),
}


class IndiaError(Exception):
    """Yahoo Finance couldn't be asked, or didn't answer properly."""


def normalise_symbol(text):
    """"reliance" -> "RELIANCE.NS" (the NSE, unless .BO is given)."""
    text = text.strip().upper()
    if not text.endswith((".NS", ".BO")):
        text += ".NS"
    return text


def exchange_of(symbol):
    return EXCHANGES[symbol.rsplit(".", 1)[1]]


def number(value):
    """A plain float from Yahoo's tables: None for gaps (NaN) and non-numbers."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(value) or math.isinf(value) else value


def explain(problem):
    """A short reason for the page, from whatever yfinance raised."""
    name = type(problem).__name__
    if "RateLimit" in name:
        return ("Yahoo Finance is limiting requests from this server just now; "
                "please try again later")
    return f"Yahoo Finance couldn't be reached ({name})"


def search_companies(q):
    """Indian companies matching a name or symbol: [{"symbol": "TCS.NS",
    "name": "Tata Consultancy Services Limited", "exchange": "NSE"}, ...]."""
    import yfinance as yf
    try:
        quotes = yf.Search(q, max_results=20, news_count=0).quotes
    except Exception as problem:
        raise IndiaError(explain(problem)) from problem
    found = []
    for quote in quotes:
        symbol = str(quote.get("symbol") or "").upper()
        if quote.get("quoteType") != "EQUITY" or not SYMBOL_PATTERN.match(symbol):
            continue                    # funds, and other countries' stocks
        found.append({"symbol": symbol,
                      "name": quote.get("longname") or quote.get("shortname") or symbol,
                      "exchange": exchange_of(symbol)})
    return found


def row_value(table, names, column):
    """The first of these rows with a value in this column (None if none)."""
    for name in names:
        if name in table.index:
            value = number(table.loc[name, column])
            if value is not None:
                return value
    return None


def yearly_figures(income, balance):
    """[{"end": "2026-03-31", "revenue": ..., ...}, ...], oldest first: the
    last few financial years with a revenue or profit figure."""
    tables = {"income": income, "balance": balance}
    ends = sorted({str(column.date()) for table in tables.values() for column in table.columns})
    years = []
    for end in ends:
        year = {"end": end}
        for key, (table_name, names) in ROWS.items():
            table = tables[table_name]
            columns = [c for c in table.columns if str(c.date()) == end]
            year[key] = row_value(table, names, columns[0]) if columns else None
        if year["revenue"] is None and year["net_income"] is None:
            continue                    # Yahoo sometimes adds an empty year
        # Yahoo rarely has EPS for Indian companies: work it out instead.
        year["eps_worked_out"] = False
        if year["eps"] is None and year["net_income"] is not None and year["shares"]:
            year["eps"] = year["net_income"] / year["shares"]
            year["eps_worked_out"] = True
        years.append(year)
    return years[-YEARS:]


def weekly_prices(history):
    """A year of daily prices -> the closing price at the end of each week:
    [{"date": "2026-12-04", "close": 2670.1}, ...]."""
    if history.empty or "Close" not in history:
        return []
    closes = history["Close"].resample("W-FRI").last().dropna()
    # The last week's date is its last trading day so far, not next Friday.
    points = [{"date": str(day.date()), "close": round(float(close), 2)}
              for day, close in closes.items()]
    if points:
        points[-1]["date"] = str(history.index[-1].date())
    return points


def company_financials(symbol):
    """Everything the India stock page shows, for one symbol (RELIANCE.NS).
    None if Yahoo doesn't know the symbol."""
    import yfinance as yf
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}
        name = info.get("longName") or info.get("shortName")
        if not name:
            return None                 # Yahoo answers {} for unknown symbols
        income = ticker.income_stmt
        balance = ticker.balance_sheet
        history = ticker.history(period="1y", interval="1d", auto_adjust=False)
    except Exception as problem:
        raise IndiaError(explain(problem)) from problem

    prices = weekly_prices(history)
    website = info.get("website") or ""
    currency = info.get("currency") or "INR"
    return {
        "name": name,
        "exchange": exchange_of(symbol),
        "currency": currency,                                # the share price's
        "financial_currency": info.get("financialCurrency") or currency,  # the results'
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "website": website if website.startswith(("https://", "http://")) else None,
        "summary": (info.get("longBusinessSummary") or "")[:2000],
        # The last closing price, so the number matches the end of the chart.
        "price": prices[-1]["close"] if prices
                 else number(info.get("currentPrice") or info.get("regularMarketPrice")),
        "price_date": prices[-1]["date"] if prices else None,
        "market_cap": number(info.get("marketCap")),
        "pe": number(info.get("trailingPE")),
        "dividend_yield": number(info.get("dividendYield")),  # already a % (1.49)
        "high52": number(info.get("fiftyTwoWeekHigh")),
        "low52": number(info.get("fiftyTwoWeekLow")),
        "years": yearly_figures(income, balance),
        "prices": prices,
    }
