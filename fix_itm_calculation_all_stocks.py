#!/usr/bin/env python3
"""
Fix ITM calculation for all monthly options files.
New logic: ITM = "YES" if underlying_spot_at_expiry > underlying_spot (entry spot)
           ITM = "NO" otherwise

This means: If the stock price went up from entry to expiry, mark as ITM.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

def fix_itm_for_file(file_path):
    """Fix ITM calculation for a single file."""
    try:
        df = pd.read_csv(file_path)
        
        if len(df) == 0:
            return False, 0
        
        original_itm = df['ITM'].copy() if 'ITM' in df.columns else None
        
        # Check required columns
        if 'underlying_spot_at_expiry' not in df.columns:
            print(f"  ⚠️  Missing 'underlying_spot_at_expiry' column")
            return False, 0
        
        if 'underlying_spot' not in df.columns:
            # Try alternative columns
            if 'underlying_high' in df.columns:
                df['underlying_spot'] = df['underlying_high']
            elif 'underlying_close' in df.columns:
                df['underlying_spot'] = df['underlying_close']
            else:
                print(f"  ⚠️  Missing 'underlying_spot' column and alternatives")
                return False, 0
        
        # Calculate new ITM: YES if underlying_spot_at_expiry > underlying_spot
        # Only calculate where both values are available
        valid_mask = (
            df['underlying_spot_at_expiry'].notna() &
            df['underlying_spot'].notna() &
            (df['underlying_spot_at_expiry'] > 0) &
            (df['underlying_spot'] > 0)
        )
        
        # Initialize ITM column if it doesn't exist
        if 'ITM' not in df.columns:
            df['ITM'] = 'NO'
        
        # Update ITM for valid rows
        df.loc[valid_mask, 'ITM'] = (
            df.loc[valid_mask, 'underlying_spot_at_expiry'] > 
            df.loc[valid_mask, 'underlying_spot']
        ).map({True: 'YES', False: 'NO'})
        
        # Count changes
        if original_itm is not None:
            changed = (df['ITM'] != original_itm).sum()
        else:
            changed = len(df[df['ITM'] == 'YES'])
        
        # Save file
        df.to_csv(file_path, index=False)
        
        return True, changed
        
    except Exception as e:
        print(f"  ❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return False, 0

def main():
    """Main function to fix ITM for all monthly files."""
    data_dir = Path("python-boilerplate/data")
    
    print("=" * 100)
    print("FIXING ITM CALCULATION FOR ALL MONTHLY OPTIONS FILES")
    print("=" * 100)
    print("New logic: ITM = 'YES' if underlying_spot_at_expiry > underlying_spot (entry spot)")
    print("           ITM = 'NO' otherwise")
    print()
    
    ticker_dirs = sorted([d for d in data_dir.iterdir() if d.is_dir()])
    
    total_files = 0
    successful_files = 0
    failed_files = []
    total_changed = 0
    
    for ticker_dir in ticker_dirs:
        ticker = ticker_dir.name
        monthly_dir = ticker_dir / 'monthly'
        
        if not monthly_dir.exists():
            continue
        
        monthly_files = sorted(monthly_dir.glob('*_options_pessimistic.csv'))
        
        if not monthly_files:
            continue
        
        print(f"Processing {ticker}...")
        ticker_changed = 0
        
        for file_path in monthly_files:
            year = file_path.stem.split('_')[0]
            total_files += 1
            
            success, changed = fix_itm_for_file(file_path)
            
            if success:
                successful_files += 1
                ticker_changed += changed
                total_changed += changed
                if changed > 0:
                    print(f"  {year}: {changed:,} rows changed")
            else:
                failed_files.append((ticker, year, file_path.name))
                print(f"  {year}: Failed")
        
        if ticker_changed > 0:
            print(f"  Total for {ticker}: {ticker_changed:,} rows changed")
        print()
    
    # Summary
    print("=" * 100)
    print("SUMMARY")
    print("=" * 100)
    print(f"Total files processed: {total_files}")
    print(f"Successful: {successful_files}")
    print(f"Failed: {len(failed_files)}")
    print(f"Total rows changed: {total_changed:,}")
    print()
    
    if failed_files:
        print("Failed files:")
        for ticker, year, filename in failed_files:
            print(f"  {ticker}/{year}: {filename}")
        print()
    
    print("=" * 100)
    print("✅ ITM CALCULATION FIXED")
    print("=" * 100)

if __name__ == "__main__":
    main()
