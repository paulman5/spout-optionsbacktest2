#!/usr/bin/env python3
"""
Analyze borrower costs: Covered Calls (0% rate) vs Aave for any stock.

This script reads detailed results from ITM yield analysis and compares
the total cost to borrowers between:
- Covered Call Strategy: 0% interest rate, but liquidation losses
- Aave Strategy: 3.5% APY interest, no liquidation risk

Usage:
    python3 analyze_borrower_costs_vs_aave.py <TICKER> <results_file>
    
Example:
    python3 analyze_borrower_costs_vs_aave.py NVDA results/nvda_4pct_itm_liquidations_detailed.csv
    python3 analyze_borrower_costs_vs_aave.py AAPL results/aapl_5pct_4pct_itm_yield_detailed.csv
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Assumptions
COLLATERAL_VALUE = 100  # $100 collateral
BORROWED_AMOUNT = 75  # $75 borrowed (75% LTV)
AAVE_APY = 0.035  # 3.5% APY
AAVE_MONTHLY_RATE = AAVE_APY / 12

def analyze_borrower_costs(df, ticker):
    """
    Analyze borrower costs for covered calls vs Aave.
    
    Args:
        df: DataFrame with columns: year, entry_date, expiration_date, 
            entry_spot, strike, expiry_spot, premium, premium_yield_pct,
            is_liquidated, liquidation_depth, liquidation_depth_pct
        ticker: Stock ticker symbol
    """
    print("=" * 100)
    print(f"BORROWER COST ANALYSIS: {ticker} - Covered Calls (0% rate) vs Aave")
    print("=" * 100)
    print()
    print("Assumptions:")
    print(f"  - Covered Call: 0% interest rate (all premiums go to lenders)")
    print(f"  - Borrower loses liquidation_depth when option expires ITM")
    print(f"  - Aave: ~{AAVE_APY*100:.1f}% APY interest on borrowed amount")
    print(f"  - LTV: {BORROWED_AMOUNT/COLLATERAL_VALUE*100:.0f}% (borrower provides ${COLLATERAL_VALUE} collateral, borrows ${BORROWED_AMOUNT})")
    print()
    
    # Calculate costs
    total_liquidation_loss = df['liquidation_depth'].sum()
    total_aave_interest = len(df) * BORROWED_AMOUNT * AAVE_MONTHLY_RATE
    net_savings = total_aave_interest - total_liquidation_loss
    
    # Calculate total premiums (for reference)
    total_premiums = df['premium'].sum()
    
    print("OVERALL SUMMARY:")
    print("-" * 100)
    print(f"Total periods analyzed: {len(df)} (~{len(df)/12:.1f} years)")
    print()
    print(f"Covered Call Strategy (0% rate, premiums to lenders):")
    print(f"  Total premiums collected (by lenders): ${total_premiums:.2f}")
    print(f"  Total liquidation losses (paid by borrower): ${total_liquidation_loss:.2f}")
    print(f"  Net cost to borrower: ${total_liquidation_loss:.2f}")
    print(f"  Average cost per period: ${total_liquidation_loss/len(df):.2f}")
    print()
    print(f"Aave Strategy ({AAVE_APY*100:.1f}% APY):")
    print(f"  Total interest paid (over {len(df)} periods): ${total_aave_interest:.2f}")
    print(f"  Average interest per period: ${total_aave_interest/len(df):.2f}")
    print()
    print("COMPARISON:")
    print("-" * 100)
    if net_savings > 0:
        print(f"✅ Borrower saves ${net_savings:.2f} with Covered Calls")
        print(f"   Savings: {(net_savings/total_aave_interest)*100:.1f}% less than Aave")
        print(f"   Savings per period: ${net_savings/len(df):.2f}")
        print(f"   Annualized savings: ${net_savings/len(df) * 12:.2f} per year")
    else:
        print(f"❌ Borrower pays ${abs(net_savings):.2f} MORE with Covered Calls")
        print(f"   Additional cost: {(abs(net_savings)/total_aave_interest)*100:.1f}% more than Aave")
        print(f"   Additional cost per period: ${abs(net_savings)/len(df):.2f}")
    print()
    
    # As percentage of borrowed amount
    print("As percentage of borrowed amount ($75):")
    print(f"  Covered Call cost: {(total_liquidation_loss/BORROWED_AMOUNT)*100:.2f}%")
    print(f"  Aave interest cost: {(total_aave_interest/BORROWED_AMOUNT)*100:.2f}%")
    if net_savings > 0:
        print(f"  Net savings: {(net_savings/BORROWED_AMOUNT)*100:.2f}%")
    else:
        print(f"  Net additional cost: {(abs(net_savings)/BORROWED_AMOUNT)*100:.2f}%")
    print()
    
    # Breakdown by year
    print("=" * 100)
    print("BREAKDOWN BY YEAR")
    print("=" * 100)
    print()
    
    for year in sorted(df['year'].unique()):
        year_data = df[df['year'] == year].copy()
        
        year_liquidation_loss = year_data['liquidation_depth'].sum()
        year_aave_interest = len(year_data) * BORROWED_AMOUNT * AAVE_MONTHLY_RATE
        year_net_benefit = year_aave_interest - year_liquidation_loss
        
        print(f"{year}:")
        print(f"  Periods: {len(year_data)}")
        print(f"  Liquidation losses: ${year_liquidation_loss:.2f}")
        print(f"  Aave interest: ${year_aave_interest:.2f}")
        print(f"  Net benefit: ${year_net_benefit:.2f}")
        if year_net_benefit > 0:
            print(f"  ✅ Better off with Covered Calls")
        else:
            print(f"  ❌ Better off with Aave")
        print()
    
    # Show liquidation events
    liquidated = df[df['is_liquidated'] == True].copy()
    
    if len(liquidated) > 0:
        print("=" * 100)
        print(f"LIQUIDATION EVENTS ({len(liquidated)} total):")
        print("=" * 100)
        print()
        
        for idx, row in liquidated.iterrows():
            entry_spot = row['entry_spot']
            strike = row['strike']
            expiry_spot = row['expiry_spot']
            liquidation_loss = row['liquidation_depth']
            liquidation_pct = row.get('liquidation_depth_pct', (liquidation_loss / entry_spot) * 100 if entry_spot > 0 else 0)
            aave_interest = BORROWED_AMOUNT * AAVE_MONTHLY_RATE
            
            print(f"{row['entry_date']} → {row['expiration_date']}:")
            print(f"  Entry: ${entry_spot:.2f}, Strike: ${strike:.0f}, Expiry: ${expiry_spot:.2f}")
            print(f"  Liquidation loss: ${liquidation_loss:.2f} ({liquidation_pct:.2f}%)")
            print(f"  Aave interest (for this period): ${aave_interest:.2f}")
            print(f"  Net cost vs Aave: ${liquidation_loss - aave_interest:.2f}")
            print()
    
    # Key insights
    print("=" * 100)
    print("KEY INSIGHTS:")
    print("=" * 100)
    print()
    
    non_liquidated = len(df) - len(liquidated)
    non_liquidated_pct = (non_liquidated / len(df)) * 100
    liquidated_pct = (len(liquidated) / len(df)) * 100
    
    print(f"Risk Distribution:")
    print(f"  ✅ {non_liquidated} periods ({non_liquidated_pct:.1f}%): No liquidation → Save ${AAVE_MONTHLY_RATE * BORROWED_AMOUNT:.2f}/period vs Aave")
    print(f"  ❌ {len(liquidated)} periods ({liquidated_pct:.1f}%): Liquidation → Pay liquidation loss")
    print()
    
    if len(liquidated) > 0:
        avg_liquidation = liquidated['liquidation_depth'].mean()
        max_liquidation = liquidated['liquidation_depth'].max()
        print(f"Liquidation Statistics:")
        print(f"  Average liquidation loss: ${avg_liquidation:.2f}")
        print(f"  Maximum liquidation loss: ${max_liquidation:.2f}")
        print()
    
    if net_savings > 0:
        print(f"Overall, the borrower is better off with Covered Calls because:")
        print(f"  - Savings in non-liquidated periods (${AAVE_MONTHLY_RATE * BORROWED_AMOUNT:.2f}/period × {non_liquidated} periods = ${AAVE_MONTHLY_RATE * BORROWED_AMOUNT * non_liquidated:.2f})")
        print(f"  - Outweigh liquidation losses (${total_liquidation_loss:.2f})")
        print(f"  - Net benefit: ${net_savings:.2f}")
    else:
        print(f"Overall, the borrower is worse off with Covered Calls because:")
        print(f"  - Liquidation losses (${total_liquidation_loss:.2f})")
        print(f"  - Exceed Aave interest savings (${total_aave_interest:.2f})")
        print(f"  - Net cost: ${abs(net_savings):.2f}")
    print()
    
    print("=" * 100)
    print("✅ ANALYSIS COMPLETE")
    print("=" * 100)
    
    # Return summary for potential export
    return {
        'ticker': ticker,
        'total_periods': len(df),
        'total_liquidation_loss': total_liquidation_loss,
        'total_aave_interest': total_aave_interest,
        'net_savings': net_savings,
        'liquidation_count': len(liquidated),
        'liquidation_rate': liquidated_pct,
        'better_off_with_covered_calls': net_savings > 0
    }

def main():
    """Main function."""
    if len(sys.argv) < 3:
        print("Usage: python3 analyze_borrower_costs_vs_aave.py <TICKER> <results_file>")
        print()
        print("Example:")
        print("  python3 analyze_borrower_costs_vs_aave.py NVDA results/nvda_4pct_itm_liquidations_detailed.csv")
        print("  python3 analyze_borrower_costs_vs_aave.py AAPL results/aapl_5pct_4pct_itm_yield_detailed.csv")
        sys.exit(1)
    
    ticker = sys.argv[1].upper()
    results_file = Path(sys.argv[2])
    
    if not results_file.exists():
        print(f"❌ Error: Results file not found: {results_file}")
        sys.exit(1)
    
    # Read results
    try:
        df = pd.read_csv(results_file)
        print(f"✅ Loaded {len(df)} periods from {results_file}")
        print()
    except Exception as e:
        print(f"❌ Error reading file: {e}")
        sys.exit(1)
    
    # Validate required columns
    required_cols = ['year', 'entry_date', 'expiration_date', 'entry_spot', 'strike', 
                     'expiry_spot', 'premium', 'is_liquidated', 'liquidation_depth']
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        print(f"❌ Error: Missing required columns: {missing_cols}")
        sys.exit(1)
    
    # Analyze
    summary = analyze_borrower_costs(df, ticker)
    
    # Save summary to CSV
    summary_file = Path(f"results/{ticker.lower()}_borrower_costs_summary.csv")
    summary_df = pd.DataFrame([summary])
    summary_df.to_csv(summary_file, index=False)
    print(f"\n✅ Summary saved to: {summary_file}")

if __name__ == "__main__":
    main()
