"""
Add protection trigger signals to backtest results.
Identifies weeks where buying a protective call would have been advisable
based on historical patterns that precede liquidation events.
"""

import pandas as pd
import numpy as np

def add_protection_signals(df):
    """
    Add columns indicating when to buy protective calls.

    Rules:
    1. POST_LIQUIDATION: Prior week was liquidated (consecutive liquidation risk)
    2. BIG_DROP: Week-over-week entry price dropped >8% (mean reversion setup)
    3. LOW_YIELD: Premium yield <= 0.05% (compressed IV, expansion coming)
    4. MOMENTUM_RUN: 3+ consecutive weeks of gains totaling >15%
    """

    df = df.copy()

    # Calculate week-over-week return at entry
    df['prior_entry_spot'] = df['entry_spot'].shift(1)
    df['wow_return_pct'] = ((df['entry_spot'] - df['prior_entry_spot']) / df['prior_entry_spot'] * 100).round(2)

    # Rule 1: Post-liquidation
    df['prior_was_liquidated'] = df['is_liquidated'].shift(1).fillna(False)

    # Rule 2: Big drop (>8% decline)
    df['big_drop'] = df['wow_return_pct'] < -8

    # Rule 3: Low yield (<=0.05%)
    df['low_yield'] = df['premium_yield_pct'] <= 0.05

    # Rule 4: Momentum run (3+ weeks of gains totaling >15%)
    df['3wk_momentum'] = (
        df['wow_return_pct'].shift(0).fillna(0) +
        df['wow_return_pct'].shift(1).fillna(0) +
        df['wow_return_pct'].shift(2).fillna(0)
    ).round(2)
    df['momentum_run'] = (df['3wk_momentum'] > 15) & (df['wow_return_pct'] > 0)

    # Combine signals
    df['buy_protection'] = (
        df['prior_was_liquidated'] |
        df['big_drop'] |
        df['low_yield'] |
        df['momentum_run']
    )

    # Create reason column
    def get_reason(row):
        reasons = []
        if row['prior_was_liquidated']:
            reasons.append('POST_LIQ')
        if row['big_drop']:
            reasons.append(f'DROP_{row["wow_return_pct"]:.1f}%')
        if row['low_yield']:
            reasons.append(f'LOW_YIELD_{row["premium_yield_pct"]}%')
        if row['momentum_run']:
            reasons.append(f'MOMENTUM_{row["3wk_momentum"]:.1f}%')
        return ' | '.join(reasons) if reasons else ''

    df['protection_reason'] = df.apply(get_reason, axis=1)

    return df


def analyze_effectiveness(df):
    """Analyze how well the signals predicted liquidations."""

    # Weeks where we bought protection
    protected_weeks = df[df['buy_protection'] == True]

    # Liquidation events
    liquidations = df[df['is_liquidated'] == True]

    # Liquidations we caught (prior week or same week had signal)
    df['signal_prior_week'] = df['buy_protection'].shift(-1).fillna(False)
    caught = liquidations[liquidations.index.isin(
        df[df['buy_protection'] | df['signal_prior_week']].index
    )]

    print("\n=== PROTECTION SIGNAL EFFECTIVENESS ===\n")
    print(f"Total weeks: {len(df)}")
    print(f"Weeks with protection signal: {len(protected_weeks)} ({len(protected_weeks)/len(df)*100:.1f}%)")
    print(f"Total liquidations: {len(liquidations)}")

    # Check each liquidation - was there a signal the same week?
    caught_count = 0
    missed = []
    for idx, liq in liquidations.iterrows():
        if df.loc[idx, 'buy_protection']:
            caught_count += 1
        else:
            missed.append(liq)

    print(f"Liquidations with protection signal: {caught_count}/{len(liquidations)}")
    print(f"Missed liquidations: {len(missed)}")

    if missed:
        print("\n--- Missed Liquidations ---")
        for m in missed:
            print(f"  {m['entry_date']}: spot {m['entry_spot']:.2f} → {m['expiry_spot']:.2f} "
                  f"(+{(m['expiry_spot']-m['entry_spot'])/m['entry_spot']*100:.1f}%), "
                  f"depth: {m['liquidation_depth_pct']:.1f}%")

    # False positives (protection signal but no liquidation)
    false_positives = df[(df['buy_protection'] == True) & (df['is_liquidated'] == False)]
    print(f"\nFalse positives (protection bought, no liquidation): {len(false_positives)}")
    if len(protected_weeks) > 0:
        print(f"False positive rate: {len(false_positives)/len(protected_weeks)*100:.1f}%")

    # Cost analysis
    # Assume protective call costs ~0.15% of spot (rough estimate for 5-7% OTM weekly call)
    protection_cost_pct = 0.15
    total_protection_cost = len(protected_weeks) * protection_cost_pct

    # Value saved on caught liquidations
    caught_liqs = df[(df['is_liquidated'] == True) & (df['buy_protection'] == True)]
    value_saved = caught_liqs['liquidation_depth_pct'].sum()

    print(f"\n--- Cost/Benefit Analysis ---")
    print(f"Estimated protection cost: {total_protection_cost:.2f}% (over {len(protected_weeks)} weeks)")
    print(f"Liquidation depth saved: {value_saved:.2f}% (caught liquidations)")
    print(f"Net benefit: {value_saved - total_protection_cost:.2f}%")

    return df


if __name__ == "__main__":
    # Load the data
    input_file = "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_4pct_3pct_itm_yield_detailed.csv"

    df = pd.read_csv(input_file)

    # Clean up any bad rows
    df = df.dropna(subset=['entry_date'])

    # Convert numeric columns
    numeric_cols = ['entry_spot', 'strike', 'expiry_spot', 'probability_itm',
                    'premium', 'premium_yield_pct', 'liquidation_depth', 'liquidation_depth_pct']
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    # Convert boolean
    df['is_liquidated'] = df['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # Add signals
    df = add_protection_signals(df)

    # Analyze
    df = analyze_effectiveness(df)

    # Save enhanced file
    output_file = "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_4pct_3pct_itm_yield_with_protection.csv"

    # Select columns for output
    output_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'wow_return_pct', 'buy_protection', 'protection_reason'
    ]

    df[output_cols].to_csv(output_file, index=False)
    print(f"\nEnhanced file saved to: {output_file}")

    # Print rows with protection signals
    print("\n=== WEEKS WITH PROTECTION SIGNALS ===\n")
    protection_weeks = df[df['buy_protection'] == True][['entry_date', 'entry_spot', 'is_liquidated', 'liquidation_depth_pct', 'protection_reason']]
    for _, row in protection_weeks.iterrows():
        liq_marker = " *** LIQUIDATED ***" if row['is_liquidated'] else ""
        print(f"{row['entry_date']}: ${row['entry_spot']:.2f} - {row['protection_reason']}{liq_marker}")
