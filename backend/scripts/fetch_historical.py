"""
One-time script to generate data/seed_historical.sql.gz from live sources.
Run AFTER verifying scheme_codes against live NAVAll.txt.

REQUIRES MANUAL VERIFICATION — scheme_codes in constants.py are placeholders.

Usage (from backend/):
    python scripts/fetch_historical.py

Steps:
  1. Fetch NAV history for each fund via AMFI (90-day window loop)
  2. Fetch MCWB constituent data for each benchmark
  3. Fetch NSE Bhavcopy for each trading day
  4. Compute benchmark_monthly_returns from constituents × stock_prices
  5. pg_dump → data/seed_historical.sql.gz

Full implementation deferred to M2 (Data Ingestion milestone).
"""
print("fetch_historical.py: M2 not yet implemented.")
print("See ingestion/ module for AMFI, MCWB, and Bhavcopy pipelines.")
