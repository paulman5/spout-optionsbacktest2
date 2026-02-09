#!/usr/bin/env python3
"""
Analyze any stock's monthly options for 2023-2025 with 5% ITM probability (fallback to 4%).
Days to expiry: 30, 31, 32 only
Calculate yield (premium_yield_pct) for lenders

This script generates the exact same format as aapl_5pct_4pct_itm_yield_detailed.csv

Usage:
    python3 analyze_stock_5pct_4pct_itm_yield.py <TICKER>
    
Example:
    python3 analyze_stock_5pct_4pct_itm_yield.py NVDA
    python3 analyze_stock_5pct_4pct_itm_yield.py TSLA
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Strategy parameters
PROB_ITM_TARGET_PRIMARY = 0.05  # 5% ITM probability (preferred)
PROB_ITM_TARGET_FALLBACK = 0.04  # 4% ITM probability (fallback)
PROB_ITM_TOLERANCE = 0.005  # ±0.5% tolerance
DAYS_TO_EXPIRY_RANGE = [30, 31, 32]  # Only use these days to expiry

def find_5pct_or_4pct_itm_call(df_exp, days_range=[30, 31, 32]):
    """
    Find call option with 5% ITM probability, fallback to 4% if not available.
    Only consider options with days_to_expiry in the specified range.
    """
    # Filter to calls with valid probability_itm and correct days_to_expiry
    if 'probability_itm' not in df_exp.columns or 'days_to_expiry' not in df_exp.columns:
        return None
    
    valid_calls = df_exp[
        (df_exp['option_type'] == 'C') &
        (df_exp['days_to_expiry'].isin(days_range)) &
        (df_exp['probability_itm'].notna()) &
        (df_exp['premium'].notna()) &
        (df_exp['premium'] > 0) &
        (df_exp['underlying_spot'].notna()) &
        (df_exp['underlying_spot'] > 0)
    ].copy()
    
    if len(valid_calls) == 0:
        return None
    
    # First, try to find 5% ITM probability (within tolerance)
    prob_5pct_diff = abs(valid_calls['probability_itm'] - PROB_ITM_TARGET_PRIMARY)
    within_5pct_tolerance = prob_5pct_diff <= PROB_ITM_TOLERANCE
    
    if within_5pct_tolerance.any():
        # Use the one closest to 5%
        best_idx = prob_5pct_diff[within_5pct_tolerance].idxmin()
        return valid_calls.loc[best_idx]
    
    # If no 5% found, try 4% ITM probability (within tolerance)
    prob_4pct_diff = abs(valid_calls['probability_itm'] - PROB_ITM_TARGET_FALLBACK)
    within_4pct_tolerance = prob_4pct_diff <= PROB_ITM_TOLERANCE
    
    if within_4pct_tolerance.any():
        # Use the one closest to 4%
        best_idx = prob_4pct_diff[within_4pct_tolerance].idxmin()
        return valid_calls.loc[best_idx]
    
    # If neither 5% nor 4% within tolerance, try closest to 5% first
    closest_to_5pct = prob_5pct_diff.idxmin()
    if prob_5pct_diff.loc[closest_to_5pct] <= 0.01:  # Within 1% of 5%
        return valid_calls.loc[closest_to_5pct]
    
    # Otherwise, try closest to 4%
    closest_to_4pct = prob_4pct_diff.idxmin()
    if prob_4pct_diff.loc[closest_to_4pct] <= 0.01:  # Within 1% of 4%
        return valid_calls.loc[closest_to_4pct]
    
    return None

def analyze_stock_file(file_path, year, ticker):
    """Analyze a single stock monthly file."""
    try:
        df = pd.read_csv(file_path)
        
        if len(df) == 0:
            return None
        
        df = df[df['option_type'] == 'C'].copy()
        
        if len(df) == 0:
            return None
        
        results = []
        
        # Group by expiration date and entry date
        for (exp_date, entry_date), df_exp in df.groupby(['expiration_date', 'date_only']):
            # Find call with 5% ITM probability (fallback to 4%), only days 30-32
            call = find_5pct_or_4pct_itm_call(df_exp, days_range=DAYS_TO_EXPIRY_RANGE)
            
            if call is None:
                continue
            
            # Get key values
            entry_spot = call['underlying_spot']
            strike = call['strike']
            prob_itm = call['probability_itm']
            premium = call.get('premium', call.get('mid_price', np.nan))
            premium_yield_pct = call.get('premium_yield_pct', np.nan)
            days_to_expiry = call['days_to_expiry']
            
            # Get expiry spot price
            if 'underlying_spot_at_expiry' in call.index and pd.notna(call.get('underlying_spot_at_expiry')):
                expiry_spot = call['underlying_spot_at_expiry']
            elif 'underlying_high_at_expiry' in call.index and pd.notna(call.get('underlying_high_at_expiry')):
                expiry_spot = call['underlying_high_at_expiry']
            elif 'underlying_close_at_expiry' in call.index and pd.notna(call.get('underlying_close_at_expiry')):
                expiry_spot = call['underlying_close_at_expiry']
            else:
                continue
            
            # Check if liquidated (expiry spot > strike)
            is_liquidated = expiry_spot > strike
            
            # Calculate liquidation depth
            if is_liquidated:
                liquidation_depth = expiry_spot - strike
                liquidation_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if entry_spot > 0 else np.nan
            else:
                liquidation_depth = 0.0
                liquidation_depth_pct = 0.0
            
            # Determine which target was used (5% or 4%)
            target_used = '5%' if abs(prob_itm - PROB_ITM_TARGET_PRIMARY) <= abs(prob_itm - PROB_ITM_TARGET_FALLBACK) else '4%'
            
            results.append({
                'year': year,
                'entry_date': entry_date,
                'expiration_date': exp_date,
                'days_to_expiry': days_to_expiry,
                'entry_spot': entry_spot,
                'strike': strike,
                'expiry_spot': expiry_spot,
                'probability_itm': prob_itm,
                'target_used': target_used,
                'premium': premium,
                'premium_yield_pct': premium_yield_pct,
                'is_liquidated': is_liquidated,
                'liquidation_depth': liquidation_depth,
                'liquidation_depth_pct': liquidation_depth_pct
            })
        
        if results:
            return pd.DataFrame(results)
        return None
        
    except Exception as e:
        print(f"  ❌ Error processing {file_path.name}: {e}")
        import traceback
        traceback.print_exc()
        return None

def main():
    """Main analysis function."""
    if len(sys.argv) < 2:
        print("Usage: python3 analyze_stock_5pct_4pct_itm_yield.py <TICKER>")
        print()
        print("Example:")
        print("  python3 analyze_stock_5pct_4pct_itm_yield.py NVDA")
        print("  python3 analyze_stock_5pct_4pct_itm_yield.py TSLA")
        sys.exit(1)
    
    TICKER = sys.argv[1].upper()
    data_dir = Path(f"python-boilerplate/data/{TICKER}/monthly")
    
    if not data_dir.exists():
        print(f"❌ Error: Data directory not found: {data_dir}")
        sys.exit(1)
    
    print("=" * 100)
    print(f"{TICKER} MONTHLY OPTIONS ANALYSIS - 5% ITM (Fallback to 4%)")
    print("=" * 100)
    print(f"Target: {PROB_ITM_TARGET_PRIMARY*100:.0f}% ITM probability (preferred)")
    print(f"Fallback: {PROB_ITM_TARGET_FALLBACK*100:.0f}% ITM probability (if 5% not available)")
    print(f"Tolerance: ±{PROB_ITM_TOLERANCE*100:.1f}%")
    print(f"Days to expiry: {DAYS_TO_EXPIRY_RANGE} only")
    print(f"Years: 2023, 2024, 2025")
    print()
    
    all_results = []
    
    for year in [2023, 2024, 2025]:
        file_path = data_dir / f"{year}_options_pessimistic.csv"
        
        if not file_path.exists():
            print(f"{year}: File not found")
            continue
        
        print(f"Processing {year}...")
        result_df = analyze_stock_file(file_path, year, TICKER)
        
        if result_df is not None and len(result_df) > 0:
            all_results.append(result_df)
            print(f"  Found {len(result_df)} expiration dates")
        else:
            print(f"  No data found")
        print()
    
    if not all_results:
        print("❌ No data found")
        return
    
    final_df = pd.concat(all_results, ignore_index=True)
    
    # Save detailed results - exact same format as AAPL
    output_file = Path(f"results/{TICKER.lower()}_5pct_4pct_itm_yield_detailed.csv")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    final_df.to_csv(output_file, index=False)
    print(f"✅ Detailed results saved to: {output_file}")
    print()
    
    # Analysis by year
    print("=" * 100)
    print("ANALYSIS BY YEAR")
    print("=" * 100)
    
    for year in [2023, 2024, 2025]:
        year_data = final_df[final_df['year'] == year].copy()
        
        if len(year_data) == 0:
            print(f"\n{year}: No data")
            continue
        
        valid_yields = year_data[year_data['premium_yield_pct'].notna()]['premium_yield_pct']
        
        print(f"\n{year}:")
        print("-" * 100)
        print(f"Total periods analyzed: {len(year_data)}")
        print(f"5% ITM used: {(year_data['target_used'] == '5%').sum()} ({(year_data['target_used'] == '5%').sum()/len(year_data)*100:.1f}%)")
        print(f"4% ITM used: {(year_data['target_used'] == '4%').sum()} ({(year_data['target_used'] == '4%').sum()/len(year_data)*100:.1f}%)")
        print()
        
        if len(valid_yields) > 0:
            print("Yield Generated (premium_yield_pct):")
            print(f"  Average monthly: {valid_yields.mean():.2f}%")
            print(f"  Median monthly: {valid_yields.median():.2f}%")
            print(f"  Min: {valid_yields.min():.2f}%")
            print(f"  Max: {valid_yields.max():.2f}%")
            print()
            print("Annualized APY:")
            print(f"  Average: {valid_yields.mean() * 12:.2f}%")
            print(f"  Median: {valid_yields.median() * 12:.2f}%")
            print()
        
        liquidated = year_data[year_data['is_liquidated'] == True]
        if len(liquidated) > 0:
            print(f"Liquidations: {len(liquidated)} ({len(liquidated)/len(year_data)*100:.1f}%)")
            print(f"  Average depth: ${liquidated['liquidation_depth'].mean():.2f} ({liquidated['liquidation_depth_pct'].mean():.2f}%)")
            print()
    
    # Overall summary
    print("=" * 100)
    print("OVERALL SUMMARY (2023-2025)")
    print("=" * 100)
    
    total_periods = len(final_df)
    valid_yields = final_df[final_df['premium_yield_pct'].notna()]['premium_yield_pct']
    
    print(f"Total periods analyzed: {total_periods}")
    print(f"5% ITM used: {(final_df['target_used'] == '5%').sum()} ({(final_df['target_used'] == '5%').sum()/total_periods*100:.1f}%)")
    print(f"4% ITM used: {(final_df['target_used'] == '4%').sum()} ({(final_df['target_used'] == '4%').sum()/total_periods*100:.1f}%)")
    print()
    
    if len(valid_yields) > 0:
        print("Overall Yield Statistics:")
        print(f"  Average monthly yield: {valid_yields.mean():.2f}%")
        print(f"  Median monthly yield: {valid_yields.median():.2f}%")
        print(f"  Min: {valid_yields.min():.2f}%")
        print(f"  Max: {valid_yields.max():.2f}%")
        print()
        print("Overall Annualized APY:")
        print(f"  Average: {valid_yields.mean() * 12:.2f}%")
        print(f"  Median: {valid_yields.median() * 12:.2f}%")
        print()
        
        # Leveraged APY at different LTV ratios
        print("Leveraged APY for Lenders (at different LTV ratios):")
        print("-" * 100)
        ltv_ratios = [0.50, 0.70, 0.75, 0.80]
        for ltv in ltv_ratios:
            leveraged_apy_avg = (valid_yields.mean() / ltv) * 12
            leveraged_apy_median = (valid_yields.median() / ltv) * 12
            print(f"  {ltv*100:.0f}% LTV: Average {leveraged_apy_avg:.2f}% APY, Median {leveraged_apy_median:.2f}% APY")
        print()
    
    liquidated_all = final_df[final_df['is_liquidated'] == True]
    print(f"Total liquidations: {len(liquidated_all)} ({len(liquidated_all)/total_periods*100:.1f}%)")
    if len(liquidated_all) > 0:
        print(f"Average liquidation depth: ${liquidated_all['liquidation_depth'].mean():.2f} ({liquidated_all['liquidation_depth_pct'].mean():.2f}%)")
        print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)

if __name__ == "__main__":
    main()
