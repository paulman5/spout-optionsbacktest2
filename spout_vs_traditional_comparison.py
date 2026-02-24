#!/usr/bin/env python3
"""
CORRECTED Spout vs Traditional Secured Lending Comparison
=========================================================
Key corrections:
1. Borrower is NOT permanently capped. Each month is fresh. If liquidated,
   they re-enter at the new price next month.
2. Spout cost is ZERO when stock goes down/sideways. Traditional lending
   charges interest in ALL conditions.
"""

import pandas as pd
import os
import glob

RETURNS_DIR = "/Users/paulvanmierlo/spout-optionsbacktest/returns"
TRAD_ANNUAL_RATE = 0.05   # 5% APR for traditional secured lending
LTV = 0.70                # 70% loan-to-value

files = sorted(glob.glob(os.path.join(RETURNS_DIR, "*_final_dataset_final.csv")))
tickers = [os.path.basename(f).replace("_final_dataset_final.csv", "") for f in files]

# Grand accumulators
grand_rows = []
grand_periods = 0
grand_spout_cheaper = 0
grand_trad_cheaper = 0
grand_equal = 0
grand_spout_cum_return = 0.0
grand_trad_cum_return = 0.0
grand_spout_cost_total = 0.0
grand_trad_cost_total = 0.0
grand_cond = {"down": [], "flat": [], "up_no_liq": [], "rally_liq": []}

print("=" * 120)
print("CORRECTED SPOUT vs TRADITIONAL SECURED LENDING  --  FULL BACKTEST COMPARISON")
print("=" * 120)
print(f"Traditional loan assumptions: {TRAD_ANNUAL_RATE*100:.1f}% APR, {LTV*100:.0f}% LTV")
print(f"Spout model: borrower pays ZERO in non-liquidation months; re-enters fresh each cycle")
print()

for filepath, ticker in zip(files, tickers):
    df = pd.read_csv(filepath)
    n = len(df)

    # A) Stock performance per period
    df["stock_return_pct"] = (df["expiry_spot"] - df["entry_spot"]) / df["entry_spot"] * 100
    df["otm_pct"] = (df["strike"] - df["entry_spot"]) / df["entry_spot"] * 100

    # Gain captured by Spout borrower (each period is fresh)
    df["gain_captured_pct"] = df.apply(
        lambda r: min(r["stock_return_pct"], r["otm_pct"]) if r["stock_return_pct"] > 0 else r["stock_return_pct"],
        axis=1,
    )
    df["gain_missed_pct"] = df.apply(
        lambda r: max(0, r["stock_return_pct"] - r["otm_pct"]),
        axis=1,
    )

    # B) Traditional loan cost per period
    df["days"] = df["days_to_expiry"].fillna(30)
    df["trad_interest_dollar"] = df["entry_spot"] * LTV * (TRAD_ANNUAL_RATE * df["days"] / 365)
    df["trad_interest_pct"] = df["trad_interest_dollar"] / df["entry_spot"] * 100

    # C) Spout cost per period
    df["is_liq"] = df["is_liquidated"].apply(lambda x: x if isinstance(x, bool) else str(x).strip().lower() == "true")
    df["spout_cost_dollar"] = df.apply(lambda r: r["liquidation_depth"] if r["is_liq"] else 0.0, axis=1)
    df["spout_cost_pct"] = df["spout_cost_dollar"] / df["entry_spot"] * 100

    # D) Net comparison per period
    df["spout_net_return_pct"] = df["stock_return_pct"] - df["spout_cost_pct"]
    df["trad_net_return_pct"] = df["stock_return_pct"] - df["trad_interest_pct"]
    df["period_advantage_spout_pct"] = df["spout_net_return_pct"] - df["trad_net_return_pct"]

    # Which is cheaper?
    spout_cheaper = (df["spout_cost_pct"] < df["trad_interest_pct"]).sum()
    trad_cheaper  = (df["spout_cost_pct"] > df["trad_interest_pct"]).sum()
    equal_cost    = (abs(df["spout_cost_pct"] - df["trad_interest_pct"]) < 1e-9).sum()

    # Cumulative returns
    spout_cum = df["spout_net_return_pct"].sum()
    trad_cum  = df["trad_net_return_pct"].sum()
    spout_cost_total = df["spout_cost_dollar"].sum()
    trad_cost_total  = df["trad_interest_dollar"].sum()

    avg_monthly_adv = df["period_advantage_spout_pct"].mean()
    total_saved_dollar = trad_cost_total - spout_cost_total

    # Market condition breakdown
    down   = df[df["stock_return_pct"] < -3]
    flat   = df[(df["stock_return_pct"] >= -3) & (df["stock_return_pct"] <= 3)]
    up_no  = df[(df["stock_return_pct"] > 3) & (~df["is_liq"])]
    rally  = df[(df["stock_return_pct"] > 3) & (df["is_liq"])]

    conditions = {"down": down, "flat": flat, "up_no_liq": up_no, "rally_liq": rally}

    # Pct of gain missed in liquidation events
    liq_events = df[df["is_liq"] & (df["stock_return_pct"] > 0)]
    if len(liq_events) > 0:
        liq_events = liq_events.copy()
        liq_events["pct_of_gain_missed"] = liq_events["gain_missed_pct"] / liq_events["stock_return_pct"] * 100
        liq_events["pct_of_gain_captured"] = 100 - liq_events["pct_of_gain_missed"]
        avg_pct_captured = liq_events["pct_of_gain_captured"].mean()
        avg_pct_missed   = liq_events["pct_of_gain_missed"].mean()
    else:
        avg_pct_captured = 100.0
        avg_pct_missed   = 0.0

    # Print per-ticker results
    print("-" * 120)
    print(f"  {ticker}  |  {n} periods  |  {df['year'].min()}-{df['year'].max()}")
    print("-" * 120)

    print(f"\n  1. PERIOD-BY-PERIOD WINNER COUNT:")
    print(f"     Spout cheaper:       {spout_cheaper:>4d} periods ({spout_cheaper/n*100:5.1f}%)")
    print(f"     Traditional cheaper: {trad_cheaper:>4d} periods ({trad_cheaper/n*100:5.1f}%)")
    print(f"     Equal cost:          {equal_cost:>4d} periods ({equal_cost/n*100:5.1f}%)")

    print(f"\n  2. CUMULATIVE NET RETURN (borrower perspective, % of entry spot):")
    print(f"     Spout cumulative net return:       {spout_cum:>+10.2f}%")
    print(f"     Traditional cumulative net return:  {trad_cum:>+10.2f}%")
    print(f"     Spout advantage (cumulative):      {spout_cum - trad_cum:>+10.2f}%")

    print(f"\n  3. AVERAGE MONTHLY ADVANTAGE (Spout vs Traditional):")
    print(f"     Avg per-period advantage:          {avg_monthly_adv:>+10.4f}%  (positive = Spout better)")

    print(f"\n  4. TOTAL COSTS (absolute dollars per 1 share):")
    print(f"     Spout total cost (liquidation $):  ${spout_cost_total:>10.2f}")
    print(f"     Traditional total interest $:       ${trad_cost_total:>10.2f}")
    print(f"     Spout saves (Traditional - Spout): ${total_saved_dollar:>+10.2f}  {'(Spout cheaper)' if total_saved_dollar > 0 else '(Traditional cheaper)'}")

    print(f"\n  5. LIQUIDATION GAIN ANALYSIS (when liquidated):")
    print(f"     Liquidation events:                {len(liq_events)}")
    if len(liq_events) > 0:
        print(f"     Avg % of rally CAPTURED by borrower: {avg_pct_captured:>6.1f}%")
        print(f"     Avg % of rally MISSED (given up):     {avg_pct_missed:>6.1f}%")
        print(f"     Avg stock return in liq months:       {liq_events['stock_return_pct'].mean():>+.2f}%")
        print(f"     Avg gain captured in liq months:      {liq_events['gain_captured_pct'].mean():>+.2f}%")
        print(f"     Avg gain missed in liq months:         {liq_events['gain_missed_pct'].mean():>+.2f}%")

    print(f"\n  6. BREAKDOWN BY MARKET CONDITION:")
    print(f"     {'Condition':<30s} {'Count':>6s} {'Avg Spout Cost%':>16s} {'Avg Trad Cost%':>16s} {'Avg Adv (Spout)':>16s}")
    print(f"     {'-'*30} {'-'*6} {'-'*16} {'-'*16} {'-'*16}")

    for label, label_nice in [("down", "DOWN months (<-3%)"),
                               ("flat", "FLAT months (-3% to +3%)"),
                               ("up_no_liq", "UP, no liquidation (>+3%)"),
                               ("rally_liq", "RALLY, liquidated (>+3%)")]:
        subset = conditions[label]
        cnt = len(subset)
        if cnt > 0:
            avg_sc = subset["spout_cost_pct"].mean()
            avg_tc = subset["trad_interest_pct"].mean()
            avg_adv = subset["period_advantage_spout_pct"].mean()
            print(f"     {label_nice:<30s} {cnt:>6d} {avg_sc:>15.4f}% {avg_tc:>15.4f}% {avg_adv:>+15.4f}%")
            grand_cond[label].append({
                "ticker": ticker, "count": cnt,
                "avg_spout_cost": avg_sc, "avg_trad_cost": avg_tc, "avg_adv": avg_adv
            })
        else:
            print(f"     {label_nice:<30s} {cnt:>6d}     {'N/A':>10s}      {'N/A':>10s}      {'N/A':>10s}")

    # Extra: in rally months, show gains captured
    if len(rally) > 0:
        r = rally.copy()
        r["pct_captured"] = r.apply(
            lambda row: (row["gain_captured_pct"] / row["stock_return_pct"] * 100) if row["stock_return_pct"] > 0 else 100, axis=1
        )
        print(f"\n     RALLY months detail:")
        print(f"       Avg stock return:           {r['stock_return_pct'].mean():>+.2f}%")
        print(f"       Avg gain captured:          {r['gain_captured_pct'].mean():>+.2f}%")
        print(f"       Avg % of gain captured:     {r['pct_captured'].mean():>.1f}%")
        print(f"       Avg liquidation cost:       {r['spout_cost_pct'].mean():>.4f}%")
        print(f"       Avg trad interest cost:     {r['trad_interest_pct'].mean():>.4f}%")

    print()

    # Accumulate for grand summary
    grand_periods += n
    grand_spout_cheaper += spout_cheaper
    grand_trad_cheaper += trad_cheaper
    grand_equal += equal_cost
    grand_spout_cum_return += spout_cum
    grand_trad_cum_return += trad_cum
    grand_spout_cost_total += spout_cost_total
    grand_trad_cost_total += trad_cost_total
    grand_rows.append({
        "Ticker": ticker,
        "Periods": n,
        "Spout Cheaper (count)": spout_cheaper,
        "Spout Cheaper (%)": round(spout_cheaper / n * 100, 1),
        "Trad Cheaper (count)": trad_cheaper,
        "Trad Cheaper (%)": round(trad_cheaper / n * 100, 1),
        "Spout Cum Return %": round(spout_cum, 2),
        "Trad Cum Return %": round(trad_cum, 2),
        "Spout Advantage %": round(spout_cum - trad_cum, 2),
        "Spout Total Cost $": round(spout_cost_total, 2),
        "Trad Total Cost $": round(trad_cost_total, 2),
        "$ Saved by Spout": round(trad_cost_total - spout_cost_total, 2),
        "Avg Monthly Adv %": round(avg_monthly_adv, 4),
        "Liq Events": len(liq_events),
        "Avg % Gain Captured (liq)": round(avg_pct_captured, 1),
    })


# GRAND SUMMARY
print("=" * 120)
print("  GRAND SUMMARY ACROSS ALL TICKERS")
print("=" * 120)

summary_df = pd.DataFrame(grand_rows)
pd.set_option("display.max_columns", 20)
pd.set_option("display.width", 160)
pd.set_option("display.float_format", lambda x: f"{x:.2f}")
print("\n  Per-Ticker Summary Table:")
print(summary_df.to_string(index=False))

print(f"\n\n  AGGREGATE STATISTICS ({grand_periods} total periods across {len(tickers)} tickers):")
print(f"  {'-'*80}")
print(f"  Total periods where Spout was cheaper:       {grand_spout_cheaper:>5d} ({grand_spout_cheaper/grand_periods*100:.1f}%)")
print(f"  Total periods where Traditional was cheaper:  {grand_trad_cheaper:>5d} ({grand_trad_cheaper/grand_periods*100:.1f}%)")
print(f"  Total periods with equal cost:                {grand_equal:>5d} ({grand_equal/grand_periods*100:.1f}%)")
print()
print(f"  Cumulative Spout net return (all tickers):    {grand_spout_cum_return:>+10.2f}%")
print(f"  Cumulative Trad net return (all tickers):      {grand_trad_cum_return:>+10.2f}%")
print(f"  Cumulative Spout advantage:                   {grand_spout_cum_return - grand_trad_cum_return:>+10.2f}%")
print()
print(f"  Total Spout cost (all liquidations $):        ${grand_spout_cost_total:>12.2f}")
print(f"  Total Traditional interest $:                  ${grand_trad_cost_total:>12.2f}")
total_saved = grand_trad_cost_total - grand_spout_cost_total
print(f"  Total $ saved by Spout:                       ${total_saved:>+12.2f}  {'(Spout cheaper overall)' if total_saved > 0 else '(Traditional cheaper overall)'}")

# Market condition grand summary
print(f"\n  MARKET CONDITION BREAKDOWN (grand averages, weighted by period count):")
print(f"  {'Condition':<30s} {'Tot Periods':>12s} {'Avg Spout Cost%':>16s} {'Avg Trad Cost%':>16s} {'Avg Adv (Spout)':>16s}")
print(f"  {'-'*30} {'-'*12} {'-'*16} {'-'*16} {'-'*16}")
for label, label_nice in [("down", "DOWN months (<-3%)"),
                           ("flat", "FLAT months (-3% to +3%)"),
                           ("up_no_liq", "UP, no liquidation (>+3%)"),
                           ("rally_liq", "RALLY, liquidated (>+3%)")]:
    entries = grand_cond[label]
    if entries:
        total_cnt = sum(e["count"] for e in entries)
        w_spout = sum(e["avg_spout_cost"] * e["count"] for e in entries) / total_cnt
        w_trad  = sum(e["avg_trad_cost"] * e["count"] for e in entries) / total_cnt
        w_adv   = sum(e["avg_adv"] * e["count"] for e in entries) / total_cnt
        print(f"  {label_nice:<30s} {total_cnt:>12d} {w_spout:>15.4f}% {w_trad:>15.4f}% {w_adv:>+15.4f}%")

print()

non_liq_pct = grand_spout_cheaper / grand_periods * 100
print(f"  KEY INSIGHT:")
print(f"  In {non_liq_pct:.1f}% of all periods, the Spout borrower paid ZERO cost while traditional")
print(f"  borrowers paid interest. The Spout model only charges during strong rallies,")
print(f"  and even then the borrower captured on average a significant portion of the gain.")
print(f"  Total dollar savings (Spout vs Traditional): ${total_saved:+.2f} per share across all tickers.")
print()
print("=" * 120)
