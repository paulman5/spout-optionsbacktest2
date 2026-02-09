"""
Analyze ALL liquidation events to find common patterns.
Reverse-engineer signals that would catch each liquidation.
"""

import pandas as pd
import numpy as np

def analyze_liquidations(df, period_type='weekly'):
    """
    Deep dive into what happened BEFORE each liquidation.
    Look at multiple periods back to find patterns.
    """

    df = df.copy()

    # Calculate returns for multiple lookback periods
    df['return_1p'] = ((df['entry_spot'] - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)
    df['return_2p'] = ((df['entry_spot'] - df['entry_spot'].shift(2)) / df['entry_spot'].shift(2) * 100).round(2)
    df['return_3p'] = ((df['entry_spot'] - df['entry_spot'].shift(3)) / df['entry_spot'].shift(3) * 100).round(2)

    # Price relative to recent range
    df['price_4p_min'] = df['entry_spot'].rolling(4).min()
    df['price_4p_max'] = df['entry_spot'].rolling(4).max()
    df['price_position'] = ((df['entry_spot'] - df['price_4p_min']) / (df['price_4p_max'] - df['price_4p_min']) * 100).round(1)

    # Prior period outcomes
    df['prior_liq'] = df['is_liquidated'].shift(1)
    df['prior_2_liq'] = df['is_liquidated'].shift(2)

    # Intra-period move (how much did stock move during prior period)
    df['prior_intra_move'] = ((df['expiry_spot'].shift(1) - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)

    # Premium yield patterns
    df['yield_vs_avg'] = df['premium_yield_pct'] / df['premium_yield_pct'].rolling(10).mean()

    # Get liquidation events
    liquidations = df[df['is_liquidated'] == True].copy()

    print(f"\n{'='*80}")
    print(f"DETAILED ANALYSIS OF ALL {len(liquidations)} LIQUIDATION EVENTS ({period_type.upper()})")
    print(f"{'='*80}\n")

    for idx, liq in liquidations.iterrows():
        entry_date = liq['entry_date']
        move_pct = (liq['expiry_spot'] - liq['entry_spot']) / liq['entry_spot'] * 100

        print(f"--- {entry_date} ---")
        print(f"  Entry: ${liq['entry_spot']:.2f} → Expiry: ${liq['expiry_spot']:.2f} (+{move_pct:.1f}%)")
        print(f"  Liquidation depth: {liq['liquidation_depth_pct']:.1f}%")
        print(f"  Premium yield: {liq['premium_yield_pct']:.2f}%")
        print()
        print(f"  LOOKBACK PATTERNS:")
        print(f"    1-period return: {liq['return_1p']:+.1f}%" if pd.notna(liq['return_1p']) else "    1-period return: N/A (first)")
        print(f"    2-period return: {liq['return_2p']:+.1f}%" if pd.notna(liq['return_2p']) else "    2-period return: N/A")
        print(f"    3-period return: {liq['return_3p']:+.1f}%" if pd.notna(liq['return_3p']) else "    3-period return: N/A")
        print(f"    Price position in 4-period range: {liq['price_position']:.0f}%" if pd.notna(liq['price_position']) else "    Price position: N/A")
        print(f"    Prior period intra-move: {liq['prior_intra_move']:+.1f}%" if pd.notna(liq['prior_intra_move']) else "    Prior intra-move: N/A")
        print(f"    Yield vs 10-period avg: {liq['yield_vs_avg']:.2f}x" if pd.notna(liq['yield_vs_avg']) else "    Yield vs avg: N/A")
        print(f"    Prior period liquidated: {liq['prior_liq']}")
        print()

        # Identify what signal WOULD have caught this
        signals = []
        if pd.notna(liq['return_1p']) and liq['return_1p'] > 8:
            signals.append(f"MOMENTUM_1P (+{liq['return_1p']:.1f}%)")
        if pd.notna(liq['return_2p']) and liq['return_2p'] < -8:
            signals.append(f"DROP_2P_BACK ({liq['return_2p']:.1f}%)")
        if pd.notna(liq['return_2p']) and liq['return_2p'] > 15:
            signals.append(f"MOMENTUM_2P (+{liq['return_2p']:.1f}%)")
        if pd.notna(liq['price_position']) and liq['price_position'] < 30:
            signals.append(f"NEAR_4P_LOW ({liq['price_position']:.0f}%)")
        if liq['prior_liq'] == True:
            signals.append("POST_LIQ")
        if pd.notna(liq['yield_vs_avg']) and liq['yield_vs_avg'] < 0.7:
            signals.append(f"LOW_YIELD_REL ({liq['yield_vs_avg']:.2f}x)")
        if pd.notna(liq['prior_intra_move']) and liq['prior_intra_move'] < -5:
            signals.append(f"PRIOR_BEARISH_WEEK ({liq['prior_intra_move']:.1f}%)")

        if signals:
            print(f"  SIGNALS THAT WOULD CATCH THIS: {' | '.join(signals)}")
        else:
            print(f"  ⚠️  NO STANDARD SIGNAL - NEEDS NEW PATTERN")
        print()

    return df, liquidations


def create_enhanced_signals(df, period_type='weekly'):
    """
    Create enhanced signals based on liquidation pattern analysis.
    """
    df = df.copy()

    # Thresholds differ by period type
    if period_type == 'weekly':
        drop_1p_thresh = -8
        drop_2p_thresh = -10  # 2-period lookback
        momentum_thresh = 10
        low_yield_thresh = 0.06
        near_low_thresh = 25  # percentage in 4-period range
    else:  # monthly
        drop_1p_thresh = -12
        drop_2p_thresh = -15
        momentum_thresh = 20
        low_yield_thresh = 0.40
        near_low_thresh = 25

    # Calculate all metrics
    df['return_1p'] = ((df['entry_spot'] - df['entry_spot'].shift(1)) / df['entry_spot'].shift(1) * 100).round(2)
    df['return_2p'] = ((df['entry_spot'] - df['entry_spot'].shift(2)) / df['entry_spot'].shift(2) * 100).round(2)
    df['return_3p'] = ((df['entry_spot'] - df['entry_spot'].shift(3)) / df['entry_spot'].shift(3) * 100).round(2)

    # Price position in recent range
    df['price_4p_min'] = df['entry_spot'].rolling(4).min()
    df['price_4p_max'] = df['entry_spot'].rolling(4).max()
    df['price_position'] = ((df['entry_spot'] - df['price_4p_min']) / (df['price_4p_max'] - df['price_4p_min']) * 100).round(1)

    # Prior liquidation
    df['prior_liq'] = df['is_liquidated'].shift(1).fillna(False)

    # Cumulative momentum (2 and 3 period)
    df['momentum_2p'] = df['return_1p'].fillna(0) + df['return_1p'].shift(1).fillna(0)
    df['momentum_3p'] = df['momentum_2p'] + df['return_1p'].shift(2).fillna(0)

    # ENHANCED SIGNALS

    # 1. Drop in last 1 period
    df['sig_drop_1p'] = df['return_1p'] < drop_1p_thresh

    # 2. Drop in last 2 periods (mean reversion with lag)
    df['sig_drop_2p'] = df['return_2p'] < drop_2p_thresh

    # 3. Post-liquidation
    df['sig_post_liq'] = df['prior_liq'] == True

    # 4. Low yield (absolute)
    df['sig_low_yield'] = df['premium_yield_pct'] <= low_yield_thresh

    # 5. Strong momentum (multi-period)
    df['sig_momentum'] = df['momentum_2p'] > momentum_thresh

    # 6. Near recent low (mean reversion setup)
    df['sig_near_low'] = df['price_position'] < near_low_thresh

    # 7. Extended mean reversion: big drop 2-3 periods ago, now stabilized
    df['sig_extended_mr'] = (
        (df['return_2p'] < drop_2p_thresh) |
        (df['return_3p'] < drop_2p_thresh * 1.5)
    ) & (df['return_1p'] > -3)  # Price stabilizing

    # Combine all signals
    df['buy_protection'] = (
        df['sig_drop_1p'] |
        df['sig_drop_2p'] |
        df['sig_post_liq'] |
        df['sig_low_yield'] |
        df['sig_momentum'] |
        df['sig_near_low'] |
        df['sig_extended_mr']
    )

    # Build reason string
    def get_reason(row):
        reasons = []
        if row['sig_post_liq']:
            reasons.append('POST_LIQ')
        if row['sig_drop_1p']:
            reasons.append(f'DROP_1P_{row["return_1p"]:.0f}%')
        if row['sig_drop_2p'] and not row['sig_drop_1p']:
            reasons.append(f'DROP_2P_{row["return_2p"]:.0f}%')
        if row['sig_low_yield']:
            reasons.append(f'LOW_YIELD_{row["premium_yield_pct"]:.2f}%')
        if row['sig_momentum']:
            reasons.append(f'MOMENTUM_{row["momentum_2p"]:.0f}%')
        if row['sig_near_low'] and not (row['sig_drop_1p'] or row['sig_drop_2p']):
            reasons.append(f'NEAR_LOW_{row["price_position"]:.0f}%')
        if row['sig_extended_mr'] and not (row['sig_drop_1p'] or row['sig_drop_2p']):
            reasons.append('EXTENDED_MR')
        return ' | '.join(reasons) if reasons else ''

    df['protection_reason'] = df.apply(get_reason, axis=1)

    return df


def evaluate_enhanced_signals(df, period_type='weekly'):
    """Evaluate the enhanced signal effectiveness."""

    protected = df[df['buy_protection'] == True]
    liquidations = df[df['is_liquidated'] == True]

    caught = liquidations[liquidations['buy_protection'] == True]
    missed = liquidations[liquidations['buy_protection'] == False]

    print(f"\n{'='*80}")
    print(f"ENHANCED SIGNAL EFFECTIVENESS ({period_type.upper()})")
    print(f"{'='*80}\n")

    print(f"Total periods: {len(df)}")
    print(f"Periods with protection signal: {len(protected)} ({len(protected)/len(df)*100:.1f}%)")
    print(f"Total liquidations: {len(liquidations)}")
    print(f"✅ Liquidations CAUGHT: {len(caught)}/{len(liquidations)} ({len(caught)/len(liquidations)*100:.0f}%)")
    print(f"❌ Liquidations MISSED: {len(missed)}/{len(liquidations)}")

    if len(caught) > 0:
        print(f"\n--- CAUGHT LIQUIDATIONS ---")
        for _, row in caught.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            print(f"  {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}% - {row['protection_reason']}")

    if len(missed) > 0:
        print(f"\n--- MISSED LIQUIDATIONS ---")
        for _, row in missed.iterrows():
            move = (row['expiry_spot'] - row['entry_spot']) / row['entry_spot'] * 100
            print(f"  {row['entry_date']}: +{move:.1f}%, depth {row['liquidation_depth_pct']:.1f}%")
            # Show what was close to triggering
            close_signals = []
            if pd.notna(row['return_2p']) and row['return_2p'] < -5:
                close_signals.append(f"2P return: {row['return_2p']:.1f}%")
            if pd.notna(row['price_position']) and row['price_position'] < 40:
                close_signals.append(f"Price position: {row['price_position']:.0f}%")
            if close_signals:
                print(f"    Close to triggering: {', '.join(close_signals)}")

    # Cost/benefit
    protection_cost = 0.15 if period_type == 'weekly' else 0.40
    total_cost = len(protected) * protection_cost
    value_saved = caught['liquidation_depth_pct'].sum() if len(caught) > 0 else 0

    print(f"\n--- COST/BENEFIT ---")
    print(f"Protection signals: {len(protected)}")
    print(f"False positives: {len(protected) - len(caught)}")
    print(f"Estimated cost: {total_cost:.2f}%")
    print(f"Value saved: {value_saved:.2f}%")
    print(f"Net benefit: {value_saved - total_cost:.2f}%")

    return df


if __name__ == "__main__":

    # ===== WEEKLY ANALYSIS =====
    print("\n" + "="*80)
    print("WEEKLY OPTIONS ANALYSIS")
    print("="*80)

    df_weekly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_4pct_3pct_itm_yield_detailed.csv")
    df_weekly = df_weekly.dropna(subset=['entry_date'])

    numeric_cols = ['entry_spot', 'strike', 'expiry_spot', 'probability_itm',
                    'premium', 'premium_yield_pct', 'liquidation_depth', 'liquidation_depth_pct']
    for col in numeric_cols:
        df_weekly[col] = pd.to_numeric(df_weekly[col], errors='coerce')
    df_weekly['is_liquidated'] = df_weekly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # Analyze patterns
    df_weekly, _ = analyze_liquidations(df_weekly, 'weekly')

    # Create enhanced signals
    df_weekly = create_enhanced_signals(df_weekly, 'weekly')

    # Evaluate
    df_weekly = evaluate_enhanced_signals(df_weekly, 'weekly')

    # Save
    output_cols = [
        'year', 'entry_date', 'expiration_date', 'days_to_expiry',
        'entry_spot', 'strike', 'expiry_spot', 'probability_itm', 'target_used',
        'premium', 'premium_yield_pct', 'is_liquidated', 'liquidation_depth', 'liquidation_depth_pct',
        'return_1p', 'return_2p', 'price_position', 'buy_protection', 'protection_reason'
    ]
    df_weekly[output_cols].to_csv(
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_weekly_enhanced_protection.csv",
        index=False
    )

    # ===== MONTHLY ANALYSIS =====
    print("\n" + "="*80)
    print("MONTHLY OPTIONS ANALYSIS")
    print("="*80)

    df_monthly = pd.read_csv("/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_4pct_3pct_itm_yield_detailed.csv")
    df_monthly = df_monthly.dropna(subset=['entry_date'])

    for col in numeric_cols:
        df_monthly[col] = pd.to_numeric(df_monthly[col], errors='coerce')
    df_monthly['is_liquidated'] = df_monthly['is_liquidated'].map({'True': True, 'False': False, True: True, False: False})

    # For monthly, group by expiration and take first entry
    df_monthly_grouped = df_monthly.groupby('expiration_date').first().reset_index()

    # Analyze patterns
    df_monthly_grouped, _ = analyze_liquidations(df_monthly_grouped, 'monthly')

    # Create enhanced signals
    df_monthly_grouped = create_enhanced_signals(df_monthly_grouped, 'monthly')

    # Evaluate
    df_monthly_grouped = evaluate_enhanced_signals(df_monthly_grouped, 'monthly')

    # Merge back and save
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
        "/Users/paulvanmierlo/spout-optionsbacktest/results/tsla_monthly_enhanced_protection.csv",
        index=False
    )

    print(f"\n\nFiles saved:")
    print(f"  - results/tsla_weekly_enhanced_protection.csv")
    print(f"  - results/tsla_monthly_enhanced_protection.csv")
