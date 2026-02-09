#!/usr/bin/env python3
"""
Run 8% max ITM baseline (probability_itm in [3%, 8%], yield per year) for multiple stocks.
Or 0.08% max ITM for Magnificent 7: use --008pct (outputs *_monthly_008pct_itm_*.csv).
Days to expiry: 30, 31, 32 only.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

# 8% max, 3% floor (default)
PROB_ITM_MAX = 0.08
PROB_ITM_FLOOR = 0.03

# 0.08% max for Magnificent 7 (--008pct): max 0.0008, floor 0
PROB_ITM_MAX_008PCT = 0.0008   # 0.08%
PROB_ITM_FLOOR_008PCT = 0.0

DAYS_TO_EXPIRY_RANGE = [30, 31, 32]
DATA_ROOT = Path("python-boilerplate/data")
RESULTS_DIR = Path("results")

# Only include the last 3 years
YEARS_TO_INCLUDE = [2023, 2024, 2025]

# Default tickers (6 stocks)
DEFAULT_TICKERS = ["AAPL", "AMZN", "MSFT", "META", "GOOG", "NVDA"]

# Magnificent 7 (for 0.08% max ITM baseline)
MAGNIFICENT_7 = ["AAPL", "AMZN", "GOOG", "META", "MSFT", "NVDA", "TSLA"]


def find_max_or_max_lower_call(df_exp, prob_max, prob_floor, days_range=(30, 31, 32)):
    """Pick OTM call (strike > spot) with probability_itm in [prob_floor, prob_max]; take highest in range."""
    if "probability_itm" not in df_exp.columns or "days_to_expiry" not in df_exp.columns:
        return None
    valid = df_exp[
        (df_exp["option_type"] == "C")
        & (df_exp["days_to_expiry"].isin(days_range))
        & (df_exp["probability_itm"].notna())
        & (df_exp["probability_itm"] >= prob_floor)
        & (df_exp["probability_itm"] <= prob_max)
        & (df_exp["strike"] > df_exp["underlying_spot"])  # OTM only: 8% max prob ITM => strike > spot
        & (df_exp["premium"].notna())
        & (df_exp["premium"] > 0)
        & (df_exp["underlying_spot"].notna())
        & (df_exp["underlying_spot"] > 0)
    ].copy()
    if len(valid) == 0:
        return None
    best_idx = valid["probability_itm"].idxmax()
    return valid.loc[best_idx]


def analyze_ticker_file(file_path, year, prob_max, prob_floor):
    """Build one row per (entry_date, expiration_date) with chosen call."""
    try:
        df = pd.read_csv(file_path)
        df = df[df["option_type"] == "C"].copy()
        if len(df) == 0:
            return None
        results = []
        for (exp_date, entry_date), df_exp in df.groupby(["expiration_date", "date_only"]):
            call = find_max_or_max_lower_call(df_exp, prob_max, prob_floor, days_range=DAYS_TO_EXPIRY_RANGE)
            if call is None:
                continue
            entry_spot = call["underlying_spot"]
            strike = call["strike"]
            prob_itm = call["probability_itm"]
            premium = call.get("premium", call.get("mid_price", np.nan))
            premium_yield_pct = call.get("premium_yield_pct", np.nan)
            days_to_expiry = call["days_to_expiry"]
            if "underlying_spot_at_expiry" in call.index and pd.notna(call.get("underlying_spot_at_expiry")):
                expiry_spot = call["underlying_spot_at_expiry"]
            elif "underlying_high_at_expiry" in call.index and pd.notna(call.get("underlying_high_at_expiry")):
                expiry_spot = call["underlying_high_at_expiry"]
            elif "underlying_close_at_expiry" in call.index and pd.notna(call.get("underlying_close_at_expiry")):
                expiry_spot = call["underlying_close_at_expiry"]
            else:
                continue
            is_liquidated = expiry_spot > strike
            if is_liquidated:
                liquidation_depth = float(expiry_spot - strike)
                liquidation_depth_pct = ((expiry_spot - strike) / entry_spot) * 100 if entry_spot > 0 else 0.0
            else:
                liquidation_depth = 0.0
                liquidation_depth_pct = 0.0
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
                "liquidation_depth": liquidation_depth,
                "liquidation_depth_pct": liquidation_depth_pct,
            })
        if results:
            return pd.DataFrame(results)
        return None
    except Exception as e:
        print(f"    Error {file_path.name}: {e}")
        return None


def run_ticker(ticker: str, prob_max: float, prob_floor: float, suffix: str) -> bool:
    """Run baseline + yearly summary for one ticker. Returns True if any data written."""
    data_dir = DATA_ROOT / ticker / "monthly"
    if not data_dir.exists():
        print(f"  {ticker}: no monthly/ folder, skip")
        return False
    option_files = sorted(data_dir.glob("*_options_pessimistic.csv"))
    if not option_files:
        print(f"  {ticker}: no options files, skip")
        return False
    years = []
    for f in option_files:
        try:
            y = int(f.stem.split("_")[0])
            years.append(y)
        except ValueError:
            continue
    years = sorted(set(years))
    years = [y for y in years if y in YEARS_TO_INCLUDE]
    if not years:
        print(f"  {ticker}: no data for {YEARS_TO_INCLUDE}, skip")
        return False

    all_dfs = []
    for year in years:
        path = data_dir / f"{year}_options_pessimistic.csv"
        if not path.exists():
            continue
        df = analyze_ticker_file(path, year, prob_max, prob_floor)
        if df is not None and len(df) > 0:
            all_dfs.append(df)

    if not all_dfs:
        print(f"  {ticker}: no rows after analysis, skip")
        return False

    final = pd.concat(all_dfs, ignore_index=True)
    final["avg_yearly_yield_pct"] = final.groupby("year")["premium_yield_pct"].transform("mean").round(3)
    final["total_yield_pct_per_year"] = final.groupby("year")["premium_yield_pct"].transform("sum").round(3)

    out_cols = [
        "year", "entry_date", "expiration_date", "days_to_expiry", "entry_spot", "strike",
        "expiry_spot", "probability_itm", "premium", "premium_yield_pct", "avg_yearly_yield_pct",
        "total_yield_pct_per_year", "is_liquidated", "liquidation_depth", "liquidation_depth_pct",
    ]
    ticker_lower = ticker.split(" ")[0].split("(")[0].strip().lower()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    baseline_path = RESULTS_DIR / f"{ticker_lower}_monthly_{suffix}_itm_baseline.csv"
    final[out_cols].to_csv(baseline_path, index=False)

    yearly = final.groupby("year").agg(
        cycles=("premium_yield_pct", "count"),
        avg_yield_pct=("premium_yield_pct", "mean"),
        total_yield_pct=("premium_yield_pct", "sum"),
        liquidations=("is_liquidated", "sum"),
        liq_depth_pct=("liquidation_depth_pct", "sum"),
    ).reset_index()
    yearly["avg_yield_pct"] = yearly["avg_yield_pct"].round(3)
    yearly["total_yield_pct"] = yearly["total_yield_pct"].round(3)
    yearly["liq_depth_pct"] = yearly["liq_depth_pct"].round(2)
    yearly["net_yield_pct"] = (yearly["total_yield_pct"] - yearly["liq_depth_pct"]).round(3)
    summary_path = RESULTS_DIR / f"{ticker_lower}_monthly_{suffix}_itm_yearly_summary.csv"
    yearly.to_csv(summary_path, index=False)

    prob_min = final["probability_itm"].min()
    prob_max_val = final["probability_itm"].max()
    print(f"  {ticker}: {len(final)} rows -> {baseline_path.name}, {summary_path.name} (prob_itm {prob_min:.4f}-{prob_max_val:.4f})")
    return True


def main():
    args = [a for a in sys.argv[1:] if a.strip()]
    use_008pct = any(a in ("--008pct", "008pct") for a in args)
    if use_008pct:
        args = [a for a in args if a not in ("--008pct", "008pct")]
    if use_008pct:
        tickers = MAGNIFICENT_7
        prob_max = PROB_ITM_MAX_008PCT
        prob_floor = PROB_ITM_FLOOR_008PCT
        suffix = "008pct"
        print(f"0.08% max ITM baseline (Magnificent 7), prob <= 0.0008. Tickers: {tickers}")
    else:
        tickers = [t.upper() for t in args] if args else DEFAULT_TICKERS
        prob_max = PROB_ITM_MAX
        prob_floor = PROB_ITM_FLOOR
        suffix = "6pct"
        print(f"8% max ITM baseline (prob in [3%, 8%]), yield per year. Tickers: {tickers}")
    ok = 0
    for ticker in tickers:
        if run_ticker(ticker, prob_max, prob_floor, suffix):
            ok += 1
    print(f"Done: {ok}/{len(tickers)} tickers written.")


if __name__ == "__main__":
    main()
