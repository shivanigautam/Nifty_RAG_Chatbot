"""Per-company documents: corporate announcements and annual reports. These endpoints
work through the curl_cffi session. (BRSR was removed — NSE's BRSR endpoint is dead
and annual reports already cover sustainability content.)

We ingest documents updated within DOC_LOOKBACK_DAYS. If a company has none that
recent, we optionally seed the most-recent few so the vector store has real content
to search (controlled by DOC_SEED_PER_COMPANY)."""
import logging
from datetime import date, datetime, timedelta

from app.config import settings
from app.scrapers.nse_session import nse

logger = logging.getLogger(__name__)

# NSE uses different field names across endpoints; try the common ones in order.
_DATE_FIELDS = ["an_dt", "broadcast_dttm", "disseminationDateTime", "sort_date",
                "dissemDT", "sm_dt", "date", "submissionDate", "exchdisstime"]
_URL_FIELDS = ["attchmntFile", "fileName", "fileLink", "file", "attachmentFile", "csvFile"]
_SUBJECT_FIELDS = ["subject", "desc", "attchmntText", "smName", "comp", "attachmentText"]

# BRSR filings appear in the corporate-filings feed (NSE's dedicated BRSR API endpoint
# is dead). We detect them by subject keyword and re-tag them as doc_type 'brsr'.
_BRSR_KEYWORDS = ("business responsibility", "brsr", "sustainability report",
                  "sustainability reporting")


def _first(d: dict, fields: list[str]):
    for f in fields:
        v = d.get(f)
        if v:
            return v
    return None


def _parse_date(value) -> date | None:
    if not value:
        return None
    value = str(value).strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%d %b %Y",
                "%d-%b-%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    if value.isdigit() and len(value) == 4:        # year only (annual reports)
        return date(int(value), 3, 31)
    return None


def fetch_announcements(symbol: str) -> list[dict]:
    data = nse.get_json("/api/corporate-announcements", params={"index": "equities", "symbol": symbol})
    items = data if isinstance(data, list) else data.get("data", data.get("rows", []))
    return [
        {
            "doc_type": "announcement",
            "symbol": symbol,
            "company_name": _first(it, ["sm_name", "companyName", "smName"]),
            "subject": _first(it, _SUBJECT_FIELDS),
            "url": _first(it, _URL_FIELDS),
            "date": _parse_date(_first(it, _DATE_FIELDS)),
        }
        for it in (items or [])
    ]


def fetch_annual_reports(symbol: str) -> list[dict]:
    data = nse.get_json("/api/annual-reports", params={"index": "equities", "symbol": symbol})
    container = data.get("data", data) if isinstance(data, dict) else data
    items = container if isinstance(container, list) else container.get("data", [])
    return [
        {
            "doc_type": "annual_report",
            "symbol": symbol,
            "company_name": it.get("companyName"),
            "subject": f"Annual report {it.get('fromYr', '')}-{it.get('toYr', '')}".strip(),
            "url": _first(it, _URL_FIELDS),
            "date": _parse_date(_first(it, _DATE_FIELDS)),
        }
        for it in (items or [])
    ]


def brsr_from_announcements(announcements: list[dict]) -> list[dict]:
    """Detect Business Responsibility & Sustainability Report filings within the
    announcements feed and re-tag them as doc_type 'brsr'."""
    out = []
    for d in announcements:
        subject = (d.get("subject") or "").lower()
        if any(k in subject for k in _BRSR_KEYWORDS):
            out.append({**d, "doc_type": "brsr"})
    return out


def documents_updated_today(symbol: str, today: date | None = None) -> list[dict]:
    """Documents to ingest for a company: those updated within DOC_LOOKBACK_DAYS,
    falling back to the most-recent few (seed) so the vector store isn't empty.
    Covers announcements, annual reports, and BRSR. (Name kept for pipeline compat.)"""
    today = today or date.today()
    cutoff = today - timedelta(days=settings.doc_lookback_days)

    docs: list[dict] = []
    announcements: list[dict] = []
    try:
        announcements = fetch_announcements(symbol)
        docs += announcements
    except Exception as exc:  # noqa: BLE001 - one source failing must not stop the run
        logger.warning("announcements failed for %s: %s", symbol, exc)
    try:
        docs += fetch_annual_reports(symbol)
    except Exception as exc:  # noqa: BLE001
        logger.warning("annual reports failed for %s: %s", symbol, exc)
    docs += brsr_from_announcements(announcements)  # BRSR (derived from filings)

    with_url = [d for d in docs if d.get("url")]
    recent = [d for d in with_url if d.get("date") and d["date"] >= cutoff]
    recent.sort(key=lambda d: d["date"], reverse=True)  # newest first

    if recent:
        capped = recent[: settings.doc_max_per_company]
        logger.info("%s: %d recent documents (<= %dd), ingesting %d (of %d total)",
                    symbol, len(recent), settings.doc_lookback_days, len(capped), len(docs))
        return capped

    if settings.doc_seed_per_company > 0 and with_url:
        seed = with_url[: settings.doc_seed_per_company]
        logger.info("%s: no docs in last %dd; seeding %d most-recent with a URL",
                    symbol, settings.doc_lookback_days, len(seed))
        return seed

    logger.info("%s: no ingestable documents (of %d total)", symbol, len(docs))
    return []