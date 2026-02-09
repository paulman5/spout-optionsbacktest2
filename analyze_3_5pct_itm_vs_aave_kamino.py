#!/usr/bin/env python3
"""
Comprehensive analysis: 3%, 4%, 5% ITM thresholds across all tickers.
Compares Spout (0% borrow + capped upside) vs AAVE and Kamino at current rates.
Includes looping/leverage calculations.

Output:
  results/spout_vs_aave_kamino_3_5pct_itm.csv         (per-ticker per-strategy summary)
  results/spout_vs_aave_kamino_3_5pct_itm_detailed.csv (every trade)
  results/spout_vs_aave_kamino_looping.csv             (looping comparison at diff leverage)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)

# ── Current market rates (Feb 2026) ──────────────────────────────────────────
AAVE_ETH_BORROW_APR = 0.0263      # 2.63% (Aavescan WETH V3 Ethereum)
AAVE_ETH_SUPPLY_APR = 0.0210      # 2.10%
KAMINO_SOL_BORROW_APR = 0.069     # ~6.9% (OnChainTimes / Kamino docs)
KAMINO_SOL_SUPPLY_APR = 0.04      # ~4% estimate

# ── Strategy parameters ─────────────────────────────────────────────────────
STRATEGIES = {
    "3pct": {"prob_max": 0.035, "prob_floor": 0.025, "label": "3% ITM"},
    "4pct": {"prob_max": 0.045, "prob_floor": 0.035, "label": "4% ITM"},
    "5pct": {"prob_max": 0.055, "prob_floor": 0.045, "label": "5% ITM"},
}

DAYS_TO_EXPIRY_RANGE = [30, 31, 32]
DATA_ROOT = Path("python-boilerplate/data")
RESULTS_DIR = Path("results")

LTV = 0.75  # 75% LTV
COLLATERAL = 100  # $100 collateral base
BORROWED = COLLATERAL * LTV  # $75

# All years available
ALL_YEARS = list(range(2016, 2026))

# All tickers to analyze
ALL_TICKERS = sorted([
    d.name for d in DATA_ROOT.iterdir()
    if d.is_dir() and (d / "monthly").exists()
    and not any(x in d.name for x in ["(", " "])  # skip "(scarce)", "(low data)" etc
])


def find_best_call(df_exp, prob_max, prob_floor):
    """Pick OTM call with probability_itm in [floor, max]; take highest in range."""
    if "probability_itm" not in df_exp.columns:
        return None
    valid = df_exp[
        (df_exp["option_type"] == "C")
        & (df_exp["days_to_expiry"].isin(DAYS_TO_EXPIRY_RANGE))
        & (df_exp["probability_itm"].notna())
        & (df_exp["probability_itm"] >= prob_floor)
        & (df_exp["probability_itm"] <= prob_max)
        & (df_exp["strike"] > df_exp["underlying_spot"])
        & (df_exp["premium"].notna())
        & (df_exp["premium"] > 0)
        & (df_exp["underlying_spot"].notna())
        & (df_exp["underlying_spot"] > 0)
    ]
    if len(valid) == 0:
        return None
    return valid.loc[valid["probability_itm"].idxmax()]


def analyze_file(file_path, year, prob_max, prob_floor):
    """Analyze one year file, return DataFrame of trades."""
    try:
        df = pd.read_csv(file_path)
        df = df[df["option_type"] == "C"].copy()
        if len(df) == 0:
            return None
    except Exception:
        return None

    results = []
    for (exp_date, entry_date), df_exp in df.groupby(["expiration_date", "date_only"]):
        call = find_best_call(df_exp, prob_max, prob_floor)
        if call is None:
            continue

        entry_spot = call["underlying_spot"]
        strike = call["strike"]
        prob_itm = call["probability_itm"]
        premium = call.get("premium", call.get("mid_price", np.nan))
        premium_yield_pct = call.get("premium_yield_pct", np.nan)
        days_to_expiry = call["days_to_expiry"]

        # Get expiry spot
        for col in ["underlying_spot_at_expiry", "underlying_high_at_expiry", "underlying_close_at_expiry"]:
            if col in call.index and pd.notna(call.get(col)):
                expiry_spot = call[col]
                break
        else:
            continue

        is_liquidated = expiry_spot > strike
        liq_depth = float(expiry_spot - strike) if is_liquidated else 0.0
        liq_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if is_liquidated and entry_spot > 0 else 0.0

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
        })

    return pd.DataFrame(results) if results else None


def run_analysis():
    """Run all strategies across all tickers."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    all_trades = []      # every single trade
    all_summaries = []   # per ticker x strategy summary

    print(f"Tickers to analyze: {len(ALL_TICKERS)}")
    print(f"Strategies: {list(STRATEGIES.keys())}")
    print(f"Years: {ALL_YEARS}")
    print()

    for ticker in ALL_TICKERS:
        data_dir = DATA_ROOT / ticker / "monthly"
        for strat_key, strat in STRATEGIES.items():
            prob_max = strat["prob_max"]
            prob_floor = strat["prob_floor"]
            dfs = []

            for year in ALL_YEARS:
                path = data_dir / f"{year}_options_pessimistic.csv"
                if not path.exists():
                    continue
                df = analyze_file(path, year, prob_max, prob_floor)
                if df is not None and len(df) > 0:
                    dfs.append(df)

            if not dfs:
                continue

            trades = pd.concat(dfs, ignore_index=True)
            trades["ticker"] = ticker
            trades["strategy"] = strat_key
            all_trades.append(trades)

            # ── Per-ticker summary ────────────────────────────────────────
            n = len(trades)
            n_years = trades["year"].nunique()
            years_range = f"{trades['year'].min()}-{trades['year'].max()}"

            mean_prob_itm = trades["probability_itm"].mean()
            mean_premium_yield = trades["premium_yield_pct"].mean()
            total_premium_yield = trades["premium_yield_pct"].sum()
            annualized_premium_yield = mean_premium_yield * 12  # monthly → annual

            n_liq = int(trades["is_liquidated"].sum())
            liq_rate = n_liq / n * 100 if n > 0 else 0
            total_liq_depth = trades["liquidation_depth"].sum()
            total_liq_depth_pct = trades["liquidation_depth_pct"].sum()
            avg_liq_depth_pct = trades.loc[trades["is_liquidated"], "liquidation_depth_pct"].mean() if n_liq > 0 else 0

            # ── Borrower costs comparison ─────────────────────────────────
            # Spout: 0% interest, pay only on liquidation
            spout_borrower_cost = total_liq_depth_pct  # total % cost from liquidations

            # AAVE: pay interest every period on borrowed amount
            # Per period interest = borrowed_pct * APR / 12
            # With $100 collateral, $75 borrowed, interest on $75
            aave_per_period = (BORROWED / COLLATERAL) * (AAVE_ETH_BORROW_APR / 12) * 100  # in pct of collateral
            aave_total_cost = aave_per_period * n

            kamino_per_period = (BORROWED / COLLATERAL) * (KAMINO_SOL_BORROW_APR / 12) * 100
            kamino_total_cost = kamino_per_period * n

            # Net benefit: positive = Spout is cheaper for borrower
            net_vs_aave = aave_total_cost - spout_borrower_cost
            net_vs_kamino = kamino_total_cost - spout_borrower_cost

            # ── Lender yield comparison ───────────────────────────────────
            # Lender gets premium yield, but absorbs risk (in this model lender is separate from borrower)
            # For fair comparison: lender net yield = premium yield - any losses passed to lender
            # In this model, lender gets 100% of premiums, borrower absorbs liquidation cost
            lender_annual_yield = annualized_premium_yield

            all_summaries.append({
                "ticker": ticker,
                "strategy": strat_key,
                "label": strat["label"],
                "years_range": years_range,
                "n_years": n_years,
                "n_periods": n,
                "mean_prob_itm_pct": round(mean_prob_itm * 100, 2),
                "mean_monthly_premium_yield_pct": round(mean_premium_yield, 3),
                "annualized_premium_yield_pct": round(annualized_premium_yield, 2),
                "n_liquidations": n_liq,
                "liquidation_rate_pct": round(liq_rate, 2),
                "total_liq_depth_pct": round(total_liq_depth_pct, 2),
                "avg_liq_depth_pct_when_liq": round(avg_liq_depth_pct, 2),
                # Borrower comparison
                "spout_borrower_cost_pct": round(spout_borrower_cost, 2),
                "aave_borrower_cost_pct": round(aave_total_cost, 2),
                "kamino_borrower_cost_pct": round(kamino_total_cost, 2),
                "net_vs_aave_pct": round(net_vs_aave, 2),
                "net_vs_kamino_pct": round(net_vs_kamino, 2),
                "beats_aave": net_vs_aave > 0,
                "beats_kamino": net_vs_kamino > 0,
                # Lender comparison
                "lender_annual_yield_pct": round(lender_annual_yield, 2),
                "aave_supply_apr_pct": round(AAVE_ETH_SUPPLY_APR * 100, 2),
                "kamino_supply_apr_pct": round(KAMINO_SOL_SUPPLY_APR * 100, 2),
                "lender_beats_aave_supply": lender_annual_yield > AAVE_ETH_SUPPLY_APR * 100,
                "lender_beats_kamino_supply": lender_annual_yield > KAMINO_SOL_SUPPLY_APR * 100,
            })

        print(f"  {ticker}: done")

    if not all_summaries:
        print("No data found.")
        return

    # ── Save results ──────────────────────────────────────────────────────
    summary_df = pd.DataFrame(all_summaries)
    summary_path = RESULTS_DIR / "spout_vs_aave_kamino_3_5pct_itm.csv"
    summary_df.to_csv(summary_path, index=False)
    print(f"\nSummary: {summary_path} ({len(summary_df)} rows)")

    # Save all trades
    if all_trades:
        trades_df = pd.concat(all_trades, ignore_index=True)
        trades_path = RESULTS_DIR / "spout_vs_aave_kamino_3_5pct_itm_detailed.csv"
        trades_df.to_csv(trades_path, index=False)
        print(f"Detailed: {trades_path} ({len(trades_df)} rows)")

    # ── Looping comparison ────────────────────────────────────────────────
    print("\n" + "=" * 120)
    print("LOOPING / LEVERAGE COMPARISON")
    print("=" * 120)

    leverage_levels = [1, 2, 3, 4]  # 1x = no loop, 4x = max at 75% LTV
    looping_rows = []

    for _, row in summary_df.iterrows():
        for lev in leverage_levels:
            total_collateral = COLLATERAL * lev
            total_borrowed = total_collateral - COLLATERAL  # net borrowed through looping

            # Spout: 0% interest, but cap applies to total_collateral
            # Liquidation cost scales with leverage (more collateral = more capped)
            spout_liq_cost_scaled = row["total_liq_depth_pct"] * lev
            spout_monthly_interest = 0

            # AAVE: interest on total_borrowed
            aave_monthly_interest = total_borrowed * (AAVE_ETH_BORROW_APR / 12)
            aave_total_interest = aave_monthly_interest * row["n_periods"]

            # Kamino: interest on total_borrowed
            kamino_monthly_interest = total_borrowed * (KAMINO_SOL_BORROW_APR / 12)
            kamino_total_interest = kamino_monthly_interest * row["n_periods"]

            # Net per $100 initial capital
            spout_total_cost = spout_liq_cost_scaled
            aave_total_cost = aave_total_interest
            kamino_total_cost = kamino_total_interest

            # Premium yield also scales with leverage (lender earns on total collateral)
            premium_yield_scaled = row["annualized_premium_yield_pct"] * lev

            looping_rows.append({
                "ticker": row["ticker"],
                "strategy": row["strategy"],
                "leverage": f"{lev}x",
                "total_collateral": total_collateral,
                "total_borrowed": total_borrowed,
                "n_periods": row["n_periods"],
                "spout_total_cost_pct": round(spout_total_cost, 2),
                "aave_total_cost_usd": round(aave_total_cost, 2),
                "kamino_total_cost_usd": round(kamino_total_cost, 2),
                "spout_vs_aave_saving_usd": round(aave_total_cost - spout_total_cost, 2),
                "spout_vs_kamino_saving_usd": round(kamino_total_cost - spout_total_cost, 2),
                "lender_premium_yield_annual_pct": round(premium_yield_scaled, 2),
            })

    looping_df = pd.DataFrame(looping_rows)
    looping_path = RESULTS_DIR / "spout_vs_aave_kamino_looping.csv"
    looping_df.to_csv(looping_path, index=False)
    print(f"Looping: {looping_path} ({len(looping_df)} rows)")

    # ── Print summary tables ──────────────────────────────────────────────
    print("\n" + "=" * 120)
    print("BORROWER PERSPECTIVE: Spout (0% rate + liquidation risk) vs AAVE / Kamino")
    print("=" * 120)
    print(f"AAVE ETH borrow: {AAVE_ETH_BORROW_APR*100:.2f}% | Kamino SOL borrow: {KAMINO_SOL_BORROW_APR*100:.1f}%")
    print(f"LTV: {LTV*100:.0f}% | Collateral: ${COLLATERAL} | Borrowed: ${BORROWED}")
    print()

    for strat_key in STRATEGIES:
        strat_data = summary_df[summary_df["strategy"] == strat_key].copy()
        if len(strat_data) == 0:
            continue
        label = STRATEGIES[strat_key]["label"]
        print(f"\n--- {label} ---")
        print(f"{'Ticker':<8} {'Periods':>7} {'ProbITM':>8} {'LiqRate':>8} {'LiqCost%':>9} "
              f"{'AaveCost%':>10} {'KamCost%':>10} {'vsAave':>8} {'vsKam':>8} "
              f"{'BeatA':>6} {'BeatK':>6} {'LenderAPY':>10}")
        print("-" * 120)

        for _, r in strat_data.sort_values("ticker").iterrows():
            print(f"{r['ticker']:<8} {r['n_periods']:>7} {r['mean_prob_itm_pct']:>7.2f}% "
                  f"{r['liquidation_rate_pct']:>7.2f}% {r['spout_borrower_cost_pct']:>8.2f}% "
                  f"{r['aave_borrower_cost_pct']:>9.2f}% {r['kamino_borrower_cost_pct']:>9.2f}% "
                  f"{r['net_vs_aave_pct']:>+7.2f}% {r['net_vs_kamino_pct']:>+7.2f}% "
                  f"{'YES' if r['beats_aave'] else 'NO':>6} {'YES' if r['beats_kamino'] else 'NO':>6} "
                  f"{r['lender_annual_yield_pct']:>9.2f}%")

        # Averages
        n_beat_aave = strat_data["beats_aave"].sum()
        n_beat_kamino = strat_data["beats_kamino"].sum()
        n_total = len(strat_data)
        avg_liq_rate = strat_data["liquidation_rate_pct"].mean()
        avg_lender_apy = strat_data["lender_annual_yield_pct"].mean()
        median_lender_apy = strat_data["lender_annual_yield_pct"].median()

        print("-" * 120)
        print(f"SUMMARY: {n_beat_aave}/{n_total} beat AAVE | {n_beat_kamino}/{n_total} beat Kamino | "
              f"Avg liq rate: {avg_liq_rate:.2f}% | Avg lender APY: {avg_lender_apy:.2f}% | "
              f"Median lender APY: {median_lender_apy:.2f}%")

    # ── Looping summary for key tickers ───────────────────────────────────
    print("\n" + "=" * 120)
    print("LOOPING COMPARISON (4x leverage, selected tickers)")
    print("=" * 120)

    key_tickers = ["AAPL", "NVDA", "META", "MSFT", "GOOG", "AMZN", "TSLA", "SPY"]
    loop_4x = looping_df[
        (looping_df["leverage"] == "4x")
        & (looping_df["ticker"].isin(key_tickers))
    ].copy()

    if len(loop_4x) > 0:
        print(f"{'Ticker':<8} {'Strat':>6} {'Periods':>7} {'SpoutCost':>10} {'AaveCost':>10} "
              f"{'KamCost':>10} {'SaveVsAave':>11} {'SaveVsKam':>11} {'LenderAPY':>10}")
        print("-" * 100)
        for _, r in loop_4x.sort_values(["ticker", "strategy"]).iterrows():
            print(f"{r['ticker']:<8} {r['strategy']:>6} {r['n_periods']:>7} "
                  f"${r['spout_total_cost_pct']:>8.2f} ${r['aave_total_cost_usd']:>8.2f} "
                  f"${r['kamino_total_cost_usd']:>8.2f} ${r['spout_vs_aave_saving_usd']:>+9.2f} "
                  f"${r['spout_vs_kamino_saving_usd']:>+9.2f} {r['lender_premium_yield_annual_pct']:>9.2f}%")

    print("\nDone.")


if __name__ == "__main__":
    run_analysis()
