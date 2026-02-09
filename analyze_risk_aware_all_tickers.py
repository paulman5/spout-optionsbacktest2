#!/usr/bin/env python3
"""
Risk-aware dynamic rate model across ALL tickers.

For each monthly option period:
  - Compute risk signals: earnings overlap, IV > 0.50, trailing 1M return > 15%
  - If ANY entry date for an expiration is high-risk, flag the whole expiration
  - High-risk months: charge AAVE-equivalent lending rate (no call sold)
  - Normal months: 0% borrow rate + covered call (baseline model)

Compares Spout risk-aware vs baseline vs AAVE vs Kamino at 3%, 4%, 5% ITM.

Output:
  results/risk_aware_all_tickers_summary.csv     (per ticker x strategy)
  results/risk_aware_all_tickers_detailed.csv    (every trade with risk flags)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)

# ── Current market rates ────────────────────────────────────────────────────
AAVE_ETH_BORROW_APR = 0.0263
AAVE_ETH_SUPPLY_APR = 0.0210
KAMINO_SOL_BORROW_APR = 0.069
KAMINO_SOL_SUPPLY_APR = 0.04

LTV = 0.75
COLLATERAL = 100
BORROWED = COLLATERAL * LTV
AAVE_MONTHLY_COST_PCT = (BORROWED / COLLATERAL) * (AAVE_ETH_BORROW_APR / 12) * 100
KAMINO_MONTHLY_COST_PCT = (BORROWED / COLLATERAL) * (KAMINO_SOL_BORROW_APR / 12) * 100

# ── Risk thresholds ─────────────────────────────────────────────────────────
IV_THRESHOLD = 0.50
MOMENTUM_THRESHOLD = 15  # trailing 1M return %

# ── Strategy parameters ─────────────────────────────────────────────────────
STRATEGIES = {
    "3pct": {"prob_max": 0.035, "prob_floor": 0.025, "label": "3% ITM"},
    "4pct": {"prob_max": 0.045, "prob_floor": 0.035, "label": "4% ITM"},
    "5pct": {"prob_max": 0.055, "prob_floor": 0.045, "label": "5% ITM"},
}

DAYS_TO_EXPIRY_RANGE = [30, 31, 32]
DATA_ROOT = Path("python-boilerplate/data")
RESULTS_DIR = Path("results")
EARNINGS_DIR = RESULTS_DIR / "earnings_data"
ALL_YEARS = list(range(2016, 2026))

ALL_TICKERS = sorted([
    d.name for d in DATA_ROOT.iterdir()
    if d.is_dir() and (d / "monthly").exists()
    and not any(x in d.name for x in ["(", " "])
])


def load_earnings_dates(ticker):
    path = EARNINGS_DIR / f"{ticker}_earnings_dates.csv"
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path)
        dates = []
        for d in df["Earnings Date"]:
            try:
                dt = pd.to_datetime(str(d).split(" ")[0])
                dates.append(dt.date())
            except Exception:
                continue
        return sorted(dates)
    except Exception:
        return []


def earnings_in_window(entry_str, expiry_str, earnings_dates):
    if not earnings_dates:
        return False
    entry = pd.to_datetime(entry_str).date()
    expiry = pd.to_datetime(expiry_str).date()
    for ed in earnings_dates:
        if entry <= ed <= expiry:
            return True
    return False


def analyze_ticker(ticker, prob_max, prob_floor):
    data_dir = DATA_ROOT / ticker / "monthly"
    earnings_dates = load_earnings_dates(ticker)

    # Load all raw data for trailing return calculation (include 1 extra year for lookback)
    all_raw = []
    for year in range(min(ALL_YEARS) - 1, max(ALL_YEARS) + 1):
        path = data_dir / f"{year}_options_pessimistic.csv"
        if path.exists():
            try:
                df = pd.read_csv(path)
                df = df[df["option_type"] == "C"].copy()
                if len(df) > 0:
                    all_raw.append(df)
            except Exception:
                continue

    if not all_raw:
        return None

    all_data = pd.concat(all_raw, ignore_index=True)

    if "underlying_spot" not in all_data.columns:
        return None

    # Spot price lookup by date
    spot_by_date = (
        all_data.groupby("date_only")
        .agg(spot=("underlying_spot", "first"))
        .reset_index()
    )
    spot_by_date["date_dt"] = pd.to_datetime(spot_by_date["date_only"])
    spot_by_date = spot_by_date.sort_values("date_dt")

    results = []

    for year in ALL_YEARS:
        path = data_dir / f"{year}_options_pessimistic.csv"
        if not path.exists():
            continue
        try:
            df = pd.read_csv(path)
            df = df[df["option_type"] == "C"].copy()
            if len(df) == 0:
                continue
        except Exception:
            continue

        required_cols = ["probability_itm", "days_to_expiry", "strike", "underlying_spot", "premium"]
        if not all(c in df.columns for c in required_cols):
            continue

        for (exp_date, entry_date), df_exp in df.groupby(["expiration_date", "date_only"]):
            valid = df_exp[
                (df_exp["days_to_expiry"].isin(DAYS_TO_EXPIRY_RANGE))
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
                continue
            call = valid.loc[valid["probability_itm"].idxmax()]

            entry_spot = call["underlying_spot"]
            strike = call["strike"]
            prob_itm = call["probability_itm"]
            premium_yield_pct = call.get("premium_yield_pct", np.nan)
            iv = call.get("implied_volatility", np.nan)

            for col in ["underlying_spot_at_expiry", "underlying_high_at_expiry", "underlying_close_at_expiry"]:
                if col in call.index and pd.notna(call.get(col)):
                    expiry_spot = call[col]
                    break
            else:
                continue

            is_liquidated = expiry_spot > strike
            liq_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if is_liquidated and entry_spot > 0 else 0.0

            # ── Risk signals ────────────────────────────────────────────
            iv_val = iv if pd.notna(iv) and iv > 0 else np.nan

            # Trailing 1M return
            entry_dt = pd.to_datetime(entry_date)
            target_dt = entry_dt - pd.Timedelta(days=30)
            prior = spot_by_date[spot_by_date["date_dt"] <= target_dt]
            if len(prior) > 0:
                prior_spot = prior.iloc[-1]["spot"]
                trailing_return_pct = ((entry_spot - prior_spot) / prior_spot) * 100
            else:
                trailing_return_pct = np.nan

            has_earnings = earnings_in_window(entry_date, exp_date, earnings_dates)

            risk_earnings = has_earnings
            risk_momentum = trailing_return_pct > MOMENTUM_THRESHOLD if pd.notna(trailing_return_pct) else False
            risk_iv = iv_val > IV_THRESHOLD if pd.notna(iv_val) else False
            high_risk = risk_earnings or risk_momentum or risk_iv

            results.append({
                "year": year,
                "entry_date": entry_date,
                "expiration_date": exp_date,
                "entry_spot": entry_spot,
                "strike": strike,
                "expiry_spot": expiry_spot,
                "probability_itm": prob_itm,
                "premium_yield_pct": premium_yield_pct,
                "is_liquidated": is_liquidated,
                "liquidation_depth_pct": liq_depth_pct,
                "implied_volatility": iv_val if pd.notna(iv_val) else np.nan,
                "trailing_1m_return_pct": trailing_return_pct if pd.notna(trailing_return_pct) else np.nan,
                "earnings_in_window": has_earnings,
                "risk_earnings": risk_earnings,
                "risk_momentum": risk_momentum,
                "risk_high_iv": risk_iv,
                "high_risk": high_risk,
            })

    if not results:
        return None

    result_df = pd.DataFrame(results)

    # ── Propagate high_risk per expiration ───────────────────────────────
    exp_risk = result_df.groupby("expiration_date")["high_risk"].transform("max").astype(bool)
    result_df["high_risk"] = exp_risk

    # ── Calculate dynamic columns ───────────────────────────────────────
    result_df["dynamic_mode"] = result_df["high_risk"].map({True: "LENDING_RATE", False: "CALL_OPTION"})
    result_df["dynamic_borrower_cost_pct"] = result_df.apply(
        lambda r: AAVE_MONTHLY_COST_PCT if r["high_risk"] else r["liquidation_depth_pct"], axis=1)
    result_df["dynamic_lender_yield_pct"] = result_df.apply(
        lambda r: AAVE_MONTHLY_COST_PCT if r["high_risk"] else (r["premium_yield_pct"] if pd.notna(r["premium_yield_pct"]) else 0), axis=1)
    result_df["dynamic_is_liquidated"] = result_df.apply(
        lambda r: False if r["high_risk"] else r["is_liquidated"], axis=1)

    result_df["aave_borrower_cost_pct"] = AAVE_MONTHLY_COST_PCT
    result_df["kamino_borrower_cost_pct"] = KAMINO_MONTHLY_COST_PCT

    return result_df


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    all_trades = []
    all_summaries = []

    print(f"Tickers: {len(ALL_TICKERS)}")
    print(f"Strategies: {list(STRATEGIES.keys())}")
    print(f"Risk thresholds: IV > {IV_THRESHOLD}, Momentum > {MOMENTUM_THRESHOLD}%, + Earnings")
    print()

    for ticker in ALL_TICKERS:
        for strat_key, strat in STRATEGIES.items():
            trades = analyze_ticker(ticker, strat["prob_max"], strat["prob_floor"])
            if trades is None or len(trades) == 0:
                continue

            trades["ticker"] = ticker
            trades["strategy"] = strat_key
            all_trades.append(trades)

            # ── Per-ticker summary ──────────────────────────────────────
            n = len(trades)
            n_liq_base = int(trades["is_liquidated"].sum())
            n_liq_dyn = int(trades["dynamic_is_liquidated"].sum())
            n_high_risk = int(trades["high_risk"].sum())

            base_borrower_cost = trades["liquidation_depth_pct"].sum()
            dyn_borrower_cost = trades["dynamic_borrower_cost_pct"].sum()
            aave_cost = trades["aave_borrower_cost_pct"].sum()
            kamino_cost = trades["kamino_borrower_cost_pct"].sum()

            base_lender_yield = trades["premium_yield_pct"].sum()
            dyn_lender_yield = trades["dynamic_lender_yield_pct"].sum()

            mean_premium = trades["premium_yield_pct"].mean()

            all_summaries.append({
                "ticker": ticker,
                "strategy": strat_key,
                "label": strat["label"],
                "n_periods": n,
                "n_high_risk": n_high_risk,
                "high_risk_pct": round(n_high_risk / n * 100, 1),
                # Baseline
                "base_n_liquidations": n_liq_base,
                "base_liq_rate_pct": round(n_liq_base / n * 100, 2),
                "base_borrower_cost_pct": round(base_borrower_cost, 2),
                "base_lender_yield_pct": round(base_lender_yield, 2),
                "base_lender_annual_yield_pct": round(mean_premium * 12, 2),
                # Risk-aware
                "dyn_n_liquidations": n_liq_dyn,
                "dyn_liq_rate_pct": round(n_liq_dyn / n * 100, 2),
                "dyn_borrower_cost_pct": round(dyn_borrower_cost, 2),
                "dyn_lender_yield_pct": round(dyn_lender_yield, 2),
                # Benchmarks
                "aave_borrower_cost_pct": round(aave_cost, 2),
                "kamino_borrower_cost_pct": round(kamino_cost, 2),
                # Comparisons
                "base_vs_aave_pct": round(aave_cost - base_borrower_cost, 2),
                "dyn_vs_aave_pct": round(aave_cost - dyn_borrower_cost, 2),
                "base_vs_kamino_pct": round(kamino_cost - base_borrower_cost, 2),
                "dyn_vs_kamino_pct": round(kamino_cost - dyn_borrower_cost, 2),
                "base_beats_aave": (aave_cost - base_borrower_cost) > 0,
                "dyn_beats_aave": (aave_cost - dyn_borrower_cost) > 0,
                "base_beats_kamino": (kamino_cost - base_borrower_cost) > 0,
                "dyn_beats_kamino": (kamino_cost - dyn_borrower_cost) > 0,
            })

        print(f"  {ticker}: done")

    if not all_summaries:
        print("No data found.")
        return

    summary_df = pd.DataFrame(all_summaries)
    summary_df.to_csv(RESULTS_DIR / "risk_aware_all_tickers_summary.csv", index=False)

    if all_trades:
        trades_df = pd.concat(all_trades, ignore_index=True)
        trades_df.to_csv(RESULTS_DIR / "risk_aware_all_tickers_detailed.csv", index=False)
        print(f"\nDetailed: {len(trades_df)} trades saved")

    print(f"Summary: {len(summary_df)} ticker-strategy combos saved")
    print()

    # ── Print results ───────────────────────────────────────────────────────
    for strat_key in STRATEGIES:
        strat_data = summary_df[summary_df["strategy"] == strat_key].copy()
        if len(strat_data) == 0:
            continue
        label = STRATEGIES[strat_key]["label"]

        n_total = len(strat_data)
        base_beat_aave = int(strat_data["base_beats_aave"].sum())
        dyn_beat_aave = int(strat_data["dyn_beats_aave"].sum())
        base_beat_kamino = int(strat_data["base_beats_kamino"].sum())
        dyn_beat_kamino = int(strat_data["dyn_beats_kamino"].sum())

        print("=" * 130)
        print(f"  {label}  |  Tickers: {n_total}")
        print("=" * 130)
        print(f"{'Ticker':<8} {'N':>5} {'Risk%':>6} "
              f"{'BaseLiq':>8} {'BaseCost%':>10} {'DynLiq':>7} {'DynCost%':>9} "
              f"{'AAVE%':>8} {'Kam%':>8} "
              f"{'B>AAVE':>7} {'D>AAVE':>7} {'B>Kam':>6} {'D>Kam':>6}")
        print("-" * 130)

        for _, r in strat_data.sort_values("ticker").iterrows():
            print(f"{r['ticker']:<8} {r['n_periods']:>5} {r['high_risk_pct']:>5.1f}% "
                  f"{r['base_n_liquidations']:>8} {r['base_borrower_cost_pct']:>9.2f}% "
                  f"{r['dyn_n_liquidations']:>7} {r['dyn_borrower_cost_pct']:>8.2f}% "
                  f"{r['aave_borrower_cost_pct']:>7.2f}% {r['kamino_borrower_cost_pct']:>7.2f}% "
                  f"{'YES' if r['base_beats_aave'] else 'NO':>7} "
                  f"{'YES' if r['dyn_beats_aave'] else 'NO':>7} "
                  f"{'YES' if r['base_beats_kamino'] else 'NO':>6} "
                  f"{'YES' if r['dyn_beats_kamino'] else 'NO':>6}")

        print("-" * 130)
        print(f"BEAT AAVE:  Baseline {base_beat_aave}/{n_total} ({base_beat_aave/n_total*100:.0f}%)  |  "
              f"Risk-Aware {dyn_beat_aave}/{n_total} ({dyn_beat_aave/n_total*100:.0f}%)")
        print(f"BEAT KAMINO: Baseline {base_beat_kamino}/{n_total} ({base_beat_kamino/n_total*100:.0f}%)  |  "
              f"Risk-Aware {dyn_beat_kamino}/{n_total} ({dyn_beat_kamino/n_total*100:.0f}%)")

        # Lender yield
        avg_base_lender = strat_data["base_lender_annual_yield_pct"].mean()
        median_base_lender = strat_data["base_lender_annual_yield_pct"].median()
        print(f"LENDER:  Avg annual yield: {avg_base_lender:.2f}%  |  Median: {median_base_lender:.2f}%  |  "
              f"AAVE supply: {AAVE_ETH_SUPPLY_APR*100:.2f}%  |  Kamino supply: {KAMINO_SOL_SUPPLY_APR*100:.1f}%")
        print()

    # ── Grand summary ───────────────────────────────────────────────────────
    print("=" * 130)
    print("GRAND SUMMARY: RISK-AWARE IMPROVEMENT")
    print("=" * 130)
    print(f"{'Strategy':<10} {'Tickers':>8} "
          f"{'Base>AAVE':>10} {'Dyn>AAVE':>10} {'Improve':>8} "
          f"{'Base>Kam':>9} {'Dyn>Kam':>9} {'Improve':>8}")
    print("-" * 80)

    for strat_key in STRATEGIES:
        sd = summary_df[summary_df["strategy"] == strat_key]
        n = len(sd)
        ba = int(sd["base_beats_aave"].sum())
        da = int(sd["dyn_beats_aave"].sum())
        bk = int(sd["base_beats_kamino"].sum())
        dk = int(sd["dyn_beats_kamino"].sum())
        print(f"{STRATEGIES[strat_key]['label']:<10} {n:>8} "
              f"{ba:>10} {da:>10} {da-ba:>+8} "
              f"{bk:>9} {dk:>9} {dk-bk:>+8}")

    print("\nDone.")


if __name__ == "__main__":
    main()
