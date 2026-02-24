#!/usr/bin/env python3
"""
Recalculate TSLA rollover costs using the holidays folder data (4 days before expiry).

For each row where roll_needed=True, looks up the same strike in the holidays
pessimistic data for the expiration_date. The rollover cost is the premium
(mid_price) of the option 4 trading days before expiry.
"""

import pandas as pd
import numpy as np
from pathlib import Path

BASE = Path(__file__).resolve().parent
RETURNS_CSV = BASE / "returns" / "TSLA_returns_with_rollover_4d.csv"
HOLIDAYS_DIR = BASE / "python-boilerplate" / "data" / "TSLA" / "holidays"

# Load returns
ret = pd.read_csv(RETURNS_CSV)
print(f"Loaded {len(ret)} rows from returns file")

# Load all holidays data into one DataFrame
all_holidays = []
for year in range(2016, 2026):
    path = HOLIDAYS_DIR / f"{year}_options_pessimistic.csv"
    if path.exists():
        df = pd.read_csv(path)
        all_holidays.append(df)
        print(f"  Loaded {len(df)} rows from {year}_options_pessimistic.csv")
    else:
        print(f"  WARNING: {path.name} not found")

hol = pd.concat(all_holidays, ignore_index=True)
print(f"\nTotal holidays data: {len(hol)} rows")

# Build a lookup: (expiration_date, strike) -> premium
# The holidays data has one date per expiry (the 4-days-before date)
hol_lookup = {}
for _, row in hol.iterrows():
    key = (row['expiration_date'], round(row['strike'], 4))
    hol_lookup[key] = {
        'premium': row['premium'],
        'close_price': row['close_price'],
        'date_only': row['date_only'],
    }

print(f"Built lookup with {len(hol_lookup)} entries\n")

# Recalculate rollover costs
updated = 0
not_found = 0
for idx, row in ret.iterrows():
    if not row['roll_needed']:
        continue

    exp_date = row['expiration_date']
    strike = round(row['strike'], 4)

    # Try exact match first
    key = (exp_date, strike)
    match = hol_lookup.get(key)

    # If no exact match, try nearest strike for same expiry (within 5% of strike value)
    if match is None:
        best_key = None
        best_diff = float('inf')
        max_tolerance = strike * 0.05  # 5% of strike value
        for k in hol_lookup:
            if k[0] == exp_date:
                diff = abs(k[1] - strike)
                if diff < best_diff and diff < max_tolerance:
                    best_diff = diff
                    best_key = k
        if best_key is not None:
            match = hol_lookup[best_key]
            print(f"  NOTE: Fuzzy match for {exp_date} strike={strike:.4f} -> {best_key[1]:.4f} (diff={best_diff:.4f})")

    # If still no match, the strike is beyond the available range — option is worthless
    if match is None:
        # Check if the expiry exists at all in holidays data
        has_expiry = any(k[0] == exp_date for k in hol_lookup)
        if has_expiry:
            match = {'premium': 0.0, 'close_price': 0.0, 'date_only': 'N/A (strike beyond range, assumed 0)'}
            print(f"  NOTE: Strike {strike:.4f} beyond available range for {exp_date}, assuming rollover cost = 0")

    if match is not None:
        old_cost = row['rollover_cost']
        new_cost = match['premium']
        entry_spot = row['entry_spot']

        ret.at[idx, 'rollover_cost'] = round(new_cost, 4)
        ret.at[idx, 'premium_after_rollover'] = round(row['premium'] - new_cost, 4)
        ret.at[idx, 'rollover_cost_pct'] = round(new_cost / entry_spot * 100, 4) if entry_spot > 0 else 0.0
        ret.at[idx, 'premium_yield_after_rollover_pct'] = round((row['premium'] - new_cost) / entry_spot * 100, 4) if entry_spot > 0 else 0.0

        if abs(old_cost - new_cost) > 0.0001:
            print(f"  {exp_date} strike={strike:.4f}: old_cost={old_cost:.4f} -> new_cost={new_cost:.4f} (date={match['date_only']})")
        updated += 1
    else:
        print(f"  WARNING: No match for {exp_date} strike={strike:.4f}")
        not_found += 1

print(f"\nUpdated: {updated}, Not found: {not_found}")

# Save
ret.to_csv(RETURNS_CSV, index=False)
print(f"Saved -> {RETURNS_CSV}")
