#!/usr/bin/env python3
"""
Update TSLA_returns_with_rollover_4d.csv with premium data from holidays folder
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta

def parse_tsla_ticker(ticker):
    """
    Parse TSLA ticker to extract strike and expiration
    Example: O:TSLA251110C00075000 -> strike=75.0, expiry=2025-01-10
    """
    try:
        parts = ticker.split(':')
        if len(parts) < 2:
            return None, None
            
        option_part = parts[1]
        
        # Extract date: 251110 -> 2025-01-10
        date_part = option_part[4:10]
        year = 2000 + int(date_part[:2])
        month = int(date_part[2:4])
        day = int(date_part[4:6])
        expiry_date = datetime(year, month, day)
        
        # Extract strike: 00075000 -> 75.0
        strike_part = option_part[11:]  # Skip 'TSLA251110C'
        strike = float(strike_part) / 1000
        
        return strike, expiry_date
        
    except Exception as e:
        print(f"Error parsing ticker {ticker}: {e}")
        return None, None

def find_matching_option_data(holidays_df, target_expiry, target_strike):
    """
    Find matching option data in holidays DataFrame
    """
    # Convert target_expiry to date string format
    target_expiry_str = target_expiry.strftime('%Y-%m-%d')
    
    # Filter for matching expiration date and strike
    matches = holidays_df[
        (holidays_df['expiration_date'] == target_expiry_str) & 
        (abs(holidays_df['strike'] - target_strike) < 0.01)  # Allow small floating point differences
    ]
    
    if not matches.empty:
        return matches.iloc[0]  # Return first match
    
    return None

def update_tsla_4d_with_holidays():
    """
    Update TSLA_returns_with_rollover_4d.csv with data from holidays folder
    """
    # Read the existing TSLA 4d data
    tsla_4d_df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d.csv')
    
    # Read the holidays data
    holidays_df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/python-boilerplate/data/TSLA/holidays/2025_options_pessimistic.csv')
    
    print(f"Loaded {len(tsla_4d_df)} rows from TSLA_returns_with_rollover_4d.csv")
    print(f"Loaded {len(holidays_df)} rows from holidays data")
    
    # Add new columns for 4-day-before data
    new_columns = [
        'premium_4d_before', 'premium_yield_pct_4d_before', 
        'close_price_4d_before', 'underlying_spot_4d_before',
        'days_to_expiry_4d_before', 'probability_itm_4d_before'
    ]
    
    for col in new_columns:
        tsla_4d_df[col] = None
    
    # Process each row in TSLA 4d data
    updated_count = 0
    for index, row in tsla_4d_df.iterrows():
        try:
            entry_date = pd.to_datetime(row['entry_date'])
            expiry_date = pd.to_datetime(row['expiration_date'])
            strike = row['strike']
            
            # Calculate 4 days before expiry
            expiry_minus_4d = expiry_date - timedelta(days=4)
            
            print(f"Processing row {index + 1}/{len(tsla_4d_df)}: {entry_date.strftime('%Y-%m-%d')} -> {expiry_date.strftime('%Y-%m-%d')}, Strike: {strike}")
            print(f"Looking for data 4 days before expiry: {expiry_minus_4d.strftime('%Y-%m-%d')}")
            
            # Find matching option data in holidays file
            match_data = find_matching_option_data(holidays_df, expiry_date, strike)
            
            if match_data is not None:
                print(f"Found match: premium={match_data['premium']}, close_price={match_data['close_price']}")
                
                # Update the row with 4-day-before data
                tsla_4d_df.at[index, 'premium_4d_before'] = match_data['premium']
                tsla_4d_df.at[index, 'premium_yield_pct_4d_before'] = match_data['premium_yield_pct']
                tsla_4d_df.at[index, 'close_price_4d_before'] = match_data['close_price']
                tsla_4d_df.at[index, 'underlying_spot_4d_before'] = match_data['underlying_spot']
                tsla_4d_df.at[index, 'days_to_expiry_4d_before'] = match_data['days_to_expiry']
                tsla_4d_df.at[index, 'probability_itm_4d_before'] = match_data['probability_itm']
                
                updated_count += 1
            else:
                print(f"No match found for expiry {expiry_date.strftime('%Y-%m-%d')}, strike {strike}")
                
                # Try to find closest strike if exact match not found
                expiry_matches = holidays_df[holidays_df['expiration_date'] == expiry_date.strftime('%Y-%m-%d')]
                
                if not expiry_matches.empty:
                    # Find closest strike
                    closest_idx = (expiry_matches['strike'] - strike).abs().idxmin()
                    closest_match = expiry_matches.loc[closest_idx]
                    
                    print(f"Using closest strike: {closest_match['strike']} (target: {strike})")
                    
                    tsla_4d_df.at[index, 'premium_4d_before'] = closest_match['premium']
                    tsla_4d_df.at[index, 'premium_yield_pct_4d_before'] = closest_match['premium_yield_pct']
                    tsla_4d_df.at[index, 'close_price_4d_before'] = closest_match['close_price']
                    tsla_4d_df.at[index, 'underlying_spot_4d_before'] = closest_match['underlying_spot']
                    tsla_4d_df.at[index, 'days_to_expiry_4d_before'] = closest_match['days_to_expiry']
                    tsla_4d_df.at[index, 'probability_itm_4d_before'] = closest_match['probability_itm']
                    
                    updated_count += 1
            
        except Exception as e:
            print(f"Error processing row {index}: {e}")
            continue
    
    print(f"\nUpdated {updated_count} out of {len(tsla_4d_df)} rows")
    
    # Save the updated DataFrame
    output_file = '/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_updated.csv'
    tsla_4d_df.to_csv(output_file, index=False)
    
    print(f"Updated data saved to: {output_file}")
    
    # Display sample of updated data
    print("\nSample of updated data:")
    sample_columns = [
        'entry_date', 'expiration_date', 'strike', 'premium',
        'premium_4d_before', 'premium_yield_pct_4d_before', 
        'close_price_4d_before', 'underlying_spot_4d_before'
    ]
    
    # Show rows that were updated
    updated_rows = tsla_4d_df[tsla_4d_df['premium_4d_before'].notna()]
    print(updated_rows[sample_columns].head(10))
    
    return tsla_4d_df

if __name__ == "__main__":
    updated_df = update_tsla_4d_with_holidays()
