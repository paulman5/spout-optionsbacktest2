#!/usr/bin/env python3
"""
Fix column order for all TSLA monthly files to match holidays file structure.
Order: basic columns -> time_remaining_category -> underlying columns -> fedfunds_rate/mid_price/high_yield_pct -> implied_volatility/probability_itm
"""

import pandas as pd
from pathlib import Path

base_dir = Path("python-boilerplate/data/TSLA/monthly")
files = sorted(base_dir.glob('*_options_pessimistic.csv'))

print("=" * 80)
print("FIXING COLUMN ORDER FOR ALL TSLA MONTHLY FILES")
print("=" * 80)
print("Target order: basic -> time_remaining_category -> underlying -> fedfunds_rate/mid_price/high_yield_pct -> implied_volatility/probability_itm")
print()

# Target column order matching holidays file
target_column_order = [
    'ticker', 'date_only', 'expiration_date', 'underlying_symbol', 'option_type', 'strike',
    'volume', 'open_price', 'close_price', 'otm_pct', 'ITM', 'premium', 'premium_yield_pct',
    'premium_low', 'premium_yield_pct_low', 'high_price', 'low_price', 'transactions',
    'window_start', 'days_to_expiry', 'time_remaining_category',
    'underlying_open', 'underlying_close', 'underlying_high', 'underlying_low', 'underlying_spot',
    'underlying_close_at_expiry', 'underlying_high_at_expiry', 'underlying_spot_at_expiry',
    'fedfunds_rate', 'mid_price', 'high_yield_pct',
    'implied_volatility', 'probability_itm'
]

files_processed = 0
files_failed = []

for file in files:
    year = file.stem.split('_')[0]
    print(f"Processing {year}...")
    
    try:
        df = pd.read_csv(file)
        original_rows = len(df)
        
        print(f"  Rows: {original_rows:,}")
        
        # Get existing columns in target order, then add any remaining columns
        existing_ordered = [col for col in target_column_order if col in df.columns]
        remaining_cols = [col for col in df.columns if col not in existing_ordered]
        final_column_order = existing_ordered + remaining_cols
        
        # Reorder dataframe
        df = df[final_column_order]
        
        # Save the file
        df.to_csv(file, index=False)
        print(f"  ✅ Reordered and saved ({len(final_column_order)} columns)")
        files_processed += 1
        
    except Exception as e:
        print(f"  ❌ Error: {str(e)}")
        files_failed.append((year, str(e)))
        import traceback
        traceback.print_exc()
    
    print()

print("=" * 80)
print("SUMMARY")
print("=" * 80)
print(f"Files processed: {files_processed}")
if files_failed:
    print(f"Files failed: {len(files_failed)}")
    for year, error in files_failed:
        print(f"  - {year}: {error}")
print("=" * 80)
