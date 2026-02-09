"""
PRECISION-OPTIMIZED protection signals.
Goal: Minimize protection buys while catching HIGH-VALUE liquidations.
Accept missing small liquidations (<3% depth) to reduce false positives.
"""

import pandas as pd
import numpy as np

def analyze_signal_precision(df, period_type='weekly'):
    """
    Analyze which signals have the best precision (fewest false positives).
    """
    df = df.copy()

    # Calculate metrics
    df['return_1p'] = ((df['entry_spot'] - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)
    df['return_2p'] = ((df['entry_spot'] - df['entry_spot'].shift(2)) / df['entry_spot'].shift(2) * 100).round(2)

    df['price_4p_min'] = df['entry_spot'].rolling(4).min()
    df['price_4p_max'] = df['entry_spot'].rolling(4).max()
    df['price_range'] = df['price_4p_max'] - df['price_4p_min']
    df['price_position'] = np.where(
        df['price_range'] > 0,
        ((df['entry_spot'] - df['price_4p_min']) / df['price_range'] * 100).round(1),
        50
    )

    df['prior_liq'] = df['is_liquidated'].shift(1).fillna(False)
    df['momentum_2p'] = df['return_1p'].fillna(0) + df['return_1p'].shift(1).fillna(0)

    # Define individual signals
    signals = {
        'POST_LIQ': df['prior_liq'] == True,
        'DROP_1P_BIG': df['return_1p'] < -12,
        'DROP_2P_BIG': df['return_2p'] < -15,
        'NEAR_LOW': df['price_position'] < 15,
        'MOMENTUM_STRONG': df['momentum_2p'] > 18,
        'LOW_YIELD': df['premium_yield_pct'] <= 0.05,
        'DROP_AND_LOW': (df['return_1p'] < -10) & (df['price_position'] < 20),
    }

    print(f"\n{'='*70}")
    print(f"SIGNAL PRECISION ANALYSIS ({period_type.upper()})")
    print(f"{'='*70}\n")

    # Focus on liquidations with depth > 3%
    significant_liqs = df[(df['is_liquidated'] == True) & (df['liquidation_depth_pct'] > 3)]
    all_liqs = df[df['is_liquidated'] == True]

    print(f"Total liquidations: {len(all_liqs)}")
    print(f"Significant liquidations (>3% depth): {len(significant_liqs)}")
    print(f"Total depth to protect: {all_liqs['liquidation_depth_pct'].sum():.1f}%")
    print(f"Significant depth: {significant_liqs['liquidation_depth_pct'].sum():.1f}%")

    print(f"\n{'Signal':<20} {'Fires':<8} {'Catches':<10} {'Sig Catch':<12} {'Precision':<12} {'Depth Saved':<12}")
    print("-" * 74)

    for name, mask in signals.items():
        fires = mask.sum()
        catches_all = df[mask & (df['is_liquidated'] == True)]
        catches_sig = df[mask & (df['is_liquidated'] == True) & (df['liquidation_depth_pct'] > 3)]
        precision = len(catches_all) / fires * 100 if fires > 0 else 0
        depth_saved = catches_all['liquidation_depth_pct'].sum()

        print(f"{name:<20} {fires:<8} {len(catches_all):<10} {len(catches_sig):<12} {precision:>6.1f}%      {depth_saved:>6.1f}%")

    return df


def create_precision_signals(df, period_type='weekly'):
    """
    Create HIGH-PRECISION signals.
    Only trigger when we're very confident a liquidation will occur.
    """
    df = df.copy()

    # Calculate metrics
    df['return_1p'] = ((df['entry_spot'] - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)
    df['return_2p'] = ((df['entry_spot'] - df['entry_spot'].shift(2)) / df['entry_spot'].shift(2) * 100).round(2)
    df['return_3p'] = ((df['entry_spot'] - df['entry_spot'].shift(3)) / df['entry_spot'].shift(3) * 100).round(2)

    df['price_4p_min'] = df['entry_spot'].rolling(4).min()
    df['price_4p_max'] = df['entry_spot'].rolling(4).max()
    df['price_range'] = df['price_4p_max'] - df['price_4p_min']
    df['price_position'] = np.where(
        df['price_range'] > 0,
        ((df['entry_spot'] - df['price_4p_min']) / df['price_range'] * 100).round(1),
        50
    )

    df['prior_liq'] = df['is_liquidated'].shift(1).fillna(False)
    df['momentum_2p'] = df['return_1p'].fillna(0) + df['return_1p'].shift(1).fillna(0)
    df['momentum_3p'] = df['momentum_2p'] + df['return_1p'].shift(2).fillna(0)

    # HIGH-PRECISION RULES (require strong evidence)

    if period_type == 'weekly':
        # Rule 1: POST_LIQ - Very high precision, consecutive liquidations common
        rule_post_liq = df['prior_liq'] == True

        # Rule 2: EXTREME DROP + AT LOW - Strong mean reversion setup
        rule_extreme_drop = (df['return_1p'] < -12) & (df['price_position'] < 20)

        # Rule 3: 2-PERIOD DROP + AT ABSOLUTE LOW - Delayed mean reversion
        rule_delayed_mr = (df['return_2p'] < -15) & (df['price_position'] < 10)

        # Rule 4: STRONG MOMENTUM - Only very strong trends (>18%)
        rule_strong_momentum = df['momentum_2p'] > 18

        # Rule 5: AT EXTREME LOW + LOW YIELD (confluence required)
        rule_low_confluence = (df['price_position'] < 10) & (df['premium_yield_pct'] <= 0.05)

        df['buy_protection'] = (
            rule_post_liq |
            rule_extreme_drop |
            rule_delayed_mr |
            rule_strong_momentum |
            rule_low_confluence
        )

    else:  # monthly
        rule_post_liq = df['prior_liq'] == True
        rule_extreme_drop = (df['return_1p'] < -15) & (df['price_position'] < 20)
        rule_delayed_mr = (df['return_2p'] < -20) & (df['price_position'] < 15)
        rule_strong_momentum = df['momentum_2p'] > 30
        rule_low_confluence = (df['price_position'] < 10) & (df['premium_yield_pct'] <= 0.35)

        df['buy_protection'] = (
            rule_post_liq |
            rule_extreme_drop |
            rule_delayed_mr |
            rule_strong_momentum |
            rule_low_confluence
        )

    # Build reason
    def get_reason(row):
        if not row['buy_protection']:
            return ''
        reasons = []
        if row['prior_liq'] == True:
            reasons.append('POST_LIQ')
        if row['return_1p'] < -12 and row['price_position'] < 20:
            reasons.append(f'EXTREME_DROP_{row["return_1p"]:.0f}%')
        if row['return_2p'] < -15 and row['price_position'] < 10:
            reasons.append('DELAYED_MR')
        if row['momentum_2p'] > 18:
            reasons.append(f'STRONG_MOM_{row["momentum_2p"]:.0f}%')
        if row['price_position'] < 10 and row['premium_yield_pct'] <= 0.05:
            reasons.append('LOW_CONFLUENCE')
        return ' | '.join(reasons) if reasons else ''

    df['protection_reason'] = df.apply(get_reason, axis=1)

    return df


def evaluate_precision(df, period_type='weekly'):
    """Evaluate with focus on significant liquidations."""

    protected = df[df['buy_protection'] == True]
    all_liqs = df[df['is_liquidated'] == True]
    sig_liqs = all_liqs[all_liqs['liquidation_depth_pct'] > 3]

    caught_all = all_liqs[all_liqs['buy_protection'] == True]
    caught_sig = sig_liqs[sig_liqs['buy_protection'] == True]
    missed_all = all_liqs[all_liqs['buy_protection'] == False]
    missed_sig = sig_liqs[sig_liqs['buy_protection'] == False]

    protection_cost = 0.15 if period_type == 'weekly' else 0.40

    print(f"\n{'='*70}")
    print(f"PRECISION-OPTIMIZED RESULTS ({period_type.upper()})")
    print(f"{'='*70}\n")

    print(f"Total periods: {len(df)}")
    print(f"Protection signals: {len(protected)} ({len(protected)/len(df)*100:.1f}%)")

    print(f"\n--- ALL LIQUIDATIONS ---")
    print(f"Total: {len(all_liqs)}")
    print(f"Caught: {len(caught_all)}/{len(all_liqs)} ({len(caught_all)/len(all_liqs)*100:.0f}%)")

    print(f"\n--- SIGNIFICANT LIQUIDATIONS (>3% depth) ---")
    print(f"Total: {len(sig_liqs)}")
    print(f"Caught: {len(caught_sig)}/{len(sig_liqs)} ({len(caught_sig)/len(sig_liqs)*100:.0f}%)" if len(sig_liqs) > 0 else "N/A")

    if len(caught_all) > 0:
        print(f"\n--- CAUGHT ---")
        for _, row in caught_all.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            sig_marker = "★" if row['liquidation_depth_pct'] > 3 else " "
            print(f"  {sig_marker} {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}% - {row['protection_reason']}")

    if len(missed_all) > 0:
        print(f"\n--- MISSED ---")
        for _, row in missed_all.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            sig_marker = "★" if row['liquidation_depth_pct'] > 3 else " "
            print(f"  {sig_marker} {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}%")

    total_cost = len(protected) * protection_cost
    value_saved = caught_all['liquidation_depth_pct'].sum()
    sig_value_saved = caught_sig['liquidation_depth_pct'].sum() if len(caught_sig) > 0 else 0
    missed_depth = missed_all['liquidation_depth_pct'].sum()

    print(f"\n--- COST/BENEFIT ---")
    print(f"Protection cost: {total_cost:.2f}% ({len(protected)} protections)")
    print(f"Value saved (all): {value_saved:.2f}%")
    print(f"Value saved (significant): {sig_value_saved:.2f}%")
    print(f"Missed depth: {missed_depth:.2f}%")
    print(f"NET BENEFIT: {value_saved - total_cost:.2f}%")

    if len(protected) > 0:
        print(f"Efficiency: {value_saved/len(protected):.2f}% saved per protection")
        print(f"Precision: {len(caught_all)/len(protected)*100:.1f}% of protections hit a liquidation")

    return df


if __name__ == "__main__":

    # ===== WEEKLY =====
    print("\n" + "="*70)
    print("WEEKLY OPTIONS - PRECISION OPTIMIZATION")
    print("="*70)

    df_weekly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_4pct_3pct_itm_yield_detailed.csv")
    df_weekly = df_weekly.dropna(subset=['entry_date'])

    numeric_cols = ['entry_spot', 'strike', 'expiry_spot', 'probability_itm',
                    'premium', 'premium_yield_pct', 'liquidation_depth', 'liquidation_depth_pct']
    for col in numeric_cols:
        df_weekly[col] = pd.to_numeric(df_weekly[col], errors='coerce')
    df_weekly['is_liquidated'] = df_weekly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # Analyze signal precision
    df_weekly = analyze_signal_precision(df_weekly, 'weekly')

    # Create precision signals
    df_weekly = create_precision_signals(df_weekly, 'weekly')

    # Evaluate
    df_weekly = evaluate_precision(df_weekly, 'weekly')

    # Save
    output_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'return_1p', 'return_2p', 'price_position', 'buy_protection', 'protection_reason'
    ]
    df_weekly[output_cols].to_csv(
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_precision_protection.csv",
        index=False
    )

    # ===== MONTHLY =====
    print("\n" + "="*70)
    print("MONTHLY OPTIONS - PRECISION OPTIMIZATION")
    print("="*70)

    df_monthly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_4pct_3pct_itm_yield_detailed.csv")
    df_monthly = df_monthly.dropna(subset=['entry_date'])

    for col in numeric_cols:
        df_monthly[col] = pd.to_numeric(df_monthly[col], errors='coerce')
    df_monthly['is_liquidated'] = df_monthly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    df_monthly_grouped = df_monthly.groupby('expiration_date').first().reset_index()

    # Analyze
    df_monthly_grouped = analyze_signal_precision(df_monthly_grouped, 'monthly')

    # Create precision signals
    df_monthly_grouped = create_precision_signals(df_monthly_grouped, 'monthly')

    # Evaluate
    df_monthly_grouped = evaluate_precision(df_monthly_grouped, 'monthly')

    # Merge back
    signal_cols = ['expiration_date', 'return_1p', 'return_2p', 'price_position', 'buy_protection', 'protection_reason']
    df_monthly = df_monthly.drop(columns=['return_1p', 'return_2p', 'price_position', 'buy_protection', 'protection_reason'], errors='ignore')
    df_monthly = df_monthly.merge(df_monthly_grouped[signal_cols], on='expiration_date', how='left')

    output_cols_monthly = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'return_1p', 'return_2p', 'price_position', 'buy_protection', 'protection_reason'
    ]
    df_monthly[output_cols_monthly].to_csv(
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_monthly_precision_protection.csv",
        index=False
    )

    print(f"\n\nFiles saved:")
    print(f"  - results/tsla_weekly_precision_protection.csv")
    print(f"  - results/tsla_monthly_precision_protection.csv")
