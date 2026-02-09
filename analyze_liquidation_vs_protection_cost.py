#!/usr/bin/env python3
"""
Analyze the trade-off between:
1. Getting liquidated when stock soars (but stock price appreciated)
2. Paying borrow rate to buy protective calls (e.g., 3% monthly = 36% annualized)

Key question: Is it less worrying to get liquidated after stock appreciates vs paying protection costs?

Analysis:
- Calculate liquidation scenarios (when stock price exceeds short call strike)
- Calculate cumulative protection costs over time
- Compare: Stock appreciation vs protection costs vs liquidation loss
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Strategy parameters
SHORT_CALL_PROB_ITM_TARGET = 0.05  # 5% ITM probability for short call
LONG_CALL_OTM_PCT_MIN = 10.0
LONG_CALL_OTM_PCT_MAX = 30.0
PROTECTION_COST_MONTHLY_PCT = 3.0  # Example: 3% monthly protection cost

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
    """Get underlying spot price."""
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

def analyze_liquidation_scenarios(file_path):
    """Analyze liquidation scenarios vs protection costs."""
    try:
        df = pd.read_csv(file_path)
        
        if len(df) == 0:
            return None
        
        df = df[df['option_type'] == 'C'].copy()
        
        if len(df) == 0:
            return None
        
        results = []
        
        for (exp_date, entry_date), df_exp in df.groupby(['expiration_date', 'date_only']):
            short_call = find_short_call(df_exp, prob_target=SHORT_CALL_PROB_ITM_TARGET)
            
            if short_call is None:
                continue
            
            # Get entry spot price
            if 'underlying_spot' in short_call.index and pd.notna(short_call.get('underlying_spot')):
                entry_spot = short_call['underlying_spot']
            elif 'underlying_high' in short_call.index and pd.notna(short_call.get('underlying_high')):
                entry_spot = short_call['underlying_high']
            elif 'underlying_close' in short_call.index and pd.notna(short_call.get('underlying_close')):
                entry_spot = short_call['underlying_close']
            else:
                continue
            
            short_strike = short_call['strike']
            days_to_expiry = short_call['days_to_expiry']
            
            # Get expiration spot price (pessimistic = high price)
            if 'underlying_high_at_expiry' in short_call.index and pd.notna(short_call.get('underlying_high_at_expiry')):
                expiry_spot = short_call['underlying_high_at_expiry']
            elif 'underlying_spot_at_expiry' in short_call.index and pd.notna(short_call.get('underlying_spot_at_expiry')):
                expiry_spot = short_call['underlying_spot_at_expiry']
            elif 'underlying_close_at_expiry' in short_call.index and pd.notna(short_call.get('underlying_close_at_expiry')):
                expiry_spot = short_call['underlying_close_at_expiry']
            else:
                continue
            
            # Check if liquidated (stock price exceeded short call strike)
            is_liquidated = expiry_spot > short_strike
            
            # Calculate stock appreciation
            stock_appreciation_pct = ((expiry_spot - entry_spot) / entry_spot) * 100 if entry_spot > 0 else np.nan
            
            # Calculate liquidation loss
            # If liquidated: borrower loses the stock (worth expiry_spot) but received short call premium
            # Net loss = expiry_spot - short_strike (the amount by which stock exceeded strike)
            if is_liquidated:
                liquidation_loss_pct = ((expiry_spot - short_strike) / entry_spot) * 100 if entry_spot > 0 else np.nan
            else:
                liquidation_loss_pct = 0.0
            
            # Calculate protection cost for this period
            # Using example 3% monthly cost
            protection_cost_pct = PROTECTION_COST_MONTHLY_PCT  # Monthly cost
            annualized_protection_cost = protection_cost_pct * 12
            
            # Net outcome comparison
            # Scenario 1: No protection, get liquidated
            if is_liquidated:
                net_without_protection = stock_appreciation_pct - liquidation_loss_pct
            else:
                net_without_protection = stock_appreciation_pct  # No liquidation, keep stock gains
            
            # Scenario 2: Pay protection, avoid liquidation
            net_with_protection = stock_appreciation_pct - protection_cost_pct
            
            # Calculate how many months of protection cost equals liquidation loss
            if liquidation_loss_pct > 0:
                months_to_break_even = liquidation_loss_pct / protection_cost_pct if protection_cost_pct > 0 else np.inf
            else:
                months_to_break_even = np.inf
            
            results.append({
                'ticker': short_call['underlying_symbol'],
                'entry_date': entry_date,
                'expiration_date': exp_date,
                'days_to_expiry': days_to_expiry,
                'entry_spot': entry_spot,
                'short_strike': short_strike,
                'expiry_spot': expiry_spot,
                'is_liquidated': is_liquidated,
                'stock_appreciation_pct': stock_appreciation_pct,
                'liquidation_loss_pct': liquidation_loss_pct,
                'protection_cost_pct': protection_cost_pct,
                'net_without_protection': net_without_protection,
                'net_with_protection': net_with_protection,
                'months_to_break_even': months_to_break_even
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
    data_dir = Path("python-boilerplate/data")
    
    print("=" * 100)
    print("LIQUIDATION vs PROTECTION COST ANALYSIS")
    print("=" * 100)
    print(f"Scenario Comparison:")
    print(f"  1. No Protection: Get liquidated when stock soars (lose stock above strike)")
    print(f"  2. With Protection: Pay {PROTECTION_COST_MONTHLY_PCT}% monthly ({PROTECTION_COST_MONTHLY_PCT*12}% annualized) to avoid liquidation")
    print()
    print(f"Key Question: Is it less worrying to get liquidated after stock appreciates")
    print(f"              vs paying protection costs?")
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
            result_df = analyze_liquidation_scenarios(file_path)
            
            if result_df is not None and len(result_df) > 0:
                result_df['year'] = year
                ticker_results.append(result_df)
        
        if ticker_results:
            ticker_df = pd.concat(ticker_results, ignore_index=True)
            ticker_df['ticker'] = ticker
            all_results.append(ticker_df)
    
    if not all_results:
        print("❌ No data found")
        return
    
    final_df = pd.concat(all_results, ignore_index=True)
    
    # Save detailed results
    output_file = Path("results/liquidation_vs_protection_analysis.csv")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    final_df.to_csv(output_file, index=False)
    print(f"✅ Detailed results saved to: {output_file}")
    print()
    
    # Analysis
    print("=" * 100)
    print("ANALYSIS RESULTS")
    print("=" * 100)
    
    total_periods = len(final_df)
    liquidated_periods = final_df[final_df['is_liquidated'] == True]
    non_liquidated_periods = final_df[final_df['is_liquidated'] == False]
    
    print(f"Total periods analyzed: {total_periods:,}")
    print(f"Liquidated periods: {len(liquidated_periods):,} ({len(liquidated_periods)/total_periods*100:.1f}%)")
    print(f"Non-liquidated periods: {len(non_liquidated_periods):,} ({len(non_liquidated_periods)/total_periods*100:.1f}%)")
    print()
    
    # Liquidation analysis
    if len(liquidated_periods) > 0:
        print("LIQUIDATION SCENARIOS (Stock Soared Above Strike):")
        print("-" * 100)
        print(f"Average stock appreciation: {liquidated_periods['stock_appreciation_pct'].mean():.2f}%")
        print(f"Average liquidation loss: {liquidated_periods['liquidation_loss_pct'].mean():.2f}%")
        print(f"Median liquidation loss: {liquidated_periods['liquidation_loss_pct'].median():.2f}%")
        print(f"Max liquidation loss: {liquidated_periods['liquidation_loss_pct'].max():.2f}%")
        print()
        print(f"Net outcome (appreciation - liquidation loss):")
        print(f"  Mean: {liquidated_periods['net_without_protection'].mean():.2f}%")
        print(f"  Median: {liquidated_periods['net_without_protection'].median():.2f}%")
        print()
        print(f"With protection ({PROTECTION_COST_MONTHLY_PCT}% monthly):")
        print(f"  Mean net: {liquidated_periods['net_with_protection'].mean():.2f}%")
        print(f"  Median net: {liquidated_periods['net_with_protection'].median():.2f}%")
        print()
        print(f"Break-even analysis:")
        print(f"  Average months of protection cost = liquidation loss: {liquidated_periods['months_to_break_even'].mean():.1f} months")
        print(f"  Median: {liquidated_periods['months_to_break_even'].median():.1f} months")
        print()
    
    # Non-liquidation analysis
    if len(non_liquidated_periods) > 0:
        print("NON-LIQUIDATION SCENARIOS (Stock Stayed Below Strike):")
        print("-" * 100)
        print(f"Average stock appreciation: {non_liquidated_periods['stock_appreciation_pct'].mean():.2f}%")
        print(f"Average stock depreciation: {non_liquidated_periods[non_liquidated_periods['stock_appreciation_pct'] < 0]['stock_appreciation_pct'].mean():.2f}%")
        print()
        print(f"Without protection (no liquidation, keep all gains):")
        print(f"  Mean net: {non_liquidated_periods['net_without_protection'].mean():.2f}%")
        print(f"  Median net: {non_liquidated_periods['net_without_protection'].median():.2f}%")
        print()
        print(f"With protection ({PROTECTION_COST_MONTHLY_PCT}% monthly cost):")
        print(f"  Mean net: {non_liquidated_periods['net_with_protection'].mean():.2f}%")
        print(f"  Median net: {non_liquidated_periods['net_with_protection'].median():.2f}%")
        print()
    
    # Overall comparison
    print("=" * 100)
    print("OVERALL COMPARISON")
    print("=" * 100)
    
    print(f"Strategy 1: No Protection (Accept Liquidation Risk)")
    print(f"  - Mean net outcome: {final_df['net_without_protection'].mean():.2f}%")
    print(f"  - Median net outcome: {final_df['net_without_protection'].median():.2f}%")
    print(f"  - Liquidation rate: {len(liquidated_periods)/total_periods*100:.1f}%")
    print()
    
    print(f"Strategy 2: Pay Protection ({PROTECTION_COST_MONTHLY_PCT}% monthly = {PROTECTION_COST_MONTHLY_PCT*12}% annualized)")
    print(f"  - Mean net outcome: {final_df['net_with_protection'].mean():.2f}%")
    print(f"  - Median net outcome: {final_df['net_with_protection'].median():.2f}%")
    print(f"  - Avoid liquidation: 100%")
    print()
    
    difference = final_df['net_with_protection'].mean() - final_df['net_without_protection'].mean()
    print(f"Cost of Protection:")
    print(f"  Average difference: {difference:.2f}% per month")
    print(f"  Annualized: {difference * 12:.2f}%")
    print()
    
    # Key insights
    print("=" * 100)
    print("KEY INSIGHTS")
    print("=" * 100)
    
    if len(liquidated_periods) > 0:
        avg_liquidation_loss = liquidated_periods['liquidation_loss_pct'].mean()
        avg_appreciation = liquidated_periods['stock_appreciation_pct'].mean()
        
        print(f"1. When liquidated (stock soars):")
        print(f"   - Stock appreciates by {avg_appreciation:.2f}% on average")
        print(f"   - But you lose {avg_liquidation_loss:.2f}% due to liquidation")
        print(f"   - Net: You still benefit from {avg_appreciation - avg_liquidation_loss:.2f}% of the appreciation")
        print()
        
        if avg_liquidation_loss > PROTECTION_COST_MONTHLY_PCT:
            print(f"2. Liquidation loss ({avg_liquidation_loss:.2f}%) > Protection cost ({PROTECTION_COST_MONTHLY_PCT}%)")
            print(f"   → Protection might be worth it IF liquidation happens frequently")
        else:
            print(f"2. Liquidation loss ({avg_liquidation_loss:.2f}%) < Protection cost ({PROTECTION_COST_MONTHLY_PCT}%)")
            print(f"   → Protection costs more than average liquidation loss")
        print()
        
        liquidation_rate = len(liquidated_periods) / total_periods * 100
        expected_liquidation_cost = (liquidation_rate / 100) * avg_liquidation_loss
        protection_cost = PROTECTION_COST_MONTHLY_PCT
        
        print(f"3. Expected cost comparison:")
        print(f"   - Expected liquidation cost: {liquidation_rate:.1f}% × {avg_liquidation_loss:.2f}% = {expected_liquidation_cost:.2f}% per month")
        print(f"   - Protection cost: {protection_cost:.2f}% per month")
        print()
        
        if expected_liquidation_cost < protection_cost:
            print(f"   → Expected liquidation cost ({expected_liquidation_cost:.2f}%) < Protection cost ({protection_cost:.2f}%)")
            print(f"   → It's cheaper to accept liquidation risk on average")
        else:
            print(f"   → Expected liquidation cost ({expected_liquidation_cost:.2f}%) > Protection cost ({protection_cost:.2f}%)")
            print(f"   → Protection is worth it on average")
        print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)

if __name__ == "__main__":
    main()
