#!/usr/bin/env python3
"""
Compare probability ITM and actual liquidation events to dynamic-rate lending (Aave).

Uses the same data you already have:
- probability_itm (ex-ante model risk)
- is_liquidated (actual outcome)

Output: results/prob_itm_and_liquidations_vs_aave.csv

Assumptions (aligned with analyze_borrower_costs_vs_aave.py):
- Aave: interest on borrowed amount only (e.g. 3.5% APY).
- Our product: 0% rate; borrower pays only when liquidated (loss on collateral = capped upside).
- LTV 75%: $100 collateral, $75 borrowed.
"""

import re
from pathlib import Path

import pandas as pd

RESULTS_DIR = Path(__file__).resolve().parent / "results"
BORROWED_AMOUNT = 75
AAVE_APY = 0.035
# Per-period Aave interest (monthly)
AAVE_PER_PERIOD = BORROWED_AMOUNT * (AAVE_APY / 12)


def find_ticker_strategy(path: Path) -> tuple[str, str] | None:
    """Parse (ticker, strategy) from filename. Returns (TICKER, strategy) or None."""
    name = path.stem.lower()
    # e.g. nvda_monthly_6pct_itm_baseline -> (NVDA, 6pct); nvda_4pct_itm_liquidations_detailed -> (NVDA, 4pct)
    m = re.match(r"^([a-z]+)_monthly_(\d+pct|008pct)_itm_baseline$", name)
    if m:
        return m.group(1).upper(), m.group(2).lower()
    m = re.match(r"^([a-z]+)_(\d+pct)_itm_.*$", name)
    if m:
        return m.group(1).upper(), m.group(2).lower()
    m = re.match(r"^([a-z]+)_(\d+pct_\d+pct)_itm_.*$", name)
    if m:
        return m.group(1).upper(), m.group(2).lower()
    return None


def main():
    required = {"probability_itm", "is_liquidated"}
    rows = []
    for p in sorted(RESULTS_DIR.glob("*.csv")):
        if p.name.startswith("prob_itm") or p.name.startswith("product_vs_aave"):
            continue
        try:
            df = pd.read_csv(p, nrows=1)
        except Exception:
            continue
        if not required.issubset(df.columns):
            continue
        full = pd.read_csv(p)
        full = full.dropna(subset=["probability_itm", "is_liquidated"], how="all")
        if len(full) == 0:
            continue
        parsed = find_ticker_strategy(p)
        if not parsed:
            ticker, strategy = p.stem[:4].upper(), "unknown"
        else:
            ticker, strategy = parsed

        n = len(full)
        mean_prob_itm = full["probability_itm"].mean()
        realized_liq_rate_pct = full["is_liquidated"].mean() * 100
        total_liq_depth = full["liquidation_depth"].sum() if "liquidation_depth" in full.columns else 0
        total_liq_depth_pct = full["liquidation_depth_pct"].sum() if "liquidation_depth_pct" in full.columns else 0
        n_liquidated = full["is_liquidated"].sum()

        aave_interest_total = n * AAVE_PER_PERIOD
        net_borrower_benefit = aave_interest_total - total_liq_depth  # positive = better with our product
        better_than_aave = net_borrower_benefit > 0

        rows.append({
            "ticker": ticker,
            "strategy": strategy,
            "source_file": p.name,
            "n_periods": n,
            "mean_probability_itm_pct": round(mean_prob_itm * 100, 2),
            "realized_liquidation_rate_pct": round(realized_liq_rate_pct, 2),
            "n_liquidated": int(n_liquidated),
            "total_liquidation_depth": round(total_liq_depth, 2),
            "total_liquidation_depth_pct": round(total_liq_depth_pct, 2),
            "aave_interest_same_periods": round(aave_interest_total, 2),
            "net_borrower_benefit_vs_aave": round(net_borrower_benefit, 2),
            "better_than_aave": better_than_aave,
        })

    if not rows:
        print("No CSVs with probability_itm and is_liquidated found in results/")
        return

    out = pd.DataFrame(rows)
    out_path = RESULTS_DIR / "prob_itm_and_liquidations_vs_aave.csv"
    out.to_csv(out_path, index=False)
    print(f"Wrote {out_path} ({len(out)} rows)")
    print("\nComparison: probability ITM (ex-ante) + actual liquidations (ex-post) vs Aave interest on borrowed amount")
    print("Assumptions: 0% rate (premiums to lender); full collateral at risk when liquidated; Aave 3.5% APY on $75 borrowed.")
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
