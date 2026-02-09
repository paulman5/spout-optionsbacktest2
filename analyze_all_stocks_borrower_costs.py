#!/usr/bin/env python3
"""
Analyze borrower costs for all stocks that have detailed results files.

This script finds all detailed results files in the results/ directory
and runs the borrower cost analysis for each one.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import sys
import subprocess

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

def find_results_files():
    """Find all detailed results files."""
    results_dir = Path("results")
    
    # Pattern: <ticker>_<strategy>_detailed.csv
    # Examples:
    # - nvda_4pct_itm_liquidations_detailed.csv
    # - aapl_5pct_4pct_itm_yield_detailed.csv
    
    results_files = []
    
    for file_path in results_dir.glob("*_detailed.csv"):
        # Extract ticker from filename
        # Format: <TICKER>_<rest>_detailed.csv
        parts = file_path.stem.split('_')
        if len(parts) >= 2:
            ticker = parts[0].upper()
            results_files.append((ticker, file_path))
    
    return results_files

def main():
    """Main function."""
    print("=" * 100)
    print("ANALYZING BORROWER COSTS FOR ALL STOCKS")
    print("=" * 100)
    print()
    
    results_files = find_results_files()
    
    if not results_files:
        print("❌ No detailed results files found in results/ directory")
        print()
        print("Expected format: <TICKER>_<strategy>_detailed.csv")
        print("Examples:")
        print("  - results/nvda_4pct_itm_liquidations_detailed.csv")
        print("  - results/aapl_5pct_4pct_itm_yield_detailed.csv")
        return
    
    print(f"Found {len(results_files)} detailed results files:")
    for ticker, file_path in results_files:
        print(f"  - {ticker}: {file_path.name}")
    print()
    
    # Run analysis for each stock
    all_summaries = []
    
    for ticker, file_path in sorted(results_files):
        print("=" * 100)
        print(f"Analyzing {ticker}...")
        print("=" * 100)
        print()
        
        try:
            # Run the analysis script
            result = subprocess.run(
                [sys.executable, "analyze_borrower_costs_vs_aave.py", ticker, str(file_path)],
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode == 0:
                print(result.stdout)
                if result.stderr:
                    print(result.stderr, file=sys.stderr)
                
                # Try to load the summary
                summary_file = Path(f"results/{ticker.lower()}_borrower_costs_summary.csv")
                if summary_file.exists():
                    summary_df = pd.read_csv(summary_file)
                    all_summaries.append(summary_df)
            else:
                print(f"❌ Error analyzing {ticker}:")
                print(result.stderr)
                print()
        except Exception as e:
            print(f"❌ Error analyzing {ticker}: {e}")
            print()
    
    # Create combined summary
    if all_summaries:
        combined_summary = pd.concat(all_summaries, ignore_index=True)
        combined_summary = combined_summary.sort_values('net_savings', ascending=False)
        
        output_file = Path("results/all_stocks_borrower_costs_summary.csv")
        combined_summary.to_csv(output_file, index=False)
        
        print("=" * 100)
        print("COMBINED SUMMARY - ALL STOCKS")
        print("=" * 100)
        print()
        print(combined_summary.to_string(index=False))
        print()
        print(f"✅ Combined summary saved to: {output_file}")
        print()
        
        # Summary statistics
        print("=" * 100)
        print("SUMMARY STATISTICS")
        print("=" * 100)
        print()
        print(f"Total stocks analyzed: {len(combined_summary)}")
        print(f"Stocks better off with Covered Calls: {(combined_summary['better_off_with_covered_calls']).sum()}")
        print(f"Stocks better off with Aave: {(~combined_summary['better_off_with_covered_calls']).sum()}")
        print()
        print(f"Average net savings: ${combined_summary['net_savings'].mean():.2f}")
        print(f"Median net savings: ${combined_summary['net_savings'].median():.2f}")
        print()
        print(f"Average liquidation rate: {combined_summary['liquidation_rate'].mean():.1f}%")
        print(f"Median liquidation rate: {combined_summary['liquidation_rate'].median():.1f}%")
        print()

if __name__ == "__main__":
    main()
