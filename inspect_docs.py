"""Shows the real shape of NSE's announcement / annual-report records so we can map
url/date fields correctly. Run:  python inspect_docs.py  (needs no database)."""
import json
import logging

logging.basicConfig(level="WARNING")

SYMBOL = "INFY"


def main() -> None:
    from app.scrapers.nse_session import nse

    for label, path in [
        ("ANNOUNCEMENTS", "/api/corporate-announcements"),
        ("ANNUAL REPORTS", "/api/annual-reports"),
    ]:
        print(f"\n===== {label} ({SYMBOL}) =====")
        try:
            data = nse.get_json(path, params={"index": "equities", "symbol": SYMBOL})
        except Exception as exc:  # noqa: BLE001
            print("  fetch failed:", exc)
            continue
        # find the list of records
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get("data") or data.get("rows") or []
            if isinstance(items, dict):
                items = items.get("data", [])
        else:
            items = []
        print(f"  total records: {len(items)}")
        if items:
            print("  first record keys:", list(items[0].keys()))
            print("  first record sample:")
            print(json.dumps(items[0], indent=2, default=str)[:1200])


if __name__ == "__main__":
    main()