#!/usr/bin/env python3
"""
Merge historical stock data with META monthly options files for 2016-2022.
Then fix columns to match 2024 format.
"""

import pandas as pd
from pathlib import Path
import sys

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

def load_historical_stock_prices(csv_path: str) -> pd.DataFrame:
    """
    Load historical stock prices from a CSV file.
    
    Expected CSV format:
    - Date column in MM/DD/YYYY format
    - Close/Last, Open, High, Low columns with $ prefix
    - Volume column
    """
    df = pd.read_csv(csv_path)
    
    # Parse date column (assuming MM/DD/YYYY format)
    df['date'] = pd.to_datetime(df['Date'], format='%m/%d/%Y').dt.date
    
    # Extract numeric values from price columns (remove $ and commas)
    def clean_price(value):
        if pd.isna(value):
            return None
        str_val = str(value).replace('$', '').replace(',', '').strip()
        try:
            return float(str_val)
        except ValueError:
            return None
    
    # Clean price columns
    df['close'] = df['Close/Last'].apply(clean_price)
    df['open'] = df['Open'].apply(clean_price)
    df['high'] = df['High'].apply(clean_price)
    df['low'] = df['Low'].apply(clean_price)
    
    # Select and return only the columns we need
    result = df[['date', 'open', 'high', 'low', 'close']].copy()
    
    # Sort by date (ascending - oldest first)
    result = result.sort_values('date').reset_index(drop=True)
    
    return result

def merge_historical_data_for_file(csv_file: Path, stock_csv_path: Path, use_pessimistic: bool = True):
    """
    Merge historical stock data with an options CSV file.
    """
    try:
        # Load options data
        df = pd.read_csv(csv_file)
        
        if len(df) <= 1:  # Only header or empty
            return False, 0, 0
        
        # Load historical stock prices
        stock_prices = load_historical_stock_prices(str(stock_csv_path))
        
        if stock_prices.empty:
            print(f"   ⚠️  No stock price data found in {stock_csv_path.name}")
            return False, 0, 0
        
        # Convert date_only to date for joining
        df['date_only_date'] = pd.to_datetime(df['date_only']).dt.date
        
        # FIRST: Clean up ALL duplicate expiration columns (with _x, _y suffixes from previous merges)
        # Drop ALL variations of expiration price columns
        exp_cols_to_drop = [col for col in df.columns if (
            col.startswith('underlying_close_at_expiry') or 
            col.startswith('underlying_high_at_expiry') or 
            col == 'underlying_spot_at_expiry'
        )]
        df = df.drop(columns=exp_cols_to_drop, errors='ignore')
        
        # SECOND: Drop entry date underlying price columns (we'll recreate them)
        entry_cols_to_drop = [col for col in df.columns if (
            col == 'underlying_open' or 
            col == 'underlying_close' or 
            col == 'underlying_high' or 
            col == 'underlying_low' or 
            col == 'underlying_spot'
        )]
        df = df.drop(columns=entry_cols_to_drop, errors='ignore')
        
        # Create a lookup dictionary from stock_prices for date_only
        stock_price_dict_date = stock_prices.set_index('date')[['open', 'close', 'high', 'low']].to_dict('index')
        
        # Map underlying prices from date_only using the lookup dictionary
        def get_date_price(row, price_type):
            date_val = row['date_only_date']
            if date_val in stock_price_dict_date:
                return stock_price_dict_date[date_val][price_type]
            return None
        
        df['underlying_open'] = df.apply(lambda row: get_date_price(row, 'open'), axis=1)
        df['underlying_close'] = df.apply(lambda row: get_date_price(row, 'close'), axis=1)
        df['underlying_high'] = df.apply(lambda row: get_date_price(row, 'high'), axis=1)
        df['underlying_low'] = df.apply(lambda row: get_date_price(row, 'low'), axis=1)
        
        # Set underlying_spot (pessimistic = high, otherwise close)
        if use_pessimistic:
            df['underlying_spot'] = df['underlying_high']
        else:
            df['underlying_spot'] = df['underlying_close']
        
        # Drop temporary column
        df = df.drop(columns=['date_only_date'], errors='ignore')
        
        # Add expiration day prices using map (to avoid merge duplicate column issues)
        if 'expiration_date' in df.columns:
            df['expiration_date_date'] = pd.to_datetime(df['expiration_date']).dt.date
            
            # Create a lookup dictionary from stock_prices
            stock_price_dict = stock_prices.set_index('date')[['close', 'high']].to_dict('index')
            
            # Map expiration prices using the lookup dictionary
            def get_exp_price(row, price_type):
                exp_date = row['expiration_date_date']
                if exp_date in stock_price_dict:
                    return stock_price_dict[exp_date][price_type]
                return None
            
            df['underlying_close_at_expiry'] = df.apply(lambda row: get_exp_price(row, 'close'), axis=1)
            df['underlying_high_at_expiry'] = df.apply(lambda row: get_exp_price(row, 'high'), axis=1)
            
            # Set underlying_spot_at_expiry (pessimistic = high, otherwise close)
            if use_pessimistic:
                df['underlying_spot_at_expiry'] = df['underlying_high_at_expiry']
            else:
                df['underlying_spot_at_expiry'] = df['underlying_close_at_expiry']
            
            # Drop temporary column
            df = df.drop(columns=['expiration_date_date'], errors='ignore')
        
        # Save the updated file
        df.to_csv(csv_file, index=False)
        
        # Count how many rows have underlying prices
        has_spot = df['underlying_spot'].notna().sum() if 'underlying_spot' in df.columns else 0
        
        return True, has_spot, len(df)
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False, 0, 0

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

def fix_columns_for_file(csv_file: Path, fedfunds_rates: dict):
    """Fix columns to match 2024 format."""
    try:
        # Load data
        df = pd.read_csv(csv_file)
        
        if len(df) <= 1:  # Only header or empty
            return False, 0
        
        print(f"     Fixing columns for {csv_file.name} ({len(df):,} rows)...")
        
        # Extract strike from ticker and divide by 1000
        if 'ticker' in df.columns:
            df['strike'] = df['ticker'].apply(parse_strike_from_ticker)
        
        # Ensure underlying_spot exists
        if 'underlying_spot' not in df.columns:
            if 'underlying_high' in df.columns:
                df['underlying_spot'] = df['underlying_high']
            elif 'underlying_close' in df.columns:
                df['underlying_spot'] = df['underlying_close']
        
        # Calculate otm_pct: ((strike - underlying_spot) / underlying_spot) * 100
        df['otm_pct'] = (((df['strike'] - df['underlying_spot']) / df['underlying_spot']) * 100).round(2)
        
        # Calculate ITM: YES if strike < underlying_spot, NO otherwise
        df['ITM'] = (df['strike'] < df['underlying_spot']).map({True: 'YES', False: 'NO'})
        
        # Calculate mid_price = (high_price + low_price) / 2
        if 'high_price' in df.columns and 'low_price' in df.columns:
            df['mid_price'] = ((df['high_price'] + df['low_price']) / 2.0).round(2)
        else:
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
        
        # Add empty columns for implied_volatility and probability_itm (to match 2024 format)
        if 'implied_volatility' not in df.columns:
            df['implied_volatility'] = None
        if 'probability_itm' not in df.columns:
            df['probability_itm'] = None
        
        # Define target column order (matching 2024 format exactly)
        target_columns = [
            'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type', 'strike',
            'volume', 'open_price', 'close_price', 'otm_pct', 'ITM', 'premium', 'premium_yield_pct',
            'premium_low', 'premium_yield_pct_low', 'high_price', 'low_price', 'transactions',
            'window_start', 'days_to_expiry', 'time_remaining_category', 'fedfunds_rate', 'mid_price',
            'high_yield_pct', 'implied_volatility', 'probability_itm',
            'underlying_open', 'underlying_close', 'underlying_high', 'underlying_low', 'underlying_spot',
            'underlying_close_at_expiry', 'underlying_high_at_expiry', 'underlying_spot_at_expiry'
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
        print(f"       ❌ Error fixing {csv_file.name}: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def main():
    """Main function to process META 2016-2022."""
    data_dir = Path('python-boilerplate/data')
    ticker_symbol = 'META'
    ticker_dir = data_dir / ticker_symbol
    monthly_dir = ticker_dir / 'monthly'
    
    # Find historical stock data file
    stock_file = ticker_dir / f"HistoricalData_{ticker_symbol}.csv"
    
    if not stock_file.exists():
        print(f"❌ Historical stock data not found: {stock_file}")
        return
    
    if not monthly_dir.exists():
        print(f"❌ Monthly directory not found: {monthly_dir}")
        return
    
    # Find all monthly CSV files for 2016-2022
    years = list(range(2016, 2023))
    monthly_files = []
    for year in years:
        csv_file = monthly_dir / f"{year}_options_pessimistic.csv"
        if csv_file.exists():
            monthly_files.append(csv_file)
    
    if not monthly_files:
        print(f"❌ No monthly files found for {ticker_symbol} 2016-2022")
        return
    
    print("=" * 80)
    print("MERGING HISTORICAL STOCK DATA WITH META MONTHLY FILES (2016-2022)")
    print("=" * 80)
    print(f"Found {len(monthly_files)} monthly files")
    print()
    
    # Step 1: Merge historical stock data
    print("Step 1: Merging historical stock data...")
    use_pessimistic = True  # Files are pessimistic
    
    successful_merge = 0
    total_rows_merge = 0
    
    for csv_file in sorted(monthly_files):
        try:
            success, rows_with_data, total = merge_historical_data_for_file(
                csv_file, stock_file, use_pessimistic=use_pessimistic
            )
            
            if success:
                successful_merge += 1
                total_rows_merge += total
                print(f"     ✓ {csv_file.name}: {rows_with_data:,}/{total:,} rows with underlying prices")
            else:
                print(f"     ⚠️  {csv_file.name}: Failed to merge")
                
        except Exception as e:
            print(f"     ❌ {csv_file.name}: {e}")
            continue
    
    print()
    print(f"✅ Merged {successful_merge} files, {total_rows_merge:,} rows")
    print()
    
    # Step 2: Fix columns to match 2024 format
    print("Step 2: Fixing columns to match 2024 format...")
    
    # Load FEDFUNDS rates
    fedfunds_rates = load_fedfunds_rate()
    print(f"   Loaded {len(fedfunds_rates)} FEDFUNDS rate entries")
    print()
    
    successful_fix = 0
    total_rows_fix = 0
    
    for csv_file in sorted(monthly_files):
        success, rows = fix_columns_for_file(csv_file, fedfunds_rates)
        if success:
            successful_fix += 1
            total_rows_fix += rows
    
    print()
    print("=" * 80)
    print("✅ COMPLETED")
    print("=" * 80)
    print(f"Files merged: {successful_merge}")
    print(f"Files fixed: {successful_fix}")
    print(f"Total rows: {total_rows_fix:,}")
    print("=" * 80)

if __name__ == "__main__":
    main()
