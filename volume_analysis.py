import pandas as pd
import numpy as np

def analyze_volume_liquidity():
    # Load the SPY options data
    df = pd.read_csv('/Users/paulvanmierlo/spout-optionsbacktest/python-boilerplate/data/SPY/monthly/2025_options_pessimistic.csv')
    
    # Convert date_only to datetime
    df['date_only'] = pd.to_datetime(df['date_only'])
    
    # Basic volume statistics
    print("=== SPY Options Volume Analysis ===")
    print(f"Total contracts in dataset: {len(df):,}")
    print(f"Total daily volume across all contracts: {df['volume'].sum():,}")
    print(f"Average daily volume per contract: {df['volume'].mean():.1f}")
    print(f"Median daily volume per contract: {df['volume'].median():.1f}")
    
    # Volume distribution
    print(f"\n=== Volume Distribution ===")
    print(f"Contracts with >1000 daily volume: {(df['volume'] > 1000).sum():,}")
    print(f"Contracts with >500 daily volume: {(df['volume'] > 500).sum():,}")
    print(f"Contracts with >100 daily volume: {(df['volume'] > 100).sum():,}")
    print(f"Contracts with >50 daily volume: {(df['volume'] > 50).sum():,}")
    print(f"Contracts with 0 volume: {(df['volume'] == 0).sum():,}")
    
    # Volume by strike ranges (ATM vs OTM)
    print(f"\n=== Volume by Strike Proximity ===")
    # Calculate moneyness (assuming we have underlying_close)
    df['moneyness'] = df['strike'] / df['underlying_close']
    
    atm_contracts = df[(df['moneyness'] >= 0.95) & (df['moneyness'] <= 1.05)]
    near_atm = df[(df['moneyness'] >= 0.90) & (df['moneyness'] <= 1.10)]
    otm_contracts = df[df['moneyness'] > 1.05]
    
    print(f"ATM contracts (95-105%): {len(atm_contracts):,} contracts, avg volume: {atm_contracts['volume'].mean():.1f}")
    print(f"Near-ATM contracts (90-110%): {len(near_atm):,} contracts, avg volume: {near_atm['volume'].mean():.1f}")
    print(f"OTM contracts (>105%): {len(otm_contracts):,} contracts, avg volume: {otm_contracts['volume'].mean():.1f}")
    
    # Top volume contracts
    print(f"\n=== Top 10 Highest Volume Contracts ===")
    top_volume = df.nlargest(10, 'volume')[['ticker', 'date_only', 'strike', 'volume', 'underlying_close']]
    for _, row in top_volume.iterrows():
        print(f"{row['ticker']} - {row['date_only'].strftime('%Y-%m-%d')} - Strike ${row['strike']}: {row['volume']:,} contracts")
    
    # Volume by expiration
    print(f"\n=== Volume by Expiration Date ===")
    expir_volume = df.groupby('expiration_date')['volume'].agg(['sum', 'mean', 'count']).round(1)
    print(expir_volume.sort_values('sum', ascending=False))
    
    # Liquidity assessment for different position sizes
    print(f"\n=== Liquidity Assessment ===")
    
    # For small positions (10-50 contracts)
    small_liquid = len(df[df['volume'] >= 50])
    print(f"Contracts with enough liquidity for small positions (50+ contracts): {small_liquid:,} ({small_liquid/len(df)*100:.1f}%)")
    
    # For medium positions (100-500 contracts)
    medium_liquid = len(df[df['volume'] >= 500])
    print(f"Contracts with enough liquidity for medium positions (500+ contracts): {medium_liquid:,} ({medium_liquid/len(df)*100:.1f}%)")
    
    # For large positions (1000+ contracts)
    large_liquid = len(df[df['volume'] >= 1000])
    print(f"Contracts with enough liquidity for large positions (1000+ contracts): {large_liquid:,} ({large_liquid/len(df)*100:.1f}%)")
    
    # Volume trends over time
    print(f"\n=== Daily Volume Trends ===")
    daily_volume = df.groupby('date_only')['volume'].sum().reset_index()
    print(f"Average daily total volume: {daily_volume['volume'].mean():,.0f}")
    print(f"Highest volume day: {daily_volume.loc[daily_volume['volume'].idxmax(), 'date_only'].strftime('%Y-%m-%d')} with {daily_volume['volume'].max():,} contracts")
    print(f"Lowest volume day: {daily_volume.loc[daily_volume['volume'].idxmin(), 'date_only'].strftime('%Y-%m-%d')} with {daily_volume['volume'].min():,} contracts")
    
    return df

if __name__ == "__main__":
    analyze_volume_liquidity()
