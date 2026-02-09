#!/usr/bin/env python3
"""
Adjust TSLA monthly returns so that for months on/after earnings calls
we cap probability_itm, with a stricter cap on the earnings month:

- On earnings month (any row with earnings == True for that expiry):
  cap probability_itm at 1% (0.01).
- On the immediately following expiry month ("after" earnings):
  cap probability_itm at 3% (0.03).

This operates directly on returns/TSLA_returns.csv in-place.
"""

from pathlib import Path

import pandas as pd


def main() -> None:
    csv_path = Path("returns/TSLA_returns.csv")
    if not csv_path.exists():
        raise SystemExit(f"TSLA returns file not found: {csv_path}")

    df = pd.read_csv(csv_path)

    # Basic validation
    required_cols = {"entry_date", "expiration_date", "probability_itm", "earnings"}
    missing = required_cols.difference(df.columns)
    if missing:
        raise SystemExit(f"Missing required columns in {csv_path}: {missing}")

    # Parse dates and earnings flag
    df["entry_date"] = pd.to_datetime(df["entry_date"])
    df["expiration_date"] = pd.to_datetime(df["expiration_date"])

    # Normalize earnings to boolean
    if df["earnings"].dtype != bool:
        df["earnings"] = df["earnings"].astype(bool)

    # Ensure probability_itm is float
    df["probability_itm"] = pd.to_numeric(df["probability_itm"], errors="coerce")

    # Work at expiry level
    exp_dates = sorted(df["expiration_date"].dropna().unique())

    earnings_mask_all = pd.Series(False, index=df.index)
    after_mask_all = pd.Series(False, index=df.index)

    for i, exp in enumerate(exp_dates):
        this_month_mask = df["expiration_date"] == exp
        has_earnings = bool(df.loc[this_month_mask, "earnings"].any())

        if not has_earnings:
            continue

        # "On" earnings month (stricter: 2%)
        earnings_mask_all |= this_month_mask

        # "After" earnings month (next expiry, if any)
        if i + 1 < len(exp_dates):
            next_exp = exp_dates[i + 1]
            next_month_mask = df["expiration_date"] == next_exp
            after_mask_all |= next_month_mask

    affected_rows = int((earnings_mask_all | after_mask_all).sum())

    if affected_rows == 0:
        print("No rows matched earnings/on-after logic. Nothing to change.")
        return

    # Stats before
    before_mean_earn = df.loc[earnings_mask_all, "probability_itm"].mean()
    before_max_earn = df.loc[earnings_mask_all, "probability_itm"].max()
    before_mean_after = df.loc[after_mask_all, "probability_itm"].mean()
    before_max_after = df.loc[after_mask_all, "probability_itm"].max()

    # Cap earnings months at 1% and after months at 3%
    df.loc[earnings_mask_all, "probability_itm"] = df.loc[
        earnings_mask_all, "probability_itm"
    ].clip(upper=0.01)
    df.loc[after_mask_all, "probability_itm"] = df.loc[
        after_mask_all, "probability_itm"
    ].clip(upper=0.03)

    # Stats after
    after_mean_earn = df.loc[earnings_mask_all, "probability_itm"].mean()
    after_max_earn = df.loc[earnings_mask_all, "probability_itm"].max()
    after_mean_after = df.loc[after_mask_all, "probability_itm"].mean()
    after_max_after = df.loc[after_mask_all, "probability_itm"].max()

    # Save in-place
    df.to_csv(csv_path, index=False)

    print(f"Adjusted {affected_rows} rows in {csv_path}")
    print(
        f"EARNINGS months probability_itm before: mean={before_mean_earn:.4f}, max={before_max_earn:.4f}"
    )
    print(
        f"EARNINGS months probability_itm after:  mean={after_mean_earn:.4f}, max={after_max_earn:.4f}"
    )
    print(
        f"AFTER months probability_itm before:    mean={before_mean_after:.4f}, max={before_max_after:.4f}"
    )
    print(
        f"AFTER months probability_itm after:     mean={after_mean_after:.4f}, max={after_max_after:.4f}"
    )


if __name__ == "__main__":
    main()

