"""
Optimize protection signals to minimize false positives while catching high-value liquidations.
Uses a scoring system instead of OR logic - requires confluence of signals.
"""

import pandas as pd
import numpy as np

def create_optimized_signals(df, period_type='weekly'):
    """
    Create a SCORING-based protection system.
    Only trigger protection when multiple signals align.
    """
    df = df.copy()

    # Thresholds - TIGHTER than before
    if period_type == 'weekly':
        drop_1p_thresh = -10  # Was -8, now stricter
        drop_2p_thresh = -12  # Was -10
        momentum_thresh = 15   # Was 10
        low_yield_thresh = 0.05  # Was 0.06
        near_low_thresh = 15   # Was 25, now only very bottom of range
    else:  # monthly
        drop_1p_thresh = -15
        drop_2p_thresh = -18
        momentum_thresh = 25
        low_yield_thresh = 0.35
        near_low_thresh = 15

    # Calculate all metrics
    df['return_1p'] = ((df['entry_spot'] - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)
    df['return_2p'] = ((df['entry_spot'] - df['entry_spot'].shift(2)) / df['entry_spot'].shift(2) * 100).round(2)
    df['return_3p'] = ((df['entry_spot'] - df['entry_spot'].shift(3)) / df['entry_spot'].shift(3) * 100).round(2)

    # Price position in recent range
    df['price_4p_min'] = df['entry_spot'].rolling(4).min()
    df['price_4p_max'] = df['entry_spot'].rolling(4).max()
    df['price_range'] = df['price_4p_max'] - df['price_4p_min']
    df['price_position'] = np.where(
        df['price_range'] > 0,
        ((df['entry_spot'] - df['price_4p_min']) / df['price_range'] * 100).round(1),
        50  # If no range, assume middle
    )

    # Prior liquidation
    df['prior_liq'] = df['is_liquidated'].shift(1).fillna(False)

    # Cumulative momentum
    df['momentum_2p'] = df['return_1p'].fillna(0) + df['return_1p'].shift(1).fillna(0)

    # SCORING SYSTEM - each signal adds points
    df['score'] = 0.0

    # HIGH VALUE SIGNALS (strong predictors)
    # Post-liquidation: Very strong signal - consecutive liquidations are common
    df.loc[df['prior_liq'] == True, 'score'] += 3.0

    # Big drop in last period with price at bottom: Strong mean reversion signal
    df.loc[(df['return_1p'] < drop_1p_thresh) & (df['price_position'] < near_low_thresh), 'score'] += 2.5

    # MEDIUM VALUE SIGNALS
    # Drop 2 periods back + price at low (delayed mean reversion)
    df.loc[(df['return_2p'] < drop_2p_thresh) & (df['price_position'] < near_low_thresh), 'score'] += 2.0

    # Strong momentum (trend runners)
    df.loc[df['momentum_2p'] > momentum_thresh, 'score'] += 1.5

    # LOWER VALUE SIGNALS (need confluence)
    # Just a drop (without being at low)
    df.loc[(df['return_1p'] < drop_1p_thresh) & (df['price_position'] >= near_low_thresh), 'score'] += 1.0

    # Just at price low (without recent drop)
    df.loc[(df['price_position'] < near_low_thresh) & (df['return_1p'] >= drop_1p_thresh) & (df['return_2p'] >= drop_2p_thresh), 'score'] += 1.0

    # Low yield adds to other signals
    df.loc[df['premium_yield_pct'] <= low_yield_thresh, 'score'] += 0.5

    return df


def find_optimal_threshold(df, period_type='weekly'):
    """
    Find the optimal score threshold that maximizes value while minimizing cost.
    """
    protection_cost = 0.15 if period_type == 'weekly' else 0.40

    results = []

    for threshold in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]:
        df_test = df.copy()
        df_test['buy_protection'] = df_test['score'] >= threshold

        protected = df_test[df_test['buy_protection'] == True]
        liquidations = df_test[df_test['is_liquidated'] == True]
        caught = liquidations[liquidations['buy_protection'] == True]

        total_cost = len(protected) * protection_cost
        value_saved = caught['liquidation_depth_pct'].sum()
        net_benefit = value_saved - total_cost

        # Calculate efficiency: value saved per protection bought
        efficiency = value_saved / len(protected) if len(protected) > 0 else 0

        results.append({
            'threshold': threshold,
            'protections': len(protected),
            'caught': len(caught),
            'total_liquidations': len(liquidations),
            'catch_rate': len(caught) / len(liquidations) * 100 if len(liquidations) > 0 else 0,
            'cost': total_cost,
            'value_saved': value_saved,
            'net_benefit': net_benefit,
            'efficiency': efficiency
        })

    return pd.DataFrame(results)


def apply_optimal_threshold(df, threshold, period_type='weekly'):
    """Apply the chosen threshold and generate reasons."""

    df = df.copy()
    df['buy_protection'] = df['score'] >= threshold

    # Build reason string
    def get_reason(row):
        if row['score'] < threshold:
            return ''

        reasons = []
        if row['prior_liq'] == True:
            reasons.append('POST_LIQ')
        if row['return_1p'] < -10 and row['price_position'] < 15:
            reasons.append(f'DROP+LOW_{row["return_1p"]:.0f}%')
        elif row['return_1p'] < -10:
            reasons.append(f'DROP_{row["return_1p"]:.0f}%')
        if row['return_2p'] < -12 and row['price_position'] < 15:
            reasons.append(f'DROP_2P+LOW')
        if row['momentum_2p'] > 15:
            reasons.append(f'MOMENTUM_{row["momentum_2p"]:.0f}%')
        if row['price_position'] < 15 and 'LOW' not in ''.join(reasons):
            reasons.append(f'NEAR_LOW_{row["price_position"]:.0f}%')
        if row['premium_yield_pct'] <= 0.05:
            reasons.append('LOW_YIELD')

        return f"[{row['score']:.1f}] " + ' | '.join(reasons) if reasons else f"[{row['score']:.1f}]"

    df['protection_reason'] = df.apply(get_reason, axis=1)

    return df


def evaluate_optimized(df, period_type='weekly'):
    """Print detailed evaluation."""

    protected = df[df['buy_protection'] == True]
    liquidations = df[df['is_liquidated'] == True]
    caught = liquidations[liquidations['buy_protection'] == True]
    missed = liquidations[liquidations['buy_protection'] == False]

    protection_cost = 0.15 if period_type == 'weekly' else 0.40

    print(f"\n{'='*70}")
    print(f"OPTIMIZED SIGNALS - {period_type.upper()}")
    print(f"{'='*70}\n")

    print(f"Total periods: {len(df)}")
    print(f"Protection signals: {len(protected)} ({len(protected)/len(df)*100:.1f}%)")
    print(f"Total liquidations: {len(liquidations)}")
    print(f"✅ CAUGHT: {len(caught)}/{len(liquidations)} ({len(caught)/len(liquidations)*100:.0f}%)")
    print(f"❌ MISSED: {len(missed)}/{len(liquidations)}")

    if len(caught) > 0:
        print(f"\n--- CAUGHT ---")
        for _, row in caught.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            print(f"  {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}% - {row['protection_reason']}")

    if len(missed) > 0:
        print(f"\n--- MISSED ---")
        for _, row in missed.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            print(f"  {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}% (score: {row['score']:.1f})")

    total_cost = len(protected) * protection_cost
    value_saved = caught['liquidation_depth_pct'].sum()
    missed_depth = missed['liquidation_depth_pct'].sum() if len(missed) > 0 else 0

    print(f"\n--- COST/BENEFIT ---")
    print(f"Protection cost: {total_cost:.2f}% ({len(protected)} × {protection_cost}%)")
    print(f"Value saved: {value_saved:.2f}%")
    print(f"Missed depth: {missed_depth:.2f}%")
    print(f"NET BENEFIT: {value_saved - total_cost:.2f}%")
    print(f"Efficiency: {value_saved/len(protected):.2f}% saved per protection" if len(protected) > 0 else "")

    return df


if __name__ == "__main__":

    # ===== WEEKLY =====
    print("\n" + "="*70)
    print("WEEKLY OPTIONS - THRESHOLD OPTIMIZATION")
    print("="*70)

    df_weekly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_4pct_3pct_itm_yield_detailed.csv")
    df_weekly = df_weekly.dropna(subset=['entry_date'])

    numeric_cols = ['entry_spot', 'strike', 'expiry_spot', 'probability_itm',
                    'premium', 'premium_yield_pct', 'liquidation_depth', 'liquidation_depth_pct']
    for col in numeric_cols:
        df_weekly[col] = pd.to_numeric(df_weekly[col], errors='coerce')
    df_weekly['is_liquidated'] = df_weekly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # Create scores
    df_weekly = create_optimized_signals(df_weekly, 'weekly')

    # Find optimal threshold
    print("\nThreshold Analysis:")
    print("-" * 70)
    thresholds_weekly = find_optimal_threshold(df_weekly, 'weekly')
    print(thresholds_weekly.to_string(index=False))

    # Apply threshold of 1.0 (best net benefit while catching most liquidations)
    optimal_threshold = 1.0
    print(f"\n>>> Using threshold: {optimal_threshold}")

    df_weekly = apply_optimal_threshold(df_weekly, optimal_threshold, 'weekly')
    df_weekly = evaluate_optimized(df_weekly, 'weekly')

    # Save
    output_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'return_1p', 'return_2p', 'price_position', 'score', 'buy_protection', 'protection_reason'
    ]
    df_weekly[output_cols].to_csv(
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_optimized_protection.csv",
        index=False
    )

    # ===== MONTHLY =====
    print("\n" + "="*70)
    print("MONTHLY OPTIONS - THRESHOLD OPTIMIZATION")
    print("="*70)

    df_monthly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_4pct_3pct_itm_yield_detailed.csv")
    df_monthly = df_monthly.dropna(subset=['entry_date'])

    for col in numeric_cols:
        df_monthly[col] = pd.to_numeric(df_monthly[col], errors='coerce')
    df_monthly['is_liquidated'] = df_monthly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # Group by expiration for monthly
    df_monthly_grouped = df_monthly.groupby('expiration_date').first().reset_index()

    # Create scores
    df_monthly_grouped = create_optimized_signals(df_monthly_grouped, 'monthly')

    # Find optimal threshold
    print("\nThreshold Analysis:")
    print("-" * 70)
    thresholds_monthly = find_optimal_threshold(df_monthly_grouped, 'monthly')
    print(thresholds_monthly.to_string(index=False))

    # Apply threshold
    optimal_threshold_monthly = 1.0
    print(f"\n>>> Using threshold: {optimal_threshold_monthly}")

    df_monthly_grouped = apply_optimal_threshold(df_monthly_grouped, optimal_threshold_monthly, 'monthly')
    df_monthly_grouped = evaluate_optimized(df_monthly_grouped, 'monthly')

    # Merge back
    signal_cols = ['expiration_date', 'return_1p', 'return_2p', 'price_position', 'score', 'buy_protection', 'protection_reason']
    df_monthly = df_monthly.drop(columns=['return_1p', 'return_2p', 'price_position', 'score', 'buy_protection', 'protection_reason'], errors='ignore')
    df_monthly = df_monthly.merge(df_monthly_grouped[signal_cols], on='expiration_date', how='left')

    output_cols_monthly = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'return_1p', 'return_2p', 'price_position', 'score', 'buy_protection', 'protection_reason'
    ]
    df_monthly[output_cols_monthly].to_csv(
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_monthly_optimized_protection.csv",
        index=False
    )

    print(f"\n\nFiles saved:")
    print(f"  - results/tsla_weekly_optimized_protection.csv")
    print(f"  - results/tsla_monthly_optimized_protection.csv")
