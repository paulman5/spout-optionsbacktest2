#!/usr/bin/env python3
"""
Calculate the cost of buying protective calls during high volatility periods.
When volatility is super high, buying calls to protect upside becomes expensive.
This cost comes from the borrower's LTV (Loan-to-Value), effectively increasing borrowing costs.

Analysis:
- Identify high volatility periods (IV > threshold, e.g., 80th percentile)
- Calculate cost of buying protective long calls during those periods
- Show impact on borrowing costs and LTV
"""

import pandas as pd
import numpy as np
from pathlib import Path
import glob

# Force unbuffered output
import sys
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Strategy parameters
SHORT_CALL_PROB_ITM_TARGET = 0.05  # 5% ITM probability for short call
LONG_CALL_OTM_PCT_MIN = 10.0  # Long call should be at least 10% OTM from spot
LONG_CALL_OTM_PCT_MAX = 30.0  # Long call should be at most 30% OTM from spot
HIGH_VOL_THRESHOLD_PCT = 80  # Consider top 20% of IV as "high volatility"

def get_price_column(df):
    """Determine which price column to use."""
    if 'premium' in df.columns:
        return 'premium'
    elif 'mid_price' in df.columns:
        return 'mid_price'
    elif 'close_price' in df.columns:
        return 'close_price'
    return None

def get_underlying_spot(df):
    """Get underlying spot price, trying different columns."""
    if 'underlying_spot' in df.columns:
        return 'underlying_spot'
    elif 'underlying_high' in df.columns:
        return 'underlying_high'
    elif 'underlying_close' in df.columns:
        return 'underlying_close'
    return None

def find_short_call(df_exp, prob_target=0.05, tolerance=0.02):
    """Find the short call option closest to target ITM probability."""
    price_col = get_price_column(df_exp)
    spot_col = get_underlying_spot(df_exp)
    
    if price_col is None or spot_col is None:
        return None
    
    base_filter = (
        (df_exp['option_type'] == 'C') &
        (df_exp[price_col].notna()) &
        (df_exp[price_col] > 0) &
        (df_exp[spot_col].notna()) &
        (df_exp[spot_col] > 0)
    )
    
    if 'probability_itm' in df_exp.columns:
        valid_calls = df_exp[base_filter & (df_exp['probability_itm'].notna())].copy()
        if len(valid_calls) > 0:
            prob_diff = abs(valid_calls['probability_itm'] - prob_target)
            within_tolerance = prob_diff <= tolerance
            if within_tolerance.any():
                best_idx = prob_diff[within_tolerance].idxmin()
                return valid_calls.loc[best_idx]
            else:
                best_idx = prob_diff.idxmin()
                return valid_calls.loc[best_idx]
    
    if 'otm_pct' in df_exp.columns:
        valid_calls = df_exp[base_filter & (df_exp['otm_pct'].notna())].copy()
        if len(valid_calls) > 0:
            otm_filtered = valid_calls[
                (valid_calls['otm_pct'] >= -5.0) &
                (valid_calls['otm_pct'] <= 15.0)
            ]
            if len(otm_filtered) > 0:
                otm_target = 5.0
                otm_diff = abs(otm_filtered['otm_pct'] - otm_target)
                best_idx = otm_diff.idxmin()
                return otm_filtered.loc[best_idx]
            else:
                otm_diff = abs(valid_calls['otm_pct'] - 5.0)
                best_idx = otm_diff.idxmin()
                return valid_calls.loc[best_idx]
    
    return None

def find_long_call(df_exp, short_call_strike, underlying_spot, otm_min=10.0, otm_max=30.0):
    """Find a long call option for upside protection."""
    price_col = get_price_column(df_exp)
    if price_col is None:
        return None
    
    target_strike_min = underlying_spot * (1 + otm_min / 100.0)
    target_strike_max = underlying_spot * (1 + otm_max / 100.0)
    target_strike_min = max(target_strike_min, short_call_strike * 1.1)
    
    valid_calls = df_exp[
        (df_exp['option_type'] == 'C') &
        (df_exp['strike'] >= target_strike_min) &
        (df_exp['strike'] <= target_strike_max) &
        (df_exp[price_col].notna()) &
        (df_exp[price_col] > 0)
    ].copy()
    
    if len(valid_calls) == 0:
        # Try wider range if no call found
        target_strike_min = underlying_spot * (1 + 5.0 / 100.0)
        target_strike_max = underlying_spot * (1 + 50.0 / 100.0)
        target_strike_min = max(target_strike_min, short_call_strike * 1.1)
        
        valid_calls = df_exp[
            (df_exp['option_type'] == 'C') &
            (df_exp['strike'] >= target_strike_min) &
            (df_exp['strike'] <= target_strike_max) &
            (df_exp[price_col].notna()) &
            (df_exp[price_col] > 0)
        ].copy()
        
        if len(valid_calls) == 0:
            return None
    
    valid_calls = valid_calls.sort_values('strike')
    return valid_calls.iloc[0]

def calculate_protection_costs_for_file(file_path):
    """Calculate protection costs, identifying high volatility periods."""
    try:
        df = pd.read_csv(file_path)
        
        if len(df) == 0:
            return None
        
        df = df[df['option_type'] == 'C'].copy()
        
        if len(df) == 0:
            return None
        
        # Calculate IV threshold for high volatility
        if 'implied_volatility' in df.columns:
            iv_values = df['implied_volatility'].dropna()
            if len(iv_values) > 0:
                iv_threshold = np.percentile(iv_values, HIGH_VOL_THRESHOLD_PCT)
            else:
                iv_threshold = None
        else:
            iv_threshold = None
        
        results = []
        
        for (exp_date, entry_date), df_exp in df.groupby(['expiration_date', 'date_only']):
            short_call = find_short_call(df_exp, prob_target=SHORT_CALL_PROB_ITM_TARGET)
            
            if short_call is None:
                continue
            
            # Get underlying spot
            if 'underlying_spot' in short_call.index and pd.notna(short_call.get('underlying_spot')):
                underlying_spot = short_call['underlying_spot']
            elif 'underlying_high' in short_call.index and pd.notna(short_call.get('underlying_high')):
                underlying_spot = short_call['underlying_high']
            elif 'underlying_close' in short_call.index and pd.notna(short_call.get('underlying_close')):
                underlying_spot = short_call['underlying_close']
            else:
                continue
            
            short_strike = short_call['strike']
            
            # Get premium
            if 'premium' in short_call.index and pd.notna(short_call.get('premium')):
                short_premium = short_call['premium']
            elif 'mid_price' in short_call.index and pd.notna(short_call.get('mid_price')):
                short_premium = short_call['mid_price']
            elif 'close_price' in short_call.index and pd.notna(short_call.get('close_price')):
                short_premium = short_call['close_price']
            else:
                continue
            
            # Get IV
            iv = short_call.get('implied_volatility', np.nan) if 'implied_volatility' in short_call.index else np.nan
            
            # Check if high volatility
            is_high_vol = False
            if pd.notna(iv) and iv_threshold is not None:
                is_high_vol = iv >= iv_threshold
            
            # Find long call
            long_call = find_long_call(
                df_exp, 
                short_strike, 
                underlying_spot,
                otm_min=LONG_CALL_OTM_PCT_MIN,
                otm_max=LONG_CALL_OTM_PCT_MAX
            )
            
            if long_call is None:
                continue
            
            long_strike = long_call['strike']
            
            # Get long call premium
            if 'premium' in long_call.index and pd.notna(long_call.get('premium')):
                long_premium = long_call['premium']
            elif 'mid_price' in long_call.index and pd.notna(long_call.get('mid_price')):
                long_premium = long_call['mid_price']
            elif 'close_price' in long_call.index and pd.notna(long_call.get('close_price')):
                long_premium = long_call['close_price']
            else:
                continue
            
            days_to_expiry = short_call['days_to_expiry']
            
            # Calculate costs
            long_call_cost_pct = (long_premium / underlying_spot) * 100 if underlying_spot > 0 else np.nan
            annualized_long_cost_pct = (long_call_cost_pct * 365 / days_to_expiry) if days_to_expiry > 0 else np.nan
            
            # Net cost (negative = credit, positive = debit)
            net_premium_cost = long_premium - short_premium
            collar_cost_pct = (net_premium_cost / underlying_spot) * 100 if underlying_spot > 0 else np.nan
            
            results.append({
                'ticker': short_call['underlying_symbol'],
                'entry_date': entry_date,
                'expiration_date': exp_date,
                'days_to_expiry': days_to_expiry,
                'underlying_spot': underlying_spot,
                'implied_volatility': iv,
                'is_high_vol': is_high_vol,
                'short_strike': short_strike,
                'short_premium': short_premium,
                'long_strike': long_strike,
                'long_premium': long_premium,
                'long_call_cost_pct': long_call_cost_pct,
                'annualized_long_cost_pct': annualized_long_cost_pct,
                'collar_cost_pct': collar_cost_pct,
                'iv_threshold': iv_threshold if iv_threshold is not None else np.nan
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
    """Main function to calculate high volatility protection costs."""
    data_dir = Path("python-boilerplate/data")
    
    print("=" * 100)
    print("CALCULATING HIGH VOLATILITY PROTECTION COSTS")
    print("=" * 100)
    print(f"Strategy:")
    print(f"  - Short call: ~{SHORT_CALL_PROB_ITM_TARGET*100:.0f}% ITM probability (current covered call)")
    print(f"  - Long call: {LONG_CALL_OTM_PCT_MIN:.0f}-{LONG_CALL_OTM_PCT_MAX:.0f}% OTM from spot (upside protection)")
    print(f"  - High volatility: Top {100-HIGH_VOL_THRESHOLD_PCT}% of IV values")
    print(f"  - Cost comes from borrower's LTV (reduces available collateral)")
    print()
    
    ticker_dirs = sorted([d for d in data_dir.iterdir() if d.is_dir()])
    
    all_results = []
    
    for ticker_dir in ticker_dirs:
        ticker = ticker_dir.name
        monthly_dir = ticker_dir / 'monthly'
        
        if not monthly_dir.exists():
            continue
        
        monthly_files = sorted(monthly_dir.glob('*_options_pessimistic.csv'))
        
        if not monthly_files:
            continue
        
        print(f"Processing {ticker}...")
        ticker_results = []
        
        for file_path in monthly_files:
            year = file_path.stem.split('_')[0]
            result_df = calculate_protection_costs_for_file(file_path)
            
            if result_df is not None and len(result_df) > 0:
                result_df['year'] = year
                ticker_results.append(result_df)
        
        if ticker_results:
            ticker_df = pd.concat(ticker_results, ignore_index=True)
            ticker_df['ticker'] = ticker
            
            # Calculate summary
            all_vol = ticker_df['long_call_cost_pct'].dropna()
            high_vol = ticker_df[ticker_df['is_high_vol'] == True]['long_call_cost_pct'].dropna()
            
            if len(all_vol) > 0:
                print(f"  All periods: Mean={all_vol.mean():.2f}%, Median={all_vol.median():.2f}%")
                if len(high_vol) > 0:
                    print(f"  High volatility: Mean={high_vol.mean():.2f}%, Median={high_vol.median():.2f}% ({len(high_vol)} periods)")
                print()
            
            all_results.append(ticker_df)
    
    if not all_results:
        print("❌ No data found")
        return
    
    final_df = pd.concat(all_results, ignore_index=True)
    
    # Save detailed results
    output_file = Path("results/high_volatility_protection_costs_detailed.csv")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    final_df.to_csv(output_file, index=False)
    print(f"✅ Detailed results saved to: {output_file}")
    print()
    
    # Analysis: High volatility vs normal volatility
    print("=" * 100)
    print("HIGH VOLATILITY IMPACT ANALYSIS")
    print("=" * 100)
    
    # Overall statistics
    all_costs = final_df['long_call_cost_pct'].dropna()
    high_vol_costs = final_df[final_df['is_high_vol'] == True]['long_call_cost_pct'].dropna()
    normal_vol_costs = final_df[final_df['is_high_vol'] == False]['long_call_cost_pct'].dropna()
    
    print(f"Total periods analyzed: {len(final_df):,}")
    print(f"High volatility periods: {len(high_vol_costs):,} ({len(high_vol_costs)/len(final_df)*100:.1f}%)")
    print(f"Normal volatility periods: {len(normal_vol_costs):,} ({len(normal_vol_costs)/len(final_df)*100:.1f}%)")
    print()
    
    print("Monthly Long Call Protection Cost (% of collateral):")
    print("-" * 100)
    print(f"All periods:")
    print(f"  Mean: {all_costs.mean():.2f}%")
    print(f"  Median: {all_costs.median():.2f}%")
    print(f"  Std Dev: {all_costs.std():.2f}%")
    print(f"  Min: {all_costs.min():.2f}%")
    print(f"  Max: {all_costs.max():.2f}%")
    print()
    
    if len(high_vol_costs) > 0:
        print(f"High volatility periods (top {100-HIGH_VOL_THRESHOLD_PCT}% IV):")
        print(f"  Mean: {high_vol_costs.mean():.2f}%")
        print(f"  Median: {high_vol_costs.median():.2f}%")
        print(f"  Std Dev: {high_vol_costs.std():.2f}%")
        print(f"  Min: {high_vol_costs.min():.2f}%")
        print(f"  Max: {high_vol_costs.max():.2f}%")
        print()
    
    if len(normal_vol_costs) > 0:
        print(f"Normal volatility periods:")
        print(f"  Mean: {normal_vol_costs.mean():.2f}%")
        print(f"  Median: {normal_vol_costs.median():.2f}%")
        print(f"  Std Dev: {normal_vol_costs.std():.2f}%")
        print(f"  Min: {normal_vol_costs.min():.2f}%")
        print(f"  Max: {normal_vol_costs.max():.2f}%")
        print()
    
    # Calculate annualized costs
    all_annualized = final_df['annualized_long_cost_pct'].dropna()
    high_vol_annualized = final_df[final_df['is_high_vol'] == True]['annualized_long_cost_pct'].dropna()
    normal_vol_annualized = final_df[final_df['is_high_vol'] == False]['annualized_long_cost_pct'].dropna()
    
    print("Annualized Long Call Protection Cost (% of collateral):")
    print("-" * 100)
    print(f"All periods:")
    print(f"  Mean: {all_annualized.mean():.2f}%")
    print(f"  Median: {all_annualized.median():.2f}%")
    print()
    
    if len(high_vol_annualized) > 0:
        print(f"High volatility periods:")
        print(f"  Mean: {high_vol_annualized.mean():.2f}%")
        print(f"  Median: {high_vol_annualized.median():.2f}%")
        print()
    
    if len(normal_vol_annualized) > 0:
        print(f"Normal volatility periods:")
        print(f"  Mean: {normal_vol_annualized.mean():.2f}%")
        print(f"  Median: {normal_vol_annualized.median():.2f}%")
        print()
    
    # Impact on borrowing cost
    if len(high_vol_costs) > 0 and len(normal_vol_costs) > 0:
        cost_increase = high_vol_costs.mean() - normal_vol_costs.mean()
        cost_increase_annualized = high_vol_annualized.mean() - normal_vol_annualized.mean()
        
        print("=" * 100)
        print("BORROWING COST IMPACT")
        print("=" * 100)
        print(f"When volatility is high, the cost of buying protective calls increases:")
        print(f"  Additional monthly cost: +{cost_increase:.2f}% of collateral")
        print(f"  Additional annualized cost: +{cost_increase_annualized:.2f}% of collateral")
        print()
        print(f"This cost comes from the borrower's LTV:")
        print(f"  - Reduces available collateral by {high_vol_costs.mean():.2f}% per month during high vol")
        print(f"  - Effectively increases borrowing cost by {cost_increase_annualized:.2f}% annually")
        print()
        print(f"Example: If base borrowing rate is 10% APY:")
        print(f"  Normal vol: Borrowing cost = 10% + {normal_vol_annualized.mean():.2f}% = {10 + normal_vol_annualized.mean():.2f}% APY")
        print(f"  High vol: Borrowing cost = 10% + {high_vol_annualized.mean():.2f}% = {10 + high_vol_annualized.mean():.2f}% APY")
        print()
    
    # Breakdown by ticker
    print("=" * 100)
    print("BREAKDOWN BY TICKER (High Volatility Periods)")
    print("=" * 100)
    ticker_high_vol = final_df[final_df['is_high_vol'] == True].groupby('ticker')['long_call_cost_pct'].agg(['mean', 'median', 'count']).round(2)
    ticker_high_vol.columns = ['Mean Cost %', 'Median Cost %', 'Count']
    ticker_high_vol = ticker_high_vol.sort_values('Mean Cost %', ascending=False)
    print(ticker_high_vol.to_string())
    print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)

if __name__ == "__main__":
    main()
