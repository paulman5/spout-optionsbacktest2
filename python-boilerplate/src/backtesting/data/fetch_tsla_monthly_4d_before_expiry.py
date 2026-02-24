#!/usr/bin/env python3
"""
Fetch TSLA monthly options data at ~4 days before expiry.

For each monthly expiration, fetches the full option chain at 3-5 days before
expiry (centered on 4 days). This complements the existing monthly data which
captures entry at ~32 days before expiry.

Output: data/TSLA/monthly_4d_before_expiry/YYYY_options_pessimistic.csv
"""

import os
import sys
import duckdb
import time
import pandas as pd
from datetime import datetime, date
from pathlib import Path
from dotenv import load_dotenv
import importlib.util

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

TICKER = 'TSLA'
YEARS_TO_PROCESS = list(range(2016, 2026))  # 2016-2025
MONTHLY_CLOSE_DAYS_RANGE = (3, 5)  # 3-5 days to expiry (centered on 4)

print("=" * 80)
print(f"FETCHING {TICKER} MONTHLY OPTIONS AT ~4 DAYS BEFORE EXPIRY")
print("=" * 80)
print(f"Years: {YEARS_TO_PROCESS[0]}-{YEARS_TO_PROCESS[-1]}")
print(f"Days to expiry range: {MONTHLY_CLOSE_DAYS_RANGE}")
print()

# ------------------------------------------------------------
# 1. Load environment variables
# ------------------------------------------------------------

print("Loading environment variables...", flush=True)
load_dotenv()

S3_ACCESS_KEY = os.getenv("MASSIVE_S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("MASSIVE_API_KEY")
S3_ENDPOINT   = os.getenv("MASSIVE_S3_ENDPOINT")
S3_BUCKET     = os.getenv("MASSIVE_S3_BUCKET")
S3_REGION     = os.getenv("MASSIVE_S3_REGION", "us-east-1")

missing = [
    name for name, value in {
        "MASSIVE_S3_ACCESS_KEY": S3_ACCESS_KEY,
        "MASSIVE_S3_SECRET_KEY": S3_SECRET_KEY,
        "MASSIVE_S3_ENDPOINT": S3_ENDPOINT,
        "MASSIVE_S3_BUCKET": S3_BUCKET,
    }.items()
    if not value
]

if missing:
    raise RuntimeError(f"Missing required env vars: {', '.join(missing)}")

print("Environment variables loaded", flush=True)

# ------------------------------------------------------------
# 2. Connect to DuckDB
# ------------------------------------------------------------

print("\nConnecting to DuckDB...", flush=True)
DB_PATH = Path(__file__).parent / "options.duckdb"

try:
    con = duckdb.connect(str(DB_PATH))
    print("DuckDB connected", flush=True)
except Exception as e:
    print(f"Error connecting to DuckDB: {e}", flush=True)
    raise

# ------------------------------------------------------------
# 3. Enable S3 support
# ------------------------------------------------------------

con.execute("INSTALL httpfs;")
con.execute("LOAD httpfs;")

endpoint_clean = S3_ENDPOINT.replace('https://', '').replace('http://', '')
con.execute(f"""
SET s3_endpoint='{endpoint_clean}';
SET s3_access_key_id='{S3_ACCESS_KEY}';
SET s3_secret_access_key='{S3_SECRET_KEY}';
SET s3_region='{S3_REGION}';
SET s3_use_ssl=true;
SET s3_url_style='path';
""")

print("DuckDB S3 configuration set", flush=True)

# ------------------------------------------------------------
# 4. Import helper functions
# ------------------------------------------------------------

monthly_path = Path(__file__).parent.parent / "weekly-monthly" / "monthly.py"
spec = importlib.util.spec_from_file_location("monthly", monthly_path)
monthly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monthly)

premium_path = Path(__file__).parent.parent / "add_premium_columns.py"
spec_premium = importlib.util.spec_from_file_location("add_premium_columns", premium_path)
premium_module = importlib.util.module_from_spec(spec_premium)
spec_premium.loader.exec_module(premium_module)

add_underlying_prices_from_csv = monthly.add_underlying_prices_from_csv
add_premium_columns = premium_module.add_premium_columns

# ------------------------------------------------------------
# 5. Helper: parse option ticker
# ------------------------------------------------------------

def parse_option_ticker(ticker: str):
    """Parse option ticker to extract symbol, expiration, type, and strike."""
    if not ticker.startswith('O:'):
        return None
    ticker = ticker[2:]
    symbol_end = 0
    for i, char in enumerate(ticker):
        if char.isdigit():
            symbol_end = i
            break
    if symbol_end == 0:
        return None
    symbol = ticker[:symbol_end]
    remaining = ticker[symbol_end:]
    if len(remaining) < 7:
        return None
    expiration_str = remaining[:6]
    option_type = remaining[6]
    strike_str = remaining[7:]
    try:
        year = 2000 + int(expiration_str[:2])
        month = int(expiration_str[2:4])
        day = int(expiration_str[4:6])
        expiration_date = date(year, month, day)
        strike = float(strike_str) / 100.0
        return {
            'symbol': symbol,
            'expiration_date': expiration_date,
            'option_type': option_type,
            'strike': strike
        }
    except (ValueError, IndexError):
        return None

# ------------------------------------------------------------
# 6. Process each year
# ------------------------------------------------------------

script_start_time = time.time()

for TEST_YEAR in YEARS_TO_PROCESS:
    year_start_time = time.time()
    print("\n" + "=" * 80)
    print(f"PROCESSING YEAR: {TEST_YEAR}")
    print("=" * 80)

    # Check if output file already exists
    base_path = Path(__file__).parent.parent.parent.parent  # python-boilerplate
    output_dir = base_path / "data" / TICKER / "monthly_4d_before_expiry"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / f"{TEST_YEAR}_options_pessimistic.csv"

    if output_file.exists():
        print(f"Skipping {TEST_YEAR} - {output_file} already exists")
        continue

    # ------------------------------------------------------------
    # 6.1. Aggregate data from S3
    # ------------------------------------------------------------

    # Use a separate table name to avoid reusing pre-filtered weekly-only data
    table_name = f"tsla_full_{TEST_YEAR}"

    print(f"\nStep 1: Aggregating data from S3 for {TEST_YEAR}...")

    # Check if table already exists in DuckDB
    table_exists = False
    try:
        result = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
        if result and result[0] > 0:
            table_exists = True
            print(f"   Table {table_name} already exists with {result[0]:,} rows")
    except:
        pass

    if not table_exists:
        print(f"   Finding files for {TEST_YEAR}...")
        all_files = con.execute(f"""
        SELECT file
        FROM glob('s3://{S3_BUCKET}/us_options_opra/day_aggs_v1/{TEST_YEAR}/*/*.csv.gz')
        ORDER BY file;
        """).fetchall()

        if not all_files:
            print(f"   No files found for {TEST_YEAR}, skipping...")
            continue

        print(f"   Found {len(all_files)} files")

        # Filter for TSLA only
        ticker_condition = f"WHERE ticker LIKE 'O:{TICKER}%'"

        print(f"   Reading and aggregating files (filtering for {TICKER})...")
        start_time = time.time()

        file_paths = [f"'{row[0]}'" for row in all_files]
        file_list = ',\n        '.join(file_paths)

        con.execute(f"""
        CREATE OR REPLACE TABLE {table_name} AS
        SELECT *
        FROM read_csv_auto([
            {file_list}
        ], compression='gzip')
        {ticker_condition};
        """)

        elapsed = time.time() - start_time
        print(f"   Finished reading files (took {elapsed:.1f}s / {elapsed/60:.1f}min)")

    # ------------------------------------------------------------
    # 6.2. Process and filter data
    # ------------------------------------------------------------

    print(f"\nStep 2: Processing and filtering data...")

    df = con.execute(f"SELECT * FROM {table_name}").df()

    if len(df) == 0:
        print(f"   No data for {TEST_YEAR}, skipping...")
        continue

    print(f"   Loaded {len(df):,} rows")

    # Parse tickers
    print(f"   Parsing option tickers...")
    parsed = df['ticker'].apply(parse_option_ticker)
    df['underlying_symbol'] = parsed.apply(lambda x: x['symbol'] if x else None)
    df['expiration_date'] = parsed.apply(lambda x: x['expiration_date'] if x else None)
    df['option_type'] = parsed.apply(lambda x: x['option_type'] if x else None)
    df['strike'] = parsed.apply(lambda x: x['strike'] if x else None)

    # Filter to TSLA only
    df = df[df['underlying_symbol'] == TICKER].copy()

    # Convert dates
    df['date_only'] = pd.to_datetime(df['window_start'] / 1_000_000_000, unit='s').dt.date
    df['expiration_date'] = pd.to_datetime(df['expiration_date'])

    # Calculate days_to_expiry
    df['days_to_expiry'] = (df['expiration_date'] - pd.to_datetime(df['date_only'])).dt.days

    # Identify monthly expirations (3rd Friday of the month)
    def is_monthly_expiration(exp_date):
        first_day = exp_date.replace(day=1)
        days_until_friday = (4 - first_day.weekday()) % 7
        first_friday = first_day.replace(day=1 + days_until_friday)
        third_friday = first_friday.replace(day=first_friday.day + 14)

        if exp_date.date() == third_friday.date():
            return True
        # Thursday before 3rd Friday (holiday adjustment)
        thursday_before = third_friday - pd.Timedelta(days=1)
        if exp_date.date() == thursday_before.date() and exp_date.dayofweek == 3:
            return True
        return False

    df['is_monthly'] = df['expiration_date'].apply(is_monthly_expiration)
    df_monthly = df[df['is_monthly']].copy()

    if len(df_monthly) == 0:
        print(f"   No monthly expirations found for {TEST_YEAR}, skipping...")
        continue

    print(f"   Found {len(df_monthly):,} rows with monthly expirations")

    # Filter to 3-5 days before expiry
    min_days, max_days = MONTHLY_CLOSE_DAYS_RANGE
    df_close = df_monthly[
        (df_monthly['days_to_expiry'] >= min_days) &
        (df_monthly['days_to_expiry'] <= max_days)
    ].copy()

    if len(df_close) == 0:
        print(f"   No data at {min_days}-{max_days} days to expiry for {TEST_YEAR}, skipping...")
        continue

    dte_dist = df_close['days_to_expiry'].value_counts().sort_index()
    print(f"   Filtered to {len(df_close):,} rows at {min_days}-{max_days} days to expiry")
    print(f"   Days to expiry distribution: {dict(dte_dist)}")

    # Add time_remaining_category
    df_close['time_remaining_category'] = 'Weekly'  # 3-5 days = Weekly category

    # Rename columns to match expected format
    df_close = df_close.rename(columns={
        'open': 'open_price',
        'close': 'close_price',
        'high': 'high_price',
        'low': 'low_price'
    })

    # ------------------------------------------------------------
    # 6.3. Match with stock prices and save
    # ------------------------------------------------------------

    print(f"\nStep 3: Matching with stock prices and saving...")

    essential_columns = [
        'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type',
        'strike', 'volume', 'open_price', 'close_price', 'high_price', 'low_price',
        'transactions', 'window_start', 'days_to_expiry', 'time_remaining_category'
    ]

    # Only keep columns that exist
    available_cols = [c for c in essential_columns if c in df_close.columns]
    ticker_data_clean = df_close[available_cols].copy()

    # Find historical stock price file
    stock_files = list((base_path / "data" / TICKER).glob("HistoricalData*.csv"))
    if stock_files:
        stock_file = stock_files[0]
        print(f"   Matching with historical stock prices from {stock_file.name}...")
        try:
            ticker_data_with_prices = add_underlying_prices_from_csv(
                ticker_data_clean,
                str(stock_file),
                symbol=TICKER,
                use_pessimistic=True
            )

            ticker_data_final = add_premium_columns(ticker_data_with_prices)
            ticker_data_final.to_csv(output_file, index=False)
            print(f"   Saved {output_file} ({len(ticker_data_final):,} rows)")
        except Exception as e:
            print(f"   Error processing: {e}")
            ticker_data_clean.to_csv(output_file, index=False)
            print(f"   Saved {output_file} ({len(ticker_data_clean):,} rows, without stock prices)")
    else:
        print(f"   No historical stock file found for {TICKER}, saving without prices")
        ticker_data_clean.to_csv(output_file, index=False)
        print(f"   Saved {output_file} ({len(ticker_data_clean):,} rows)")

    year_elapsed = time.time() - year_start_time
    print(f"\nCompleted {TEST_YEAR} in {year_elapsed:.1f}s ({year_elapsed/60:.1f}min)")

# ------------------------------------------------------------
# 7. Summary
# ------------------------------------------------------------

total_elapsed = time.time() - script_start_time
print("\n" + "=" * 80)
print("ALL DONE")
print("=" * 80)
print(f"Total time: {total_elapsed:.1f}s ({total_elapsed/60:.1f}min)")

# List output files
output_dir = base_path / "data" / TICKER / "monthly_4d_before_expiry"
output_files = sorted(output_dir.glob("*_options_pessimistic.csv"))
print(f"\nOutput files in {output_dir}:")
for f in output_files:
    size_kb = f.stat().st_size / 1024
    print(f"   {f.name} ({size_kb:.0f} KB)")
