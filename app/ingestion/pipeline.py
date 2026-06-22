"""End-to-end ingestion pipeline:

  scrape -> clean -> (download PDF -> extract/OCR -> chunk) -> embed -> store
  structured facts -> MongoDB ; embeddings -> Qdrant ; everything logged to MongoDB.

Run via `python run_pipeline.py` or POST /run-ingestion.
"""
import logging
from datetime import date


from app.config import settings
from app.ingestion.chunker import chunk_text
from app.ingestion.embedder import embed_passages
from app.ingestion.pdf_extract import download_pdf, extract_text
from app.scrapers.company_docs import documents_updated_today
from app.scrapers.equities import fetch_nifty50_equities
from app.scrapers.option_chain import fetch_option_chain
from app.storage.mongo import mongo
from app.storage.vectorstore import vector_store

logger = logging.getLogger(__name__)


def _equities_summary_text(run_date: str, rows: list[dict]) -> str:
    """A compact natural-language snapshot of the day, embedded so that broad
    questions ('summarize today's movement') have something to retrieve."""
    stocks = [r for r in rows if not r["is_index"] and r.get("pct_change") is not None]
    gainers = sorted(stocks, key=lambda r: r["pct_change"], reverse=True)[:5]
    losers = sorted(stocks, key=lambda r: r["pct_change"])[:5]
    index = next((r for r in rows if r["is_index"]), None)
    lines = [f"Nifty 50 market snapshot for {run_date}."]
    if index:
        lines.append(f"The Nifty 50 index is at {index['last_price']} ({index['pct_change']}%).")
    lines.append("Top gainers: " + ", ".join(f"{g['symbol']} ({g['pct_change']}%)" for g in gainers))
    lines.append("Top losers: " + ", ".join(f"{l['symbol']} ({l['pct_change']}%)" for l in losers))
    return "\n".join(lines)


def run(trigger: str = "manual") -> dict:
    run_date = date.today().isoformat()
    log_id = mongo.start_log(trigger)
    summary = {
        "run_date": run_date,
        "equities_rows": 0,
        "option_chain_rows": 0,
        "pdfs_ingested": 0,
        "chunks_added": 0,
        "errors": [],
    }
    logger.info("=== Ingestion run %s (trigger=%s) ===", run_date, trigger)

    # 1) Structured: Nifty 50 equities ------------------------------------------------
    try:
        rows = fetch_nifty50_equities()
        summary["equities_rows"] = mongo.upsert_equities(run_date, rows)
        snapshot = _equities_summary_text(run_date, rows)
        vecs = embed_passages([snapshot])
        summary["chunks_added"] += vector_store.upsert(
            vecs, [snapshot],
            [{"company": "NIFTY 50", "doc_type": "market_summary", "date": run_date}],
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("equities stage failed")
        summary["errors"].append(f"equities: {exc}")

    # 2) Structured: option chain -----------------------------------------------------
    try:
        oc = fetch_option_chain("NIFTY")
        summary["option_chain_rows"] = mongo.upsert_option_chain(run_date, oc)
    except Exception as exc:  # noqa: BLE001
        logger.exception("option chain stage failed")
        summary["errors"].append(f"option_chain: {exc}")

    # 3) Unstructured: company documents updated today --------------------------------
    if settings.ingest_pdfs:
        try:
            symbols = [r["symbol"] for r in mongo.equities_for(run_date) if r["symbol"] != "NIFTY 50"]
            for symbol in symbols[: settings.max_companies]:
                for doc in documents_updated_today(symbol, today=date.today()):
                    try:
                        path = download_pdf(doc["url"])
                        text = extract_text(path)
                        chunks = chunk_text(text)
                        if not chunks:
                            continue
                        metas = [
                            {
                                "company": symbol,
                                "company_name": doc.get("company_name") or symbol,
                                "doc_type": doc["doc_type"],
                                "source_url": doc["url"],
                                "subject": doc.get("subject"),
                                "update_date": str(doc["date"]) if doc.get("date") else None,
                                "chunk_index": i,
                            }
                            for i in range(len(chunks))
                        ]
                        vecs = embed_passages(chunks)
                        summary["chunks_added"] += vector_store.upsert(vecs, chunks, metas)
                        mongo.record_document(
                            {
                                "symbol": symbol,
                                "company_name": doc.get("company_name") or symbol,
                                "doc_type": doc["doc_type"],
                                "source_url": doc["url"],
                                "subject": doc.get("subject"),
                                "update_date": str(doc["date"]) if doc.get("date") else None,
                                "local_path": path,
                                "num_chunks": len(chunks),
                            }
                        )
                        summary["pdfs_ingested"] += 1
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("doc ingest failed (%s): %s", symbol, exc)
                        summary["errors"].append(f"{symbol} doc: {exc}")
        except Exception as exc:  # noqa: BLE001
            logger.exception("document stage failed")
            summary["errors"].append(f"documents: {exc}")

    status = "success" if not summary["errors"] else "partial"
    mongo.finish_log(log_id, summary, status=status)
    logger.info("=== Run complete: %s ===", summary)
    return {"status": status, **summary}


if __name__ == "__main__":
    import json

    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(trigger="cli"), indent=2, default=str))