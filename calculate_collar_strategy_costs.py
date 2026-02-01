#!/usr/bin/env python3
"""
Calculate collar strategy costs for monthly options.
Collar = Sell covered call (short call) + Buy protective long call

Strategy:
- Short call: Currently selling at ~5% ITM probability (very OTM)
- Long call: Buy further OTM call to protect upside (e.g., 10-20% OTM from spot)
- Net cost = (Long call premium - Short call premium) / Underlying spot
- This cost would be added as a borrow rate to the borrower

Output: Percentage cost per month for each ticker/year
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
SHORT_CALL_PROB_ITM_TARGET = 0.05  # 5% ITM probability for short call (current strategy)
LONG_CALL_OTM_PCT_MIN = 10.0  # Long call should be at least 10% OTM from spot
LONG_CALL_OTM_PCT_MAX = 30.0  # Long call should be at most 30% OTM from spot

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
    """
    Find the short call option closest to target ITM probability.
    Falls back to OTM percentage if probability_itm is not available.
    
    Args:
        df_exp: DataFrame filtered to a single expiration date
        prob_target: Target ITM probability (default 0.05 = 5%)
        tolerance: Acceptable range around target (default ±2%)
    
    Returns:
        Series with the best matching short call, or None
    """
    # Determine which columns to use
    price_col = get_price_column(df_exp)
    spot_col = get_underlying_spot(df_exp)
    
    if price_col is None or spot_col is None:
        return None
    
    # Filter to calls with valid data
    base_filter = (
        (df_exp['option_type'] == 'C') &
        (df_exp[price_col].notna()) &
        (df_exp[price_col] > 0) &
        (df_exp[spot_col].notna()) &
        (df_exp[spot_col] > 0)
    )
    
    # Try using probability_itm if available
    if 'probability_itm' in df_exp.columns:
        valid_calls = df_exp[base_filter & (df_exp['probability_itm'].notna())].copy()
        
        if len(valid_calls) > 0:
            # Find calls within tolerance of target probability
            prob_diff = abs(valid_calls['probability_itm'] - prob_target)
            within_tolerance = prob_diff <= tolerance
            
            if within_tolerance.any():
                # Use the one closest to target
                best_idx = prob_diff[within_tolerance].idxmin()
                return valid_calls.loc[best_idx]
            else:
                # If none within tolerance, use the one closest to target
                best_idx = prob_diff.idxmin()
                return valid_calls.loc[best_idx]
    
    # Fallback: Use OTM percentage (target ~5-10% OTM for ~5% ITM prob)
    # For ~5% ITM probability, typically means strike is slightly above spot
    # So OTM% would be around 0-10%
    if 'otm_pct' in df_exp.columns:
        valid_calls = df_exp[base_filter & (df_exp['otm_pct'].notna())].copy()
        
        if len(valid_calls) > 0:
            # Target OTM% around 0-10% (slightly OTM for ~5% ITM prob)
            # Filter to reasonable range
            otm_filtered = valid_calls[
                (valid_calls['otm_pct'] >= -5.0) &  # Allow slightly ITM
                (valid_calls['otm_pct'] <= 15.0)    # Up to 15% OTM
            ]
            
            if len(otm_filtered) > 0:
                # Prefer calls around 0-10% OTM
                otm_target = 5.0  # Target 5% OTM
                otm_diff = abs(otm_filtered['otm_pct'] - otm_target)
                best_idx = otm_diff.idxmin()
                return otm_filtered.loc[best_idx]
            else:
                # Use closest available
                otm_diff = abs(valid_calls['otm_pct'] - 5.0)
                best_idx = otm_diff.idxmin()
                return valid_calls.loc[best_idx]
    
    return None

def find_long_call(df_exp, short_call_strike, underlying_spot, otm_min=10.0, otm_max=30.0):
    """
    Find a long call option for upside protection.
    
    Args:
        df_exp: DataFrame filtered to a single expiration date
        short_call_strike: Strike of the short call
        underlying_spot: Current underlying spot price
        otm_min: Minimum OTM percentage for long call (default 10%)
        otm_max: Maximum OTM percentage for long call (default 30%)
    
    Returns:
        Series with the best matching long call, or None
    """
    # Determine which columns to use
    price_col = get_price_column(df_exp)
    if price_col is None:
        return None
    
    # Calculate target strike range for long call
    target_strike_min = underlying_spot * (1 + otm_min / 100.0)
    target_strike_max = underlying_spot * (1 + otm_max / 100.0)
    
    # Long call should be higher strike than short call
    target_strike_min = max(target_strike_min, short_call_strike * 1.1)
    
    # Filter to calls with valid data
    valid_calls = df_exp[
        (df_exp['option_type'] == 'C') &
        (df_exp['strike'] >= target_strike_min) &
        (df_exp['strike'] <= target_strike_max) &
        (df_exp[price_col].notna()) &
        (df_exp[price_col] > 0)
    ].copy()
    
    if len(valid_calls) == 0:
        return None
    
    # Prefer calls with higher strike (more OTM = cheaper) but still reasonable
    # Sort by strike ascending (closer to target_strike_min is better)
    valid_calls = valid_calls.sort_values('strike')
    
    # Use the first valid call (lowest strike in range = best protection)
    return valid_calls.iloc[0]

def calculate_collar_costs_for_file(file_path):
    """
    Calculate collar strategy costs for a single monthly file.
    
    Returns:
        DataFrame with collar cost analysis per expiration
    """
    try:
        df = pd.read_csv(file_path)
        
        if len(df) == 0:
            return None
        
        # Filter to call options only
        df = df[df['option_type'] == 'C'].copy()
        
        if len(df) == 0:
            return None
        
        results = []
        
        # Group by expiration date and entry date (date_only)
        for (exp_date, entry_date), df_exp in df.groupby(['expiration_date', 'date_only']):
            # Find short call (target ~5% ITM probability)
            short_call = find_short_call(df_exp, prob_target=SHORT_CALL_PROB_ITM_TARGET)
            
            if short_call is None:
                continue
            
            # Get underlying spot from appropriate column
            if 'underlying_spot' in short_call.index and pd.notna(short_call.get('underlying_spot')):
                underlying_spot = short_call['underlying_spot']
            elif 'underlying_high' in short_call.index and pd.notna(short_call.get('underlying_high')):
                underlying_spot = short_call['underlying_high']
            elif 'underlying_close' in short_call.index and pd.notna(short_call.get('underlying_close')):
                underlying_spot = short_call['underlying_close']
            else:
                continue
            
            short_strike = short_call['strike']
            
            # Get premium from appropriate column
            if 'premium' in short_call.index and pd.notna(short_call.get('premium')):
                short_premium = short_call['premium']
            elif 'mid_price' in short_call.index and pd.notna(short_call.get('mid_price')):
                short_premium = short_call['mid_price']
            elif 'close_price' in short_call.index and pd.notna(short_call.get('close_price')):
                short_premium = short_call['close_price']
            else:
                continue
            
            short_prob_itm = short_call.get('probability_itm', np.nan) if 'probability_itm' in short_call.index else np.nan
            
            # Find long call for protection
            long_call = find_long_call(
                df_exp, 
                short_strike, 
                underlying_spot,
                otm_min=LONG_CALL_OTM_PCT_MIN,
                otm_max=LONG_CALL_OTM_PCT_MAX
            )
            
            if long_call is None:
                # Try wider range if no call found
                long_call = find_long_call(
                    df_exp,
                    short_strike,
                    underlying_spot,
                    otm_min=5.0,  # Lower minimum
                    otm_max=50.0  # Higher maximum
                )
            
            if long_call is None:
                continue
            
            long_strike = long_call['strike']
            # Get premium from appropriate column
            if 'premium' in long_call.index and pd.notna(long_call.get('premium')):
                long_premium = long_call['premium']
            elif 'mid_price' in long_call.index and pd.notna(long_call.get('mid_price')):
                long_premium = long_call['mid_price']
            elif 'close_price' in long_call.index and pd.notna(long_call.get('close_price')):
                long_premium = long_call['close_price']
            else:
                continue
            long_prob_itm = long_call.get('probability_itm', np.nan) if 'probability_itm' in long_call.index else np.nan
            
            # Calculate net cost (negative = credit, positive = debit)
            net_premium_cost = long_premium - short_premium
            
            # Calculate as percentage of underlying spot
            collar_cost_pct = (net_premium_cost / underlying_spot) * 100 if underlying_spot > 0 else np.nan
            
            # Calculate the absolute cost of the long call protection (what you pay for protection)
            long_call_cost_pct = (long_premium / underlying_spot) * 100 if underlying_spot > 0 else np.nan
            
            # Calculate annualized cost (assuming ~30 days to expiry)
            days_to_expiry = short_call['days_to_expiry']
            annualized_cost_pct = (collar_cost_pct * 365 / days_to_expiry) if days_to_expiry > 0 else np.nan
            annualized_long_cost_pct = (long_call_cost_pct * 365 / days_to_expiry) if days_to_expiry > 0 else np.nan
            
            results.append({
                'ticker': short_call['underlying_symbol'],
                'entry_date': entry_date,
                'expiration_date': exp_date,
                'days_to_expiry': days_to_expiry,
                'underlying_spot': underlying_spot,
                'short_strike': short_strike,
                'short_premium': short_premium,
                'short_prob_itm': short_prob_itm,
                'short_otm_pct': short_call['otm_pct'],
                'long_strike': long_strike,
                'long_premium': long_premium,
                'long_prob_itm': long_prob_itm,
                'long_otm_pct': long_call['otm_pct'],
                'net_premium_cost': net_premium_cost,
                'collar_cost_pct': collar_cost_pct,
                'long_call_cost_pct': long_call_cost_pct,
                'annualized_cost_pct': annualized_cost_pct,
                'annualized_long_cost_pct': annualized_long_cost_pct,
                'strike_spread_pct': ((long_strike - short_strike) / underlying_spot) * 100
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
    """Main function to calculate collar costs for all tickers."""
    data_dir = Path("python-boilerplate/data")
    
    print("=" * 100)
    print("CALCULATING COLLAR STRATEGY COSTS FOR MONTHLY OPTIONS")
    print("=" * 100)
    print(f"Strategy:")
    print(f"  - Short call: ~{SHORT_CALL_PROB_ITM_TARGET*100:.0f}% ITM probability (current covered call)")
    print(f"  - Long call: {LONG_CALL_OTM_PCT_MIN:.0f}-{LONG_CALL_OTM_PCT_MAX:.0f}% OTM from spot (upside protection)")
    print(f"  - Net cost = (Long premium - Short premium) / Underlying spot")
    print(f"  - This cost would be added as a borrow rate to the borrower")
    print()
    
    # Find all ticker directories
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
            result_df = calculate_collar_costs_for_file(file_path)
            
            if result_df is not None and len(result_df) > 0:
                result_df['year'] = year
                ticker_results.append(result_df)
                print(f"  {year}: {len(result_df)} expiration dates analyzed")
        
        if ticker_results:
            ticker_df = pd.concat(ticker_results, ignore_index=True)
            ticker_df['ticker'] = ticker
            
            # Calculate summary statistics
            valid_costs = ticker_df['collar_cost_pct'].dropna()
            valid_annualized = ticker_df['annualized_cost_pct'].dropna()
            
            if len(valid_costs) > 0:
                print(f"  Summary for {ticker}:")
                print(f"    Monthly cost: Mean={valid_costs.mean():.2f}%, Median={valid_costs.median():.2f}%, Min={valid_costs.min():.2f}%, Max={valid_costs.max():.2f}%")
                print(f"    Annualized cost: Mean={valid_annualized.mean():.2f}%, Median={valid_annualized.median():.2f}%, Min={valid_annualized.min():.2f}%, Max={valid_annualized.max():.2f}%")
                print()
            
            all_results.append(ticker_df)
    
    if not all_results:
        print("❌ No data found")
        return
    
    # Combine all results
    final_df = pd.concat(all_results, ignore_index=True)
    
    # Save detailed results
    output_file = Path("results/collar_strategy_costs_detailed.csv")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    final_df.to_csv(output_file, index=False)
    print(f"✅ Detailed results saved to: {output_file}")
    print()
    
    # Create summary by ticker and year
    summary = final_df.groupby(['ticker', 'year']).agg({
        'collar_cost_pct': ['mean', 'median', 'std', 'min', 'max', 'count'],
        'long_call_cost_pct': ['mean', 'median', 'std', 'min', 'max'],
        'annualized_cost_pct': ['mean', 'median', 'std', 'min', 'max'],
        'annualized_long_cost_pct': ['mean', 'median', 'std', 'min', 'max']
    }).round(2)
    
    summary.columns = ['_'.join(col).strip() for col in summary.columns.values]
    summary = summary.reset_index()
    
    summary_file = Path("results/collar_strategy_costs_summary.csv")
    summary.to_csv(summary_file, index=False)
    print(f"✅ Summary saved to: {summary_file}")
    print()
    
    # Print overall summary
    print("=" * 100)
    print("OVERALL SUMMARY")
    print("=" * 100)
    
    valid_costs = final_df['collar_cost_pct'].dropna()
    valid_annualized = final_df['annualized_cost_pct'].dropna()
    
    print(f"Total expiration dates analyzed: {len(final_df):,}")
    print(f"Tickers analyzed: {final_df['ticker'].nunique()}")
    print()
    valid_long_costs = final_df['long_call_cost_pct'].dropna()
    valid_annualized_long = final_df['annualized_long_cost_pct'].dropna()
    
    print("Monthly Net Collar Cost (% of collateral):")
    print(f"  (Negative = Credit/Income, Positive = Debit/Cost)")
    print(f"  Mean: {valid_costs.mean():.2f}%")
    print(f"  Median: {valid_costs.median():.2f}%")
    print(f"  Std Dev: {valid_costs.std():.2f}%")
    print(f"  Min: {valid_costs.min():.2f}%")
    print(f"  Max: {valid_costs.max():.2f}%")
    print()
    print("Monthly Long Call Protection Cost (% of collateral):")
    print(f"  (Absolute cost of buying the protective long call)")
    print(f"  Mean: {valid_long_costs.mean():.2f}%")
    print(f"  Median: {valid_long_costs.median():.2f}%")
    print(f"  Std Dev: {valid_long_costs.std():.2f}%")
    print(f"  Min: {valid_long_costs.min():.2f}%")
    print(f"  Max: {valid_long_costs.max():.2f}%")
    print()
    print("Annualized Net Collar Cost (% of collateral):")
    print(f"  Mean: {valid_annualized.mean():.2f}%")
    print(f"  Median: {valid_annualized.median():.2f}%")
    print(f"  Std Dev: {valid_annualized.std():.2f}%")
    print(f"  Min: {valid_annualized.min():.2f}%")
    print(f"  Max: {valid_annualized.max():.2f}%")
    print()
    print("Annualized Long Call Protection Cost (% of collateral):")
    print(f"  Mean: {valid_annualized_long.mean():.2f}%")
    print(f"  Median: {valid_annualized_long.median():.2f}%")
    print(f"  Std Dev: {valid_annualized_long.std():.2f}%")
    print(f"  Min: {valid_annualized_long.min():.2f}%")
    print(f"  Max: {valid_annualized_long.max():.2f}%")
    print()
    
    # Show breakdown by ticker
    print("Breakdown by Ticker (Net Collar Cost):")
    print("-" * 100)
    ticker_summary = final_df.groupby('ticker')['collar_cost_pct'].agg(['mean', 'median', 'count']).round(2)
    ticker_summary.columns = ['Mean Net Cost %', 'Median Net Cost %', 'Count']
    ticker_summary = ticker_summary.sort_values('Mean Net Cost %')
    print(ticker_summary.to_string())
    print()
    
    print("Breakdown by Ticker (Long Call Protection Cost):")
    print("-" * 100)
    ticker_long_summary = final_df.groupby('ticker')['long_call_cost_pct'].agg(['mean', 'median', 'count']).round(2)
    ticker_long_summary.columns = ['Mean Long Cost %', 'Median Long Cost %', 'Count']
    ticker_long_summary = ticker_long_summary.sort_values('Mean Long Cost %')
    print(ticker_long_summary.to_string())
    print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)

if __name__ == "__main__":
    main()
