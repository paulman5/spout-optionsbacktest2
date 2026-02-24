#!/usr/bin/env python3
"""
Round all numeric values in final corrected TSLA file to 2 decimal places only
"""

import pandas as pd
import numpy as np

def round_final_corrected():
    """
    Round all numeric columns to exactly 2 decimal places
    """
    # Read final corrected file
    df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_final_corrected.csv')
    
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
    
    # Round each numeric column to exactly 2 decimal places
    for col in numeric_columns:
        if col in df.columns:
            # Round to exactly 2 decimal places
            df[col] = df[col].round(2)
            
            # Show sample of rounded values
            sample_values = df[col].dropna().head(3).tolist()
            print(f"Rounded {col}: sample values {sample_values}")
    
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
    output_file = '/Users/paulvanmierlo/spout-optionsbacktest/returns/TSLA_returns_with_rollover_4d_final_rounded.csv'
    df.to_csv(output_file, index=False)
    
    print(f"Final rounded data saved to: {output_file}")
    
    # Display sample of rounded data
    print("\nSample of final rounded data:")
    print(df.head(10))
    
    # Verify rounding - show that all values have exactly 2 decimal places
    print("\nVerification of 2-decimal rounding:")
    for col in numeric_columns:
        if col in df.columns:
            # Check if values have exactly 2 decimal places
            sample = df[col].dropna().head(5)
            for val in sample:
                if pd.notna(val):
                    decimal_str = f"{val:.2f}"
                    if float(decimal_str) != val:
                        print(f"WARNING: {col} value {val} is not exactly 2 decimal places")
    
    return df

if __name__ == "__main__":
    rounded_df = round_final_corrected()
