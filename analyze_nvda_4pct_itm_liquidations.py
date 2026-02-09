#!/usr/bin/env python3
"""
Analyze NVDA monthly options for 2023-2025 with 4% ITM probability:
- Count liquidations (when stock exceeded strike at expiry)
- Calculate depth of liquidation (how far ITM)
- Calculate yield generated (premium_yield_pct)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Strategy parameters
PROB_ITM_TARGET_PRIMARY = 0.04  # 4% ITM probability (preferred)
PROB_ITM_TARGET_FALLBACK = 0.03  # 3% ITM probability (fallback)
PROB_ITM_TOLERANCE = 0.005  # ±0.5% tolerance
DAYS_TO_EXPIRY_RANGE = [30, 31, 32]  # Only use these days to expiry

def find_4pct_or_3pct_itm_call(df_exp, days_range=[30, 31, 32]):
    """
    Find call option with 4% ITM probability, fallback to 3% if not available.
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
    
    # First, try to find 4% ITM probability (within tolerance)
    prob_4pct_diff = abs(valid_calls['probability_itm'] - PROB_ITM_TARGET_PRIMARY)
    within_4pct_tolerance = prob_4pct_diff <= PROB_ITM_TOLERANCE
    
    if within_4pct_tolerance.any():
        # Use the one closest to 4%
        best_idx = prob_4pct_diff[within_4pct_tolerance].idxmin()
        return valid_calls.loc[best_idx]
    
    # If no 4% found, try 3% ITM probability (within tolerance)
    prob_3pct_diff = abs(valid_calls['probability_itm'] - PROB_ITM_TARGET_FALLBACK)
    within_3pct_tolerance = prob_3pct_diff <= PROB_ITM_TOLERANCE
    
    if within_3pct_tolerance.any():
        # Use the one closest to 3%
        best_idx = prob_3pct_diff[within_3pct_tolerance].idxmin()
        return valid_calls.loc[best_idx]
    
    # If neither 4% nor 3% within tolerance, try closest to 4% first
    closest_to_4pct = prob_4pct_diff.idxmin()
    if prob_4pct_diff.loc[closest_to_4pct] <= 0.01:  # Within 1% of 4%
        return valid_calls.loc[closest_to_4pct]
    
    # Otherwise, try closest to 3%
    closest_to_3pct = prob_3pct_diff.idxmin()
    if prob_3pct_diff.loc[closest_to_3pct] <= 0.01:  # Within 1% of 3%
        return valid_calls.loc[closest_to_3pct]
    
    return None

def analyze_nvda_file(file_path, year):
    """Analyze a single NVDA monthly file."""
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
            # Find call with 4% ITM probability (fallback to 3%), only days 30-32
            call = find_4pct_or_3pct_itm_call(df_exp, days_range=DAYS_TO_EXPIRY_RANGE)
            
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
            
            # Calculate liquidation depth (how far ITM)
            if is_liquidated:
                liquidation_depth = expiry_spot - strike
                liquidation_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if entry_spot > 0 else np.nan
            else:
                liquidation_depth = 0.0
                liquidation_depth_pct = 0.0
            
            # Stock appreciation
            stock_appreciation_pct = ((expiry_spot - entry_spot) / entry_spot) * 100 if entry_spot > 0 else np.nan
            
            # Determine which target was used (4% or 3%)
            target_used = '4%' if abs(prob_itm - PROB_ITM_TARGET_PRIMARY) <= abs(prob_itm - PROB_ITM_TARGET_FALLBACK) else '3%'
            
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
                'liquidation_depth_pct': liquidation_depth_pct,
                'stock_appreciation_pct': stock_appreciation_pct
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
    data_dir = Path("python-boilerplate/data/NVDA/monthly")
    
    print("=" * 100)
    print("NVDA MONTHLY OPTIONS ANALYSIS - 4% ITM PROBABILITY (Fallback to 3%)")
    print("=" * 100)
    print(f"Target: {PROB_ITM_TARGET_PRIMARY*100:.0f}% ITM probability (preferred)")
    print(f"Fallback: {PROB_ITM_TARGET_FALLBACK*100:.0f}% ITM probability (if 4% not available)")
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
        result_df = analyze_nvda_file(file_path, year)
        
        if result_df is not None and len(result_df) > 0:
            all_results.append(result_df)
            print(f"  Found {len(result_df)} expiration dates with 4% ITM calls")
        else:
            print(f"  No data found")
        print()
    
    if not all_results:
        print("❌ No data found")
        return
    
    final_df = pd.concat(all_results, ignore_index=True)
    
    # Save detailed results
    output_file = Path("results/nvda_4pct_itm_liquidations_detailed.csv")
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
        
        total_periods = len(year_data)
        liquidated = year_data[year_data['is_liquidated'] == True]
        not_liquidated = year_data[year_data['is_liquidated'] == False]
        
        print(f"\n{year}:")
        print("-" * 100)
        print(f"Total periods analyzed: {total_periods}")
        print(f"Liquidated: {len(liquidated)} ({len(liquidated)/total_periods*100:.1f}%)")
        print(f"Not liquidated: {len(not_liquidated)} ({len(not_liquidated)/total_periods*100:.1f}%)")
        print()
        
        if len(liquidated) > 0:
            print("Liquidation Details:")
            print(f"  Average depth: ${liquidated['liquidation_depth'].mean():.2f} ({liquidated['liquidation_depth_pct'].mean():.2f}%)")
            print(f"  Median depth: ${liquidated['liquidation_depth'].median():.2f} ({liquidated['liquidation_depth_pct'].median():.2f}%)")
            print(f"  Min depth: ${liquidated['liquidation_depth'].min():.2f} ({liquidated['liquidation_depth_pct'].min():.2f}%)")
            print(f"  Max depth: ${liquidated['liquidation_depth'].max():.2f} ({liquidated['liquidation_depth_pct'].max():.2f}%)")
            print()
            print("Liquidation Examples:")
            for idx, row in liquidated.head(5).iterrows():
                print(f"  {row['entry_date']} → {row['expiration_date']}: Strike ${row['strike']:.2f}, Expiry ${row['expiry_spot']:.2f}, Depth ${row['liquidation_depth']:.2f} ({row['liquidation_depth_pct']:.2f}%)")
            print()
        
        # Yield analysis
        valid_yields = year_data[year_data['premium_yield_pct'].notna()]['premium_yield_pct']
        if len(valid_yields) > 0:
            print("Yield Generated (premium_yield_pct):")
            print(f"  Average: {valid_yields.mean():.2f}%")
            print(f"  Median: {valid_yields.median():.2f}%")
            print(f"  Min: {valid_yields.min():.2f}%")
            print(f"  Max: {valid_yields.max():.2f}%")
            print()
            
            if len(liquidated) > 0:
                liquidated_yields = liquidated[liquidated['premium_yield_pct'].notna()]['premium_yield_pct']
                if len(liquidated_yields) > 0:
                    print("Yield for Liquidated Periods:")
                    print(f"  Average: {liquidated_yields.mean():.2f}%")
                    print(f"  Median: {liquidated_yields.median():.2f}%")
                    print()
            
            if len(not_liquidated) > 0:
                not_liquidated_yields = not_liquidated[not_liquidated['premium_yield_pct'].notna()]['premium_yield_pct']
                if len(not_liquidated_yields) > 0:
                    print("Yield for Non-Liquidated Periods:")
                    print(f"  Average: {not_liquidated_yields.mean():.2f}%")
                    print(f"  Median: {not_liquidated_yields.median():.2f}%")
                    print()
    
    # Overall summary
    print("=" * 100)
    print("OVERALL SUMMARY (2023-2025)")
    print("=" * 100)
    
    total_periods = len(final_df)
    total_liquidated = final_df[final_df['is_liquidated'] == True]
    
    print(f"Total periods analyzed: {total_periods}")
    print(f"Total liquidations: {len(total_liquidated)} ({len(total_liquidated)/total_periods*100:.1f}%)")
    print()
    
    if len(total_liquidated) > 0:
        print("Overall Liquidation Depth:")
        print(f"  Average: ${total_liquidated['liquidation_depth'].mean():.2f} ({total_liquidated['liquidation_depth_pct'].mean():.2f}%)")
        print(f"  Median: ${total_liquidated['liquidation_depth'].median():.2f} ({total_liquidated['liquidation_depth_pct'].median():.2f}%)")
        print(f"  Min: ${total_liquidated['liquidation_depth'].min():.2f} ({total_liquidated['liquidation_depth_pct'].min():.2f}%)")
        print(f"  Max: ${total_liquidated['liquidation_depth'].max():.2f} ({total_liquidated['liquidation_depth_pct'].max():.2f}%)")
        print()
    
    valid_yields = final_df[final_df['premium_yield_pct'].notna()]['premium_yield_pct']
    if len(valid_yields) > 0:
        print("Overall Yield Generated:")
        print(f"  Average: {valid_yields.mean():.2f}%")
        print(f"  Median: {valid_yields.median():.2f}%")
        print(f"  Total periods with yield: {len(valid_yields)}")
        print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)

if __name__ == "__main__":
    main()
