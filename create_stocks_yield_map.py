#!/usr/bin/env python3
"""
Create a yield map for all stocks: summary CSV + optional heatmap/bar chart of pct yield.
Uses *_monthly_6pct_itm_yearly_summary.csv from results/ (8% max ITM, last 3 years).
"""

import pandas as pd
import numpy as np
from pathlib import Path

RESULTS_DIR = Path("results")
SUMMARY_PATTERN = "*_monthly_6pct_itm_yearly_summary.csv"


def load_all_yearly_summaries():
    """Load all ticker yearly summaries and combine with ticker column."""
    files = sorted(RESULTS_DIR.glob(SUMMARY_PATTERN))
    if not files:
        raise FileNotFoundError(f"No files matching {SUMMARY_PATTERN} in {RESULTS_DIR}")
    dfs = []
    for f in files:
        ticker = f.name.replace("_monthly_6pct_itm_yearly_summary.csv", "").upper()
        df = pd.read_csv(f)
        df["ticker"] = ticker
        dfs.append(df)
    return pd.concat(dfs, ignore_index=True)


def write_map_csv(df):
    """Write combined yield map CSV and pivot tables for easy viewing."""
    cols = ["ticker", "year", "cycles", "avg_yield_pct", "total_yield_pct", "liquidations", "liq_depth_pct", "net_yield_pct"]
    df = df[cols]
    map_path = RESULTS_DIR / "all_stocks_6pct_itm_yield_map.csv"
    df.to_csv(map_path, index=False)
    print(f"Wrote yield map CSV: {map_path} ({len(df)} rows)")

    # Pivot: tickers x years for total_yield_pct and net_yield_pct (map view)
    pivot_total = df.pivot(index="ticker", columns="year", values="total_yield_pct")
    pivot_net = df.pivot(index="ticker", columns="year", values="net_yield_pct")
    pivot_total.to_csv(RESULTS_DIR / "all_stocks_6pct_itm_total_yield_pivot.csv")
    pivot_net.to_csv(RESULTS_DIR / "all_stocks_6pct_itm_net_yield_pivot.csv")
    print(f"Wrote pivot CSVs: total_yield and net_yield (tickers x years)")


def plot_charts(df):
    """Generate heatmap and bar chart if matplotlib is available."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping charts. Install with: pip install matplotlib")
        return

    pivot_total = df.pivot(index="ticker", columns="year", values="total_yield_pct")
    pivot_net = df.pivot(index="ticker", columns="year", values="net_yield_pct")

    fig, axes = plt.subplots(2, 1, figsize=(10, 8), sharex=True)
    ax1 = axes[0]
    im1 = ax1.imshow(pivot_total.values, aspect="auto", cmap="RdYlGn", vmin=0, vmax=15)
    ax1.set_xticks(range(len(pivot_total.columns)))
    ax1.set_xticklabels(pivot_total.columns)
    ax1.set_yticks(range(len(pivot_total.index)))
    ax1.set_yticklabels(pivot_total.index)
    ax1.set_title("Total yield % (sum of premium_yield_pct per year)")
    for i in range(len(pivot_total.index)):
        for j in range(len(pivot_total.columns)):
            v = pivot_total.values[i, j]
            ax1.text(j, i, f"{v:.1f}" if pd.notna(v) else "-", ha="center", va="center", fontsize=9)
    plt.colorbar(im1, ax=ax1, label="Total yield %")

    ax2 = axes[1]
    vmin_net = min(0, pivot_net.min().min()) if pivot_net.size else 0
    vmax_net = max(10, pivot_net.max().max()) if pivot_net.size else 10
    im2 = ax2.imshow(pivot_net.values, aspect="auto", cmap="RdYlGn", vmin=vmin_net, vmax=vmax_net)
    ax2.set_xticks(range(len(pivot_net.columns)))
    ax2.set_xticklabels(pivot_net.columns)
    ax2.set_yticks(range(len(pivot_net.index)))
    ax2.set_yticklabels(pivot_net.index)
    ax2.set_title("Net yield % (total yield - liquidation depth)")
    for i in range(len(pivot_net.index)):
        for j in range(len(pivot_net.columns)):
            v = pivot_net.values[i, j]
            ax2.text(j, i, f"{v:.1f}" if pd.notna(v) else "-", ha="center", va="center", fontsize=9)
    plt.colorbar(im2, ax=ax2, label="Net yield %")
    plt.tight_layout()
    fig.savefig(RESULTS_DIR / "all_stocks_6pct_itm_yield_map.png", dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Wrote yield map chart: {RESULTS_DIR / 'all_stocks_6pct_itm_yield_map.png'}")

    fig2, ax = plt.subplots(figsize=(9, 5))
    by_ticker = df.groupby("ticker").agg(
        mean_total_yield=("total_yield_pct", "mean"),
        mean_net_yield=("net_yield_pct", "mean"),
    ).reset_index()
    x = np.arange(len(by_ticker))
    w = 0.35
    ax.bar(x - w / 2, by_ticker["mean_total_yield"], w, label="Avg total yield %", color="steelblue")
    ax.bar(x + w / 2, by_ticker["mean_net_yield"], w, label="Avg net yield %", color="darkorange")
    ax.set_xticks(x)
    ax.set_xticklabels(by_ticker["ticker"])
    ax.set_ylabel("Yield %")
    ax.set_title("Average yield by stock (2023–2025, 8% max ITM)")
    ax.legend()
    ax.axhline(0, color="gray", linewidth=0.5)
    plt.tight_layout()
    fig2.savefig(RESULTS_DIR / "all_stocks_6pct_itm_yield_bars.png", dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Wrote bar chart: {RESULTS_DIR / 'all_stocks_6pct_itm_yield_bars.png'}")


def main():
    df = load_all_yearly_summaries()
    write_map_csv(df)
    plot_charts(df)


if __name__ == "__main__":
    main()
