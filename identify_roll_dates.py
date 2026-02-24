import pandas as pd
import numpy as np
from datetime import datetime
import os

def identify_roll_dates():
    """Identify dates where options need to be rolled to next month"""
    
    # Path to SPY monthly data
    spy_data_path = '/Users/paulvanmierlo/spout-optionsbacktest/python-boilerplate/data/SPY/monthly'
    
    # Get all CSV files
    csv_files = [f for f in os.listdir(spy_data_path) if f.endswith('.csv')]
    csv_files.sort()  # Sort by year
    
    all_roll_dates = []
    
    for csv_file in csv_files:
        year = csv_file.split('_')[0]
        print(f"\n=== Analyzing {year} ===")
        
        # Load the data
        file_path = os.path.join(spy_data_path, csv_file)
        df = pd.read_csv(file_path)
        
        # Convert dates
        df['date_only'] = pd.to_datetime(df['date_only'])
        df['expiration_date'] = pd.to_datetime(df['expiration_date'])
        
        # Get unique dates and sort them
        unique_dates = sorted(df['date_only'].unique())
        
        # For each date, find the earliest expiration after that date
        roll_opportunities = []
        
        for i, current_date in enumerate(unique_dates):
            # Find next month's date
            if i < len(unique_dates) - 1:
                next_month_date = unique_dates[i + 1]
            else:
                continue  # Skip last date, no next month
            
            # Find options that expire after current date but before or on next month date
            # These are options that would need to be rolled
            current_options = df[df['date_only'] == current_date]
            
            for _, option_row in current_options.iterrows():
                expiration = option_row['expiration_date']
                
                # Check if this option expires between current date and next month date
                # OR if next month's date is earlier than expiration (meaning we need to roll)
                if next_month_date < expiration:
                    roll_opportunities.append({
                        'current_date': current_date,
                        'next_month_date': next_month_date,
                        'expiration_date': expiration,
                        'ticker': option_row['ticker'],
                        'strike': option_row['strike'],
                        'option_type': option_row['option_type'],
                        'days_to_expiration': (expiration - current_date).days,
                        'days_until_roll': (next_month_date - current_date).days,
                        'roll_needed_in_days': (expiration - next_month_date).days
                    })
        
        if roll_opportunities:
            # Group by current_date to get summary
            roll_summary = {}
            for roll in roll_opportunities:
                date_key = roll['current_date']
                if date_key not in roll_summary:
                    roll_summary[date_key] = {
                        'roll_date': date_key,
                        'next_month_date': roll['next_month_date'],
                        'options_count': 0,
                        'min_days_to_roll': float('inf'),
                        'max_days_to_roll': 0,
                        'avg_days_to_roll': 0,
                        'total_days_to_roll': 0
                    }
                
                roll_summary[date_key]['options_count'] += 1
                days_to_roll = roll['roll_needed_in_days']
                roll_summary[date_key]['min_days_to_roll'] = min(roll_summary[date_key]['min_days_to_roll'], days_to_roll)
                roll_summary[date_key]['max_days_to_roll'] = max(roll_summary[date_key]['max_days_to_roll'], days_to_roll)
                roll_summary[date_key]['total_days_to_roll'] += days_to_roll
            
            # Calculate averages
            for date_key in roll_summary:
                summary = roll_summary[date_key]
                summary['avg_days_to_roll'] = summary['total_days_to_roll'] / summary['options_count']
            
            # Convert to list and sort
            year_roll_dates = list(roll_summary.values())
            year_roll_dates.sort(key=lambda x: x['roll_date'])
            
            print(f"Found {len(year_roll_dates)} roll dates in {year}")
            
            for roll in year_roll_dates:
                print(f"  {roll['roll_date'].strftime('%Y-%m-%d')} -> {roll['next_month_date'].strftime('%Y-%m-%d')}")
                print(f"    Options needing roll: {roll['options_count']}")
                print(f"    Roll urgency: {roll['min_days_to_roll']:.0f}-{roll['max_days_to_roll']:.0f} days (avg: {roll['avg_days_to_roll']:.1f})")
            
            all_roll_dates.extend(year_roll_dates)
        else:
            print(f"No roll opportunities found in {year}")
    
    # Overall summary
    print(f"\n=== Overall Summary ===")
    print(f"Total roll dates across all years: {len(all_roll_dates)}")
    
    if all_roll_dates:
        # Group by month to see patterns
        monthly_counts = {}
        for roll in all_roll_dates:
            month = roll['roll_date'].month
            monthly_counts[month] = monthly_counts.get(month, 0) + 1
        
        print("\nRoll dates by month:")
        for month in sorted(monthly_counts.keys()):
            month_name = datetime(2024, month, 1).strftime('%B')
            print(f"  {month_name}: {monthly_counts[month]} roll dates")
        
        # Statistics
        avg_options_per_roll = np.mean([r['options_count'] for r in all_roll_dates])
        avg_days_to_roll = np.mean([r['avg_days_to_roll'] for r in all_roll_dates])
        
        print(f"\nStatistics:")
        print(f"  Average options per roll date: {avg_options_per_roll:.1f}")
        print(f"  Average days until roll needed: {avg_days_to_roll:.1f}")
    
    return all_roll_dates

def prepare_massive_api_data(roll_dates):
    """Prepare data structure for Massive API calls to get closing costs"""
    
    api_calls = []
    
    for roll in roll_dates:
        # For each roll date, we need to get the cost to close the options
        api_call = {
            'date': roll['roll_date'].strftime('%Y-%m-%d'),
            'options_to_close': [],  # Will be populated with specific option details
            'next_month_date': roll['next_month_date'].strftime('%Y-%m-%d'),
            'roll_urgency_days': roll['min_days_to_roll']
        }
        api_calls.append(api_call)
    
    return api_calls

if __name__ == "__main__":
    roll_dates = identify_roll_dates()
    
    # Prepare data for Massive API integration
    api_data = prepare_massive_api_data(roll_dates)
    
    print(f"\n=== Massive API Data Prepared ===")
    print(f"Total API calls needed: {len(api_data)}")
    print(f"Date range: {api_data[0]['date']} to {api_data[-1]['date'] if api_data else 'N/A'}")
    
    # Save the roll dates for further analysis
    if roll_dates:
        roll_df = pd.DataFrame(roll_dates)
        roll_df.to_csv('/Users/paulvanmierlo/spout-optionsbacktest/roll_dates_analysis.csv', index=False)
        print(f"\nRoll dates saved to: roll_dates_analysis.csv")
