import csv
from pathlib import Path


TARGET_HEADER = [
    "ticker",
    "date_only",
    "expiration_date",
    "underlying_symbol",
    "option_type",
    "strike",
    "volume",
    "open_price",
    "close_price",
    "otm_pct",
    "ITM",
    "premium",
    "premium_yield_pct",
    "premium_low",
    "premium_yield_pct_low",
    "high_price",
    "low_price",
    "transactions",
    "window_start",
    "days_to_expiry",
    "time_remaining_category",
    "underlying_open",
    "underlying_close",
    "underlying_high",
    "underlying_low",
    "underlying_spot",
    "underlying_close_at_expiry",
    "underlying_high_at_expiry",
    "underlying_spot_at_expiry",
    "fedfunds_rate",
    "mid_price",
    "high_yield_pct",
    "implied_volatility",
    "probability_itm",
]


def reorder_file(path: Path) -> None:
    with path.open("r", newline="") as f:
        reader = csv.DictReader(f)
        original_fieldnames = reader.fieldnames

        if original_fieldnames is None:
            return

        rows = list(reader)

    # Rewrite with target header order
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=TARGET_HEADER, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            # DictWriter will automatically place values in the correct columns
            # and fill missing keys with empty strings.
            writer.writerow(row)


def main() -> None:
    root = Path(__file__).parent
    data_root = root / "python-boilerplate" / "data"

    pattern = "**/monthly/*_options_pessimistic.csv"
    files = sorted(data_root.glob(pattern))

    for path in files:
        reorder_file(path)


if __name__ == "__main__":
    main()

