#!/usr/bin/env python3
"""
Enhance META baseline with:
  1. earnings_in_window flag
  2. Dynamic rate mode: 0% + call during non-earnings, lending APY during earnings
  3. Side-by-side borrower cost comparison
"""

import pandas as pd
import numpy as np
from pathlib import Path

RESULTS_DIR = Path("results")
EARNINGS_PATH = RESULTS_DIR / "earnings_data" / "META_earnings_dates.csv"

# Current rates
AAVE_ETH_BORROW_APR = 0.0263
KAMINO_SOL_BORROW_APR = 0.069
LTV = 0.75
COLLATERAL = 100
BORROWED = COLLATERAL * LTV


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


def main():
    # Load baseline
    baseline_path = RESULTS_DIR / "meta_monthly_6pct_itm_baseline.csv"
    df = pd.read_csv(baseline_path)
    earnings_dates = load_earnings_dates()

    print(f"META earnings dates: {earnings_dates}")
    print(f"Baseline rows: {len(df)}")
    print()

    # Add earnings columns
    earn_flags = []
    earn_dates = []
    for _, row in df.iterrows():
        flag, edate = earnings_in_window(row["entry_date"], row["expiration_date"], earnings_dates)
        earn_flags.append(flag)
        earn_dates.append(edate)

    df["earnings_in_window"] = earn_flags
    df["earnings_date"] = earn_dates

    # ── Dynamic rate model ────────────────────────────────────────────────
    # Non-earnings: 0% rate, call sold → borrower cost = liquidation_depth_pct
    # Earnings: no call sold → borrower pays dynamic rate, no liquidation risk
    #   lending_rate_cost_pct = (borrowed / collateral) * (APR / 12) * 100

    aave_monthly_cost_pct = (BORROWED / COLLATERAL) * (AAVE_ETH_BORROW_APR / 12) * 100
    kamino_monthly_cost_pct = (BORROWED / COLLATERAL) * (KAMINO_SOL_BORROW_APR / 12) * 100

    # For each row, compute costs under each model
    rows = []
    for _, row in df.iterrows():
        is_earn = row["earnings_in_window"]

        # ── BASELINE (current model: always sell call) ────────────────
        base_borrower_cost_pct = row["liquidation_depth_pct"]
        base_lender_yield_pct = row["premium_yield_pct"]

        # ── DYNAMIC RATE MODEL ────────────────────────────────────────
        if is_earn:
            # Earnings month: switch to lending rate, no call
            dynamic_borrower_cost_pct = aave_monthly_cost_pct
            dynamic_lender_yield_pct = aave_monthly_cost_pct  # lender earns the interest
            dynamic_liquidation = False
            dynamic_liq_depth_pct = 0.0
            dynamic_mode = "LENDING_RATE"
        else:
            # Non-earnings: 0% + call
            dynamic_borrower_cost_pct = row["liquidation_depth_pct"]
            dynamic_lender_yield_pct = row["premium_yield_pct"]
            dynamic_liquidation = row["is_liquidated"]
            dynamic_liq_depth_pct = row["liquidation_depth_pct"]
            dynamic_mode = "CALL_OPTION"

        # ── AAVE comparison (always pay interest) ─────────────────────
        aave_borrower_cost_pct = aave_monthly_cost_pct

        rows.append({
            **row.to_dict(),
            # Dynamic rate columns
            "dynamic_mode": dynamic_mode,
            "dynamic_borrower_cost_pct": round(dynamic_borrower_cost_pct, 4),
            "dynamic_lender_yield_pct": round(dynamic_lender_yield_pct, 4),
            "dynamic_is_liquidated": dynamic_liquidation,
            "dynamic_liq_depth_pct": round(dynamic_liq_depth_pct, 4),
            # AAVE comparison
            "aave_borrower_cost_pct": round(aave_monthly_cost_pct, 4),
            "kamino_borrower_cost_pct": round(kamino_monthly_cost_pct, 4),
        })

    result = pd.DataFrame(rows)

    # Save
    out_path = RESULTS_DIR / "meta_monthly_6pct_itm_dynamic_rate.csv"
    result.to_csv(out_path, index=False)
    print(f"Saved: {out_path}")
    print()

    # ── Summary ───────────────────────────────────────────────────────────
    n = len(result)
    n_earn = result["earnings_in_window"].sum()
    n_no_earn = n - n_earn

    print("=" * 120)
    print(f"META 6% ITM - DYNAMIC RATE MODEL (AAVE rate: {AAVE_ETH_BORROW_APR*100:.2f}%)")
    print("=" * 120)
    print(f"Total periods: {n} | Earnings periods: {n_earn} | Non-earnings: {n_no_earn}")
    print()

    # Baseline totals
    base_total_liq = result["liquidation_depth_pct"].sum()
    base_total_premium = result["premium_yield_pct"].sum()
    base_n_liq = result["is_liquidated"].sum()

    # Dynamic totals
    dyn_total_cost = result["dynamic_borrower_cost_pct"].sum()
    dyn_total_lender = result["dynamic_lender_yield_pct"].sum()
    dyn_n_liq = result["dynamic_is_liquidated"].sum()

    # AAVE totals
    aave_total = result["aave_borrower_cost_pct"].sum()
    kamino_total = result["kamino_borrower_cost_pct"].sum()

    print(f"{'':30} {'BASELINE':>12} {'DYNAMIC RATE':>14} {'AAVE':>12} {'KAMINO':>12}")
    print("-" * 85)
    print(f"{'Borrower total cost (%)':30} {base_total_liq:>11.2f}% {dyn_total_cost:>13.2f}% {aave_total:>11.2f}% {kamino_total:>11.2f}%")
    print(f"{'Liquidations':30} {int(base_n_liq):>12} {int(dyn_n_liq):>14} {'N/A':>12} {'N/A':>12}")
    print(f"{'Lender total yield (%)':30} {base_total_premium:>11.2f}% {dyn_total_lender:>13.2f}% {aave_total:>11.2f}% {kamino_total:>11.2f}%")
    print()
    print(f"{'Borrower vs AAVE':30} {aave_total - base_total_liq:>+11.2f}% {aave_total - dyn_total_cost:>+13.2f}%")
    print(f"{'Borrower vs Kamino':30} {kamino_total - base_total_liq:>+11.2f}% {kamino_total - dyn_total_cost:>+13.2f}%")
    print()

    # Year by year
    print("=" * 120)
    print("YEAR-BY-YEAR BREAKDOWN")
    print("=" * 120)
    print(f"{'Year':>6} {'Periods':>8} {'Earn':>5} {'Base Liqs':>10} {'Base LiqCost%':>14} "
          f"{'Dyn Liqs':>9} {'Dyn Cost%':>10} {'AAVE Cost%':>11} {'Dyn vs AAVE':>12}")
    print("-" * 100)

    for year in sorted(result["year"].unique()):
        yr = result[result["year"] == year]
        n_yr = len(yr)
        n_earn_yr = yr["earnings_in_window"].sum()
        base_liq_yr = int(yr["is_liquidated"].sum())
        base_cost_yr = yr["liquidation_depth_pct"].sum()
        dyn_liq_yr = int(yr["dynamic_is_liquidated"].sum())
        dyn_cost_yr = yr["dynamic_borrower_cost_pct"].sum()
        aave_cost_yr = yr["aave_borrower_cost_pct"].sum()

        print(f"{year:>6} {n_yr:>8} {n_earn_yr:>5} {base_liq_yr:>10} {base_cost_yr:>13.2f}% "
              f"{dyn_liq_yr:>9} {dyn_cost_yr:>9.2f}% {aave_cost_yr:>10.2f}% "
              f"{aave_cost_yr - dyn_cost_yr:>+11.2f}%")

    # Earnings months detail
    earn_rows = result[result["earnings_in_window"]]
    if len(earn_rows) > 0:
        print()
        print("=" * 120)
        print("EARNINGS PERIODS DETAIL")
        print("=" * 120)
        print(f"{'Entry':>12} {'Expiry':>12} {'EarnDate':>12} {'Spot':>8} {'Strike':>8} "
              f"{'ExpSpot':>8} {'WouldLiq':>9} {'BaseCost%':>10} {'DynCost%':>10} {'Saved%':>8}")
        print("-" * 110)
        for _, r in earn_rows.iterrows():
            saved = r["liquidation_depth_pct"] - r["dynamic_borrower_cost_pct"]
            print(f"{r['entry_date']:>12} {r['expiration_date']:>12} {r['earnings_date']:>12} "
                  f"{r['entry_spot']:>8.1f} {r['strike']:>8.1f} {r['expiry_spot']:>8.1f} "
                  f"{'YES' if r['is_liquidated'] else 'NO':>9} "
                  f"{r['liquidation_depth_pct']:>9.2f}% {r['dynamic_borrower_cost_pct']:>9.4f}% "
                  f"{saved:>+7.2f}%")

    print("\nDone.")


if __name__ == "__main__":
    main()
