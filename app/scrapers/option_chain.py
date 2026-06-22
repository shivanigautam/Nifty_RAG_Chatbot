"""Fetch and normalize the NIFTY option chain via the maintained `nse` library.
NSE moved this data to the `option-chain-v3` endpoint, which the library handles.
Parsing is defensive so it works whether the payload is wrapped in `records` or not."""
import logging

from app.scrapers.nse_client import get_nse

logger = logging.getLogger(__name__)


def fetch_option_chain(symbol: str = "NIFTY") -> dict:
    """Returns {'underlying': float, 'expiries': [...], 'rows': [...]}.
    Each row is one strike with call/put OI, volume, LTP, IV, etc."""
    raw = get_nse().optionChain(symbol.lower())
    records = raw.get("records", raw) if isinstance(raw, dict) else {}
    data_rows = records.get("data", []) or raw.get("data", [])
    underlying = records.get("underlyingValue") or raw.get("underlyingValue")
    expiries = records.get("expiryDates", []) or raw.get("expiryDates", [])

    rows = []
    for item in data_rows:
        ce = item.get("CE", {}) or {}
        pe = item.get("PE", {}) or {}
        rows.append(
            {
                "strike_price": item.get("strikePrice"),
                "expiry": item.get("expiryDate"),
                "call_oi": ce.get("openInterest"),
                "call_change_oi": ce.get("changeinOpenInterest"),
                "call_volume": ce.get("totalTradedVolume"),
                "call_ltp": ce.get("lastPrice"),
                "call_iv": ce.get("impliedVolatility"),
                "put_oi": pe.get("openInterest"),
                "put_change_oi": pe.get("changeinOpenInterest"),
                "put_volume": pe.get("totalTradedVolume"),
                "put_ltp": pe.get("lastPrice"),
                "put_iv": pe.get("impliedVolatility"),
            }
        )
    result = {"symbol": symbol, "underlying": underlying, "expiries": expiries, "rows": rows}
    logger.info("Option chain: %d strike rows, underlying=%s", len(rows), underlying)
    return result