"""
Add protection trigger signals to MONTHLY backtest results.
Identifies months where buying a protective call would have been advisable
based on historical patterns that precede liquidation events.
"""

import pandas as pd
import numpy as np

def add_protection_signals_monthly(df):
    """
    Add columns indicating when to buy protective calls for monthly options.

    Rules (adapted for monthly timeframes):
    1. POST_LIQUIDATION: Prior month was liquidated (consecutive liquidation risk)
    2. BIG_DROP: Month-over-month entry price dropped >15% (mean reversion setup)
    3. LOW_YIELD: Premium yield <= 0.35% (compressed IV for monthly, expansion coming)
    4. MOMENTUM_RUN: 2+ consecutive months of gains totaling >25%
    """

    df = df.copy()

    # Group by expiration_date and take the first entry of each cycle
    # This gives us one row per monthly cycle for signal calculation
    df_first = df.groupby('expiration_date').first().reset_index()

    # Calculate month-over-month return at entry
    df_first['prior_entry_spot'] = df_first['entry_spot'].shift(1)
    df_first['mom_return_pct'] = ((df_first['entry_spot'] - df_first['prior_entry_spot']) / df_first['prior_entry_spot'] * 100).round(2)

    # Rule 1: Post-liquidation
    df_first['prior_was_liquidated'] = df_first['is_liquidated'].shift(1).fillna(False)

    # Rule 2: Big drop (>15% decline for monthly)
    df_first['big_drop'] = df_first['mom_return_pct'] < -15

    # Rule 3: Low yield (<=0.35% for monthly - adjusted for longer duration)
    df_first['low_yield'] = df_first['premium_yield_pct'] <= 0.35

    # Rule 4: Momentum run (2+ months of gains totaling >25%)
    df_first['2mo_momentum'] = (
        df_first['mom_return_pct'].shift(0).fillna(0) +
        df_first['mom_return_pct'].shift(1).fillna(0)
    ).round(2)
    df_first['momentum_run'] = (df_first['2mo_momentum'] > 25) & (df_first['mom_return_pct'] > 0)

    # Combine signals
    df_first['buy_protection'] = (
        df_first['prior_was_liquidated'] |
        df_first['big_drop'] |
        df_first['low_yield'] |
        df_first['momentum_run']
    )

    # Create reason column
    def get_reason(row):
        reasons = []
        if row['prior_was_liquidated']:
            reasons.append('POST_LIQ')
        if row['big_drop']:
            reasons.append(f'DROP_{row["mom_return_pct"]:.1f}%')
        if row['low_yield']:
            reasons.append(f'LOW_YIELD_{row["premium_yield_pct"]}%')
        if row['momentum_run']:
            reasons.append(f'MOMENTUM_{row["2mo_momentum"]:.1f}%')
        return ' | '.join(reasons) if reasons else ''

    df_first['protection_reason'] = df_first.apply(get_reason, axis=1)

    # Merge signals back to original dataframe (all entry dates within a cycle get the same signal)
    signal_cols = ['expiration_date', 'mom_return_pct', 'buy_protection', 'protection_reason']
    df = df.merge(df_first[signal_cols], on='expiration_date', how='left')

    return df, df_first


def analyze_effectiveness_monthly(df_first):
    """Analyze how well the signals predicted liquidations for monthly options."""

    # Cycles where we bought protection
    protected_cycles = df_first[df_first['buy_protection'] == True]

    # Liquidation events (unique per cycle)
    liquidations = df_first[df_first['is_liquidated'] == True]

    print("\n=== MONTHLY PROTECTION SIGNAL EFFECTIVENESS ===\n")
    print(f"Total monthly cycles: {len(df_first)}")
    print(f"Cycles with protection signal: {len(protected_cycles)} ({len(protected_cycles)/len(df_first)*100:.1f}%)")
    print(f"Total liquidations: {len(liquidations)}")

    # Check each liquidation - was there a signal?
    caught_count = 0
    missed = []
    for idx, liq in liquidations.iterrows():
        if liq['buy_protection']:
            caught_count += 1
        else:
            missed.append(liq)

    print(f"Liquidations with protection signal: {caught_count}/{len(liquidations)}")
    print(f"Missed liquidations: {len(missed)}")

    if missed:
        print("\n--- Missed Liquidations ---")
        for m in missed:
            print(f"  {m['entry_date']} → {m['expiration_date']}: spot {m['entry_spot']:.2f} → {m['expiry_spot']:.2f} "
                  f"(+{(m['expiry_spot']-m['entry_spot'])/m['entry_spot']*100:.1f}%), "
                  f"depth: {m['liquidation_depth_pct']:.1f}%")

    # False positives (protection signal but no liquidation)
    false_positives = df_first[(df_first['buy_protection'] == True) & (df_first['is_liquidated'] == False)]
    print(f"\nFalse positives (protection bought, no liquidation): {len(false_positives)}")
    if len(protected_cycles) > 0:
        print(f"False positive rate: {len(false_positives)/len(protected_cycles)*100:.1f}%")

    # Cost analysis
    # Assume protective call costs ~0.4% of spot for monthly (higher than weekly due to longer duration)
    protection_cost_pct = 0.40
    total_protection_cost = len(protected_cycles) * protection_cost_pct

    # Value saved on caught liquidations
    caught_liqs = df_first[(df_first['is_liquidated'] == True) & (df_first['buy_protection'] == True)]
    value_saved = caught_liqs['liquidation_depth_pct'].sum()

    print(f"\n--- Cost/Benefit Analysis ---")
    print(f"Estimated protection cost: {total_protection_cost:.2f}% (over {len(protected_cycles)} cycles)")
    print(f"Liquidation depth saved: {value_saved:.2f}% (caught liquidations)")
    print(f"Net benefit: {value_saved - total_protection_cost:.2f}%")

    return df_first


if __name__ == "__main__":
    # Load the data
    input_file = "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_4pct_3pct_itm_yield_detailed.csv"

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
    df, df_first = add_protection_signals_monthly(df)

    # Analyze
    df_first = analyze_effectiveness_monthly(df_first)

    # Save enhanced file (full data with signals)
    output_file = "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_monthly_4pct_3pct_itm_yield_with_protection.csv"

    # Select columns for output
    output_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'mom_return_pct', 'buy_protection', 'protection_reason'
    ]

    df[output_cols].to_csv(output_file, index=False)
    print(f"\nEnhanced file saved to: {output_file}")

    # Print cycles with protection signals
    print("\n=== MONTHLY CYCLES WITH PROTECTION SIGNALS ===\n")
    protection_cycles = df_first[df_first['buy_protection'] == True][['entry_date', 'expiration_date', 'entry_spot', 'is_liquidated', 'liquidation_depth_pct', 'protection_reason']]
    for _, row in protection_cycles.iterrows():
        liq_marker = " *** LIQUIDATED ***" if row['is_liquidated'] else ""
        depth = f" (depth: {row['liquidation_depth_pct']:.1f}%)" if row['is_liquidated'] else ""
        print(f"{row['entry_date']} → {row['expiration_date']}: ${row['entry_spot']:.2f} - {row['protection_reason']}{liq_marker}{depth}")
