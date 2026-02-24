#!/usr/bin/env python3
"""
Generate NVDA returns dataset with ALL months included.

Selection strategy per month:
1. Pick the Monday entry date (earliest date in the entry week)
2. Find the strike with probability_itm closest to 0.07 (max)
3. Add rollover costs using high_price from holidays data (closest to expiry)
4. Output the complete final dataset

Note: NVDA had two stock splits:
  - 4:1 split on July 20, 2021
  - 10:1 split on June 10, 2024
  underlying_spot is always fully split-adjusted (÷40 pre Jul 2021, ÷10 pre Jun 2024).
  Strikes and premiums are NOT split-adjusted (real dollar terms).
  We only multiply spot columns, NOT premiums, and recalculate premium_yield_pct.

Usage:
  python generate_nvda_all_months.py
"""

import pandas as pd
import numpy as np
from pathlib import Path

BASE_PATH = Path(__file__).resolve().parent / "python-boilerplate"
DATA_DIR = BASE_PATH / "data" / "NVDA"
HOLIDAYS_DIR = DATA_DIR / "holidays"
RETURNS_DIR = Path(__file__).resolve().parent / "returns"

TARGET_PROB_ITM = 0.07

# NVDA split dates
SPLIT_DATE_1 = pd.Timestamp("2021-07-20")  # 4:1 split
SPLIT_DATE_2 = pd.Timestamp("2024-06-10")  # 10:1 split


def adjust_for_split(df: pd.DataFrame) -> pd.DataFrame:
    """Un-split-adjust underlying prices for pre-split dates.

    Only underlying_spot is split-adjusted in the source data.
    Strikes and premiums are already in real dollar terms.
    """
    df = df.copy()
    pre_both = df["date_only"] < SPLIT_DATE_1  # before 4:1 split → ×40
    between = (df["date_only"] >= SPLIT_DATE_1) & (df["date_only"] < SPLIT_DATE_2)  # ×10

    price_cols = [
        "underlying_spot", "underlying_close", "underlying_open",
        "underlying_high", "underlying_low",
        "underlying_close_at_expiry", "underlying_high_at_expiry",
        "underlying_spot_at_expiry",
    ]

    for col in price_cols:
        if col in df.columns:
            df.loc[pre_both, col] = df.loc[pre_both, col] * 40
            df.loc[between, col] = df.loc[between, col] * 10

    # Recalculate premium_yield_pct since source value uses split-adjusted spot
    if "premium_yield_pct" in df.columns and "premium" in df.columns and "underlying_spot" in df.columns:
        df["premium_yield_pct"] = (df["premium"] / df["underlying_spot"] * 100).round(2)

    return df


def load_monthly_options() -> pd.DataFrame:
    """Load all monthly *_options_pessimistic.csv."""
    folder_path = DATA_DIR / "monthly"
    dfs = []
    for fp in sorted(folder_path.glob("*_options_pessimistic.csv")):
        df = pd.read_csv(fp)
        dfs.append(df)
    out = pd.concat(dfs, ignore_index=True)
    out = out[out["option_type"].str.upper() == "C"].copy()
    out["date_only"] = pd.to_datetime(out["date_only"])
    out["expiration_date"] = pd.to_datetime(out["expiration_date"])
    for col in ["probability_itm", "premium_yield_pct", "strike"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out = adjust_for_split(out)
    return out


def load_holidays_data() -> pd.DataFrame:
    """Load all holidays *_options_pessimistic.csv (used for rollover cost = high_price near expiry)."""
    frames = []
    for year in range(2016, 2026):
        fp = HOLIDAYS_DIR / f"{year}_options_pessimistic.csv"
        if fp.exists():
            df = pd.read_csv(fp)
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out = out[out["option_type"].str.upper() == "C"].copy()
    out["date_only"] = pd.to_datetime(out["date_only"])
    out["expiration_date"] = pd.to_datetime(out["expiration_date"])
    out["strike"] = pd.to_numeric(out["strike"], errors="coerce")
    out["high_price"] = pd.to_numeric(out["high_price"], errors="coerce")
    out = adjust_for_split(out)
    return out


def select_one_per_month(df: pd.DataFrame) -> pd.DataFrame:
    df["_ym"] = df["date_only"].apply(lambda d: (d.year, d.month))

    chosen = []
    for ym, group in df.groupby("_ym"):
        entry_date = group["date_only"].min()
        day_group = group[group["date_only"] == entry_date]

        if day_group.empty:
            continue

        valid = day_group[day_group["probability_itm"].notna()].copy()
        if valid.empty:
            continue

        at_or_below = valid[valid["probability_itm"] <= TARGET_PROB_ITM]
        if not at_or_below.empty:
            max_prob = at_or_below["probability_itm"].max()
            best = at_or_below[at_or_below["probability_itm"] == max_prob]
            idx = best["premium_yield_pct"].idxmax()
            chosen.append(valid.loc[[idx]])
            continue

        above = valid.copy()
        idx = above["probability_itm"].idxmin()
        chosen.append(valid.loc[[idx]])

    if not chosen:
        return pd.DataFrame()
    return pd.concat(chosen, ignore_index=True)


def build_return_row(r: pd.Series) -> dict:
    entry_spot = float(r["underlying_spot"])
    expiry_spot = (
        float(r["underlying_spot_at_expiry"])
        if pd.notna(r.get("underlying_spot_at_expiry"))
        else None
    )
    if expiry_spot is None:
        expiry_spot = float(r.get("underlying_close_at_expiry", np.nan))
    if pd.isna(expiry_spot):
        return None

    strike = float(r["strike"])
    premium = float(r.get("premium", r.get("mid_price", r["close_price"])))
    premium_yield_pct = float(r["premium_yield_pct"])
    prob_itm = round(float(r["probability_itm"]), 2) if pd.notna(r.get("probability_itm")) else np.nan

    is_liquidated = expiry_spot > strike
    if is_liquidated:
        liquidation_depth = expiry_spot - strike
        liquidation_depth_pct = (liquidation_depth / strike) * 100
    else:
        liquidation_depth = 0.0
        liquidation_depth_pct = 0.0

    year = r["date_only"].year if hasattr(r["date_only"], "year") else pd.Timestamp(r["date_only"]).year

    return {
        "year": year,
        "entry_date": r["date_only"],
        "expiration_date": r["expiration_date"],
        "days_to_expiry": float(r["days_to_expiry"]),
        "entry_spot": round(entry_spot, 2),
        "strike": round(strike, 2),
        "expiry_spot": round(expiry_spot, 2),
        "probability_itm": prob_itm,
        "premium": round(premium, 2),
        "premium_yield_pct": round(premium_yield_pct, 2),
        "avg_yearly_yield_pct": np.nan,
        "total_yield_pct_per_year": np.nan,
        "is_liquidated": is_liquidated,
        "liquidation_depth": round(liquidation_depth, 2),
        "liquidation_depth_pct": round(liquidation_depth_pct, 2),
        "earnings": False,
    }


def add_rollover_costs(returns_df: pd.DataFrame, holidays_df: pd.DataFrame) -> pd.DataFrame:
    roll_needed_list = []
    rollover_cost_list = []

    for _, row in returns_df.iterrows():
        exp_date = pd.Timestamp(row["expiration_date"])
        ret_strike = float(row["strike"])

        candidates = holidays_df[holidays_df["expiration_date"] == exp_date]

        if candidates.empty:
            roll_needed_list.append(False)
            rollover_cost_list.append(0.0)
            continue

        closest_date = candidates["date_only"].max()
        near_expiry = candidates[candidates["date_only"] == closest_date]

        strike_diffs = (near_expiry["strike"] - ret_strike).abs()
        best_idx = strike_diffs.idxmin()
        best_row = near_expiry.loc[best_idx]

        cost = float(best_row["high_price"])
        roll_needed_list.append(True)
        rollover_cost_list.append(cost)

    returns_df["roll_needed"] = roll_needed_list
    returns_df["rollover_cost"] = [round(x, 2) for x in rollover_cost_list]
    returns_df["premium_after_rollover"] = (returns_df["premium"] - returns_df["rollover_cost"]).round(2)
    returns_df["premium_yield_after_rollover_pct"] = (
        returns_df["premium_after_rollover"] / (0.7 * returns_df["strike"]) * 100
    ).round(2)
    returns_df["rollover_cost_pct"] = (
        returns_df["rollover_cost"] / returns_df["entry_spot"] * 100 / 0.7
    ).round(2)

    return returns_df


def main():
    print("=" * 60)
    print("NVDA ALL-MONTHS DATASET GENERATION")
    print(f"Target probability ITM: {TARGET_PROB_ITM}")
    print("=" * 60)

    print("\nLoading monthly options data...")
    options_df = load_monthly_options()
    print(f"  Loaded {len(options_df)} call option rows")
    print(f"  Months available: {options_df['date_only'].dt.to_period('M').nunique()}")

    print(f"\nSelecting one trade per month (target prob_itm={TARGET_PROB_ITM})...")
    selected = select_one_per_month(options_df)
    print(f"  Selected {len(selected)} monthly trades")

    print("\nBuilding return records...")
    rows = []
    for _, r in selected.iterrows():
        rec = build_return_row(r)
        if rec:
            rows.append(rec)

    returns_df = pd.DataFrame(rows)
    returns_df = returns_df.sort_values(["entry_date", "expiration_date"]).reset_index(drop=True)
    print(f"  Built {len(returns_df)} return records")

    for y in returns_df["year"].unique():
        mask = returns_df["year"] == y
        n = mask.sum()
        total_yield = returns_df.loc[mask, "premium_yield_pct"].sum()
        returns_df.loc[mask, "total_yield_pct_per_year"] = round(total_yield, 2)
        returns_df.loc[mask, "avg_yearly_yield_pct"] = round(total_yield / max(n, 1), 2)

    print("\nLoading holidays data for rollover costs...")
    holidays_df = load_holidays_data()
    if not holidays_df.empty:
        print(f"  Loaded {len(holidays_df)} holidays option records")
        returns_df = add_rollover_costs(returns_df, holidays_df)
    else:
        print("  No holidays data found, skipping rollover columns")
        returns_df["roll_needed"] = False
        returns_df["rollover_cost"] = 0.0
        returns_df["premium_after_rollover"] = returns_df["premium"]
        returns_df["premium_yield_after_rollover_pct"] = returns_df["premium_yield_pct"]
        returns_df["rollover_cost_pct"] = 0.0

    for y in returns_df["year"].unique():
        mask = returns_df["year"] == y
        n = mask.sum()
        borrow = round(returns_df.loc[mask, "rollover_cost_pct"].sum(), 2)
        avg_yield = returns_df.loc[mask, "avg_yearly_yield_pct"].iloc[0]
        lend = round((avg_yield * 12) / 70 * 100, 2)
        returns_df.loc[mask, "annualized_borrow_cost_pct"] = borrow
        returns_df.loc[mask, "annualized_lending_yield_pct"] = lend

    output_path = RETURNS_DIR / "NVDA_final_dataset_final.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    returns_df.to_csv(output_path, index=False)
    print(f"\nSaved to: {output_path}")

    print(f"\n{'='*60}")
    print(f"RESULTS: {len(returns_df)} rows")
    print(f"{'='*60}")

    n_liq = returns_df["is_liquidated"].sum()
    print(f"Liquidations: {n_liq}/{len(returns_df)} ({n_liq/len(returns_df)*100:.1f}%)")
    print(f"Avg probability ITM: {returns_df['probability_itm'].mean():.2f}")
    print()

    print(f"{'Year':<6} {'Months':>6} {'Borrow Cost%':>13} {'Lend Yield%':>12} {'Liquidations':>12}")
    print("-" * 55)
    for y in sorted(returns_df["year"].unique()):
        mask = returns_df["year"] == y
        n = mask.sum()
        borrow = returns_df.loc[mask, "rollover_cost_pct"].sum()
        avg_yield = returns_df.loc[mask, "avg_yearly_yield_pct"].iloc[0]
        lend = (avg_yield * 12) / 70 * 100
        liq = returns_df.loc[mask, "is_liquidated"].sum()
        print(f"{y:<6} {n:>6} {borrow:>12.2f}% {lend:>11.2f}% {liq:>12}")

    all_months = set()
    for _, r in returns_df.iterrows():
        d = pd.Timestamp(r["entry_date"])
        all_months.add((d.year, d.month))

    expected_months = set()
    for y in range(2016, 2026):
        for m in range(1, 13):
            expected_months.add((y, m))
    max_entry = pd.Timestamp(returns_df["entry_date"].max())
    expected_months = {(y, m) for y, m in expected_months if (y, m) <= (max_entry.year, max_entry.month)}

    missing = sorted(expected_months - all_months)
    if missing:
        print(f"\nStill missing {len(missing)} months:")
        for y, m in missing:
            print(f"  {y}-{m:02d}")
    else:
        print(f"\nAll months covered!")


if __name__ == "__main__":
    main()
