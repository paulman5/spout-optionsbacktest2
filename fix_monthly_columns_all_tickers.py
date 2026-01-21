#!/usr/bin/env python3
"""
Fix monthly options files for all tickers (except AMZN):
1. Extract strike from ticker and divide by 1000
2. Calculate otm_pct, ITM, premium, premium_yield_pct, etc.
3. Reorder columns to match AMZN format (excluding implied_volatility and probability_itm)
4. Add missing columns (time_remaining_category, fedfunds_rate, mid_price, high_yield_pct)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

def parse_strike_from_ticker(ticker):
    """Extract raw strike value from ticker and divide by 1000."""
    if not isinstance(ticker, str) or not ticker.startswith('O:'):
        return None
    ticker = ticker[2:]  # Remove 'O:'
    # Find where the strike part starts (after expiration and option type)
    # Format: SYMBOL + YYMMDD + C/P + STRIKE (8 digits)
    for i, char in enumerate(ticker):
        if char.isdigit():
            symbol_end = i
            break
    else:
        return None
    remaining = ticker[symbol_end:]
    if len(remaining) < 15:  # Need at least 6 (date) + 1 (type) + 8 (strike)
        return None
    try:
        strike_str = remaining[7:]  # Skip 6-digit date and 1-char type
        raw_strike = int(strike_str)
        # Divide by 1000 to get actual strike price
        return raw_strike / 1000.0
    except (ValueError, IndexError):
        return None

def load_fedfunds_rate():
    """Load FEDFUNDS rates from CSV file."""
    fedfunds_file = Path('FEDFUNDS.csv')
    if not fedfunds_file.exists():
        return {}
    
    try:
        df = pd.read_csv(fedfunds_file)
        # Format: observation_date, FEDFUNDS
        df['date'] = pd.to_datetime(df['observation_date']).dt.date
        rates = dict(zip(df['date'], df['FEDFUNDS']))
        return rates
    except Exception as e:
        print(f"   ⚠️  Could not load FEDFUNDS.csv: {e}")
        return {}

def process_monthly_file(csv_file: Path, fedfunds_rates: dict):
    """Process a single monthly CSV file."""
    try:
        # Load data
        df = pd.read_csv(csv_file)
        
        if len(df) <= 1:  # Only header or empty
            return False, 0
        
        print(f"     Processing {csv_file.name} ({len(df):,} rows)...")
        
        # Extract strike from ticker and divide by 1000
        if 'ticker' in df.columns:
            df['strike'] = df['ticker'].apply(parse_strike_from_ticker)
            # If strike column already exists but is wrong, replace it
            if 'strike' in df.columns:
                df['strike'] = df['ticker'].apply(parse_strike_from_ticker)
        else:
            print(f"       ⚠️  No ticker column found")
            return False, 0
        
        # Ensure underlying_spot exists
        if 'underlying_spot' not in df.columns:
            if 'underlying_high' in df.columns:
                df['underlying_spot'] = df['underlying_high']
            elif 'underlying_close' in df.columns:
                df['underlying_spot'] = df['underlying_close']
            else:
                print(f"       ⚠️  No underlying_spot, underlying_high, or underlying_close found")
                return False, 0
        
        # Calculate otm_pct: ((strike - underlying_spot) / underlying_spot) * 100
        df['otm_pct'] = (((df['strike'] - df['underlying_spot']) / df['underlying_spot']) * 100).round(2)
        
        # Calculate ITM: YES if strike < underlying_spot, NO otherwise
        df['ITM'] = (df['strike'] < df['underlying_spot']).map({True: 'YES', False: 'NO'})
        
        # Calculate mid_price = (high_price + low_price) / 2
        if 'high_price' in df.columns and 'low_price' in df.columns:
            df['mid_price'] = ((df['high_price'] + df['low_price']) / 2.0).round(2)
        else:
            # Fallback to close_price
            df['mid_price'] = df['close_price'].round(2) if 'close_price' in df.columns else None
        
        # Calculate premium = mid_price
        df['premium'] = df['mid_price']
        
        # Calculate premium_yield_pct = (mid_price / underlying_spot) * 100
        df['premium_yield_pct'] = ((df['mid_price'] / df['underlying_spot']) * 100).round(2)
        
        # Calculate premium_low = low_price
        if 'low_price' in df.columns:
            df['premium_low'] = df['low_price']
        else:
            df['premium_low'] = df['close_price'] if 'close_price' in df.columns else None
        
        # Calculate premium_yield_pct_low = (low_price / underlying_spot) * 100
        if 'low_price' in df.columns:
            df['premium_yield_pct_low'] = ((df['low_price'] / df['underlying_spot']) * 100).round(2)
        else:
            df['premium_yield_pct_low'] = ((df['close_price'] / df['underlying_spot']) * 100).round(2) if 'close_price' in df.columns else None
        
        # Calculate high_yield_pct = (high_price / underlying_spot) * 100
        if 'high_price' in df.columns:
            df['high_yield_pct'] = ((df['high_price'] / df['underlying_spot']) * 100).round(2)
        else:
            df['high_yield_pct'] = None
        
        # Add time_remaining_category = "Monthly"
        df['time_remaining_category'] = 'Monthly'
        
        # Add fedfunds_rate
        if 'date_only' in df.columns:
            df['date_only_date'] = pd.to_datetime(df['date_only']).dt.date
            df['fedfunds_rate'] = df['date_only_date'].map(
                lambda d: fedfunds_rates.get(d, 0.02)
            )
            df = df.drop(columns=['date_only_date'], errors='ignore')
        else:
            df['fedfunds_rate'] = 0.02
        
        # Define target column order (matching AMZN, excluding implied_volatility and probability_itm)
        target_columns = [
            'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type', 'strike',
            'volume', 'open_price', 'close_price', 'otm_pct', 'ITM', 'premium', 'premium_yield_pct',
            'premium_low', 'premium_yield_pct_low', 'high_price', 'low_price', 'transactions',
            'window_start', 'days_to_expiry', 'time_remaining_category',
            'underlying_open', 'underlying_close', 'underlying_high', 'underlying_low', 'underlying_spot',
            'underlying_close_at_expiry', 'underlying_high_at_expiry', 'underlying_spot_at_expiry',
            'fedfunds_rate', 'mid_price', 'high_yield_pct'
        ]
        
        # Reorder columns - keep only columns that exist
        existing_columns = [col for col in target_columns if col in df.columns]
        # Add any remaining columns that aren't in target list
        remaining_columns = [col for col in df.columns if col not in existing_columns]
        final_columns = existing_columns + remaining_columns
        
        df = df[final_columns]
        
        # Save the file
        df.to_csv(csv_file, index=False)
        
        return True, len(df)
        
    except Exception as e:
        print(f"       ❌ Error processing {csv_file.name}: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def process_ticker(ticker_symbol: str, data_dir: Path, fedfunds_rates: dict):
    """Process all monthly files for a ticker."""
    ticker_dir = data_dir / ticker_symbol
    monthly_dir = ticker_dir / 'monthly'
    
    if not monthly_dir.exists():
        return 0, 0
    
    # Skip AMZN (already done)
    if ticker_symbol == 'AMZN':
        print(f"   ⏭️  Skipping {ticker_symbol} (already processed)")
        return 0, 0
    
    # Find all monthly CSV files (only options files, not historical data)
    monthly_files = [f for f in monthly_dir.glob('*.csv') if 'options' in f.name.lower()]
    
    if not monthly_files:
        return 0, 0
    
    print(f"   Processing {ticker_symbol} ({len(monthly_files)} files)...")
    
    successful = 0
    total_rows = 0
    
    for csv_file in sorted(monthly_files):
        success, rows = process_monthly_file(csv_file, fedfunds_rates)
        if success:
            successful += 1
            total_rows += rows
    
    if successful > 0:
        print(f"     ✅ {ticker_symbol}: {successful} files, {total_rows:,} rows")
    
    return successful, total_rows

def main():
    """Main function to process all tickers."""
    data_dir = Path('python-boilerplate/data')
    
    # Load FEDFUNDS rates
    print("Loading FEDFUNDS rates...")
    fedfunds_rates = load_fedfunds_rate()
    print(f"   Loaded {len(fedfunds_rates)} FEDFUNDS rate entries")
    
    # Get all ticker directories
    ticker_dirs = sorted([d for d in data_dir.iterdir() if d.is_dir()])
    
    if not ticker_dirs:
        print("❌ No ticker directories found!")
        return
    
    print("=" * 80)
    print("FIXING MONTHLY FILES: STRIKE EXTRACTION, COLUMN CALCULATION & REORDERING")
    print("=" * 80)
    print(f"Found {len(ticker_dirs)} ticker directories")
    print()
    
    total_tickers = 0
    total_files = 0
    total_rows = 0
    
    for ticker_dir in ticker_dirs:
        ticker_symbol = ticker_dir.name
        successful_files, rows = process_ticker(ticker_symbol, data_dir, fedfunds_rates)
        
        if successful_files > 0:
            total_tickers += 1
            total_files += successful_files
            total_rows += rows
    
    print()
    print("=" * 80)
    print("✅ COMPLETED")
    print("=" * 80)
    print(f"Tickers processed: {total_tickers}")
    print(f"Total files updated: {total_files}")
    print(f"Total rows: {total_rows:,}")
    print("=" * 80)

if __name__ == "__main__":
    main()
