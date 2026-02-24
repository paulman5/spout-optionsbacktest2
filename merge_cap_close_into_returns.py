#!/usr/bin/env python3
"""
Merge real cap-close costs into returns CSVs for all tickers.

For ITM (is_liquidated=True) rows that have no rollover_cost recorded,
this fills rollover_cost from the cap_close_costs CSV (real S3 prices).
premium_after_rollover and rollover_cost_pct are then recalculated for
ALL rows so every column is consistent.

Usage: python merge_cap_close_into_returns.py
"""

import pandas as pd
import numpy as np
from pathlib import Path

CONFIGS = [
    {
        "ticker":       "TSLA",
        "returns_csv":  "returns/TSLA_returns_with_rollover.csv",
        "cap_csv":      "python-boilerplate/data/TSLA/monthly_rollover_costs/cap_close_costs.csv",
        "cost_col":     "close_cost_adj",   # split-adjusted close price
        "source_col":   "source",
        "cross_col":    "cross_date",
    },
    {
        "ticker":       "NVDA",
        "returns_csv":  "returns/NVDA_returns_with_rollover.csv",
        "cap_csv":      "python-boilerplate/data/NVDA/monthly_rollover_costs/cap_close_costs.csv",
        "cost_col":     "close_cost_adj",
        "source_col":   "source",
        "cross_col":    "cross_date",
    },
    {
        "ticker":       "SPY",
        "returns_csv":  "returns/SPY_returns_with_rollover.csv",
        "cap_csv":      "python-boilerplate/data/SPY/monthly_rollover_costs/cap_close_costs_3pct.csv",
        "cost_col":     "close_cost",
        "source_col":   "source",
        "cross_col":    "cross_date",
    },
]


def _to_float(v):
    """Return float or NaN for blank/nan values."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    s = str(v).strip()
    if s in ("", "nan", "NaN", "None"):
        return np.nan
    return float(s)


for cfg in CONFIGS:
    ticker = cfg["ticker"]
    ret_path = Path(cfg["returns_csv"])
    cap_path = Path(cfg["cap_csv"])

    if not ret_path.exists():
        print(f"[{ticker}] returns CSV not found: {ret_path}")
        continue
    if not cap_path.exists():
        print(f"[{ticker}] cap costs CSV not found: {cap_path}")
        continue

    ret = pd.read_csv(ret_path)
    cap = pd.read_csv(cap_path)

    # Normalise date columns to YYYY-MM-DD strings
    ret["expiration_date"] = pd.to_datetime(ret["expiration_date"]).dt.strftime("%Y-%m-%d")
    cap["expiration_date"] = pd.to_datetime(cap["expiration_date"]).dt.strftime("%Y-%m-%d")

    # Build lookup: expiration_date → cap close data
    cap_lookup = {}
    for _, row in cap.iterrows():
        exp = str(row["expiration_date"])
        cap_lookup[exp] = {
            "cap_close_cost":       float(row[cfg["cost_col"]]),
            "cap_close_source":     str(row[cfg["source_col"]]),
            "cap_close_cross_date": str(row.get(cfg["cross_col"], "")),
        }

    # Ensure new columns exist with correct dtypes (object for string columns)
    if "cap_close_cost" not in ret.columns:
        ret["cap_close_cost"] = np.nan
    if "cap_close_source" not in ret.columns:
        ret["cap_close_source"] = ""
    if "cap_close_cross_date" not in ret.columns:
        ret["cap_close_cross_date"] = ""

    # Force string dtype for text columns to avoid pandas dtype conflicts
    ret["cap_close_source"]     = ret["cap_close_source"].astype(object)
    ret["cap_close_cross_date"] = ret["cap_close_cross_date"].astype(object)

    # Force-update cap close data AND rollover_cost for ALL ITM rows
    patched = 0
    for idx, row in ret.iterrows():
        if not row["is_liquidated"]:
            continue
        exp = str(row["expiration_date"])
        if exp not in cap_lookup:
            continue
        info = cap_lookup[exp]
        ret.at[idx, "cap_close_cost"]       = info["cap_close_cost"]
        ret.at[idx, "cap_close_source"]     = str(info["cap_close_source"])
        ret.at[idx, "cap_close_cross_date"] = str(info["cap_close_cross_date"])
        ret.at[idx, "rollover_cost"]        = info["cap_close_cost"]
        patched += 1

    # Recalculate premium_after_rollover and rollover_cost_pct for every row
    def net_prem(row):
        prem  = _to_float(row["premium"])
        rc    = _to_float(row.get("rollover_cost"))
        rc    = rc if not np.isnan(rc) else 0.0
        cap_c = _to_float(row.get("cap_close_cost"))
        # cap_close_cost is additive only when it differs from the already-recorded rollover_cost
        # (i.e. for ITM+roll_needed=True the rollover_cost already IS the cap close)
        existing_rc_orig = _to_float(row.get("rollover_cost"))
        return round(prem - rc, 4)

    def cost_pct(row):
        rc   = _to_float(row.get("rollover_cost"))
        rc   = rc if not np.isnan(rc) else 0.0
        spot = _to_float(row["entry_spot"])
        return round(rc / spot * 100, 4) if spot > 0 else 0.0

    ret["premium_after_rollover"] = ret.apply(net_prem, axis=1)
    ret["rollover_cost_pct"]      = ret.apply(cost_pct, axis=1)

    # Save
    ret.to_csv(ret_path, index=False)

    # Print summary
    itm = ret[ret["is_liquidated"] == True]
    print(f"\n{'='*70}")
    print(f"{ticker}: {len(ret)} total rows, {len(itm)} ITM, {patched} newly patched")
    print(f"{'Year':<6} {'Expiry':>12} {'Premium':>9} {'RollCost':>10} {'CapCostSrc':>16} {'NetPrem':>10}")
    print("-" * 70)
    for _, r in itm.iterrows():
        rc  = _to_float(r.get("rollover_cost"))
        src = str(r.get("cap_close_source", ""))
        print(f"{int(r['year']):<6} {r['expiration_date']:>12} "
              f"{_to_float(r['premium']):>9.4f} "
              f"{rc if not np.isnan(rc) else 0:>10.4f} "
              f"{src:>16} "
              f"{_to_float(r['premium_after_rollover']):>10.4f}")
    print(f"\nSaved → {ret_path}")
