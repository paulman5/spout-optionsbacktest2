#!/usr/bin/env python3
"""
Fix SMCI strike prices for stock split adjustment:
- SMCI had a 10-for-1 stock split in late 2024
- Underlying prices in HistoricalData_SMCI.csv are split-adjusted
- Option strikes need to be divided by 10 to match split-adjusted prices
- Applies to all data before the split date (approximately Nov 2024)
"""

import sys
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import date
from dotenv import load_dotenv
import importlib.util

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Load environment variables
load_dotenv()

# Get base path
base_path = Path(__file__).parent

# Import helper functions for IV/probability calculation (optional)
has_greeks = False
implied_volatility_call = None
probability_itm = None

greeks2_path = base_path / "python-boilerplate" / "src" / "backtesting" / "greeks2.py"
if greeks2_path.exists():
    try:
        spec = importlib.util.spec_from_file_location("greeks2", greeks2_path)
        greeks2 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(greeks2)
        implied_volatility_call = greeks2.implied_volatility_call
        probability_itm = greeks2.probability_itm
        has_greeks = True
    except ImportError as e:
        print(f"⚠️  Warning: Could not import greeks2 (missing dependencies): {e}")
        print("   Skipping IV/probability recalculation")
        has_greeks = False
else:
    print("⚠️  Warning: greeks2.py not found, skipping IV/probability recalculation")

TICKER = 'SMCI'
SPLIT_DATE = date(2024, 11, 1)  # Approximate split date (10-for-1 split)
SPLIT_RATIO = 10.0

def fix_smci_strikes_for_split(df: pd.DataFrame) -> pd.DataFrame:
    """
    Fix SMCI strikes by dividing by split ratio for data before split date.
    Also recalculates all derived fields.
    """
    df = df.copy()
    
    # Convert date_only to date if needed
    if not isinstance(df['date_only'].iloc[0], date):
        df['date_only'] = pd.to_datetime(df['date_only']).dt.date
    
    # Identify rows that need adjustment (before split date)
    needs_adjustment = df['date_only'] < SPLIT_DATE
    
    print(f"   Rows before split date ({SPLIT_DATE}): {needs_adjustment.sum():,}")
    print(f"   Rows on/after split date: {(~needs_adjustment).sum():,}")
    
    if needs_adjustment.sum() == 0:
        print("   ✅ No rows need adjustment")
        return df
    
    # Store original strikes for comparison
    strikes_before = df['strike'].copy()
    
    # Adjust strikes: divide by split ratio
    df.loc[needs_adjustment, 'strike'] = df.loc[needs_adjustment, 'strike'] / SPLIT_RATIO
    
    # Show changes
    changed = (strikes_before != df['strike']).sum()
    print(f"   ✅ Updated {changed:,} strikes ({changed/len(df)*100:.1f}%)")
    
    if changed > 0:
        print(f"   Strike range before: {strikes_before.min():.2f} - {strikes_before.max():.2f}")
        print(f"   Strike range after: {df['strike'].min():.2f} - {df['strike'].max():.2f}")
        
        # Show sample of changes
        sample_mask = needs_adjustment & (strikes_before != df['strike'])
        if sample_mask.sum() > 0:
            sample_df = pd.DataFrame({
                'ticker': df.loc[sample_mask, 'ticker'].head(5),
                'date': df.loc[sample_mask, 'date_only'].head(5),
                'strike_before': strikes_before[sample_mask].head(5),
                'strike_after': df.loc[sample_mask, 'strike'].head(5),
                'underlying_spot': df.loc[sample_mask, 'underlying_spot'].head(5)
            })
            print(f"\n   Sample changes:")
            print(sample_df.to_string(index=False))
    
    # Recalculate otm_pct
    print(f"\n🔧 Recalculating otm_pct...")
    df['otm_pct'] = ((df['strike'] - df['underlying_spot']) / df['underlying_spot'] * 100).round(2)
    
    # Recalculate ITM status
    print(f"🔧 Recalculating ITM status...")
    df['ITM'] = (df['strike'] < df['underlying_spot']).map({True: 'YES', False: 'NO'})
    
    # Recalculate IV and probability ITM if greeks2 is available
    if has_greeks and 'underlying_spot' in df.columns:
        print(f"\n📊 Calculating implied volatility and probability ITM...")
        
        # Ensure required columns
        if 'fedfunds_rate' not in df.columns or df['fedfunds_rate'].isna().all():
            df['fedfunds_rate'] = 0.02
        
        df['T'] = df['days_to_expiry'] / 365.0
        
        def calc_iv_prob(row):
            try:
                # Use mid_price if available, otherwise close_price
                C = row.get('mid_price')
                if pd.isna(C) or C <= 0:
                    C = row.get('close_price', 0)
                
                S = row.get('underlying_spot', 0)
                K = row['strike']
                T = row['T']
                r = row.get('fedfunds_rate', 0.02)
                
                if pd.isna(C) or pd.isna(S) or pd.isna(K) or pd.isna(T) or C <= 0 or S <= 0 or K <= 0 or T <= 0:
                    return np.nan, np.nan
                
                # Calculate IV
                iv = implied_volatility_call(S, K, T, r, C)
                
                # Calculate probability ITM
                prob = probability_itm(S, K, T, r, iv) if not pd.isna(iv) else np.nan
                
                return iv, prob
            except:
                return np.nan, np.nan
        
        results = df.apply(calc_iv_prob, axis=1)
        df['implied_volatility'] = [r[0] for r in results]
        df['probability_itm'] = [r[1] for r in results]
        
        iv_calculated = df['implied_volatility'].notna().sum()
        prob_calculated = df['probability_itm'].notna().sum()
        print(f"   ✅ Calculated IV for {iv_calculated:,} rows ({iv_calculated/len(df)*100:.1f}%)")
        print(f"   ✅ Calculated probability ITM for {prob_calculated:,} rows ({prob_calculated/len(df)*100:.1f}%)")
    
    return df

# Process all monthly files
print("=" * 80)
print("FIXING SMCI STRIKE PRICES FOR STOCK SPLIT")
print("=" * 80)
print(f"Split date: {SPLIT_DATE}")
print(f"Split ratio: {SPLIT_RATIO}-for-1")
print(f"Adjustment: Divide strikes by {SPLIT_RATIO} for data before split date")
print()

monthly_dir = base_path / "python-boilerplate" / "data" / TICKER / "monthly"

if not monthly_dir.exists():
    print(f"❌ Directory not found: {monthly_dir}")
    sys.exit(1)

# Find all monthly files
monthly_files = sorted(monthly_dir.glob("*_options_pessimistic.csv"))

if not monthly_files:
    print(f"❌ No monthly options files found in {monthly_dir}")
    sys.exit(1)

print(f"Found {len(monthly_files)} monthly files to process\n")

for file_path in monthly_files:
    year = file_path.stem.split('_')[0]
    print(f"\n{'='*80}")
    print(f"Processing {file_path.name}")
    print(f"{'='*80}")
    
    try:
        # Load file
        print(f"\n📖 Loading {file_path}...")
        df = pd.read_csv(file_path)
        print(f"   Loaded {len(df):,} rows")
        
        if len(df) == 0:
            print(f"   ⚠️  File is empty, skipping")
            continue
        
        # Check if strikes need adjustment
        sample_strike = df['strike'].iloc[0]
        sample_spot = df['underlying_spot'].iloc[0] if 'underlying_spot' in df.columns else None
        
        if sample_spot is not None:
            # If strike is way higher than spot (e.g., strike=25, spot=2.7), needs adjustment
            if sample_strike > sample_spot * 3:
                print(f"   ⚠️  Warning: Strike ({sample_strike}) is much higher than spot ({sample_spot})")
                print(f"   This suggests strikes need split adjustment")
        
        # Fix strikes
        df_fixed = fix_smci_strikes_for_split(df)
        
        # Save back to file
        print(f"\n💾 Saving fixed data to {file_path}...")
        df_fixed.to_csv(file_path, index=False)
        print(f"   ✅ Saved {len(df_fixed):,} rows")
        
    except Exception as e:
        print(f"   ❌ Error processing {file_path}: {e}")
        import traceback
        traceback.print_exc()
        continue

print(f"\n{'='*80}")
print("✅ DONE")
print(f"{'='*80}")
