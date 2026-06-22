"""Quick check that NSE scraping works — needs NO database. Run:  python test_nse.py

It hits the two structured endpoints and prints a sample, so you can confirm the
scraper before running the full pipeline."""
import logging

logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> None:
    from app.scrapers.equities import fetch_nifty50_equities
    from app.scrapers.option_chain import fetch_option_chain

    print("\n[1/2] Nifty 50 equities ...")
    rows = fetch_nifty50_equities()
    stocks = [r for r in rows if not r["is_index"]]
    print(f"      OK — {len(stocks)} companies fetched")
    if stocks:
        s = stocks[0]
        print(f"      sample: {s['symbol']}  price={s['last_price']}  change%={s['pct_change']}")
    gainers = sorted([r for r in stocks if r.get("pct_change") is not None],
                     key=lambda r: r["pct_change"], reverse=True)[:3]
    print("      top 3 gainers:", ", ".join(f"{g['symbol']} ({g['pct_change']}%)" for g in gainers))

    print("\n[2/2] NIFTY option chain ...")
    oc = fetch_option_chain("NIFTY")
    print(f"      OK — underlying={oc['underlying']}  strike rows={len(oc['rows'])}")

    print("\nNSE scraping works. You can now run:  python run_pipeline.py")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"\nFAILED: {exc}")
        print("If this is a 401/403/404 after retries, NSE may be rate-limiting your IP. "
              "Wait a minute, increase REQUEST_DELAY in .env, and try again. "
              "NSE is most reliable during Indian market hours from a residential connection.")
        raise SystemExit(1)
