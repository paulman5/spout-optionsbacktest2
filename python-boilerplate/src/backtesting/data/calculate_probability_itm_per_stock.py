#!/usr/bin/env python3
"""
Calculate implied_volatility and probability_itm for individual stocks.

Runs on both monthly and holidays options CSVs for each ticker.
Use this before computing hybrid returns (monthly + holidays borrowing for non-monthly weeks).

Usage:
  python calculate_probability_itm_per_stock.py --ticker NVDA
  python calculate_probability_itm_per_stock.py --ticker NVDA AAPL --folders monthly holidays
  python calculate_probability_itm_per_stock.py --tickers-file tickers.txt
"""

import sys
import argparse
import pandas as pd
import numpy as np
from pathlib import Path
from glob import glob
import importlib.util

# Base path: from data/ -> python-boilerplate
BASE_PATH = Path(__file__).resolve().parent.parent.parent.parent

# Import greeks2
greeks2_path = Path(__file__).resolve().parent.parent / "greeks2.py"
spec = importlib.util.spec_from_file_location("greeks2", greeks2_path)
greeks2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(greeks2)

implied_volatility_call = greeks2.implied_volatility_call
probability_itm = greeks2.probability_itm
black_scholes_call = greeks2.black_scholes_call


def calc_iv_prob_row(row, price_col="mid_price"):
    """Compute (iv, prob_itm) for one row. Uses price_col (mid_price or close_price)."""
    try:
        C = row[price_col]
        S = row["underlying_spot"]
        K = row["strike"]
        T = row["T"]
        r = row["fedfunds_rate"] if pd.notna(row.get("fedfunds_rate")) else 0.02

        if pd.isna(C) or pd.isna(S) or pd.isna(K) or pd.isna(T) or C <= 0 or S <= 0 or K <= 0 or T <= 0:
            return np.nan, np.nan

        intrinsic = max(S - K, 0)
        if C < intrinsic:
            pass  # still try IV

        iv = implied_volatility_call(C, S, K, T, r)

        if pd.isna(iv) or iv <= 0:
            if S > K and C >= intrinsic * 0.95:
                time_value = C - intrinsic
                if time_value > 0:
                    for test_iv in [0.5, 1.0, 2.0, 5.0]:
                        bs = black_scholes_call(S, K, T, r, test_iv)
                        if abs(bs - C) < max(C * 0.05, 0.10):
                            iv = test_iv
                            break
            if pd.isna(iv) or iv <= 0:
                return np.nan, np.nan

        prob = probability_itm(S, K, T, r, iv)
        return iv, prob
    except Exception:
        return np.nan, np.nan


def process_csv(file_path: Path, use_mid_price: bool = True, verbose: bool = True) -> bool:
    """Load CSV, compute IV and probability_itm, save. Returns True if OK."""
    df = pd.read_csv(file_path)

    if "mid_price" not in df.columns:
        if "high_price" in df.columns and "low_price" in df.columns:
            df["mid_price"] = (df["high_price"] + df["low_price"]) / 2.0
        else:
            df["mid_price"] = df["close_price"]

    price_col = "mid_price" if use_mid_price else "close_price"
    for c in [price_col, "underlying_spot", "strike", "days_to_expiry"]:
        if c not in df.columns:
            if verbose:
                print(f"   ❌ Missing column: {c}")
            return False

    if "fedfunds_rate" not in df.columns or df["fedfunds_rate"].isna().all():
        df["fedfunds_rate"] = 0.02

    df["T"] = df["days_to_expiry"] / 365.0

    iv_prob = df.apply(lambda r: calc_iv_prob_row(r, price_col), axis=1)
    df["implied_volatility"] = [x[0] for x in iv_prob]
    df["probability_itm"] = [x[1] for x in iv_prob]
    df = df.drop(columns=["T"])

    df["implied_volatility"] = df["implied_volatility"].round(4)
    df["probability_itm"] = df["probability_itm"].round(4)

    if verbose:
        n_iv = df["implied_volatility"].notna().sum()
        n_prob = df["probability_itm"].notna().sum()
        print(f"   IV valid: {n_iv}/{len(df)}, Prob ITM valid: {n_prob}/{len(df)}")

    df.to_csv(file_path, index=False)
    return True


def run_ticker(ticker: str, folders: list, use_mid_price: bool = True, verbose: bool = True) -> int:
    """Process all *_options_pessimistic.csv in each folder for ticker. Returns number of files processed."""
    data_dir = BASE_PATH / "data" / ticker
    if not data_dir.exists():
        if verbose:
            print(f"⚠️  No data dir: {data_dir}")
        return 0

    count = 0
    for folder in folders:
        dir_path = data_dir / folder
        if not dir_path.exists():
            if verbose:
                print(f"⚠️  No folder: {dir_path}")
            continue
        csv_files = sorted(dir_path.glob("*_options_pessimistic.csv"))
        for fp in csv_files:
            if verbose:
                print(f"   {fp.relative_to(BASE_PATH)}")
            if process_csv(fp, use_mid_price=use_mid_price, verbose=verbose):
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description="Calculate probability_itm (and IV) for stocks")
    parser.add_argument("--ticker", nargs="+", help="One or more tickers (e.g. NVDA AAPL)")
    parser.add_argument("--tickers-file", help="Path to file with one ticker per line")
    parser.add_argument("--folders", nargs="+", default=["monthly", "holidays"],
                        help="Folders under data/TICKER/ (default: monthly holidays)")
    parser.add_argument("--close-price", action="store_true", help="Use close_price instead of mid_price")
    parser.add_argument("-q", "--quiet", action="store_true", help="Less output")
    args = parser.parse_args()

    tickers = []
    if args.ticker:
        tickers.extend(args.ticker)
    if args.tickers_file:
        p = Path(args.tickers_file)
        if p.exists():
            tickers.extend([ln.strip() for ln in p.read_text().splitlines() if ln.strip()])
    if not tickers:
        print("Provide --ticker TICKER [TICKER ...] or --tickers-file path")
        sys.exit(1)

    use_mid = not args.close_price
    verbose = not args.quiet

    print("=" * 60)
    print("CALCULATE PROBABILITY_ITM PER STOCK")
    print("=" * 60)
    print(f"Tickers: {tickers}")
    print(f"Folders: {args.folders}")
    print(f"Price: {'mid_price' if use_mid else 'close_price'}")
    print()

    total = 0
    for ticker in tickers:
        print(f"--- {ticker} ---")
        n = run_ticker(ticker, args.folders, use_mid_price=use_mid, verbose=verbose)
        total += n
        print()

    print(f"✅ Done. Processed {total} files.")


if __name__ == "__main__":
    main()
