#!/usr/bin/env python3
"""
Aggregate all yearly summary CSVs into one table for product-vs-Aave research.
Output: results/product_vs_aave_by_stock.csv (year-level) and
        results/product_vs_aave_by_stock_summary.csv (ticker+strategy level).
"""

import re
from pathlib import Path

import pandas as pd

RESULTS_DIR = Path(__file__).resolve().parent / "results"
# Benchmark: Aave supply APY (e.g. USDC). Use one number for simplicity; can replace with time series.
AAVE_SUPPLY_APY_PCT = 3.5


def main():
    pattern = re.compile(r"^([a-z]+)_monthly_(\d+pct|008pct)_itm_yearly_summary\.csv$", re.I)
    rows = []
    for p in sorted(RESULTS_DIR.glob("*_monthly_*_itm_yearly_summary.csv")):
        m = pattern.match(p.name)
        if not m:
            continue
        ticker, strategy = m.group(1).upper(), m.group(2).lower()
        df = pd.read_csv(p)
        df["ticker"] = ticker
        df["strategy"] = strategy
        rows.append(df)

    if not rows:
        print("No yearly summary files found.")
        return

    combined = pd.concat(rows, ignore_index=True)
    combined["aave_supply_apy_pct"] = AAVE_SUPPLY_APY_PCT
    combined["net_vs_aave_pct"] = (combined["net_yield_pct"] - AAVE_SUPPLY_APY_PCT).round(2)
    combined["beat_aave"] = combined["net_yield_pct"] > AAVE_SUPPLY_APY_PCT

    out_cols = [
        "ticker", "strategy", "year", "cycles",
        "avg_yield_pct", "total_yield_pct", "liquidations", "liq_depth_pct", "net_yield_pct",
        "aave_supply_apy_pct", "net_vs_aave_pct", "beat_aave",
    ]
    combined = combined[out_cols]
    out_path = RESULTS_DIR / "product_vs_aave_by_stock.csv"
    combined.to_csv(out_path, index=False)
    print(f"Wrote {out_path} ({len(combined)} rows)")

    # Summary by ticker + strategy: mean net yield, total liquidations, years beat Aave
    summary = (
        combined.groupby(["ticker", "strategy"])
        .agg(
            years=("year", "count"),
            mean_net_yield_pct=("net_yield_pct", "mean"),
            mean_total_yield_pct=("total_yield_pct", "mean"),
            total_liquidations=("liquidations", "sum"),
            total_liq_depth_pct=("liq_depth_pct", "sum"),
            years_beat_aave=("beat_aave", "sum"),
        )
        .reset_index()
    )
    summary["mean_net_yield_pct"] = summary["mean_net_yield_pct"].round(2)
    summary["mean_total_yield_pct"] = summary["mean_total_yield_pct"].round(2)
    summary["pct_years_beat_aave"] = (100 * summary["years_beat_aave"] / summary["years"]).round(0)
    summary_path = RESULTS_DIR / "product_vs_aave_by_stock_summary.csv"
    summary.to_csv(summary_path, index=False)
    print(f"Wrote {summary_path} ({len(summary)} ticker+strategy rows)")
    print("\nSummary (mean net yield % vs Aave 3.5%, liquidations, % years beat Aave):")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
