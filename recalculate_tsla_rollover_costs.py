#!/usr/bin/env python3
"""
Recalculate TSLA rollover costs using holidays data
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta

def parse_tsla_ticker(ticker):
    """
    Parse TSLA ticker to extract strike and expiration
    Example: O:TSLA241115C00300000 -> strike=300.0, expiry=2024-11-15
    """
    try:
        parts = ticker.split(':')
        if len(parts) < 2:
            return None, None
            
        option_part = parts[1]
        
        # Extract date: 241115 -> 2024-11-15
        date_part = option_part[4:10]
        year = 2000 + int(date_part[:2])
        month = int(date_part[2:4])
        day = int(date_part[4:6])
        expiry_date = datetime(year, month, day)
        
        # Extract strike: 00300000 -> 300.0
        strike_part = option_part[11:]  # Skip 'TSLA241115C'
        strike = float(strike_part) / 1000
        
        return strike, expiry_date
        
    except Exception as e:
        print(f"Error parsing ticker {ticker}: {e}")
        return None, None

def find_rollover_cost(holidays_df, target_expiry, target_strike):
    """
    Find rollover cost from holidays data (high price 4 days before expiry)
    """
    # Convert target_expiry to date string format
    target_expiry_str = target_expiry.strftime('%Y-%m-%d')
    
    # Filter for matching expiration date and strike
    matches = holidays_df[
        (holidays_df['expiration_date'] == target_expiry_str) & 
        (abs(holidays_df['strike'] - target_strike) < 0.01)  # Allow small floating point differences
    ]
    
    if not matches.empty:
        match = matches.iloc[0]
        # Use high_price as rollover cost (maximum cost to close position)
        return match['high_price']
    
    # If no exact match, try closest strike
    expiry_matches = holidays_df[holidays_df['expiration_date'] == target_expiry_str]
    
    if not expiry_matches.empty:
        # Find closest strike
        closest_idx = (expiry_matches['strike'] - target_strike).abs().idxmin()
        closest_match = expiry_matches.loc[closest_idx]
        
        print(f"Using closest strike: {closest_match['strike']} (target: {target_strike}) for expiry {target_expiry_str}")
        return closest_match['high_price']
    
    return None

def recalculate_tsla_rollover_costs():
    """
    Recalculate TSLA rollover costs using holidays data
    """
    # Read cleaned TSLA data
    tsla_df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_cleaned.csv')
    
    # Read all holidays data files
    holidays_files = [
        '/Users/paulvanmierlo/spout-optionsbacktest/python-boilerplate/data/TSLA/holidays/2024_options_pessimistic.csv',
        '/Users/paulvanmierlo/spout-optionsbacktest/python-boilerplate/data/TSLA/holidays/2025_options_pessimistic.csv'
    ]
    
    # Combine all holidays data
    holidays_dfs = []
    for file_path in holidays_files:
        try:
            df = pd.read_csv(file_path)
            holidays_dfs.append(df)
            print(f"Loaded {len(df)} rows from {file_path}")
        except Exception as e:
            print(f"Error loading {file_path}: {e}")
    
    if holidays_dfs:
        holidays_df = pd.concat(holidays_dfs, ignore_index=True)
        print(f"Combined holidays data: {len(holidays_df)} rows")
    else:
        print("No holidays data loaded")
        return tsla_df
    
    # Store original rollover costs for comparison
    original_rollover_costs = tsla_df['rollover_cost'].copy()
    
    # Recalculate rollover costs
    updated_count = 0
    for index, row in tsla_df.iterrows():
        try:
            entry_date = pd.to_datetime(row['entry_date'])
            expiry_date = pd.to_datetime(row['expiration_date'])
            strike = row['strike']
            original_cost = row['rollover_cost']
            
            print(f"\nProcessing row {index + 1}/{len(tsla_df)}: {entry_date.strftime('%Y-%m-%d')} -> {expiry_date.strftime('%Y-%m-%d')}, Strike: {strike}")
            print(f"Original rollover cost: {original_cost}")
            
            # Find rollover cost from holidays data
            new_rollover_cost = find_rollover_cost(holidays_df, expiry_date, strike)
            
            if new_rollover_cost is not None:
                print(f"New rollover cost (from holidays): {new_rollover_cost}")
                
                # Update rollover cost
                tsla_df.at[index, 'rollover_cost'] = new_rollover_cost
                
                # Recalculate premium after rollover
                premium = row['premium']
                new_premium_after_rollover = premium - new_rollover_cost
                tsla_df.at[index, 'premium_after_rollover'] = new_premium_after_rollover
                
                # Recalculate rollover cost percentage
                loan_amount = 0.7 * strike
                if loan_amount > 0:
                    new_rollover_cost_pct = (new_rollover_cost / loan_amount) * 100
                    tsla_df.at[index, 'rollover_cost_pct'] = new_rollover_cost_pct
                
                # Recalculate premium yield after rollover
                if loan_amount > 0:
                    new_premium_yield_after_rollover = (new_premium_after_rollover / loan_amount) * 100
                    tsla_df.at[index, 'premium_yield_after_rollover_pct'] = new_premium_yield_after_rollover
                
                updated_count += 1
                
                # Show comparison
                print(f"Comparison:")
                print(f"  Original: rollover_cost={original_cost:.2f}, premium_after_rollover={row['premium_after_rollover']:.2f}")
                print(f"  New:      rollover_cost={new_rollover_cost:.2f}, premium_after_rollover={new_premium_after_rollover:.2f}")
                print(f"  Difference: {new_rollover_cost - original_cost:.2f}")
                
            else:
                print(f"No holidays data found for expiry {expiry_date.strftime('%Y-%m-%d')}, strike {strike}")
                
        except Exception as e:
            print(f"Error processing row {index}: {e}")
            continue
    
    print(f"\nUpdated {updated_count} out of {len(tsla_df)} rows")
    
    # Save updated DataFrame
    output_file = '/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_corrected.csv'
    tsla_df.to_csv(output_file, index=False)
    
    print(f"Corrected data saved to: {output_file}")
    
    # Show summary of changes
    print("\nSummary of rollover cost changes:")
    changes = tsla_df['rollover_cost'] - original_rollover_costs
    print(f"Mean change: {changes.mean():.2f}")
    print(f"Max change: {changes.max():.2f}")
    print(f"Min change: {changes.min():.2f}")
    print(f"Rows increased: {(changes > 0).sum()}")
    print(f"Rows decreased: {(changes < 0).sum()}")
    print(f"Rows unchanged: {(changes == 0).sum()}")
    
    # Display sample of corrected data
    print("\nSample of corrected data:")
    sample_columns = [
        'entry_date', 'expiration_date', 'strike', 'premium',
        'rollover_cost', 'premium_after_rollover', 'rollover_cost_pct'
    ]
    
    # Show rows with significant changes
    significant_changes = tsla_df[abs(changes) > 1.0]
    if not significant_changes.empty:
        print("Rows with significant changes (> $1.00):")
        print(significant_changes[sample_columns].head(10))
    else:
        print("No significant changes found")
    
    return tsla_df

if __name__ == "__main__":
    corrected_df = recalculate_tsla_rollover_costs()
