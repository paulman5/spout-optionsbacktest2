#!/usr/bin/env python3
"""
Fetch SMCI monthly options data from S3 for 2019.
Saves data to python-boilerplate/data/SMCI/monthly/2019_options_pessimistic.csv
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

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

TICKER = 'SMCI'
YEARS = [2019]  # Focus on missing year
MONTHLY_ENTRY_DAYS_RANGE = (28, 31)  # Entry days range: 28-31 days to expiry

print("=" * 120)
print(f"FETCHING MONTHLY OPTIONS DATA FOR {TICKER}")
print("=" * 120)
print(f"Years: {YEARS}")
print(f"Entry days: {MONTHLY_ENTRY_DAYS_RANGE[0]}-{MONTHLY_ENTRY_DAYS_RANGE[1]} days to expiry")
print(f"Expiration: 3rd Friday of each month")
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

# Remove protocol from endpoint
endpoint_clean = S3_ENDPOINT.replace('https://', '').replace('http://', '')
con.execute(f"""
SET s3_endpoint='{endpoint_clean}';
SET s3_access_key_id='{S3_ACCESS_KEY}';
SET s3_secret_access_key='{S3_SECRET_KEY}';
SET s3_region='{S3_REGION}';
SET s3_use_ssl=true;
SET s3_url_style='path';
""")

print("✅ S3 configured", flush=True)

# Parse option ticker function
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

# Check if expiration is 3rd Friday (monthly)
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

# Process SMCI
base_path = Path(__file__).parent / "python-boilerplate"
output_dir = base_path / "data" / TICKER / "monthly"
output_dir.mkdir(parents=True, exist_ok=True)
print(f"   📁 Output directory: {output_dir}", flush=True)

for TEST_YEAR in YEARS:
    print(f"\n{'='*120}")
    print(f"Processing {TICKER} {TEST_YEAR}...")
    print(f"{'='*120}")
    
    output_file = output_dir / f"{TEST_YEAR}_options_pessimistic.csv"
    if output_file.exists():
        file_size = output_file.stat().st_size
        # Check if file has actual data (more than just header)
        if file_size > 500:  # Header is ~245 bytes, so >500 means data exists
            print(f"   ⚠️  File already exists: {output_file.name} ({file_size:,} bytes) - will overwrite", flush=True)
        else:
            print(f"   ⚠️  File exists but is empty/header only ({file_size:,} bytes) - will refetch", flush=True)
    
    # Load data from TEST_YEAR and TEST_YEAR-1
    years_to_load = [TEST_YEAR]
    if TEST_YEAR > 2016:
        years_to_load.append(TEST_YEAR - 1)
    
    # Force reload from S3 (drop existing tables)
    tables_to_load = []
    for year in years_to_load:
        table_name = f"options_{TICKER}_{year}_monthly"
        # Drop existing table to force reload
        try:
            con.execute(f"DROP TABLE IF EXISTS {table_name}")
            print(f"   🔄 Dropped existing table {table_name} to force reload", flush=True)
        except:
            pass
        tables_to_load.append((year, table_name))
    
    if tables_to_load:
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
                        all_files = None
                        break
            
            if not all_files:
                print(f"   ⚠️  No files found for {year}, skipping...", flush=True)
                continue
            
            print(f"   ✅ Found {len(all_files)} files for {year}", flush=True)
            
            ticker_condition = f"ticker LIKE 'O:{TICKER}%'"
            where_clause = f"WHERE ({ticker_condition})"
            
            print(f"   ⏳ Reading and aggregating files for {year} (filtering for {TICKER})...", flush=True)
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
                continue
    
    # Load and combine data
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
        
        # Filter to calls only
        df = df[df['option_type'] == 'C'].copy()
        print(f"   Filtered to calls: {len(df):,} rows", flush=True)
        
        # Convert window_start to date_only
        df['date_only'] = pd.to_datetime(df['window_start'] / 1_000_000_000, unit='s').dt.date
        df['expiration_date'] = pd.to_datetime(df['expiration_date'])
        
        # Calculate days_to_expiry
        df['days_to_expiry'] = (df['expiration_date'] - pd.to_datetime(df['date_only'])).dt.days
        
        # Filter to monthly options (3rd Friday)
        df['is_third_friday'] = df['expiration_date'].apply(is_third_friday)
        df_monthly = df[df['is_third_friday']].copy()
        print(f"   Filtered to monthly options (3rd Friday): {len(df_monthly):,} rows", flush=True)
        
        # Filter to expirations in the target year
        df_monthly = df_monthly[pd.to_datetime(df_monthly['expiration_date']).dt.year == TEST_YEAR].copy()
        print(f"   Filtered to {TEST_YEAR} expirations: {len(df_monthly):,} rows", flush=True)
        
        # Debug: Show sample data to understand the issue
        if len(df_monthly) > 0:
            print(f"   🔍 Sample rows (first 5):", flush=True)
            sample_cols = ['date_only', 'expiration_date', 'days_to_expiry', 'ticker']
            available_sample_cols = [col for col in sample_cols if col in df_monthly.columns]
            print(df_monthly[available_sample_cols].head().to_string(), flush=True)
            
            # Check what expiration dates we have
            unique_exp_dates = sorted(df_monthly['expiration_date'].dt.date.unique())
            print(f"   📅 Unique expiration dates: {unique_exp_dates[:12]}", flush=True)
            
            # Check date_only range
            unique_date_only = sorted(df_monthly['date_only'].unique())
            print(f"   📆 Date_only range: {unique_date_only[0] if unique_date_only else 'N/A'} to {unique_date_only[-1] if unique_date_only else 'N/A'}", flush=True)
            
            unique_dte = sorted(df_monthly['days_to_expiry'].unique())
            print(f"   📊 Days to expiry found (before filtering): {unique_dte[:30]}", flush=True)
            
            # Check if any are close to our range
            close_to_range = df_monthly[
                (df_monthly['days_to_expiry'] >= 25) & 
                (df_monthly['days_to_expiry'] <= 35)
            ]
            if len(close_to_range) > 0:
                print(f"   ⚠️  Found {len(close_to_range)} rows with DTE 25-35 (close to target range)", flush=True)
                print(close_to_range[['date_only', 'expiration_date', 'days_to_expiry']].head().to_string(), flush=True)
        
        # Filter to entry day range (28-31 days to expiry)
        min_days, max_days = MONTHLY_ENTRY_DAYS_RANGE
        df_monthly = df_monthly[
            (df_monthly['days_to_expiry'] >= min_days) & 
            (df_monthly['days_to_expiry'] <= max_days)
        ].copy()
        print(f"   Filtered to entry days ({min_days}-{max_days}): {len(df_monthly):,} rows", flush=True)
        
        if len(df_monthly) == 0:
            print(f"   ⚠️  No monthly entries found for {TICKER} {TEST_YEAR}, creating empty file...", flush=True)
            # Create empty file with header
            df_empty = pd.DataFrame(columns=[
                'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type', 'strike',
                'volume', 'open_price', 'close_price', 'high_price', 'low_price', 'transactions',
                'window_start', 'days_to_expiry'
            ])
            df_empty.to_csv(output_file, index=False)
            continue
        
        # Rename columns
        df_monthly = df_monthly.rename(columns={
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
        
        # Only include columns that exist
        available_columns = [col for col in essential_columns if col in df_monthly.columns]
        df_clean = df_monthly[available_columns].copy()
        
        # Drop temporary columns
        df_clean = df_clean.drop(columns=['is_third_friday'], errors='ignore')
        
        # Save to CSV
        print(f"   💾 Saving to {output_file}...", flush=True)
        df_clean.to_csv(output_file, index=False)
        file_size = output_file.stat().st_size / (1024 * 1024)  # Size in MB
        print(f"   ✅ Saved {output_file} ({file_size:.2f} MB, {len(df_clean):,} rows)", flush=True)
        
    except Exception as e:
        print(f"   ❌ Error processing {TEST_YEAR}: {e}", flush=True)
        import traceback
        traceback.print_exc()
        continue

print(f"\n{'='*120}")
print("✅ DONE")
print(f"{'='*120}")
