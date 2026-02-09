#!/usr/bin/env python3
"""
Generate per-stock returns CSVs in the returns/ folder.

Selection logic:
  - OTM calls with days_to_expiry in [30, 31, 32]
  - probability_itm <= PROB_ITM_MAX (6%)
  - Pick the highest probability_itm available (closest to the cap)

Output columns:
  year, entry_date, expiration_date, days_to_expiry, entry_spot, strike,
  expiry_spot, probability_itm, premium, premium_yield_pct,
  avg_yearly_yield_pct, total_yield_pct_per_year,
  is_liquidated, liquidation_depth, liquidation_depth_pct
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

sys.stdout.reconfigure(line_buffering=True)

DEFAULT_PROB_ITM_MAX = 0.06
DAYS_RANGE = [30, 31, 32]
DATA_ROOT = Path("python-boilerplate/data")
RETURNS_DIR = Path("returns")
EARNINGS_DIR = Path("results/earnings_data")
ALL_YEARS = list(range(2016, 2026))

# Per-ticker ITM overrides (default is 6%)
TICKER_ITM_OVERRIDES = {
    "AAPL": 0.08,
}

ALL_TICKERS = sorted([
    d.name for d in DATA_ROOT.iterdir()
    if d.is_dir() and (d / "monthly").exists()
    and not any(x in d.name for x in ["(", " "])
])


def load_earnings_dates(ticker):
    """Load earnings dates for a ticker, return sorted list of date objects."""
    path = EARNINGS_DIR / f"{ticker}_earnings_dates.csv"
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path)
        dates = []
        for d in df["Earnings Date"]:
            try:
                dt = pd.to_datetime(str(d).split(" ")[0]).date()
                dates.append(dt)
            except Exception:
                continue
        return sorted(dates)
    except Exception:
        return []


def has_earnings_in_window(entry_date, expiration_date, earnings_dates):
    """Check if any earnings date falls within [entry_date, expiration_date]."""
    for ed in earnings_dates:
        if entry_date <= ed <= expiration_date:
            return True
        if ed > expiration_date:
            break
    return False


def generate_stock_returns(ticker, prob_itm_max=None):
    if prob_itm_max is None:
        prob_itm_max = TICKER_ITM_OVERRIDES.get(ticker, DEFAULT_PROB_ITM_MAX)
    data_dir = DATA_ROOT / ticker / "monthly"
    earnings_dates = load_earnings_dates(ticker)
    rows = []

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

        required = ["probability_itm", "days_to_expiry", "strike", "underlying_spot", "premium"]
        if not all(c in df.columns for c in required):
            continue

        for (exp_date, entry_date), df_exp in df.groupby(["expiration_date", "date_only"]):
            valid = df_exp[
                (df_exp["days_to_expiry"].isin(DAYS_RANGE))
                & (df_exp["probability_itm"].notna())
                & (df_exp["probability_itm"] > 0)
                & (df_exp["probability_itm"] <= prob_itm_max)
                & (df_exp["strike"] > df_exp["underlying_spot"])
                & (df_exp["premium"].notna())
                & (df_exp["premium"] > 0)
                & (df_exp["underlying_spot"].notna())
                & (df_exp["underlying_spot"] > 0)
            ]
            if len(valid) == 0:
                continue

            # Take highest probability_itm (closest to the cap)
            call = valid.loc[valid["probability_itm"].idxmax()]

            entry_spot = call["underlying_spot"]
            strike = call["strike"]
            prob_itm = call["probability_itm"]
            premium = call.get("premium", np.nan)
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

            # Check if earnings fall within this option window
            entry_dt = pd.to_datetime(entry_date).date()
            expiry_dt = pd.to_datetime(exp_date).date()
            earnings = has_earnings_in_window(entry_dt, expiry_dt, earnings_dates)

            rows.append({
                "year": year,
                "entry_date": entry_date,
                "expiration_date": exp_date,
                "days_to_expiry": days_to_expiry,
                "entry_spot": entry_spot,
                "strike": strike,
                "expiry_spot": expiry_spot,
                "probability_itm": prob_itm,
                "premium": premium,
                "premium_yield_pct": round(premium_yield_pct, 2) if pd.notna(premium_yield_pct) else 0,
                "is_liquidated": is_liquidated,
                "liquidation_depth": round(liq_depth, 2),
                "liquidation_depth_pct": round(liq_depth_pct, 2),
                "earnings": earnings,
            })

    if not rows:
        return None

    result_df = pd.DataFrame(rows)

    # Calculate per-year aggregates
    year_stats = result_df.groupby("year")["premium_yield_pct"].agg(
        avg_yearly_yield_pct="mean",
        total_yield_pct_per_year="sum"
    ).reset_index()
    year_stats["avg_yearly_yield_pct"] = year_stats["avg_yearly_yield_pct"].round(3)
    year_stats["total_yield_pct_per_year"] = year_stats["total_yield_pct_per_year"].round(2)

    result_df = result_df.merge(year_stats, on="year", how="left")

    # Reorder columns to match expected format
    result_df = result_df[[
        "year", "entry_date", "expiration_date", "days_to_expiry",
        "entry_spot", "strike", "expiry_spot", "probability_itm",
        "premium", "premium_yield_pct", "avg_yearly_yield_pct",
        "total_yield_pct_per_year", "is_liquidated", "liquidation_depth",
        "liquidation_depth_pct", "earnings"
    ]]

    return result_df


def main():
    RETURNS_DIR.mkdir(parents=True, exist_ok=True)

    # Parse args: generate_returns.py [TICKER ...] [--itm N]
    args = sys.argv[1:]
    cli_itm = None
    if "--itm" in args:
        idx = args.index("--itm")
        cli_itm = int(args[idx + 1]) / 100.0
        args = args[:idx] + args[idx + 2:]

    if args:
        tickers = [t.upper() for t in args]
    else:
        tickers = ALL_TICKERS

    print(f"Generating returns for {len(tickers)} tickers")
    print(f"Default ITM max: {DEFAULT_PROB_ITM_MAX*100:.0f}%  |  Overrides: {{{', '.join(f'{k}: {v*100:.0f}%' for k, v in TICKER_ITM_OVERRIDES.items())}}}")
    if cli_itm:
        print(f"CLI override: --itm {cli_itm*100:.0f}%")
    print()

    generated = 0
    for ticker in tickers:
        if ticker not in ALL_TICKERS:
            print(f"  {ticker}: not found in data")
            continue

        itm = cli_itm if cli_itm else TICKER_ITM_OVERRIDES.get(ticker, DEFAULT_PROB_ITM_MAX)
        result = generate_stock_returns(ticker, prob_itm_max=itm)
        if result is None or len(result) == 0:
            print(f"  {ticker}: no data")
            continue

        out_path = RETURNS_DIR / f"{ticker}_returns.csv"
        result.to_csv(out_path, index=False)

        n_years = result["year"].nunique()
        n_periods = len(result)
        n_liq = int(result["is_liquidated"].sum())
        avg_yield = result["premium_yield_pct"].mean()
        total_yield = result["premium_yield_pct"].sum()

        print(f"  {ticker} ({itm*100:.0f}% ITM): {n_periods} periods, {n_years} years, "
              f"{n_liq} liquidations, avg yield {avg_yield:.3f}%, "
              f"total yield {total_yield:.2f}%")
        generated += 1

    print(f"\nGenerated {generated} files in {RETURNS_DIR}/")


if __name__ == "__main__":
    main()
