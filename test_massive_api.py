#!/usr/bin/env python3
"""
Test Massive API connection for TSLA options using urllib
"""

import urllib.request
import urllib.parse
import json
from datetime import datetime

def test_massive_api():
    """Test Massive API with a known TSLA option"""
    
    # API endpoint
    api_url = "https://api.massive.markets/v1/options/historical"
    
    # Test with a recent TSLA option
    params = {
        'symbol': 'TSLA',
        'option_ticker': 'O:TSLA251219C00565000',  # Dec 19 2025 Call 565 strike
        'start_date': '2025-12-15',
        'end_date': '2025-12-19',
        'fields': 'bid,ask,mid_price,volume,open_interest'
    }
    
    # Build URL with parameters
    url_with_params = api_url + '?' + urllib.parse.urlencode(params)
    
    # Create request with headers
    req = urllib.request.Request(url_with_params)
    req.add_header('Authorization', 'Bearer qDbuJ7xIvse6tvPXbnKm1xq1qV228h7o')
    req.add_header('Content-Type', 'application/json')
    
    print("Testing Massive API connection...")
    print(f"URL: {url_with_params}")
    print(f"Headers: {req.headers}")
    
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            status_code = response.getcode()
            print(f"Status Code: {status_code}")
            print(f"Response Headers: {dict(response.headers)}")
            
            if status_code == 200:
                data = json.loads(response.read().decode())
                print(f"Response Data: {data}")
            else:
                print(f"Error Response: {response.read().decode()}")
            
    except Exception as e:
        print(f"Exception: {e}")

if __name__ == "__main__":
    test_massive_api()
