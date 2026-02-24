#!/usr/bin/env python3
"""
Round all numeric values in TSLA corrected file to 2 decimal places max
"""

import pandas as pd
import numpy as np

def round_tsla_corrected():
    """
    Round all numeric columns to 2 decimal places maximum
    """
    # Read corrected file
    df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_corrected.csv')
    
    print(f"Original data shape: {df.shape}")
    print(f"Original columns: {list(df.columns)}")
    
    # Identify numeric columns (excluding date columns and boolean columns)
    numeric_columns = []
    for col in df.columns:
        if df[col].dtype in ['float64', 'int64', 'float32', 'int32']:
            # Skip year and days_to_expiry as they should remain integers
            if col not in ['year', 'days_to_expiry']:
                numeric_columns.append(col)
    
    print(f"Numeric columns to round: {numeric_columns}")
    
    # Round each numeric column to 2 decimal places
    for col in numeric_columns:
        if col in df.columns:
            # Handle NaN values properly
            df[col] = df[col].round(2)
            print(f"Rounded {col}: sample values {df[col].dropna().head(3).tolist()}")
    
    # Ensure year and days_to_expiry remain integers
    if 'year' in df.columns:
        df['year'] = df['year'].astype(int)
    if 'days_to_expiry' in df.columns:
        df['days_to_expiry'] = df['days_to_expiry'].astype(int)
    
    # Handle boolean columns (is_liquidated, roll_needed)
    boolean_columns = ['is_liquidated', 'roll_needed']
    for col in boolean_columns:
        if col in df.columns:
            # Convert to proper boolean format
            df[col] = df[col].astype(bool)
            print(f"Converted {col} to boolean: {df[col].dropna().unique()}")
    
    print(f"Final data shape: {df.shape}")
    
    # Save rounded DataFrame
    output_file = '/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_final.csv'
    df.to_csv(output_file, index=False)
    
    print(f"Rounded data saved to: {output_file}")
    
    # Display sample of rounded data
    print("\nSample of rounded data:")
    print(df.head(10))
    
    # Show rounding statistics
    print("\nRounding summary:")
    for col in numeric_columns:
        if col in df.columns:
            original_data = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_corrected.csv')[col]
            rounded_data = df[col]
            
            # Calculate differences
            diff = rounded_data - original_data
            max_diff = diff.abs().max()
            mean_diff = diff.abs().mean()
            
            if max_diff > 0.001:  # Only show if there were actual rounding changes
                print(f"{col}: max rounding change = {max_diff:.6f}, mean change = {mean_diff:.6f}")
    
    return df

if __name__ == "__main__":
    rounded_df = round_tsla_corrected()
