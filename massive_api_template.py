
# To use this template, first install requests:
# pip install requests

import requests
import pandas as pd

def fetch_option_price_from_massive(ticker, date, api_key):
    """
    Fetch option price from Massive API
    Replace this with actual Massive API integration
    """
    
    # Massive API endpoint (example)
    url = "https://api.massive.com/v1/options/price"
    
    params = {
        'ticker': ticker,
        'date': date,
        'api_key': api_key
    }
    
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        
        data = response.json()
        
        return {
            'bid': data.get('bid', 0),
            'ask': data.get('ask', 0),
            'volume': data.get('volume', 0),
            'open_interest': data.get('open_interest', 0)
        }
        
    except requests.exceptions.RequestException as e:
        print(f"Error fetching data for {ticker} on {date}: {e}")
        return None

# Example usage in the main function:
def fetch_option_price_history_real(ticker, start_date, end_date, api_key):
    """Fetch real option price history using Massive API"""
    
    date_range = pd.date_range(start=start_date, end=end_date, freq='D')
    date_range = date_range[date_range.dayofweek < 5]  # Weekdays only
    
    price_history = []
    
    for date in date_range:
        date_str = date.strftime('%Y-%m-%d')
        
        # Fetch from Massive API
        api_data = fetch_option_price_from_massive(ticker, date_str, api_key)
        
        if api_data:
            price_history.append({
                'date': date_str,
                'ticker': ticker,
                'bid': api_data['bid'],
                'ask': api_data['ask'],
                'mid_price': (api_data['bid'] + api_data['ask']) / 2,
                'volume': api_data['volume'],
                'spread': api_data['ask'] - api_data['bid']
            })
        
        # Rate limiting - don't overwhelm the API
        time.sleep(0.1)
    
    return price_history
