#!/usr/bin/env python3
"""
Recalculate IV and probability ITM for UBER 2025 monthly options
using greeks2.py and the mid/close price logic we use for TSLA.
"""

import pandas as pd
import numpy as np
import sys
from pathlib import Path

# Add the src directory to the path to import greeks2
sys.path.insert(0, str(Path(__file__).parent / "python-boilerplate" / "src" / "backtesting"))

from greeks2 import implied_volatility_call, probability_itm

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)


def calc_iv_prob(row):
    """Calculate IV and probability ITM for a single row."""
    try:
        # Only process call options
        if row.get("option_type") != "C":
            return row.get("implied_volatility", np.nan), row.get("probability_itm", np.nan)

        # Use mid_price if available and valid (> 0), otherwise try close_price
        C = None
        if pd.notna(row.get("mid_price")) and row["mid_price"] > 0:
            C = row["mid_price"]
        elif pd.notna(row.get("close_price")) and row["close_price"] > 0:
            C = row["close_price"]
        else:
            return np.nan, np.nan

        S = row["underlying_spot"]
        K = row["strike"]
        T = row["days_to_expiry"] / 365.0
        r = row["fedfunds_rate"] if pd.notna(row.get("fedfunds_rate")) else 0.02

        # Validate inputs
        if (
            pd.isna(C)
            or pd.isna(S)
            or pd.isna(K)
            or pd.isna(T)
            or C <= 0
            or S <= 0
            or K <= 0
            or T <= 0
        ):
            return np.nan, np.nan

        # For very small prices, use a minimum threshold
        if C < 0.01:
            return np.nan, np.nan

        # Check for impossible scenarios: call price cannot exceed spot price (for standard calls)
        # This would indicate data quality issues
        if C > S * 1.1:  # Allow 10% tolerance for rounding/calculation errors
            return np.nan, np.nan

        # Calculate implied volatility
        iv = implied_volatility_call(C, S, K, T, r)

        # If IV calculation failed, return NaN
        if pd.isna(iv) or iv <= 0:
            return np.nan, np.nan

        # Calculate probability ITM using the calculated IV
        prob = probability_itm(S, K, T, r, iv)

        return iv, prob
    except Exception:
        return np.nan, np.nan


def process_file(file_path: Path):
    """Process the 2025 UBER monthly file to calculate IV and probability ITM."""
    print(f"\n{'='*100}")
    print(f"PROCESSING: {file_path.name}")
    print(f"{'='*100}")

    # Load the file
    df = pd.read_csv(file_path)
    print(f"Total rows: {len(df):,}")
    if "option_type" in df.columns:
        print(f"Call options: {(df['option_type'] == 'C').sum():,}")
        print(f"Put options: {(df['option_type'] == 'P').sum():,}")
    print()

    # Count missing values before
    iv_missing_before = df["implied_volatility"].isna().sum() if "implied_volatility" in df.columns else len(df)
    prob_missing_before = df["probability_itm"].isna().sum() if "probability_itm" in df.columns else len(df)
    print(f"IV missing before: {iv_missing_before:,}")
    print(f"Probability ITM missing before: {prob_missing_before:,}")
    print()

    # Initialize columns if they don't exist
    if "implied_volatility" not in df.columns:
        df["implied_volatility"] = np.nan
    if "probability_itm" not in df.columns:
        df["probability_itm"] = np.nan

    # Calculate IV and probability ITM for all rows
    print("Calculating IV and probability ITM...")
    print("This may take a bit for the full file...")
    print()

    # Process in batches for progress tracking
    batch_size = 100
    total_rows = len(df)
    calculated_iv = 0
    calculated_prob = 0

    for i in range(0, total_rows, batch_size):
        batch = df.iloc[i : i + batch_size]

        for idx, row in batch.iterrows():
            # Calculate for ALL rows (recalculate even if values exist)
            iv, prob = calc_iv_prob(row)

            if pd.notna(iv):
                df.at[idx, "implied_volatility"] = iv
                calculated_iv += 1

            if pd.notna(prob):
                df.at[idx, "probability_itm"] = prob
                calculated_prob += 1

        if (i // batch_size) % 10 == 0:
            print(f"  Processed {min(i + batch_size, total_rows):,} / {total_rows:,} rows...")

    print()
    print("=" * 100)
    print("RESULTS")
    print("=" * 100)

    # Count after calculation
    iv_missing_after = df["implied_volatility"].isna().sum()
    prob_missing_after = df["probability_itm"].isna().sum()
    iv_valid = df["implied_volatility"].notna().sum()
    prob_valid = df["probability_itm"].notna().sum()

    print(f"IV calculated: {calculated_iv:,}")
    print(f"Probability ITM calculated: {calculated_prob:,}")
    print()
    print(f"IV missing after: {iv_missing_after:,}")
    print(f"IV valid: {iv_valid:,} ({iv_valid/len(df)*100:.1f}%)")
    print()
    print(f"Probability ITM missing after: {prob_missing_after:,}")
    print(f"Probability ITM valid: {prob_valid:,} ({prob_valid/len(df)*100:.1f}%)")
    print()

    # Save the file (in-place)
    print("Saving file...")
    df.to_csv(file_path, index=False)
    print(f"✅ Saved: {file_path}")
    print()


def main():
    """Main function to process just the 2025 UBER monthly file."""
    data_dir = Path("python-boilerplate/data/UBER/monthly")
    target_file = data_dir / "2025_options_pessimistic.csv"

    if not target_file.exists():
        print(f"❌ UBER 2025 file not found: {target_file}")
        return

    print("=" * 100)
    print("CALCULATING IV AND PROBABILITY ITM FOR UBER 2025 MONTHLY FILE")
    print("=" * 100)
    print()

    process_file(target_file)

    print("=" * 100)
    print("DONE")
    print("=" * 100)


if __name__ == "__main__":
    main()

