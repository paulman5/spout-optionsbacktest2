#!/usr/bin/env python3
"""
AAPL monthly baseline: probability_itm in [3%, 8%] only (8% max). For each period
pick the option with highest probability_itm in that range. Floor 3%.
Days to expiry: 30, 31, 32 only.
Output: results/aapl_monthly_6pct_itm_baseline.csv (same format as existing baseline).
"""

import pandas as pd
import numpy as np
from pathlib import Path

PROB_ITM_MAX = 0.08   # Maximum 8% (do not exceed)
PROB_ITM_FLOOR = 0.03 # Minimum 3% (go lower only down to 3%)
DAYS_TO_EXPIRY_RANGE = [30, 31, 32]


def find_8pct_max_or_max_lower_call(df_exp, days_range=(30, 31, 32)):
    """
    Pick call with probability_itm in [0.03, 0.08]. Prefer closest to 0.08 (max in range).
    If none >= 0.03, skip. So: take the option with highest probability_itm in [0.03, 0.08].
    """
    if 'probability_itm' not in df_exp.columns or 'days_to_expiry' not in df_exp.columns:
        return None

    valid = df_exp[
        (df_exp['option_type'] == 'C') &
        (df_exp['days_to_expiry'].isin(days_range)) &
        (df_exp['probability_itm'].notna()) &
        (df_exp['probability_itm'] >= PROB_ITM_FLOOR) &
        (df_exp['probability_itm'] <= PROB_ITM_MAX) &
        (df_exp['premium'].notna()) &
        (df_exp['premium'] > 0) &
        (df_exp['underlying_spot'].notna()) &
        (df_exp['underlying_spot'] > 0)
    ].copy()

    if len(valid) == 0:
        return None

    # Take the one with maximum probability_itm (closest to 8% without exceeding)
    best_idx = valid['probability_itm'].idxmax()
    return valid.loc[best_idx]


def analyze_aapl_file(file_path, year):
    """Build one row per (entry_date, expiration_date) with chosen call."""
    try:
        df = pd.read_csv(file_path)
        df = df[df['option_type'] == 'C'].copy()
        if len(df) == 0:
            return None

        results = []
        for (exp_date, entry_date), df_exp in df.groupby(['expiration_date', 'date_only']):
            call = find_8pct_max_or_max_lower_call(df_exp, days_range=DAYS_TO_EXPIRY_RANGE)
            if call is None:
                continue

            entry_spot = call['underlying_spot']
            strike = call['strike']
            prob_itm = call['probability_itm']
            premium = call.get('premium', call.get('mid_price', np.nan))
            premium_yield_pct = call.get('premium_yield_pct', np.nan)
            days_to_expiry = call['days_to_expiry']

            if 'underlying_spot_at_expiry' in call.index and pd.notna(call.get('underlying_spot_at_expiry')):
                expiry_spot = call['underlying_spot_at_expiry']
            elif 'underlying_high_at_expiry' in call.index and pd.notna(call.get('underlying_high_at_expiry')):
                expiry_spot = call['underlying_high_at_expiry']
            elif 'underlying_close_at_expiry' in call.index and pd.notna(call.get('underlying_close_at_expiry')):
                expiry_spot = call['underlying_close_at_expiry']
            else:
                continue

            is_liquidated = expiry_spot > strike
            if is_liquidated:
                liquidation_depth = float(expiry_spot - strike)
                liquidation_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if entry_spot > 0 else 0.0
            else:
                liquidation_depth = 0.0
                liquidation_depth_pct = 0.0

            results.append({
                'year': year,
                'entry_date': entry_date,
                'expiration_date': exp_date,
                'days_to_expiry': days_to_expiry,
                'entry_spot': entry_spot,
                'strike': strike,
                'expiry_spot': expiry_spot,
                'probability_itm': prob_itm,
                'premium': premium,
                'premium_yield_pct': premium_yield_pct,
                'is_liquidated': is_liquidated,
                'liquidation_depth': liquidation_depth,
                'liquidation_depth_pct': liquidation_depth_pct,
            })
        if results:
            return pd.DataFrame(results)
        return None
    except Exception as e:
        print(f"  Error {file_path.name}: {e}")
        return None


def main():
    data_dir = Path("python-boilerplate/data/AAPL/monthly")
    all_dfs = []
    for year in [2023, 2024, 2025]:
        path = data_dir / f"{year}_options_pessimistic.csv"
        if not path.exists():
            continue
        df = analyze_aapl_file(path, year)
        if df is not None and len(df) > 0:
            all_dfs.append(df)

    if not all_dfs:
        print("No data.")
        return

    final = pd.concat(all_dfs, ignore_index=True)
    # avg_yearly_yield_pct = mean premium_yield_pct for that year
    final['avg_yearly_yield_pct'] = final.groupby('year')['premium_yield_pct'].transform('mean').round(3)
    # total_yield_pct_per_year = sum of premium_yield_pct for that year (yield generated per year)
    final['total_yield_pct_per_year'] = final.groupby('year')['premium_yield_pct'].transform('sum').round(3)

    out_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry', 'entry_spot', 'strike',
        'expiry_spot', 'probability_itm', 'premium', 'premium_yield_pct', 'avg_yearly_yield_pct',
        'total_yield_pct_per_year', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct'
    ]
    out_path = Path("results/aapl_monthly_6pct_itm_baseline.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final[out_cols].to_csv(out_path, index=False)
    print(f"Wrote {len(final)} rows to {out_path}")
    print(f"probability_itm: min={final['probability_itm'].min():.2f} max={final['probability_itm'].max():.2f} (all <= 0.08)")

    # Yearly summary: yield generated per year (one row per year)
    yearly = final.groupby('year').agg(
        cycles=('premium_yield_pct', 'count'),
        avg_yield_pct=('premium_yield_pct', 'mean'),
        total_yield_pct=('premium_yield_pct', 'sum'),
        liquidations=('is_liquidated', 'sum'),
        liq_depth_pct=('liquidation_depth_pct', 'sum'),
    ).reset_index()
    yearly['avg_yield_pct'] = yearly['avg_yield_pct'].round(3)
    yearly['total_yield_pct'] = yearly['total_yield_pct'].round(3)
    yearly['liq_depth_pct'] = yearly['liq_depth_pct'].round(2)
    yearly['net_yield_pct'] = (yearly['total_yield_pct'] - yearly['liq_depth_pct']).round(3)
    summary_path = Path("results/aapl_monthly_6pct_itm_yearly_summary.csv")
    yearly.to_csv(summary_path, index=False)
    print(f"Wrote yearly summary to {summary_path}")


if __name__ == "__main__":
    main()
