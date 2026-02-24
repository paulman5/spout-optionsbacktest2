#!/usr/bin/env python3
"""
Comprehensive Spout Options Backtest Analysis
Compares Spout model costs vs traditional lending benchmarks.
"""

import pandas as pd
import numpy as np
import glob
import os

pd.set_option('display.max_columns', None)
pd.set_option('display.width', 200)
pd.set_option('display.float_format', lambda x: f'{x:.4f}')

RETURNS_DIR = "/Users/paulvanmierlo/spout-optionsbacktest/returns"
files = sorted(glob.glob(os.path.join(RETURNS_DIR, "*_final_dataset_final.csv")))

# Traditional benchmarks
AAVE_APR = 0.05       # 5% average
MARGIN_LOAN_LOW = 0.06
MARGIN_LOAN_HIGH = 0.08
SBLOC_LOW = 0.05
SBLOC_HIGH = 0.07
LTV = 0.70  # 70% loan-to-value

all_data = {}
for f in files:
    ticker = os.path.basename(f).replace("_final_dataset_final.csv", "")
    df = pd.read_csv(f)
    df['entry_date'] = pd.to_datetime(df['entry_date'])
    df['expiration_date'] = pd.to_datetime(df['expiration_date'])
    all_data[ticker] = df

# ============================================================
# SECTION 1: Per-ticker summary statistics
# ============================================================
print("=" * 120)
print("SECTION 1: PER-TICKER OVERALL SUMMARY")
print("=" * 120)

ticker_summaries = []
for ticker, df in sorted(all_data.items()):
    n_periods = len(df)
    n_years = df['year'].nunique()
    year_range = f"{df['year'].min()}-{df['year'].max()}"

    avg_borrow_cost = df['annualized_borrow_cost_pct'].mean()
    avg_lending_yield = df['annualized_lending_yield_pct'].mean()

    # Annualized effective borrower cost accounting for liquidations
    # Per year: (sum of liquidation_depth_pct / number of periods) * 12
    yearly_liq_cost = df.groupby('year').apply(
        lambda g: (g['liquidation_depth_pct'].sum() / len(g)) * 12
    )
    avg_annualized_liq_cost = yearly_liq_cost.mean()

    # Negative premium_yield_after_rollover_pct periods
    n_negative = (df['premium_yield_after_rollover_pct'] < 0).sum()
    pct_negative = n_negative / n_periods * 100

    # Liquidation stats
    n_liquidations = df['is_liquidated'].sum()
    liq_rate = n_liquidations / n_periods * 100

    ticker_summaries.append({
        'Ticker': ticker,
        'Period': year_range,
        'Periods': n_periods,
        'Years': n_years,
        'Avg Borrow Cost (ann %)': avg_borrow_cost,
        'Avg Lending Yield (ann %)': avg_lending_yield,
        'Avg Ann Liq Cost (%)': avg_annualized_liq_cost,
        'Total Eff Borrower Cost (%)': avg_borrow_cost + avg_annualized_liq_cost,
        'Liquidations': int(n_liquidations),
        'Liq Rate (%)': liq_rate,
        'Negative Rollover Periods': int(n_negative),
        'Neg Rollover (%)': pct_negative,
    })

summary_df = pd.DataFrame(ticker_summaries)
print(summary_df.to_string(index=False))
print()

# ============================================================
# SECTION 2: Per-ticker, per-year detailed breakdown
# ============================================================
print("=" * 120)
print("SECTION 2: PER-TICKER, PER-YEAR DETAILED BREAKDOWN")
print("=" * 120)

for ticker, df in sorted(all_data.items()):
    print(f"\n{'~' * 100}")
    print(f"  {ticker}")
    print(f"{'~' * 100}")

    yearly_rows = []
    for year, g in df.groupby('year'):
        n = len(g)
        n_liq = int(g['is_liquidated'].sum())
        sum_prem_yield = g['premium_yield_pct'].sum()
        sum_liq_depth_pct = g['liquidation_depth_pct'].sum()
        sum_premium = g['premium'].sum()
        sum_liq_depth_dollar = g['liquidation_depth'].sum()
        net_dollar = sum_premium - sum_liq_depth_dollar
        annualized_net_pct = (sum_prem_yield - sum_liq_depth_pct) * 12 / n
        avg_borrow = g['annualized_borrow_cost_pct'].mean()
        avg_lend = g['annualized_lending_yield_pct'].mean()

        yearly_rows.append({
            'Year': int(year),
            'Periods': n,
            'Liqs': n_liq,
            'Sum Prem Yield%': sum_prem_yield,
            'Sum Liq Depth%': sum_liq_depth_pct,
            'Net Prem$': net_dollar,
            'Ann Net%': annualized_net_pct,
            'Avg Borrow%': avg_borrow,
            'Avg Lend%': avg_lend,
        })

    yearly_df = pd.DataFrame(yearly_rows)
    print(yearly_df.to_string(index=False))
    print()

# ============================================================
# SECTION 3: Negative rollover periods detail
# ============================================================
print("=" * 120)
print("SECTION 3: PERIODS WITH NEGATIVE PREMIUM AFTER ROLLOVER")
print("=" * 120)

for ticker, df in sorted(all_data.items()):
    neg = df[df['premium_yield_after_rollover_pct'] < 0]
    if len(neg) == 0:
        print(f"\n  {ticker}: No negative rollover periods")
        continue
    print(f"\n  {ticker}: {len(neg)} negative rollover period(s)")
    cols = ['year', 'entry_date', 'expiration_date', 'premium_yield_pct',
            'rollover_cost_pct', 'premium_yield_after_rollover_pct', 'is_liquidated']
    display = neg[cols].copy()
    display['entry_date'] = display['entry_date'].dt.strftime('%Y-%m-%d')
    display['expiration_date'] = display['expiration_date'].dt.strftime('%Y-%m-%d')
    print(display.to_string(index=False))
print()

# ============================================================
# SECTION 4: Spout vs Traditional Lending Benchmarks
# ============================================================
print("=" * 120)
print("SECTION 4: SPOUT MODEL vs TRADITIONAL LENDING BENCHMARKS")
print("=" * 120)
print()
print(f"  Assumptions:")
print(f"    Loan-to-Value (LTV):               {LTV*100:.0f}%")
print(f"    AAVE/DeFi average APR:             {AAVE_APR*100:.1f}%")
print(f"    Traditional margin loan APR:       {MARGIN_LOAN_LOW*100:.0f}-{MARGIN_LOAN_HIGH*100:.0f}%")
print(f"    SBLOC APR:                         {SBLOC_LOW*100:.0f}-{SBLOC_HIGH*100:.0f}%")
print(f"    Loan amount per period:            entry_spot * {LTV}")
print(f"    Interest per period:               loan * rate * days_to_expiry / 365")
print()

comparison_rows = []
for ticker, df in sorted(all_data.items()):
    n_periods = len(df)
    n_years = df['year'].nunique()
    year_range = f"{df['year'].min()}-{df['year'].max()}"

    # Total interest cost at AAVE 5% APR
    loan_amount = df['entry_spot'] * LTV
    aave_interest = loan_amount * AAVE_APR * df['days_to_expiry'] / 365
    margin_interest_low = loan_amount * MARGIN_LOAN_LOW * df['days_to_expiry'] / 365
    margin_interest_high = loan_amount * MARGIN_LOAN_HIGH * df['days_to_expiry'] / 365
    sbloc_interest_low = loan_amount * SBLOC_LOW * df['days_to_expiry'] / 365
    sbloc_interest_high = loan_amount * SBLOC_HIGH * df['days_to_expiry'] / 365

    total_aave = aave_interest.sum()
    total_margin_low = margin_interest_low.sum()
    total_margin_high = margin_interest_high.sum()
    total_sbloc_low = sbloc_interest_low.sum()
    total_sbloc_high = sbloc_interest_high.sum()

    # Spout borrower cost = total liquidation losses
    total_liq_depth = df['liquidation_depth'].sum()

    total_premium = df['premium'].sum()

    # Average collateral value
    avg_entry_spot = df['entry_spot'].mean()

    comparison_rows.append({
        'Ticker': ticker,
        'Period': year_range,
        'Periods': n_periods,
        'Avg Collateral$': avg_entry_spot,
        'Total Liq Loss$ (Spout)': total_liq_depth,
        'Total AAVE Interest$': total_aave,
        'Total Margin Lo$': total_margin_low,
        'Total Margin Hi$': total_margin_high,
        'Total SBLOC Lo$': total_sbloc_low,
        'Total SBLOC Hi$': total_sbloc_high,
        'Spout vs AAVE': f"{'CHEAPER' if total_liq_depth < total_aave else 'MORE EXPENSIVE'}",
        'Savings vs AAVE$': total_aave - total_liq_depth,
        'Savings vs AAVE%': (total_aave - total_liq_depth) / total_aave * 100 if total_aave > 0 else 0,
    })

comp_df = pd.DataFrame(comparison_rows)
print("  TOTAL COST COMPARISON (cumulative over entire backtest period, in $ per 1 share of collateral):")
print()
for _, row in comp_df.iterrows():
    print(f"  {'~' * 90}")
    print(f"  {row['Ticker']}  ({row['Period']}, {row['Periods']} periods, avg collateral ${row['Avg Collateral$']:.2f})")
    print(f"  {'~' * 90}")
    print(f"    Spout borrower cost (total liq losses):    ${row['Total Liq Loss$ (Spout)']:>10.2f}")
    print(f"    AAVE @ 5% APR (total interest):            ${row['Total AAVE Interest$']:>10.2f}")
    print(f"    Margin Loan @ 6% APR:                      ${row['Total Margin Lo$']:>10.2f}")
    print(f"    Margin Loan @ 8% APR:                      ${row['Total Margin Hi$']:>10.2f}")
    print(f"    SBLOC @ 5% APR:                            ${row['Total SBLOC Lo$']:>10.2f}")
    print(f"    SBLOC @ 7% APR:                            ${row['Total SBLOC Hi$']:>10.2f}")
    print(f"    ---")
    print(f"    Spout vs AAVE:                             {row['Spout vs AAVE']}  (savings: ${row['Savings vs AAVE$']:>+.2f}, {row['Savings vs AAVE%']:>+.1f}%)")
    print()

# ============================================================
# SECTION 5: Annualized cost comparison
# ============================================================
print("=" * 120)
print("SECTION 5: ANNUALIZED COST COMPARISON (% of collateral value)")
print("=" * 120)
print()

ann_rows = []
for ticker, df in sorted(all_data.items()):
    # Use the per-year method
    yearly_stats = df.groupby('year').apply(
        lambda g: pd.Series({
            'sum_liq_depth_pct': g['liquidation_depth_pct'].sum(),
            'n_periods': len(g),
            'ann_liq_pct': g['liquidation_depth_pct'].sum() / len(g) * 12,
            'ann_prem_pct': g['premium_yield_pct'].sum() / len(g) * 12,
            'avg_borrow_cost': g['annualized_borrow_cost_pct'].mean(),
            'avg_lending_yield': g['annualized_lending_yield_pct'].mean(),
        })
    )

    avg_ann_liq = yearly_stats['ann_liq_pct'].mean()
    avg_ann_prem = yearly_stats['ann_prem_pct'].mean()
    avg_borrow = yearly_stats['avg_borrow_cost'].mean()
    avg_lend = yearly_stats['avg_lending_yield'].mean()

    ann_rows.append({
        'Ticker': ticker,
        'Spout Eff Borrower Cost (ann %)': avg_ann_liq,
        'Spout Lender Yield (ann %)': avg_lend,
        'AAVE Borrower Cost (%)': AAVE_APR * 100,
        'AAVE Lender Yield (%)': AAVE_APR * 100 * 0.60,  # ~60% utilization typical
        'Margin Loan (%)': f"{MARGIN_LOAN_LOW*100:.0f}-{MARGIN_LOAN_HIGH*100:.0f}",
        'SBLOC (%)': f"{SBLOC_LOW*100:.0f}-{SBLOC_HIGH*100:.0f}",
        'Spout Cheaper Than AAVE?': 'YES' if avg_ann_liq < AAVE_APR * 100 else 'NO',
        'Spout Lender > AAVE Lender?': 'YES' if avg_lend > AAVE_APR * 100 * 0.60 else 'NO',
    })

ann_df = pd.DataFrame(ann_rows)

print("  Annualized Comparison (all figures are annualized percentages):")
print()
header = f"  {'Ticker':<8} {'Spout Borr%':>12} {'Spout Lend%':>12} {'AAVE Borr%':>11} {'AAVE Lend%':>11} {'Margin%':>10} {'SBLOC%':>10} {'Spout<AAVE?':>12} {'Lend>AAVE?':>11}"
print(header)
print("  " + "-" * (len(header) - 2))
for _, r in ann_df.iterrows():
    print(f"  {r['Ticker']:<8} {r['Spout Eff Borrower Cost (ann %)']:>12.2f} {r['Spout Lender Yield (ann %)']:>12.2f} {r['AAVE Borrower Cost (%)']:>11.1f} {r['AAVE Lender Yield (%)']:>11.1f} {r['Margin Loan (%)']:>10} {r['SBLOC (%)']:>10} {r['Spout Cheaper Than AAVE?']:>12} {r['Spout Lender > AAVE Lender?']:>11}")

print()

# ============================================================
# SECTION 6: Per-year Spout vs AAVE dollar comparison
# ============================================================
print("=" * 120)
print("SECTION 6: PER-YEAR SPOUT vs AAVE DOLLAR COMPARISON (per 1 share of collateral)")
print("=" * 120)

for ticker, df in sorted(all_data.items()):
    print(f"\n  {ticker}")
    print(f"  {'Year':<6} {'Periods':>8} {'Liqs':>5} {'Spout Liq$':>11} {'AAVE Int$':>10} {'Margin6%$':>10} {'Diff(AAVE-Spout)$':>18} {'Spout Cheaper?':>15}")
    print(f"  {'-'*85}")

    for year, g in df.groupby('year'):
        n = len(g)
        n_liq = int(g['is_liquidated'].sum())
        spout_cost = g['liquidation_depth'].sum()
        aave_cost = (g['entry_spot'] * LTV * AAVE_APR * g['days_to_expiry'] / 365).sum()
        margin_cost = (g['entry_spot'] * LTV * MARGIN_LOAN_LOW * g['days_to_expiry'] / 365).sum()
        diff = aave_cost - spout_cost
        cheaper = "YES" if spout_cost < aave_cost else "NO"
        print(f"  {int(year):<6} {n:>8} {n_liq:>5} {spout_cost:>11.2f} {aave_cost:>10.2f} {margin_cost:>10.2f} {diff:>+18.2f} {cheaper:>15}")

print()

# ============================================================
# SECTION 7: Cross-ticker aggregate summary
# ============================================================
print("=" * 120)
print("SECTION 7: CROSS-TICKER AGGREGATE SUMMARY")
print("=" * 120)
print()

all_dfs = pd.concat(all_data.values(), keys=all_data.keys(), names=['ticker', 'idx'])
total_periods = len(all_dfs)
total_liqs = int(all_dfs['is_liquidated'].sum())
avg_borrow_all = all_dfs['annualized_borrow_cost_pct'].mean()
avg_lend_all = all_dfs['annualized_lending_yield_pct'].mean()
total_liq_dollar = all_dfs['liquidation_depth'].sum()
total_premium_dollar = all_dfs['premium'].sum()
total_aave_dollar = (all_dfs['entry_spot'] * LTV * AAVE_APR * all_dfs['days_to_expiry'] / 365).sum()

print(f"  Total periods across all tickers:      {total_periods}")
print(f"  Total liquidations:                    {total_liqs} ({total_liqs/total_periods*100:.1f}%)")
print(f"  Average annualized borrow cost:        {avg_borrow_all:.2f}%")
print(f"  Average annualized lending yield:       {avg_lend_all:.2f}%")
print(f"  Total liquidation losses (all):        ${total_liq_dollar:,.2f}")
print(f"  Total premium collected (all):         ${total_premium_dollar:,.2f}")
print(f"  Total AAVE interest (all @ 5%):        ${total_aave_dollar:,.2f}")
print(f"  Net Spout savings vs AAVE:             ${total_aave_dollar - total_liq_dollar:,.2f}")
print()
print(f"  VERDICT: Across all 8 tickers, Spout borrowers {'SAVED' if total_liq_dollar < total_aave_dollar else 'PAID MORE THAN'} "
      f"${abs(total_aave_dollar - total_liq_dollar):,.2f} vs AAVE @ 5% APR")
print(f"           Spout lenders earned an average {avg_lend_all:.2f}% annualized yield")
print()
