#!/usr/bin/env python3
"""
Compute per-ticker and per-year summary statistics for all 8 final_dataset_final.csv files.
"""

import pandas as pd
import os

RETURNS_DIR = "/Users/paulvanmierlo/spout-optionsbacktest/returns"

TICKERS = ["AAPL", "AMZN", "GOOG", "META", "MSFT", "NVDA", "SPY", "TSLA"]

# Load all data
frames = {}
for ticker in TICKERS:
    path = os.path.join(RETURNS_DIR, f"{ticker}_final_dataset_final.csv")
    df = pd.read_csv(path)
    df["is_liquidated"] = df["is_liquidated"].astype(str).str.strip().str.lower() == "true"
    df["entry_date"] = pd.to_datetime(df["entry_date"])
    df["expiration_date"] = pd.to_datetime(df["expiration_date"])
    frames[ticker] = df

# Helper: compute stats for a dataframe slice
def compute_stats(df):
    n_periods = len(df)
    n_liquidations = df["is_liquidated"].sum()
    liq_rate = (n_liquidations / n_periods * 100) if n_periods else 0
    avg_premium_yield = df["premium_yield_pct"].mean()
    avg_premium_yield_after_roll = df["premium_yield_after_rollover_pct"].mean()
    total_premium_yield = df["premium_yield_pct"].sum()
    total_liq_depth = df["liquidation_depth_pct"].sum()
    net_yield = total_premium_yield - total_liq_depth
    avg_borrow_cost = df["annualized_borrow_cost_pct"].mean()
    avg_lending_yield = df["annualized_lending_yield_pct"].mean()
    return {
        "periods": n_periods,
        "liquidations": int(n_liquidations),
        "liq_rate_pct": round(liq_rate, 2),
        "avg_premium_yield_pct": round(avg_premium_yield, 4),
        "avg_premium_yield_after_roll_pct": round(avg_premium_yield_after_roll, 4),
        "total_premium_yield_pct": round(total_premium_yield, 2),
        "total_liq_depth_pct": round(total_liq_depth, 2),
        "net_yield_pct": round(net_yield, 2),
        "avg_annual_borrow_cost_pct": round(avg_borrow_cost, 4),
        "avg_annual_lending_yield_pct": round(avg_lending_yield, 4),
    }


# ══════════════════════════════════════════════════════════════════════════
#  PER-TICKER SUMMARY
# ══════════════════════════════════════════════════════════════════════════
print("=" * 120)
print("  PER-TICKER OVERALL SUMMARY")
print("=" * 120)

header = (
    f"{'Ticker':<8} {'Periods':>7} {'Liqs':>5} {'Liq%':>7} "
    f"{'AvgYld%':>9} {'AvgYldRoll%':>12} {'TotYld%':>9} "
    f"{'TotLiq%':>9} {'NetYld%':>9} {'AvgBorrow%':>11} {'AvgLend%':>10} {'Date Range'}"
)
print(header)
print("-" * 120)

for ticker in TICKERS:
    df = frames[ticker]
    s = compute_stats(df)
    date_min = df["entry_date"].min().strftime("%Y-%m-%d")
    date_max = df["expiration_date"].max().strftime("%Y-%m-%d")
    date_range = f"{date_min} -> {date_max}"
    print(
        f"{ticker:<8} {s['periods']:>7} {s['liquidations']:>5} {s['liq_rate_pct']:>7.2f} "
        f"{s['avg_premium_yield_pct']:>9.4f} {s['avg_premium_yield_after_roll_pct']:>12.4f} "
        f"{s['total_premium_yield_pct']:>9.2f} {s['total_liq_depth_pct']:>9.2f} "
        f"{s['net_yield_pct']:>9.2f} {s['avg_annual_borrow_cost_pct']:>11.4f} "
        f"{s['avg_annual_lending_yield_pct']:>10.4f} {date_range}"
    )

print()

# Cross-ticker aggregate
all_df = pd.concat(frames.values(), ignore_index=True)
agg = compute_stats(all_df)
date_min_all = all_df["entry_date"].min().strftime("%Y-%m-%d")
date_max_all = all_df["expiration_date"].max().strftime("%Y-%m-%d")
print(
    f"{'ALL':<8} {agg['periods']:>7} {agg['liquidations']:>5} {agg['liq_rate_pct']:>7.2f} "
    f"{agg['avg_premium_yield_pct']:>9.4f} {agg['avg_premium_yield_after_roll_pct']:>12.4f} "
    f"{agg['total_premium_yield_pct']:>9.2f} {agg['total_liq_depth_pct']:>9.2f} "
    f"{agg['net_yield_pct']:>9.2f} {agg['avg_annual_borrow_cost_pct']:>11.4f} "
    f"{agg['avg_annual_lending_yield_pct']:>10.4f} {date_min_all} -> {date_max_all}"
)


# ══════════════════════════════════════════════════════════════════════════
#  PER-TICKER, PER-YEAR BREAKDOWN
# ══════════════════════════════════════════════════════════════════════════
print("\n")
print("=" * 120)
print("  PER-TICKER, PER-YEAR BREAKDOWN")
print("=" * 120)

for ticker in TICKERS:
    df = frames[ticker]
    years = sorted(df["year"].unique())
    print(f"\n{'─' * 95}")
    print(f"  {ticker}")
    print(f"{'─' * 95}")
    yr_header = (
        f"  {'Year':<6} {'Periods':>7} {'Liqs':>5} {'Liq%':>7} "
        f"{'AvgYld%':>9} {'AvgYldRoll%':>12} {'TotYld%':>9} "
        f"{'TotLiq%':>9} {'NetYld%':>9}"
    )
    print(yr_header)
    print(f"  {'-' * 89}")
    for yr in years:
        sub = df[df["year"] == yr]
        s = compute_stats(sub)
        print(
            f"  {yr:<6} {s['periods']:>7} {s['liquidations']:>5} {s['liq_rate_pct']:>7.2f} "
            f"{s['avg_premium_yield_pct']:>9.4f} {s['avg_premium_yield_after_roll_pct']:>12.4f} "
            f"{s['total_premium_yield_pct']:>9.2f} {s['total_liq_depth_pct']:>9.2f} "
            f"{s['net_yield_pct']:>9.2f}"
        )

print("\n\nDone.")
