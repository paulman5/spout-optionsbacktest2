#!/usr/bin/env python3
"""
Fetch META monthly options data from S3 for 2016-2025 with holiday rule book.
- Expiration: 3rd Friday of each month
- Entry days: 28-31 days before expiration
- Apply holiday rule book to try every possibility for each month
- Save to python-boilerplate/data/META/monthly/{YEAR}_options_pessimistic.csv
"""

import os
import sys
import duckdb
import time
import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta
from pathlib import Path
from dotenv import load_dotenv
import re

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

TICKER = 'META'
YEARS = list(range(2016, 2026))  # 2016-2025
MONTHLY_ENTRY_DAYS_RANGE = (28, 31)  # Entry days range: 28-31 days to expiry

# Market holidays by year (2016-2025)
MARKET_HOLIDAYS = {
    2016: [
        date(2016, 1, 1), date(2016, 1, 18), date(2016, 2, 15), date(2016, 3, 25),
        date(2016, 5, 30), date(2016, 7, 4), date(2016, 9, 5), date(2016, 11, 24),
        date(2016, 12, 26),
    ],
    2017: [
        date(2017, 1, 2), date(2017, 1, 16), date(2017, 2, 20), date(2017, 4, 14),
        date(2017, 5, 29), date(2017, 7, 4), date(2017, 9, 4), date(2017, 11, 23),
        date(2017, 12, 25),
    ],
    2018: [
        date(2018, 1, 1), date(2018, 1, 15), date(2018, 2, 19), date(2018, 3, 30),
        date(2018, 5, 28), date(2018, 7, 4), date(2018, 9, 3), date(2018, 11, 22),
        date(2018, 12, 25),
    ],
    2019: [
        date(2019, 1, 1), date(2019, 1, 21), date(2019, 2, 18), date(2019, 4, 19),
        date(2019, 5, 27), date(2019, 7, 4), date(2019, 9, 2), date(2019, 11, 28),
        date(2019, 12, 25),
    ],
    2020: [
        date(2020, 1, 1), date(2020, 1, 20), date(2020, 2, 17), date(2020, 4, 10),
        date(2020, 5, 25), date(2020, 7, 3), date(2020, 9, 7), date(2020, 11, 26),
        date(2020, 12, 25),
    ],
    2021: [
        date(2021, 1, 1), date(2021, 1, 18), date(2021, 2, 15), date(2021, 4, 2),
        date(2021, 5, 31), date(2021, 7, 5), date(2021, 9, 6), date(2021, 11, 25),
        date(2021, 12, 24),
    ],
    2022: [
        date(2022, 1, 17), date(2022, 2, 21), date(2022, 4, 15), date(2022, 5, 30),
        date(2022, 6, 20), date(2022, 7, 4), date(2022, 9, 5), date(2022, 11, 24),
        date(2022, 12, 26),
    ],
    2023: [
        date(2023, 1, 2), date(2023, 1, 16), date(2023, 2, 20), date(2023, 4, 7),
        date(2023, 5, 29), date(2023, 6, 19), date(2023, 7, 4), date(2023, 9, 4),
        date(2023, 11, 23), date(2023, 12, 25),
    ],
    2024: [
        date(2024, 1, 1), date(2024, 1, 15), date(2024, 2, 19), date(2024, 3, 29),
        date(2024, 5, 27), date(2024, 6, 19), date(2024, 7, 4), date(2024, 9, 2),
        date(2024, 11, 28), date(2024, 12, 25),
    ],
    2025: [
        date(2025, 1, 1), date(2025, 1, 20), date(2025, 2, 17), date(2025, 4, 18),
        date(2025, 5, 26), date(2025, 6, 19), date(2025, 7, 4), date(2025, 9, 1),
        date(2025, 11, 27), date(2025, 12, 25),
    ],
}

def get_holidays_by_day(year):
    """Get holidays categorized by day of week for a given year."""
    all_holidays = MARKET_HOLIDAYS.get(year, [])
    monday_holidays = [d for d in all_holidays if d.weekday() == 0]
    thursday_holidays = [d for d in all_holidays if d.weekday() == 3]
    friday_holidays = [d for d in all_holidays if d.weekday() == 4]
    return monday_holidays, thursday_holidays, friday_holidays

def is_third_friday(exp_date):
    """Check if expiration date is the 3rd Friday of the month."""
    if isinstance(exp_date, pd.Timestamp):
        exp_date = exp_date.date()
    elif isinstance(exp_date, date):
        pass
    else:
        exp_date = pd.to_datetime(exp_date).date()
    
    first_day = exp_date.replace(day=1)
    days_until_friday = (4 - first_day.weekday()) % 7
    first_friday = first_day + timedelta(days=days_until_friday)
    third_friday = first_friday + timedelta(days=14)
    return exp_date == third_friday

def parse_option_ticker(ticker: str):
    """Parse option ticker format: O:META180126C00197500"""
    try:
        if ticker.startswith('O:'):
            ticker = ticker[2:]
        
        match = re.match(r'([A-Z]+)(\d{6})([CP])(\d+)', ticker)
        if not match:
            return None
        
        symbol = match.group(1)
        date_str = match.group(2)
        option_type = match.group(3)
        strike_str = match.group(4)
        
        year = 2000 + int(date_str[:2])
        month = int(date_str[2:4])
        day = int(date_str[4:6])
        expiration_date = date(year, month, day)
        
        strike_raw = float(strike_str) / 1000.0
        strike = strike_raw
        
        return {
            'symbol': symbol,
            'expiration_date': expiration_date,
            'option_type': option_type,
            'strike': strike
        }
    except (ValueError, IndexError):
        return None

print("=" * 120)
print("FETCHING META MONTHLY OPTIONS DATA (2016-2025)")
print("=" * 120)
print(f"Ticker: {TICKER}")
print(f"Years: {YEARS[0]}-{YEARS[-1]}")
print(f"Entry days: {MONTHLY_ENTRY_DAYS_RANGE[0]}-{MONTHLY_ENTRY_DAYS_RANGE[1]} days to expiry")
print(f"Expiration: 3rd Friday of each month")
print(f"Holiday rule book: Try every possibility for each month")
print()

# Load environment variables
print("📋 Loading environment variables...", flush=True)
base_path = Path(__file__).parent
load_dotenv()
load_dotenv(base_path / ".env")
load_dotenv(base_path / "python-boilerplate" / ".env")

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

print("✅ Environment variables loaded", flush=True)

# Connect to DuckDB
print("\n🔌 Connecting to DuckDB...", flush=True)
DB_PATH = Path(__file__).parent / "python-boilerplate" / "options.duckdb"

try:
    con = duckdb.connect(str(DB_PATH))
    print(f"✅ DuckDB connected ({DB_PATH})", flush=True)
except Exception as e:
    print(f"❌ Error connecting to DuckDB: {e}", flush=True)
    raise

# Enable S3 support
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

# Output directory
output_dir = Path(__file__).parent / "python-boilerplate" / "data" / TICKER / "monthly"
output_dir.mkdir(parents=True, exist_ok=True)

# Process each year
for TEST_YEAR in YEARS:
    print("\n" + "=" * 120)
    print(f"PROCESSING {TICKER} {TEST_YEAR}")
    print("=" * 120)
    
    output_file = output_dir / f"{TEST_YEAR}_options_pessimistic.csv"
    
    # Check if file already exists
    if output_file.exists():
        print(f"   ⚠️  File already exists: {output_file.name}")
        print(f"   ℹ️  Will overwrite with fresh data...")
    
    # Determine which years to load (need previous year for entries in Dec that expire in Jan)
    years_to_load = [TEST_YEAR - 1, TEST_YEAR] if TEST_YEAR > 2016 else [TEST_YEAR]
    
    # Load data for each year
    tables_to_load = []
    for year in years_to_load:
        table_name = f"options_{TICKER}_{year}_monthly"
        
        # Check if table exists
        try:
            result = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
            if result[0] > 0:
                print(f"   ✅ Table {table_name} already exists with {result[0]:,} rows", flush=True)
                continue
        except:
            pass
        
        tables_to_load.append((year, table_name))
    
    if tables_to_load:
        # Load data for each year that doesn't exist
        for year, table_name in tables_to_load:
            print(f"   🔍 Finding files for {year}...", flush=True)
            
            max_retries = 5
            retry_delay = 10
            all_files = None
            
            for attempt in range(max_retries):
                try:
                    all_files = con.execute(f"""
                    SELECT file 
                    FROM glob('s3://{S3_BUCKET}/us_options_opra/day_aggs_v1/{year}/*/*.csv.gz')
                    ORDER BY file;
                    """).fetchall()
                    break
                except Exception as e:
                    if attempt < max_retries - 1:
                        print(f"   ⚠️  S3 connection error (attempt {attempt + 1}/{max_retries}), retrying in {retry_delay}s...", flush=True)
                        time.sleep(retry_delay)
                        retry_delay *= 2
                    else:
                        print(f"   ❌ Could not connect to S3 after {max_retries} attempts: {e}", flush=True)
                        print(f"   ⚠️  Skipping {TICKER} {year}", flush=True)
                        all_files = None
                        break
            
            if not all_files:
                print(f"   ⚠️  No files found for {year}, skipping...", flush=True)
                continue
            
            print(f"   ✅ Found {len(all_files)} files for {year}", flush=True)
            
            # Build WHERE clause for ticker filtering (META or FB)
            ticker_condition = f"(ticker LIKE 'O:{TICKER}%' OR ticker LIKE 'O:FB%')"
            where_clause = f"WHERE ({ticker_condition})"
            
            print(f"   ⏳ Reading and aggregating files for {year} (filtering for {TICKER}/FB)...", flush=True)
            start_time = time.time()
            
            try:
                file_paths = [f"'{row[0]}'" for row in all_files]
                file_list = ',\n        '.join(file_paths)
                
                con.execute(f"""
                CREATE OR REPLACE TABLE {table_name} AS
                SELECT *
                FROM read_csv_auto([
                    {file_list}
                ], compression='gzip')
                {where_clause};
                """)
                
                elapsed = time.time() - start_time
                result = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
                print(f"   ✅ Finished reading files for {year} (took {elapsed:.1f}s) - Loaded {result[0]:,} rows", flush=True)
            except Exception as e:
                print(f"   ❌ Could not load data for {year}: {e}", flush=True)
                print(f"   ⚠️  Skipping {TICKER} {year}", flush=True)
                continue
    
    # Load and combine data from all years
    print(f"   🔧 Processing data for {TEST_YEAR}...", flush=True)
    try:
        dfs = []
        for year in years_to_load:
            table_name = f"options_{TICKER}_{year}_monthly"
            try:
                year_df = con.execute(f"SELECT * FROM {table_name}").df()
                if len(year_df) > 0:
                    dfs.append(year_df)
                    print(f"   Loaded {len(year_df):,} rows from {year}", flush=True)
            except:
                print(f"   ⚠️  Could not load table for {year}, skipping...", flush=True)
        
        if not dfs:
            print(f"   ⚠️  No data found for {TICKER} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        df = pd.concat(dfs, ignore_index=True)
        print(f"   Combined data: {len(df):,} total rows", flush=True)
        
        if len(df) == 0:
            print(f"   ⚠️  No data found for {TICKER} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        # Parse tickers
        parsed = df['ticker'].apply(parse_option_ticker)
        df['underlying_symbol'] = parsed.apply(lambda x: x['symbol'] if x else None)
        df['expiration_date'] = parsed.apply(lambda x: x['expiration_date'] if x else None)
        df['option_type'] = parsed.apply(lambda x: x['option_type'] if x else None)
        df['strike'] = parsed.apply(lambda x: x['strike'] if x else None)
        
        # Filter to META/FB (FB was renamed to META in 2022, but data may have both)
        print(f"   Filtering to {TICKER}/FB...", flush=True)
        before_filter = len(df)
        # For 2016-2021, use FB; for 2022+, use META
        if TEST_YEAR < 2022:
            df = df[df['underlying_symbol'] == 'FB'].copy()
            symbol_used = 'FB'
        else:
            df = df[df['underlying_symbol'] == TICKER].copy()
            symbol_used = TICKER
        after_filter = len(df)
        print(f"   ✅ Filtered from {before_filter:,} to {after_filter:,} rows ({symbol_used} only)", flush=True)
        
        if len(df) == 0:
            print(f"   ⚠️  No data found for {symbol_used} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        # Filter to calls only
        df = df[df['option_type'] == 'C'].copy()
        print(f"   Filtered to calls: {len(df):,} rows", flush=True)
        
        if len(df) == 0:
            print(f"   ⚠️  No call options found for {symbol_used} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        # Convert window_start to date_only
        df['date_only'] = pd.to_datetime(df['window_start'] / 1_000_000_000, unit='s').dt.date
        df['expiration_date'] = pd.to_datetime(df['expiration_date'])
        
        # Calculate days_to_expiry
        df['days_to_expiry'] = (df['expiration_date'] - pd.to_datetime(df['date_only'])).dt.days
        
        # Filter to monthly options (3rd Friday)
        df['is_third_friday'] = df['expiration_date'].apply(is_third_friday)
        df_monthly = df[df['is_third_friday']].copy()
        print(f"   Filtered to monthly options (3rd Friday): {len(df_monthly):,} rows", flush=True)
        
        if len(df_monthly) == 0:
            print(f"   ⚠️  No monthly options found for {symbol_used} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        # Filter to expirations in the target year
        df_monthly = df_monthly[pd.to_datetime(df_monthly['expiration_date']).dt.year == TEST_YEAR].copy()
        print(f"   Filtered to {TEST_YEAR} expirations: {len(df_monthly):,} rows", flush=True)
        
        if len(df_monthly) == 0:
            print(f"   ⚠️  No {TEST_YEAR} expirations found, skipping...", flush=True)
            continue
        
        # Get holidays for the year
        MONDAY_HOLIDAYS, THURSDAY_HOLIDAYS, FRIDAY_HOLIDAYS = get_holidays_by_day(TEST_YEAR)
        all_holidays = set(MARKET_HOLIDAYS.get(TEST_YEAR, []))
        
        # Apply holiday rule book - try every possibility for each month
        print(f"\n📊 Applying holiday rule book (trying every possibility for each month)...", flush=True)
        
        df_monthly['date_only_dt'] = pd.to_datetime(df_monthly['date_only'])
        df_monthly['day_of_week'] = df_monthly['date_only_dt'].dt.dayofweek
        
        all_valid_entries = []
        
        # Get unique expiration dates (3rd Fridays)
        unique_exp_dates = sorted(df_monthly['expiration_date'].dt.date.unique())
        print(f"   Found {len(unique_exp_dates)} unique expiration dates (3rd Fridays)", flush=True)
        
        for exp_date in unique_exp_dates:
            exp_data = df_monthly[df_monthly['expiration_date'].dt.date == exp_date].copy()
            
            # Filter to entry day range (28-31 days to expiry)
            min_days, max_days = MONTHLY_ENTRY_DAYS_RANGE
            exp_data = exp_data[
                (exp_data['days_to_expiry'] >= min_days) & 
                (exp_data['days_to_expiry'] <= max_days)
            ].copy()
            
            if len(exp_data) == 0:
                continue
            
            # Try every possibility: check all entry days (28-31) and handle holidays
            valid_entries_for_exp = []
            
            for days_to_exp in range(min_days, max_days + 1):
                entries = exp_data[exp_data['days_to_expiry'] == days_to_exp].copy()
                
                if len(entries) == 0:
                    continue
                
                # For each entry day, check if it's valid based on holiday rules
                for _, row in entries.iterrows():
                    entry_date = row['date_only']
                    entry_dow = row['day_of_week']
                    
                    # Check if entry date is a holiday
                    if entry_date in all_holidays:
                        continue  # Skip entries on holidays
                    
                    # Check if expiration date is a holiday (shouldn't happen for 3rd Friday, but check anyway)
                    if exp_date in all_holidays:
                        continue
                    
                    # For monthly options, we accept entries on any trading day within 28-31 range
                    # The key is that the entry date is not a holiday
                    valid_entries_for_exp.append(row)
            
            if valid_entries_for_exp:
                all_valid_entries.extend(valid_entries_for_exp)
                print(f"   ✅ {exp_date}: {len(valid_entries_for_exp)} valid entries", flush=True)
        
        if not all_valid_entries:
            print(f"   ⚠️  No valid monthly entries found for {TICKER} {TEST_YEAR}, skipping...", flush=True)
            continue
        
        df_final = pd.DataFrame(all_valid_entries)
        print(f"\n   ✅ Total valid entries: {len(df_final):,} rows", flush=True)
        
        # Verify we have all 12 months
        df_final['exp_month'] = pd.to_datetime(df_final['expiration_date']).dt.to_period('M')
        unique_months = sorted(df_final['exp_month'].unique())
        print(f"   📅 Found {len(unique_months)} unique expiration months", flush=True)
        
        if len(unique_months) < 12:
            missing_months = []
            for month in range(1, 13):
                month_period = pd.Period(f'{TEST_YEAR}-{month:02d}', freq='M')
                if month_period not in unique_months:
                    missing_months.append(month_period)
            if missing_months:
                print(f"   ⚠️  Missing months: {[str(m) for m in missing_months]}", flush=True)
        
        # Show days_to_expiry coverage
        unique_days_to_expiry = sorted(df_final['days_to_expiry'].unique())
        print(f"   📊 Days to expiry found: {unique_days_to_expiry}", flush=True)
        
        # Rename columns
        df_final = df_final.rename(columns={
            'open': 'open_price',
            'close': 'close_price',
            'high': 'high_price',
            'low': 'low_price'
        })
        
        # Select essential columns
        essential_columns = [
            'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type',
            'strike', 'volume', 'open_price', 'close_price', 'high_price', 'low_price', 
            'transactions', 'window_start', 'days_to_expiry'
        ]
        
        available_columns = [col for col in essential_columns if col in df_final.columns]
        df_clean = df_final[available_columns].copy()
        
        # Drop temporary columns
        df_clean = df_clean.drop(columns=['is_third_friday', 'exp_month', 'date_only_dt', 'day_of_week'], errors='ignore')
        
        # Save to CSV
        print(f"   💾 Saving to {output_file}...", flush=True)
        df_clean.to_csv(output_file, index=False)
        file_size = output_file.stat().st_size / (1024 * 1024)
        print(f"   ✅ Saved {output_file} ({file_size:.2f} MB, {len(df_clean):,} rows)", flush=True)
        
    except Exception as e:
        print(f"   ❌ Error processing data: {e}", flush=True)
        import traceback
        traceback.print_exc()
        continue

print("\n" + "=" * 120)
print("✅ ALL YEARS PROCESSED")
print("=" * 120)
