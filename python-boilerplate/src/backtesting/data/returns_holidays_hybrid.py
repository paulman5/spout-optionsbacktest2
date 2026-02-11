#!/usr/bin/env python3
"""
Holidays borrowing for non-monthly weeks: use monthly options when we can,
and holidays (weekly) options only for weeks when we cannot sell monthly.
Outputs returns per stock in the same schema as returns/TICKER_returns.csv.

Requires probability_itm (and IV) to be calculated first for monthly and holidays
(e.g. run calculate_probability_itm_per_stock.py).

Usage:
  python returns_holidays_hybrid.py --ticker NVDA
  python returns_holidays_hybrid.py --ticker NVDA AAPL --out-dir ../returns
  python returns_holidays_hybrid.py --tickers-file tickers.txt --summary
"""

import sys
import argparse
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import date, timedelta

# Base path: from data/ -> python-boilerplate
BASE_PATH = Path(__file__).resolve().parent.parent.parent.parent
# Returns dir at repo root
RETURNS_DIR = BASE_PATH.parent / "returns" if (BASE_PATH.parent / "returns").exists() else BASE_PATH / "returns"


def is_third_friday(d: date) -> bool:
    """True if d is the 3rd Friday of the month."""
    first = d.replace(day=1)
    days_until_friday = (4 - first.weekday()) % 7
    first_friday = first + timedelta(days=days_until_friday)
    third_friday = first_friday + timedelta(days=14)
    return d == third_friday


def load_options_folder(ticker: str, folder: str) -> pd.DataFrame:
    """Load all *_options_pessimistic.csv from data/TICKER/folder/ into one DataFrame."""
    data_dir = BASE_PATH / "data" / ticker / folder
    if not data_dir.exists():
        return pd.DataFrame()

    dfs = []
    for fp in sorted(data_dir.glob("*_options_pessimistic.csv")):
        df = pd.read_csv(fp)
        dfs.append(df)
    if not dfs:
        return pd.DataFrame()
    out = pd.concat(dfs, ignore_index=True)
    out["date_only"] = pd.to_datetime(out["date_only"]).dt.date
    out["expiration_date"] = pd.to_datetime(out["expiration_date"]).dt.date
    out["_source"] = folder
    return out


def pick_best_strike_per_entry(df: pd.DataFrame, prob_lo: float = 0.03, prob_hi: float = 0.12,
                                otm_lo: float = 2.0, otm_hi: float = 10.0,
                                min_volume: int = 0) -> pd.DataFrame:
    """
    For each (date_only, expiration_date), pick one row: prefer probability_itm in [prob_lo, prob_hi]
    with max premium_yield_pct; else use otm_pct in [otm_lo, otm_hi] with max premium_yield_pct.
    """
    df = df[df["option_type"].str.upper() == "C"].copy()
    if min_volume > 0:
        df = df[df["volume"] >= min_volume]

    # Ensure numeric
    for col in ["premium_yield_pct", "probability_itm", "otm_pct"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    keys = ["date_only", "expiration_date"]
    if keys[0] not in df.columns or keys[1] not in df.columns:
        return pd.DataFrame()

    chosen_list = []
    for (ed, expd), g in df.groupby(keys):
        prob_ok = g["probability_itm"].notna() & (g["probability_itm"] >= prob_lo) & (g["probability_itm"] <= prob_hi)
        if prob_ok.any():
            idx = g[prob_ok]["premium_yield_pct"].idxmax()
            chosen_list.append(g.loc[[idx]])
            continue
        otm_ok = (g["otm_pct"] >= otm_lo) & (g["otm_pct"] <= otm_hi)
        if otm_ok.any():
            idx = g[otm_ok]["premium_yield_pct"].idxmax()
            chosen_list.append(g.loc[[idx]])
            continue
        idx = g["premium_yield_pct"].idxmax()
        chosen_list.append(g.loc[[idx]])

    if not chosen_list:
        return pd.DataFrame()
    return pd.concat(chosen_list, ignore_index=True)


def row_to_return(r: pd.Series, year: int) -> dict:
    """Build one return row in the same schema as returns CSV."""
    entry_spot = float(r["underlying_spot"])
    expiry_spot = float(r["underlying_spot_at_expiry"]) if pd.notna(r.get("underlying_spot_at_expiry")) else None
    if expiry_spot is None:
        expiry_spot = float(r.get("underlying_close_at_expiry", np.nan))
    if pd.isna(expiry_spot):
        return None

    strike = float(r["strike"])
    premium = float(r.get("premium", r.get("mid_price", r["close_price"])))
    premium_yield_pct = float(r["premium_yield_pct"])
    prob_itm = r.get("probability_itm")
    if pd.notna(prob_itm):
        prob_itm = round(float(prob_itm), 2)
    else:
        prob_itm = np.nan

    is_liquidated = expiry_spot > strike
    if is_liquidated:
        liquidation_depth = expiry_spot - strike
        liquidation_depth_pct = (liquidation_depth / strike) * 100
    else:
        liquidation_depth = 0.0
        liquidation_depth_pct = 0.0

    return {
        "year": year,
        "entry_date": r["date_only"],
        "expiration_date": r["expiration_date"],
        "days_to_expiry": float(r["days_to_expiry"]),
        "entry_spot": entry_spot,
        "strike": strike,
        "expiry_spot": expiry_spot,
        "probability_itm": prob_itm,
        "premium": premium,
        "premium_yield_pct": premium_yield_pct,
        "avg_yearly_yield_pct": np.nan,  # filled later
        "total_yield_pct_per_year": np.nan,
        "is_liquidated": is_liquidated,
        "liquidation_depth": liquidation_depth,
        "liquidation_depth_pct": round(liquidation_depth_pct, 2),
        "earnings": False,  # optional: could add earnings calendar
        "source": r.get("_source", ""),
    }


def build_hybrid_returns(ticker: str, prob_lo: float = 0.03, prob_hi: float = 0.12,
                        min_volume: int = 0) -> pd.DataFrame:
    """
    Monthly: use for all monthly cycles (entry dates that lead to 3rd Friday expiration).
    Holidays: use for all holidays rows (these are by definition non-monthly weeks).
    Combine and dedupe: if the same (entry_date, expiration_date) appears in both, prefer monthly.
    """
    monthly_df = load_options_folder(ticker, "monthly")
    holidays_df = load_options_folder(ticker, "holidays")

    if monthly_df.empty and holidays_df.empty:
        return pd.DataFrame()

    # Pick best strike per (entry_date, expiration_date) in each source
    monthly_picked = pick_best_strike_per_entry(monthly_df, prob_lo=prob_lo, prob_hi=prob_hi, min_volume=min_volume) if not monthly_df.empty else pd.DataFrame()
    holidays_picked = pick_best_strike_per_entry(holidays_df, prob_lo=prob_lo, prob_hi=prob_hi, min_volume=min_volume) if not holidays_df.empty else pd.DataFrame()

    # Holidays: only include weeks that are NOT monthly expiration weeks (expiration not 3rd Friday)
    if not holidays_picked.empty:
        holidays_picked["_exp_is_third_friday"] = holidays_picked["expiration_date"].apply(is_third_friday)
        holidays_picked = holidays_picked[~holidays_picked["_exp_is_third_friday"]].drop(columns=["_exp_is_third_friday"], errors="ignore")

    # Build return rows: monthly first, then add holidays that don't overlap (by entry_date + expiration_date)
    monthly_keys = set()
    if not monthly_picked.empty:
        monthly_keys = set(zip(monthly_picked["date_only"], monthly_picked["expiration_date"]))

    rows = []
    for _, r in monthly_picked.iterrows():
        year = r["date_only"].year if hasattr(r["date_only"], "year") else pd.Timestamp(r["date_only"]).year
        rec = row_to_return(r, year)
        if rec:
            rows.append(rec)

    for _, r in holidays_picked.iterrows():
        key = (r["date_only"], r["expiration_date"])
        if key in monthly_keys:
            continue
        year = r["date_only"].year if hasattr(r["date_only"], "year") else pd.Timestamp(r["date_only"]).year
        rec = row_to_return(r, year)
        if rec:
            rows.append(rec)

    if not rows:
        return pd.DataFrame()

    out = pd.DataFrame(rows)
    out = out.sort_values(["entry_date", "expiration_date"]).reset_index(drop=True)

    # Fill avg_yearly_yield_pct and total_yield_pct_per_year per year
    for y in out["year"].unique():
        mask = out["year"] == y
        n = mask.sum()
        total_yield = out.loc[mask, "premium_yield_pct"].sum()
        out.loc[mask, "total_yield_pct_per_year"] = round(total_yield, 2)
        out.loc[mask, "avg_yearly_yield_pct"] = round(total_yield / max(n, 1), 2)

    return out


def main():
    parser = argparse.ArgumentParser(description="Holidays borrowing hybrid returns per stock")
    parser.add_argument("--ticker", nargs="+", help="One or more tickers")
    parser.add_argument("--tickers-file", help="File with one ticker per line")
    parser.add_argument("--out-dir", type=Path, default=RETURNS_DIR, help="Output directory for CSVs")
    parser.add_argument("--prob-lo", type=float, default=0.03, help="Target probability_itm lower bound")
    parser.add_argument("--prob-hi", type=float, default=0.12, help="Target probability_itm upper bound")
    parser.add_argument("--min-volume", type=int, default=0)
    parser.add_argument("--summary", action="store_true", help="Write summary CSV per stock")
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

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("HYBRID RETURNS: MONTHLY + HOLIDAYS BORROWING (NON-MONTHLY WEEKS)")
    print("=" * 60)
    print(f"Tickers: {tickers}")
    print(f"Output: {out_dir}")
    print()

    summary_rows = []
    for ticker in tickers:
        df = build_hybrid_returns(ticker, prob_lo=args.prob_lo, prob_hi=args.prob_hi, min_volume=args.min_volume)
        if df.empty:
            print(f"  {ticker}: no data")
            continue

        out_path = out_dir / f"{ticker}_returns_holidays_hybrid.csv"
        df_out = df.copy()
        df_out.to_csv(out_path, index=False)
        n_monthly = (df.get("source", pd.Series()) == "monthly").sum() if "source" in df.columns else 0
        n_holidays = (df.get("source", pd.Series()) == "holidays").sum() if "source" in df.columns else 0
        print(f"  {ticker}: {len(df)} rows (monthly ~{n_monthly}, holidays ~{n_holidays}) -> {out_path.name}")

        if args.summary:
            by_year = df_out.groupby("year").agg(
                cycles=("entry_date", "count"),
                total_yield_pct=("premium_yield_pct", "sum"),
                liquidations=("is_liquidated", "sum"),
            ).reset_index()
            # avg_yearly_yield_pct = mean of (sum of premium_yield_pct per year)
            avg_yield = by_year["total_yield_pct"].mean()
            summary_rows.append({
                "ticker": ticker,
                "total_cycles": len(df_out),
                "avg_yearly_yield_pct": round(avg_yield, 2),
                "total_yield_all_years": round(by_year["total_yield_pct"].sum(), 2),
                "n_years": len(by_year),
            })

    if args.summary and summary_rows:
        summary_path = out_dir / "holidays_hybrid_summary.csv"
        pd.DataFrame(summary_rows).to_csv(summary_path, index=False)
        print(f"\nSummary -> {summary_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()
