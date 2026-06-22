"""Agentic core. Flow:
  1. The LLM classifies the user message into a tool + arguments (JSON).
  2. We call that tool (structured_query / rag_retrieval / prediction).
  3. The LLM composes a final answer grounded ONLY in the tool output.

A keyword fallback keeps routing working even if the LLM is unavailable, and the
answer step is given a COMPACT context (trimmed passages) so the local CPU LLM
responds quickly instead of timing out on long documents."""
import json
import logging
import re

from app.agent import tools
from app.agent.llm import llm
from app.config import settings

logger = logging.getLogger(__name__)

_ROUTER_SYSTEM = """You are a router for a Nifty 50 stock assistant. Choose ONE tool and
return strict JSON with keys: tool, intent, symbol, query.

Tools:
- "structured_query": exact numbers from today's data. intent must be one of
  ["price","top_gainers","top_losers","market_summary"]. Use for prices, gainers/losers,
  index level, day movement.
- "rag_retrieval": questions about announcements, annual reports, sustainability, risks,
  or any document text. Put the user's question in "query".
- "prediction": when the user asks to predict or forecast a price or direction.
- "recommendation": when the user asks which stock(s) to buy / pick / watch / invest in
  for tomorrow, or for a suggested entry/target price.

"symbol" = the NSE ticker if a specific company is named (e.g. INFY, TCS, RELIANCE, ITC),
else null. Return ONLY JSON, no prose."""

_ANSWER_SYSTEM = """You are a helpful Nifty 50 market assistant. Answer the user's question
using ONLY the retrieved information provided below. Be concise and specific, and mention
the company, document type, and date when relevant. If the retrieved information contains
an 'error' or says nothing relevant was found, say so plainly. For predictions or stock
recommendations, clearly state that it is a heuristic and NOT financial advice. Never
invent numbers that are not in the data."""

_SYMBOL_HINTS = {
    "infosys": "INFY", "tcs": "TCS", "reliance": "RELIANCE", "itc": "ITC",
    "hdfc": "HDFCBANK", "icici": "ICICIBANK", "sbi": "SBIN", "wipro": "WIPRO",
    "hcl": "HCLTECH", "airtel": "BHARTIARTL", "ntpc": "NTPC",
}


def _keyword_route(message: str) -> dict:
    m = message.lower()
    symbol = None
    for name, sym in _SYMBOL_HINTS.items():
        if name in m:
            symbol = sym
    cap = re.search(r"\b([A-Z]{2,12})\b", message)
    if not symbol and cap:
        symbol = cap.group(1)

    if any(w in m for w in ["recommend", "should i buy", "stock to buy", "buy tomorrow",
                            "worth buying", "best stock", "invest in", "which stock to buy"]):
        return {"tool": "recommendation"}
    if any(w in m for w in ["predict", "forecast", "will ", "tomorrow"]):
        return {"tool": "prediction", "symbol": symbol}
    if any(w in m for w in ["gainer", "best perform", "rose", "gained", "advanced", "rallied", "up the most"]):
        return {"tool": "structured_query", "intent": "top_gainers", "symbol": None}
    if any(w in m for w in ["loser", "worst", "fell", "declin", "dropped", "down the most", "fall"]):
        return {"tool": "structured_query", "intent": "top_losers", "symbol": None}
    if "summar" in m and "announc" not in m and "report" not in m:
        return {"tool": "structured_query", "intent": "market_summary", "symbol": None}
    if "price" in m and symbol:
        return {"tool": "structured_query", "intent": "price", "symbol": symbol}
    return {"tool": "rag_retrieval", "query": message, "symbol": symbol}


def _extract_n(message: str, default: int = 5) -> int:
    """Pull the requested count from e.g. 'top 10 gainers'. Capped to [1, 50]."""
    m = re.search(r"\b(\d{1,3})\b", message)
    return max(1, min(50, int(m.group(1)))) if m else default


def route(message: str) -> dict:
    """Keyword routing first (fast, deterministic). Only fall back to the LLM router
    for queries the keywords can't confidently classify (the rag_retrieval default),
    which removes one LLM call for the common structured/prediction/recommend queries."""
    kw = _keyword_route(message)
    if kw.get("tool") != "rag_retrieval":
        return kw
    if settings.use_llm_router:
        try:
            decision = llm.chat_json(_ROUTER_SYSTEM, message)
            if decision.get("tool") in {"structured_query", "rag_retrieval", "prediction", "recommendation"}:
                return decision
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM routing failed (%s); using keyword result", exc)
    return kw


def _call_tool(decision: dict, message: str) -> dict:
    tool = decision.get("tool")
    symbol = decision.get("symbol")
    if tool == "structured_query":
        return tools.structured_query(
            decision.get("intent", "market_summary"), symbol=symbol, n=_extract_n(message)
        )
    if tool == "prediction":
        return tools.prediction(symbol=symbol)
    if tool == "recommendation":
        return tools.recommend(n=_extract_n(message, default=3))
    return tools.rag_retrieval(decision.get("query") or message, symbol=symbol)


def _format_context(tool: str, tool_output: dict) -> str:
    """Compact RAG context: top 3 passages, trimmed, so the local model answers fast."""
    passages = tool_output.get("passages", [])
    if not passages:
        return "No relevant documents were found in the database."
    blocks = []
    for i, p in enumerate(passages[:3], 1):
        meta = p.get("metadata", {})
        snippet = " ".join((p.get("text") or "").split())[:400]
        blocks.append(
            f"[{i}] {meta.get('company', '')} — {meta.get('doc_type', '')} "
            f"({meta.get('update_date', '')}); subject: {meta.get('subject', '')}\n{snippet}"
        )
    return "\n\n".join(blocks)


def _pct(v) -> str:
    return f"{v:+.2f}%" if isinstance(v, (int, float)) else "n/a"


def _format_answer(tool: str, out: dict) -> str:
    """Deterministic, instant natural-language answers for data tools — no LLM, so no
    timeouts, no raw JSON, and no hallucinated numbers."""
    if not isinstance(out, dict):
        return str(out)
    if out.get("error"):
        return out["error"]
    date = out.get("date", "")

    if tool == "structured_query":
        res = out.get("result")
        if isinstance(res, list):  # gainers / losers
            lines = [f"{i}. {r['symbol']} — {_pct(r.get('pct_change'))} (₹{r.get('last_price')})"
                     for i, r in enumerate(res, 1)]
            return f"As of {date}:\n" + "\n".join(lines)
        if isinstance(res, dict):  # single stock price
            return (f"{res.get('company') or res.get('symbol')} ({res.get('symbol')}) last traded at "
                    f"₹{res.get('last_price')} ({_pct(res.get('pct_change'))}) as of {date}.")
        if "index" in out:  # market summary
            idx = out.get("index") or {}
            g = ", ".join(f"{x['symbol']} ({_pct(x.get('pct_change'))})" for x in out.get("top_gainers", []))
            l = ", ".join(f"{x['symbol']} ({_pct(x.get('pct_change'))})" for x in out.get("top_losers", []))
            return (f"On {date}, the Nifty 50 closed at {idx.get('last_price')} ({_pct(idx.get('pct_change'))}), "
                    f"ranging {idx.get('day_low')}–{idx.get('day_high')}. Top gainers: {g}. Top losers: {l}.")

    if tool == "prediction":
        if "projected_next_close" in out:
            return (f"Heuristic projection for {out.get('symbol')}: next close ≈ "
                    f"₹{out['projected_next_close']} (direction: {out.get('naive_direction')}). "
                    f"{out.get('disclaimer', '')}")
        return (f"Heuristic: {out.get('target')} is projected to go {out.get('naive_direction')} "
                f"tomorrow. {out.get('disclaimer', '')}")

    if tool == "recommendation":
        picks = out.get("picks", [])
        lines = [f"{i}. {p['symbol']} — today {_pct(p.get('today_change_pct'))}, entry ₹{p.get('suggested_entry')}, "
                 f"naive target ₹{p.get('naive_target_tomorrow')}" for i, p in enumerate(picks, 1)]
        return f"Heuristic momentum picks for {date}:\n" + "\n".join(lines) + f"\n{out.get('disclaimer', '')}"

    return json.dumps(out, default=str)


def _fallback(tool: str, tool_output: dict) -> str:
    """Readable answer if the RAG LLM call fails — never raw JSON for the user."""
    passages = tool_output.get("passages", [])
    if not passages:
        return "I couldn't find any relevant documents for that question."
    lines = ["Here is what I found in the most recent filings:"]
    for p in passages[:3]:
        meta = p.get("metadata", {})
        subj = meta.get("subject") or ""
        lines.append(f"- {meta.get('company', '')} ({meta.get('update_date', '')}): {subj}")
    return "\n".join(lines)


def answer(message: str) -> dict:
    decision = route(message)
    tool = decision.get("tool")
    tool_output = _call_tool(decision, message)

    # Data tools are formatted in code (instant, clean, exact). Only RAG needs the LLM.
    if tool != "rag_retrieval":
        return {"answer": _format_answer(tool, tool_output), "tool_used": tool, "tool_output": tool_output}

    context = _format_context(tool, tool_output)
    try:
        final = llm.chat(
            _ANSWER_SYSTEM,
            f"User question: {message}\n\nRetrieved information:\n{context}",
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM answer composition failed: %s", exc)
        final = _fallback(tool, tool_output)
    return {"answer": final, "tool_used": tool, "tool_output": tool_output}