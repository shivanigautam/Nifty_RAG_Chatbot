"""Agent tools. Each is a plain function returning a dict the LLM uses to compose
the final answer. The key design rule: numbers come from MongoDB (structured_query),
narrative comes from the vector store (rag_retrieval). Never confuse the two."""
import logging

from app.ingestion.embedder import embed_query
from app.storage.mongo import mongo
from app.storage.vectorstore import vector_store

logger = logging.getLogger(__name__)


def _latest_equities() -> tuple[str | None, list[dict]]:
    d = mongo.latest_date("equity")
    if not d:
        return None, []
    rows = [r for r in mongo.equities_for(d) if r.get("symbol") != "NIFTY 50"]
    return d, rows


# ---- Tool 1: structured_query (facts from MongoDB) --------------------------------
def structured_query(intent: str, symbol: str | None = None, n: int = 5) -> dict:
    """intent in {price, top_gainers, top_losers, market_summary}."""
    run_date, rows = _latest_equities()
    if not rows:
        return {"error": "No structured data yet. Run the ingestion pipeline first."}

    if intent == "price" and symbol:
        match = next((r for r in rows if r["symbol"].upper() == symbol.upper()), None)
        if not match:
            return {"error": f"{symbol} not found in latest Nifty 50 data."}
        return {"date": run_date, "result": match}

    scored = [r for r in rows if r.get("pct_change") is not None]
    if intent == "top_gainers":
        top = sorted(scored, key=lambda r: r["pct_change"], reverse=True)[:n]
        return {"date": run_date, "result": [{"symbol": r["symbol"], "pct_change": r["pct_change"],
                                              "last_price": r["last_price"]} for r in top]}
    if intent == "top_losers":
        bottom = sorted(scored, key=lambda r: r["pct_change"])[:n]
        return {"date": run_date, "result": [{"symbol": r["symbol"], "pct_change": r["pct_change"],
                                             "last_price": r["last_price"]} for r in bottom]}

    # market_summary
    index_row = mongo.facts.find_one({"date": run_date, "kind": "equity", "symbol": "NIFTY 50"}, {"_id": 0})
    gainers = sorted(scored, key=lambda r: r["pct_change"], reverse=True)[:3]
    losers = sorted(scored, key=lambda r: r["pct_change"])[:3]
    return {
        "date": run_date,
        "index": index_row,
        "top_gainers": [{"symbol": r["symbol"], "pct_change": r["pct_change"]} for r in gainers],
        "top_losers": [{"symbol": r["symbol"], "pct_change": r["pct_change"]} for r in losers],
    }


# ---- Tool 2: rag_retrieval (semantic search over vector DB) -----------------------
def rag_retrieval(query: str, symbol: str | None = None, top_k: int = 5) -> dict:
    qvec = embed_query(query)
    flt = {"company": symbol.upper()} if symbol else None
    hits = vector_store.search(qvec, top_k=top_k, flt=flt)
    return {"query": query, "passages": hits}


# ---- Tool 3: prediction (heuristic; accuracy explicitly does not matter) ----------
def prediction(symbol: str | None = None) -> dict:
    """Naive momentum heuristic on the latest change. Clearly labelled as non-advice."""
    run_date, rows = _latest_equities()
    if not rows:
        return {"error": "No structured data yet. Run the ingestion pipeline first."}
    if symbol:
        match = next((r for r in rows if r["symbol"].upper() == symbol.upper()), None)
        if not match:
            return {"error": f"{symbol} not found."}
        pct = match.get("pct_change") or 0
        direction = "up" if pct >= 0 else "down"
        projected = round((match.get("last_price") or 0) * (1 + pct / 100 * 0.5), 2)
        return {"date": run_date, "symbol": symbol, "naive_direction": direction,
                "projected_next_close": projected,
                "disclaimer": "Heuristic only — not financial advice."}
    index_row = mongo.facts.find_one({"date": run_date, "kind": "equity", "symbol": "NIFTY 50"}, {"_id": 0})
    pct = (index_row or {}).get("pct_change") or 0
    return {"date": run_date, "target": "NIFTY 50",
            "naive_direction": "up" if pct >= 0 else "down",
            "disclaimer": "Heuristic only — not financial advice."}


# ---- Tool 4: recommendation (heuristic "what to watch tomorrow"; NOT advice) -------
def recommend(n: int = 3) -> dict:
    """Naive momentum-based picks for tomorrow with a projected target price.
    For demonstration only — accuracy is out of scope and this is NOT financial advice."""
    run_date, rows = _latest_equities()
    if not rows:
        return {"error": "No structured data yet. Run the ingestion pipeline first."}
    scored = [r for r in rows if r.get("pct_change") is not None and r.get("last_price")]
    top = sorted(scored, key=lambda r: r["pct_change"], reverse=True)[:n]
    picks = [
        {
            "symbol": r["symbol"],
            "last_price": r["last_price"],
            "today_change_pct": r["pct_change"],
            "suggested_entry": r["last_price"],
            # continue half of today's momentum as a naive next-day target
            "naive_target_tomorrow": round(r["last_price"] * (1 + r["pct_change"] / 100 * 0.5), 2),
        }
        for r in top
    ]
    return {
        "date": run_date,
        "picks": picks,
        "disclaimer": "Heuristic momentum ranking for demonstration only — NOT financial advice.",
    }