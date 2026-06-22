"""Fetch the Nifty 50 constituents table (all 50 companies + the index row) with
today's stats: price, change %, volume, day high/low, etc. — via the maintained
`nse` library, which uses NSE's current cookie/endpoint handling."""
import logging

from app.scrapers.nse_client import get_nse

logger = logging.getLogger(__name__)


def fetch_nifty50_equities() -> list[dict]:
    """Returns a list of dicts, one per company (the index row is tagged separately)."""
    data = get_nse().listEquityStocksByIndex(index="NIFTY 50")
    out = []
    for item in data.get("data", []):
        symbol = item.get("symbol")
        meta = item.get("meta", {}) or {}
        out.append(
            {
                "symbol": symbol,
                "company": meta.get("companyName", symbol),
                "is_index": symbol == "NIFTY 50",
                "last_price": item.get("lastPrice"),
                "change": item.get("change"),
                "pct_change": item.get("pChange"),
                "open": item.get("open"),
                "day_high": item.get("dayHigh"),
                "day_low": item.get("dayLow"),
                "prev_close": item.get("previousClose"),
                "volume": item.get("totalTradedVolume"),
                "traded_value": item.get("totalTradedValue"),
                "year_high": item.get("yearHigh"),
                "year_low": item.get("yearLow"),
            }
        )
    logger.info("Equities: fetched %d rows", len(out))
    return out


def nifty50_symbols() -> list[str]:
    """Convenience helper: list of constituent symbols (excludes the index row)."""
    return [r["symbol"] for r in fetch_nifty50_equities() if not r["is_index"]]