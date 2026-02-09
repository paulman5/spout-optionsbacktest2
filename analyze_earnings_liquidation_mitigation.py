#!/usr/bin/env python3
"""
Analyze whether liquidation events correlate with earnings dates,
and model two mitigation strategies:

1. EARNINGS SKIP: Skip selling calls when earnings fall within the option window
2. CALL SPREAD:   Buy a protective call at a higher strike to cap max loss

Output:
  results/earnings_liquidation_analysis.csv       (per-liquidation event detail)
  results/mitigation_impact_summary.csv           (impact of each mitigation)
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
import sys

sys.stdout.reconfigure(line_buffering=True)

RESULTS_DIR = Path("results")
EARNINGS_DIR = RESULTS_DIR / "earnings_data"
DATA_ROOT = Path("python-boilerplate/data")

# Current rates
AAVE_ETH_BORROW_APR = 0.0263
KAMINO_SOL_BORROW_APR = 0.069
LTV = 0.75
COLLATERAL = 100
BORROWED = COLLATERAL * LTV

DAYS_TO_EXPIRY_RANGE = [30, 31, 32]
ALL_YEARS = list(range(2016, 2026))

STRATEGIES = {
    "3pct": {"prob_max": 0.035, "prob_floor": 0.025, "label": "3% ITM"},
    "4pct": {"prob_max": 0.045, "prob_floor": 0.035, "label": "4% ITM"},
    "5pct": {"prob_max": 0.055, "prob_floor": 0.045, "label": "5% ITM"},
}


def load_earnings_dates(ticker):
    """Load earnings dates for a ticker, return set of date strings."""
    path = EARNINGS_DIR / f"{ticker}_earnings_dates.csv"
    if not path.exists():
        return set()
    try:
        df = pd.read_csv(path)
        dates = set()
        for d in df["Earnings Date"]:
            try:
                dt = pd.to_datetime(str(d).split(" ")[0])
                dates.add(dt.date())
            except Exception:
                continue
        return dates
    except Exception:
        return set()


def earnings_in_window(entry_date_str, expiry_date_str, earnings_dates):
    """Check if any earnings date falls within [entry_date, expiry_date]."""
    try:
        entry = pd.to_datetime(entry_date_str).date()
        expiry = pd.to_datetime(expiry_date_str).date()
        for ed in earnings_dates:
            if entry <= ed <= expiry:
                return True, ed
        return False, None
    except Exception:
        return False, None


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


def find_protective_call(df_exp, sold_strike, entry_spot):
    """
    Find a further OTM call to buy as protection (cap the max loss).
    Target: strike ~10% above the sold strike, within the same expiry.
    Returns (protective_strike, protective_premium) or (None, None).
    """
    if "probability_itm" not in df_exp.columns:
        return None, None

    target_strike = sold_strike * 1.10  # 10% above sold strike
    valid = df_exp[
        (df_exp["option_type"] == "C")
        & (df_exp["days_to_expiry"].isin(DAYS_TO_EXPIRY_RANGE))
        & (df_exp["strike"] > sold_strike)
        & (df_exp["premium"].notna())
        & (df_exp["premium"] > 0)
        & (df_exp["underlying_spot"].notna())
    ]
    if len(valid) == 0:
        return None, None

    # Find closest to target
    valid = valid.copy()
    valid["dist"] = abs(valid["strike"] - target_strike)
    best = valid.loc[valid["dist"].idxmin()]
    return best["strike"], best["premium"]


def analyze_file(file_path, year, prob_max, prob_floor, earnings_dates, with_protection=True):
    """Analyze one year file with earnings overlap and protection cost."""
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

        for col in ["underlying_spot_at_expiry", "underlying_high_at_expiry", "underlying_close_at_expiry"]:
            if col in call.index and pd.notna(call.get(col)):
                expiry_spot = call[col]
                break
        else:
            continue

        is_liquidated = expiry_spot > strike
        liq_depth = float(expiry_spot - strike) if is_liquidated else 0.0
        liq_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if is_liquidated and entry_spot > 0 else 0.0

        # Check earnings overlap
        has_earnings, earnings_date = earnings_in_window(entry_date, exp_date, earnings_dates)

        # Find protective call cost
        prot_strike, prot_premium = None, None
        if with_protection:
            prot_strike, prot_premium = find_protective_call(df_exp, strike, entry_spot)

        # Calculate spread-protected liquidation
        if prot_strike is not None and prot_premium is not None:
            # With call spread: max loss = prot_strike - sold_strike
            if is_liquidated and expiry_spot > prot_strike:
                # Protection kicks in: loss capped at spread width
                protected_liq_depth = prot_strike - strike
            else:
                protected_liq_depth = liq_depth
            protected_liq_depth_pct = (protected_liq_depth / entry_spot) * 100 if entry_spot > 0 else 0
            protection_cost_pct = (prot_premium / entry_spot) * 100 if entry_spot > 0 else 0
            net_premium_yield_with_protection = premium_yield_pct - protection_cost_pct if pd.notna(premium_yield_pct) else np.nan
        else:
            protected_liq_depth = liq_depth
            protected_liq_depth_pct = liq_depth_pct
            protection_cost_pct = 0
            net_premium_yield_with_protection = premium_yield_pct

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
            "has_earnings": has_earnings,
            "earnings_date": str(earnings_date) if earnings_date else "",
            # Protection columns
            "protective_strike": prot_strike,
            "protective_premium": prot_premium,
            "protection_cost_pct": round(protection_cost_pct, 4),
            "protected_liq_depth": protected_liq_depth,
            "protected_liq_depth_pct": round(protected_liq_depth_pct, 4),
            "net_premium_yield_with_protection": round(net_premium_yield_with_protection, 4) if pd.notna(net_premium_yield_with_protection) else np.nan,
        })

    return pd.DataFrame(results) if results else None


def run_analysis():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # Get tickers that have both earnings data and options data
    earnings_tickers = set()
    for f in EARNINGS_DIR.glob("*_earnings_dates.csv"):
        t = f.stem.replace("_earnings_dates", "")
        if (DATA_ROOT / t / "monthly").exists():
            earnings_tickers.add(t)

    tickers = sorted(earnings_tickers)
    print(f"Tickers with both earnings + options data: {len(tickers)}")
    print(f"Tickers: {tickers}")
    print()

    all_events = []
    all_summaries = []

    for ticker in tickers:
        earnings_dates = load_earnings_dates(ticker)
        data_dir = DATA_ROOT / ticker / "monthly"

        for strat_key, strat in STRATEGIES.items():
            dfs = []
            for year in ALL_YEARS:
                path = data_dir / f"{year}_options_pessimistic.csv"
                if not path.exists():
                    continue
                df = analyze_file(path, year, strat["prob_max"], strat["prob_floor"], earnings_dates)
                if df is not None and len(df) > 0:
                    dfs.append(df)

            if not dfs:
                continue

            trades = pd.concat(dfs, ignore_index=True)
            trades["ticker"] = ticker
            trades["strategy"] = strat_key
            all_events.append(trades)

            # ── Compute summaries for 3 scenarios ─────────────────────────
            n = len(trades)
            liq_mask = trades["is_liquidated"]
            earn_mask = trades["has_earnings"]

            # A) BASELINE: no mitigation
            n_liq = int(liq_mask.sum())
            total_liq_pct = trades["liquidation_depth_pct"].sum()
            total_premium_yield = trades["premium_yield_pct"].sum()
            mean_premium = trades["premium_yield_pct"].mean()

            # B) EARNINGS SKIP: skip periods with earnings
            trades_no_earnings = trades[~earn_mask]
            n_no_earn = len(trades_no_earnings)
            n_liq_no_earn = int(trades_no_earnings["is_liquidated"].sum())
            total_liq_pct_no_earn = trades_no_earnings["liquidation_depth_pct"].sum()
            total_premium_no_earn = trades_no_earnings["premium_yield_pct"].sum()
            # How many liqs were during earnings?
            n_liq_during_earnings = int((liq_mask & earn_mask).sum())
            liq_during_earnings_depth_pct = trades.loc[liq_mask & earn_mask, "liquidation_depth_pct"].sum()

            # C) CALL SPREAD PROTECTION: buy protective call every period
            total_protection_cost_pct = trades["protection_cost_pct"].sum()
            total_protected_liq_pct = trades["protected_liq_depth_pct"].sum()
            net_premium_with_prot = trades["net_premium_yield_with_protection"].sum()

            # D) EARNINGS SKIP + SPREAD on non-earnings (combined)
            trades_no_earn_prot = trades_no_earnings.copy()
            total_liq_pct_combined = trades_no_earn_prot["protected_liq_depth_pct"].sum()
            total_prot_cost_combined = trades_no_earn_prot["protection_cost_pct"].sum()
            net_premium_combined = trades_no_earn_prot["net_premium_yield_with_protection"].sum()

            # Costs comparison
            aave_per_period = (BORROWED / COLLATERAL) * (AAVE_ETH_BORROW_APR / 12) * 100
            kamino_per_period = (BORROWED / COLLATERAL) * (KAMINO_SOL_BORROW_APR / 12) * 100

            all_summaries.append({
                "ticker": ticker,
                "strategy": strat_key,
                "label": strat["label"],
                "n_periods": n,
                # ─── BASELINE ───
                "base_n_liq": n_liq,
                "base_liq_rate_pct": round(n_liq / n * 100, 2) if n > 0 else 0,
                "base_total_liq_pct": round(total_liq_pct, 2),
                "base_total_premium_pct": round(total_premium_yield, 2),
                "base_net_vs_aave": round(aave_per_period * n - total_liq_pct, 2),
                "base_net_vs_kamino": round(kamino_per_period * n - total_liq_pct, 2),
                # ─── EARNINGS DIAGNOSIS ───
                "n_periods_with_earnings": int(earn_mask.sum()),
                "n_liq_during_earnings": n_liq_during_earnings,
                "pct_liq_from_earnings": round(n_liq_during_earnings / n_liq * 100, 1) if n_liq > 0 else 0,
                "liq_depth_from_earnings_pct": round(liq_during_earnings_depth_pct, 2),
                "pct_liq_depth_from_earnings": round(liq_during_earnings_depth_pct / total_liq_pct * 100, 1) if total_liq_pct > 0 else 0,
                # ─── STRATEGY 1: EARNINGS SKIP ───
                "skip_n_periods": n_no_earn,
                "skip_n_liq": n_liq_no_earn,
                "skip_liq_rate_pct": round(n_liq_no_earn / n_no_earn * 100, 2) if n_no_earn > 0 else 0,
                "skip_total_liq_pct": round(total_liq_pct_no_earn, 2),
                "skip_total_premium_pct": round(total_premium_no_earn, 2),
                "skip_net_vs_aave": round(aave_per_period * n_no_earn - total_liq_pct_no_earn, 2),
                "skip_net_vs_kamino": round(kamino_per_period * n_no_earn - total_liq_pct_no_earn, 2),
                # ─── STRATEGY 2: CALL SPREAD ───
                "spread_total_protection_cost_pct": round(total_protection_cost_pct, 2),
                "spread_total_liq_pct": round(total_protected_liq_pct, 2),
                "spread_net_premium_pct": round(net_premium_with_prot, 2),
                "spread_borrower_cost_pct": round(total_protected_liq_pct, 2),
                "spread_net_vs_aave": round(aave_per_period * n - total_protected_liq_pct, 2),
                "spread_net_vs_kamino": round(kamino_per_period * n - total_protected_liq_pct, 2),
                # ─── STRATEGY 3: SKIP EARNINGS + SPREAD ───
                "combined_n_periods": n_no_earn,
                "combined_total_liq_pct": round(total_liq_pct_combined, 2),
                "combined_protection_cost_pct": round(total_prot_cost_combined, 2),
                "combined_net_premium_pct": round(net_premium_combined, 2),
                "combined_net_vs_aave": round(aave_per_period * n_no_earn - total_liq_pct_combined, 2),
                "combined_net_vs_kamino": round(kamino_per_period * n_no_earn - total_liq_pct_combined, 2),
            })

        print(f"  {ticker}: done")

    # ── Save results ──────────────────────────────────────────────────────
    if all_events:
        events_df = pd.concat(all_events, ignore_index=True)
        events_path = RESULTS_DIR / "earnings_liquidation_analysis.csv"
        events_df.to_csv(events_path, index=False)
        print(f"\nDetailed events: {events_path} ({len(events_df)} rows)")

    summary_df = pd.DataFrame(all_summaries)
    summary_path = RESULTS_DIR / "mitigation_impact_summary.csv"
    summary_df.to_csv(summary_path, index=False)
    print(f"Mitigation summary: {summary_path} ({len(summary_df)} rows)")

    # ── Print results ─────────────────────────────────────────────────────
    print("\n" + "=" * 140)
    print("EARNINGS vs LIQUIDATION DIAGNOSIS")
    print("=" * 140)

    for strat_key in STRATEGIES:
        strat_data = summary_df[summary_df["strategy"] == strat_key]
        if len(strat_data) == 0:
            continue
        label = STRATEGIES[strat_key]["label"]
        print(f"\n--- {label} ---")
        print(f"{'Ticker':<8} {'Periods':>7} {'Liqs':>5} {'EarnLiqs':>9} {'%LiqFromEarn':>13} "
              f"{'%DepthFromEarn':>15} {'EarnPeriods':>12}")
        print("-" * 80)
        for _, r in strat_data.sort_values("ticker").iterrows():
            print(f"{r['ticker']:<8} {r['n_periods']:>7} {r['base_n_liq']:>5} "
                  f"{r['n_liq_during_earnings']:>9} {r['pct_liq_from_earnings']:>12.1f}% "
                  f"{r['pct_liq_depth_from_earnings']:>14.1f}% {r['n_periods_with_earnings']:>12}")

        total_liq = strat_data["base_n_liq"].sum()
        total_earn_liq = strat_data["n_liq_during_earnings"].sum()
        total_depth = strat_data["base_total_liq_pct"].sum()
        total_earn_depth = strat_data["liq_depth_from_earnings_pct"].sum()
        print("-" * 80)
        print(f"{'TOTAL':<8} {'':>7} {total_liq:>5} {total_earn_liq:>9} "
              f"{total_earn_liq/total_liq*100 if total_liq > 0 else 0:>12.1f}% "
              f"{total_earn_depth/total_depth*100 if total_depth > 0 else 0:>14.1f}%")

    print("\n" + "=" * 140)
    print("MITIGATION IMPACT: Borrower Net Benefit vs AAVE (positive = Spout cheaper)")
    print("=" * 140)

    for strat_key in STRATEGIES:
        strat_data = summary_df[summary_df["strategy"] == strat_key]
        if len(strat_data) == 0:
            continue
        label = STRATEGIES[strat_key]["label"]
        print(f"\n--- {label} ---")
        print(f"{'Ticker':<8} {'Baseline':>10} {'SkipEarn':>10} {'Spread':>10} {'Skip+Spread':>12} "
              f"{'BestStrat':>12}")
        print("-" * 70)
        for _, r in strat_data.sort_values("ticker").iterrows():
            vals = {
                "Baseline": r["base_net_vs_aave"],
                "SkipEarn": r["skip_net_vs_aave"],
                "Spread": r["spread_net_vs_aave"],
                "Skip+Spread": r["combined_net_vs_aave"],
            }
            best = max(vals, key=vals.get)
            print(f"{r['ticker']:<8} {r['base_net_vs_aave']:>+9.2f}% {r['skip_net_vs_aave']:>+9.2f}% "
                  f"{r['spread_net_vs_aave']:>+9.2f}% {r['combined_net_vs_aave']:>+11.2f}% "
                  f"{best:>12}")

        # Count how many beat aave under each strategy
        n = len(strat_data)
        beat_base = (strat_data["base_net_vs_aave"] > 0).sum()
        beat_skip = (strat_data["skip_net_vs_aave"] > 0).sum()
        beat_spread = (strat_data["spread_net_vs_aave"] > 0).sum()
        beat_combined = (strat_data["combined_net_vs_aave"] > 0).sum()
        print("-" * 70)
        print(f"Beat AAVE: Baseline {beat_base}/{n} | SkipEarn {beat_skip}/{n} | "
              f"Spread {beat_spread}/{n} | Skip+Spread {beat_combined}/{n}")

    # ── Lender yield impact ───────────────────────────────────────────────
    print("\n" + "=" * 140)
    print("LENDER YIELD IMPACT (annualized)")
    print("=" * 140)

    for strat_key in STRATEGIES:
        strat_data = summary_df[summary_df["strategy"] == strat_key]
        if len(strat_data) == 0:
            continue
        label = STRATEGIES[strat_key]["label"]
        print(f"\n--- {label} ---")
        print(f"{'Ticker':<8} {'BasePrem':>10} {'SkipPrem':>10} {'SpreadNet':>10} "
              f"{'Skip+Spread':>12} {'AaveSupply':>11}")
        print("-" * 70)
        for _, r in strat_data.sort_values("ticker").iterrows():
            base_annual = r["base_total_premium_pct"] / (r["n_periods"] / 12) if r["n_periods"] > 0 else 0
            skip_annual = r["skip_total_premium_pct"] / (r["skip_n_periods"] / 12) if r["skip_n_periods"] > 0 else 0
            spread_annual = r["spread_net_premium_pct"] / (r["n_periods"] / 12) if r["n_periods"] > 0 else 0
            combined_annual = r["combined_net_premium_pct"] / (r["combined_n_periods"] / 12) if r["combined_n_periods"] > 0 else 0
            print(f"{r['ticker']:<8} {base_annual:>9.2f}% {skip_annual:>9.2f}% "
                  f"{spread_annual:>9.2f}% {combined_annual:>11.2f}% {'2.10%':>11}")

    print("\nDone.")


if __name__ == "__main__":
    run_analysis()
