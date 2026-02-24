#!/usr/bin/env python3
"""
Remove the 4d_before columns from TSLA_returns_with_rollover_4d_updated.csv
"""

import pandas as pd

def remove_4d_columns():
    """
    Remove the 4d_before columns and keep only original data
    """
    # Read the updated file
    df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_updated.csv')
    
    # Columns to remove
    columns_to_remove = [
        'premium_4d_before',
        'premium_yield_pct_4d_before', 
        'close_price_4d_before',
        'underlying_spot_4d_before',
        'days_to_expiry_4d_before',
        'probability_itm_4d_before'
    ]
    
    print(f"Original columns: {list(df.columns)}")
    print(f"Columns to remove: {columns_to_remove}")
    
    # Remove the specified columns
    df_cleaned = df.drop(columns=columns_to_remove, errors='ignore')
    
    print(f"Remaining columns: {list(df_cleaned.columns)}")
    print(f"Original shape: {df.shape}")
    print(f"Cleaned shape: {df_cleaned.shape}")
    
    # Save the cleaned DataFrame
    output_file = '/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_cleaned.csv'
    df_cleaned.to_csv(output_file, index=False)
    
    print(f"Cleaned data saved to: {output_file}")
    
    # Display sample of cleaned data
    print("\nSample of cleaned data:")
    print(df_cleaned.head())
    
    return df_cleaned

if __name__ == "__main__":
    cleaned_df = remove_4d_columns()
