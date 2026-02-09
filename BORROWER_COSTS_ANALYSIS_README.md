# Borrower Costs Analysis: Covered Calls vs Aave

This directory contains scripts to analyze whether borrowers are better off using the Covered Call strategy (0% interest rate, premiums go to lenders) compared to Aave (3.5% APY interest).

## Overview

The analysis compares:
- **Covered Call Strategy**: 0% interest rate, but borrower loses `liquidation_depth` when options expire in the money
- **Aave Strategy**: 3.5% APY interest on borrowed amount, no liquidation risk

**Assumptions:**
- LTV: 75% (borrower provides $100 collateral, borrows $75)
- Aave APY: 3.5%
- Analysis period: 2023-2025 (varies by stock)

## Files

### Main Scripts

1. **`analyze_borrower_costs_vs_aave.py`**
   - Analyzes borrower costs for a single stock
   - Usage: `python3 analyze_borrower_costs_vs_aave.py <TICKER> <results_file>`
   - Example: `python3 analyze_borrower_costs_vs_aave.py NVDA results/nvda_4pct_itm_liquidations_detailed.csv`

2. **`analyze_all_stocks_borrower_costs.py`**
   - Batch processes all stocks with detailed results files
   - Automatically finds all `*_detailed.csv` files in `results/` directory
   - Creates combined summary: `results/all_stocks_borrower_costs_summary.csv`

### Input Files Required

The analysis requires detailed results files with the following columns:
- `year`, `entry_date`, `expiration_date`
- `entry_spot`, `strike`, `expiry_spot`
- `premium`, `premium_yield_pct`
- `is_liquidated`, `liquidation_depth`, `liquidation_depth_pct`

**Example input files:**
- `results/nvda_4pct_itm_liquidations_detailed.csv`
- `results/aapl_5pct_4pct_itm_yield_detailed.csv`

### Output Files

For each stock analyzed, the script creates:
- **`results/<ticker>_borrower_costs_summary.csv`**: Summary statistics
- **Console output**: Detailed analysis with year-by-year breakdown and liquidation events

The batch script also creates:
- **`results/all_stocks_borrower_costs_summary.csv`**: Combined summary for all stocks

## Results Summary

### NVDA (4% ITM, Days 30-32)
- **Total periods**: 98 (~8.2 years)
- **Liquidation losses**: $1.35
- **Aave interest**: $21.44
- **Net savings**: **$20.09** (93.7% less than Aave)
- **Liquidation rate**: 1.0% (1 out of 98 periods)
- **✅ Borrower is significantly better off with Covered Calls**

### AAPL (5% ITM, fallback to 4%, Days 30-32)
- **Total periods**: 93 (~7.8 years)
- **Liquidation losses**: $16.89
- **Aave interest**: $20.34
- **Net savings**: **$3.45** (17.0% less than Aave)
- **Liquidation rate**: 4.3% (4 out of 93 periods)
- **✅ Borrower is slightly better off with Covered Calls**

## Key Insights

1. **NVDA performs much better** than AAPL because:
   - Lower liquidation rate (1.0% vs 4.3%)
   - Lower liquidation losses when they occur ($1.35 vs $16.89 total)
   - Higher volatility stocks with better strike selection can minimize liquidation risk

2. **Risk is asymmetric**:
   - Most periods (95-99%): No liquidation → Save $0.22/period vs Aave
   - Few periods (1-4%): Liquidation → Pay liquidation loss
   - The savings in non-liquidated periods typically outweigh liquidation losses

3. **Year-by-year variation**:
   - Some years have no liquidations (2023 for both stocks)
   - Some years have multiple liquidations (2024 for AAPL)
   - Overall, the strategy still works because liquidations are infrequent

## Usage Examples

### Analyze a single stock:
```bash
python3 analyze_borrower_costs_vs_aave.py NVDA results/nvda_4pct_itm_liquidations_detailed.csv
```

### Analyze all stocks:
```bash
python3 analyze_all_stocks_borrower_costs.py
```

### View combined summary:
```bash
cat results/all_stocks_borrower_costs_summary.csv
```

## Adding New Stocks

To analyze a new stock:

1. Create a detailed results file following the format of existing files
2. Save it as `results/<ticker>_<strategy>_detailed.csv`
3. Run: `python3 analyze_borrower_costs_vs_aave.py <TICKER> results/<ticker>_<strategy>_detailed.csv`

Or simply run the batch script to automatically process all stocks:
```bash
python3 analyze_all_stocks_borrower_costs.py
```

## Notes

- The analysis assumes a 75% LTV ratio. Different LTV ratios would change the Aave interest calculation.
- Aave APY is set to 3.5% (mid-range estimate). Actual rates may vary.
- The analysis only considers liquidation losses, not other potential costs or benefits.
- Results are based on historical data (2023-2025) and may not predict future performance.
