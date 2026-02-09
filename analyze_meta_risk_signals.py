#!/usr/bin/env python3
"""
For META: extract risk signals before each option period and check if they
predict liquidation. Then model a 'risk-aware dynamic rate' that switches
to lending rate when risk is elevated.

Risk signals tested:
  1. Implied Volatility of the sold call
  2. Trailing 1-month return (momentum)
  3. OTM distance (strike / spot - 1)
  4. Earnings in window

Output: results/meta_monthly_6pct_itm_baseline.csv (overwritten with risk columns)
"""

import pandas as pd
import numpy as np
from pathlib import Path

RESULTS_DIR = Path("results")
DATA_ROOT = Path("python-boilerplate/data/META/monthly")
EARNINGS_PATH = RESULTS_DIR / "earnings_data" / "META_earnings_dates.csv"

PROB_ITM_MAX = 0.08
PROB_ITM_FLOOR = 0.03
DAYS_RANGE = [30, 31, 32]
YEARS = [2023, 2024, 2025]

AAVE_MONTHLY_COST_PCT = (75 / 100) * (0.0263 / 12) * 100  # 0.1644%
KAMINO_MONTHLY_COST_PCT = (75 / 100) * (0.069 / 12) * 100  # 0.4313%


def load_earnings_dates():
    df = pd.read_csv(EARNINGS_PATH)
    dates = []
    for d in df["Earnings Date"]:
        try:
            dt = pd.to_datetime(str(d).split(" ")[0])
            dates.append(dt.date())
        except Exception:
            continue
    return sorted(dates)


def earnings_in_window(entry_str, expiry_str, earnings_dates):
    entry = pd.to_datetime(entry_str).date()
    expiry = pd.to_datetime(expiry_str).date()
    for ed in earnings_dates:
        if entry <= ed <= expiry:
            return True, str(ed)
    return False, ""


def get_prior_month_spot(all_data, ticker_date, entry_spot):
    """Get the spot price ~30 days before entry to calculate trailing return."""
    try:
        entry_dt = pd.to_datetime(ticker_date)
        target_dt = entry_dt - pd.Timedelta(days=30)
        # Find closest date in data
        dates = all_data["date_only"].unique()
        dates_dt = pd.to_datetime(dates)
        diffs = abs(dates_dt - target_dt)
        closest_idx = diffs.argmin()
        closest_date = dates[closest_idx]
        row = all_data[all_data["date_only"] == closest_date].iloc[0]
        return row["underlying_spot"]
    except Exception:
        return None


def main():
    earnings_dates = load_earnings_dates()

    # Load all raw data for trailing return calculation
    all_raw = []
    for year in range(2022, 2026):  # include 2022 for trailing lookback
        path = DATA_ROOT / f"{year}_options_pessimistic.csv"
        if path.exists():
            df = pd.read_csv(path)
            df = df[df["option_type"] == "C"].copy()
            all_raw.append(df)
    all_data = pd.concat(all_raw, ignore_index=True)

    # Build a lookup: date → underlying_spot (first row per date)
    spot_by_date = (
        all_data.groupby("date_only")
        .agg(spot=("underlying_spot", "first"))
        .reset_index()
    )
    spot_by_date["date_dt"] = pd.to_datetime(spot_by_date["date_only"])
    spot_by_date = spot_by_date.sort_values("date_dt")

    results = []

    for year in YEARS:
        path = DATA_ROOT / f"{year}_options_pessimistic.csv"
        if not path.exists():
            continue
        df = pd.read_csv(path)
        df = df[df["option_type"] == "C"].copy()

        for (exp_date, entry_date), df_exp in df.groupby(["expiration_date", "date_only"]):
            # Find best call in [3%, 8%] prob_itm range
            valid = df_exp[
                (df_exp["days_to_expiry"].isin(DAYS_RANGE))
                & (df_exp["probability_itm"].notna())
                & (df_exp["probability_itm"] >= PROB_ITM_FLOOR)
                & (df_exp["probability_itm"] <= PROB_ITM_MAX)
                & (df_exp["strike"] > df_exp["underlying_spot"])
                & (df_exp["premium"].notna())
                & (df_exp["premium"] > 0)
                & (df_exp["underlying_spot"].notna())
                & (df_exp["underlying_spot"] > 0)
            ]
            if len(valid) == 0:
                continue
            call = valid.loc[valid["probability_itm"].idxmax()]

            entry_spot = call["underlying_spot"]
            strike = call["strike"]
            prob_itm = call["probability_itm"]
            premium = call.get("premium", np.nan)
            premium_yield_pct = call.get("premium_yield_pct", np.nan)
            days_to_expiry = call["days_to_expiry"]
            iv = call.get("implied_volatility", np.nan)

            for col in ["underlying_spot_at_expiry", "underlying_high_at_expiry", "underlying_close_at_expiry"]:
                if col in call.index and pd.notna(call.get(col)):
                    expiry_spot = call[col]
                    break
            else:
                continue

            is_liquidated = expiry_spot > strike
            liq_depth = float(expiry_spot - strike) if is_liquidated else 0.0
            liq_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if is_liquidated and entry_spot > 0 else 0.0

            # ── Risk signals ──────────────────────────────────────────
            # 1. OTM distance
            otm_pct = ((strike - entry_spot) / entry_spot) * 100

            # 2. Implied volatility
            iv_val = iv if pd.notna(iv) and iv > 0 else np.nan

            # 3. Trailing 1-month return
            entry_dt = pd.to_datetime(entry_date)
            target_dt = entry_dt - pd.Timedelta(days=30)
            prior = spot_by_date[spot_by_date["date_dt"] <= target_dt]
            if len(prior) > 0:
                prior_spot = prior.iloc[-1]["spot"]
                trailing_return_pct = ((entry_spot - prior_spot) / prior_spot) * 100
            else:
                prior_spot = np.nan
                trailing_return_pct = np.nan

            # 4. Earnings
            has_earnings, earn_date = earnings_in_window(entry_date, exp_date, earnings_dates)

            # ── Composite risk score ──────────────────────────────────
            # Flag "high risk" if ANY of:
            #   - earnings in window
            #   - trailing return > 15% (strong momentum)
            #   - IV > 0.50 (elevated volatility)
            risk_earnings = has_earnings
            risk_momentum = trailing_return_pct > 15 if pd.notna(trailing_return_pct) else False
            risk_iv = iv_val > 0.50 if pd.notna(iv_val) else False
            high_risk = risk_earnings or risk_momentum or risk_iv

            results.append({
                "year": year,
                "entry_date": entry_date,
                "expiration_date": exp_date,
                "days_to_expiry": days_to_expiry,
                "entry_spot": entry_spot,
                "strike": strike,
                "expiry_spot": expiry_spot,
                "probability_itm": prob_itm,
                "premium": premium,
                "premium_yield_pct": premium_yield_pct,
                "is_liquidated": is_liquidated,
                "liquidation_depth": liq_depth,
                "liquidation_depth_pct": liq_depth_pct,
                # Risk signals
                "otm_pct": round(otm_pct, 2),
                "implied_volatility": round(iv_val, 4) if pd.notna(iv_val) else "",
                "trailing_1m_return_pct": round(trailing_return_pct, 2) if pd.notna(trailing_return_pct) else "",
                "earnings_in_window": has_earnings,
                "earnings_date": earn_date,
                # Risk flags
                "risk_earnings": risk_earnings,
                "risk_momentum": risk_momentum,
                "risk_high_iv": risk_iv,
                "high_risk": high_risk,
                # Dynamic rate model
                "dynamic_mode": "LENDING_RATE" if high_risk else "CALL_OPTION",
                "dynamic_borrower_cost_pct": round(AAVE_MONTHLY_COST_PCT, 4) if high_risk else round(liq_depth_pct, 4),
                "dynamic_lender_yield_pct": round(AAVE_MONTHLY_COST_PCT, 4) if high_risk else round(premium_yield_pct, 4) if pd.notna(premium_yield_pct) else 0,
                "dynamic_is_liquidated": False if high_risk else is_liquidated,
                "dynamic_liq_depth_pct": 0.0 if high_risk else round(liq_depth_pct, 4),
                # Comparison
                "aave_borrower_cost_pct": round(AAVE_MONTHLY_COST_PCT, 4),
                "kamino_borrower_cost_pct": round(KAMINO_MONTHLY_COST_PCT, 4),
            })

    result_df = pd.DataFrame(results)

    # ── Propagate high_risk per expiration ───────────────────────────────
    # If ANY entry date for a given expiration is flagged high_risk,
    # flag ALL entries for that expiration (they share the same outcome).
    exp_risk = result_df.groupby("expiration_date")["high_risk"].transform("max").astype(bool)
    result_df["high_risk"] = exp_risk

    # Recalculate dynamic columns based on propagated flags
    result_df["dynamic_mode"] = result_df["high_risk"].map({True: "LENDING_RATE", False: "CALL_OPTION"})
    result_df["dynamic_borrower_cost_pct"] = result_df.apply(
        lambda r: round(AAVE_MONTHLY_COST_PCT, 4) if r["high_risk"] else round(r["liquidation_depth_pct"], 4), axis=1)
    result_df["dynamic_lender_yield_pct"] = result_df.apply(
        lambda r: round(AAVE_MONTHLY_COST_PCT, 4) if r["high_risk"] else (round(r["premium_yield_pct"], 4) if pd.notna(r["premium_yield_pct"]) else 0), axis=1)
    result_df["dynamic_is_liquidated"] = result_df.apply(
        lambda r: False if r["high_risk"] else r["is_liquidated"], axis=1)
    result_df["dynamic_liq_depth_pct"] = result_df.apply(
        lambda r: 0.0 if r["high_risk"] else round(r["liquidation_depth_pct"], 4), axis=1)

    # Save
    out_path = RESULTS_DIR / "meta_monthly_6pct_itm_baseline.csv"
    result_df.to_csv(out_path, index=False)
    print(f"Saved: {out_path} ({len(result_df)} rows)")
    print()

    # ── Analysis: which signals predict liquidation? ──────────────────
    n = len(result_df)
    n_liq = int(result_df["is_liquidated"].sum())
    liq_rows = result_df[result_df["is_liquidated"]]
    non_liq_rows = result_df[~result_df["is_liquidated"]]

    print("=" * 120)
    print("RISK SIGNAL ANALYSIS: What predicts liquidation?")
    print("=" * 120)
    print(f"Total periods: {n} | Liquidations: {n_liq}")
    print()

    # Signal comparison
    print(f"{'Signal':40} {'Liquidated':>12} {'Not Liquidated':>16} {'Predictive?':>12}")
    print("-" * 85)

    # IV
    liq_iv = liq_rows["implied_volatility"].replace("", np.nan).astype(float)
    non_liq_iv = non_liq_rows["implied_volatility"].replace("", np.nan).astype(float)
    print(f"{'Avg Implied Volatility':40} {liq_iv.mean():>11.4f} {non_liq_iv.mean():>15.4f} "
          f"{'YES' if liq_iv.mean() > non_liq_iv.mean() else 'NO':>12}")

    # Trailing return
    liq_ret = liq_rows["trailing_1m_return_pct"].replace("", np.nan).astype(float)
    non_liq_ret = non_liq_rows["trailing_1m_return_pct"].replace("", np.nan).astype(float)
    print(f"{'Avg Trailing 1M Return %':40} {liq_ret.mean():>11.2f}% {non_liq_ret.mean():>14.2f}% "
          f"{'YES' if liq_ret.mean() > non_liq_ret.mean() else 'NO':>12}")

    # OTM distance
    liq_otm = liq_rows["otm_pct"]
    non_liq_otm = non_liq_rows["otm_pct"]
    print(f"{'Avg OTM Distance %':40} {liq_otm.mean():>11.2f}% {non_liq_otm.mean():>14.2f}% "
          f"{'YES (lower=riskier)' if liq_otm.mean() < non_liq_otm.mean() else 'NO':>12}")

    # Earnings overlap
    liq_earn = liq_rows["earnings_in_window"].sum()
    non_liq_earn = non_liq_rows["earnings_in_window"].sum()
    liq_earn_pct = liq_earn / n_liq * 100 if n_liq > 0 else 0
    non_liq_earn_pct = non_liq_earn / len(non_liq_rows) * 100 if len(non_liq_rows) > 0 else 0
    print(f"{'% with Earnings in Window':40} {liq_earn_pct:>11.1f}% {non_liq_earn_pct:>14.1f}% "
          f"{'YES' if liq_earn_pct > non_liq_earn_pct else 'NO':>12}")

    # ── Liquidation detail with signals ───────────────────────────────
    print()
    print("=" * 120)
    print("EVERY LIQUIDATION EVENT - RISK SIGNALS")
    print("=" * 120)
    print(f"{'Entry':>12} {'Expiry':>12} {'Spot':>8} {'Strike':>8} {'ExpSpot':>8} "
          f"{'LiqDpth%':>9} {'IV':>8} {'Trail1M%':>9} {'OTM%':>7} {'Earn':>5} "
          f"{'HighRisk':>9} {'Caught?':>8}")
    print("-" * 120)

    for _, r in liq_rows.iterrows():
        caught = r["high_risk"]
        print(f"{r['entry_date']:>12} {r['expiration_date']:>12} {r['entry_spot']:>8.1f} "
              f"{r['strike']:>8.1f} {r['expiry_spot']:>8.1f} {r['liquidation_depth_pct']:>8.2f}% "
              f"{str(r['implied_volatility']):>8} {str(r['trailing_1m_return_pct']):>9} "
              f"{r['otm_pct']:>6.1f}% {'YES' if r['earnings_in_window'] else 'NO':>5} "
              f"{'YES' if r['high_risk'] else 'NO':>9} {'YES' if caught else 'MISSED':>8}")

    # ── Impact of risk-aware model ────────────────────────────────────
    print()
    print("=" * 120)
    print("RISK-AWARE DYNAMIC RATE MODEL RESULTS")
    print("=" * 120)

    n_high_risk = result_df["high_risk"].sum()
    n_caught = int((result_df["is_liquidated"] & result_df["high_risk"]).sum())
    n_missed = n_liq - n_caught

    base_total_liq = result_df["liquidation_depth_pct"].sum()
    dyn_total_cost = result_df["dynamic_borrower_cost_pct"].sum()
    dyn_n_liq = int(result_df["dynamic_is_liquidated"].sum())
    aave_total = result_df["aave_borrower_cost_pct"].sum()
    kamino_total = result_df["kamino_borrower_cost_pct"].sum()

    base_lender = result_df["premium_yield_pct"].sum()
    dyn_lender = result_df["dynamic_lender_yield_pct"].sum()

    print(f"Periods flagged high risk: {int(n_high_risk)}/{n} ({n_high_risk/n*100:.1f}%)")
    print(f"Liquidations caught by risk flag: {n_caught}/{n_liq}")
    print(f"Liquidations missed: {n_missed}/{n_liq}")
    print()

    print(f"{'':35} {'BASELINE':>12} {'RISK-AWARE':>12} {'AAVE':>12} {'KAMINO':>12}")
    print("-" * 90)
    print(f"{'Borrower total cost (%)':35} {base_total_liq:>11.2f}% {dyn_total_cost:>11.2f}% {aave_total:>11.2f}% {kamino_total:>11.2f}%")
    print(f"{'Liquidations':35} {n_liq:>12} {dyn_n_liq:>12} {'N/A':>12} {'N/A':>12}")
    print(f"{'Lender total yield (%)':35} {base_lender:>11.2f}% {dyn_lender:>11.2f}% {aave_total:>11.2f}% {kamino_total:>11.2f}%")
    print()
    print(f"{'Borrower vs AAVE':35} {aave_total - base_total_liq:>+11.2f}% {aave_total - dyn_total_cost:>+11.2f}%")
    print(f"{'Borrower vs Kamino':35} {kamino_total - base_total_liq:>+11.2f}% {kamino_total - dyn_total_cost:>+11.2f}%")

    print("\nDone.")


if __name__ == "__main__":
    main()
