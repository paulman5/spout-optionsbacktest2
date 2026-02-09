# Research: Options-Based Lending vs Aave (Dynamic-Rate Lending)

## Product design (reminder)

- **Premiums from selling the call options are 100% given to the lender.** The borrower pays **0% interest**.
- **Borrower trade-off:** 0% rate vs **cap on upside** — when the option expires in the money, the position is assigned (we treat that as a “liquidation” event: borrower loses `liquidation_depth`).
- **Risk is quantified up front:** We choose strikes using **probability ITM** (from implied volatility). So we have, for each period:
  - **Probability ITM** (e.g. 3%, 6%, 0.08%) — the model’s probability of assignment.
  - **Actual outcome** — whether we were actually liquidated (option expired ITM) or not.

## Advantage vs Aave: looping at 0% rate

- **Looping:** Borrow against collateral → use borrowed funds as more collateral → borrow again. In DeFi this multiplies exposure; the cost of looping is the **borrow rate** on each leg.
- **Our product:** Borrow rate = **0%** → looping is more capital-efficient; you only “pay” when the cap hits (assignment/liquidation).
- **Aave (and similar dynamic-rate protocols):** Borrow rate = **positive, variable APY** → every loop has an interest cost; no cap on upside, but no 0% rate.

So the **fair comparison** is:

- **Our product:** Expected cost = 0% interest + **expected loss from liquidations** (we have **probability ITM** and **realized liquidation events**).
- **Aave:** Cost = **dynamic interest** (e.g. 3–8% APY on borrowed amount).

We use the **same data** you already have — **probability ITM** and **whether we actually got liquidated** — and compare that to dynamic-rate lending (Aave) over the same periods.

---

## Full collateral vs borrowed amount (critical difference)

| | Our product | Dynamic-rate lending (Aave) |
|---|-------------|----------------------------|
| **What is “used”** | The **whole collateral** is used: the call is sold against the full position. | Only the **borrowed amount** is charged: interest is calculated on the loan, not on collateral. |
| **Borrower cost (ongoing)** | 0% on the borrowed amount. | Interest (e.g. 3.5% APY) on the **borrowed amount** only. |
| **Borrower cost (when “cap hits”)** | **Capped upside on total collateral**: when the option expires ITM, the borrower loses the upside above the strike on the **entire collateral** (assignment / liquidation_depth). | No cap: collateral keeps full upside; you only pay interest on the debt. |
| **Looping** | 0% on each loop → very effective. | Interest on each loop → cost compounds. |

So the trade-off is: **0% rate + better looping** (our product) vs **interest on borrowed amount only + no cap on collateral** (Aave). We take the **same data** — probability ITM (ex-ante) and actual liquidation events (ex-post) — and compare **total liquidation cost** (loss on collateral when cap hits) to **total Aave interest** (on borrowed amount over the same periods).

---

## Comparison dimensions

### 1. Borrower: 0% + liquidation risk vs Aave interest

| | Our product | Aave (dynamic rate) |
|---|-------------|---------------------|
| **Rate** | 0% | Variable APY (e.g. 3.5% assumed) |
| **Cost when “nothing happens”** | $0 | Interest every period |
| **Cost when “cap hits”** | Liquidation loss (expiry_spot − strike) | N/A (no assignment) |
| **Looping** | Very effective (0% on each loop) | Costly (interest on each loop) |

We compare:

- **Realized cost (our product):** Sum of `liquidation_depth` over all periods (and/or `liquidation_depth_pct`).
- **Model risk (our product):** Mean/max **probability ITM** — how often we *expected* to get liquidated.
- **Realized liquidation rate:** % of periods where `is_liquidated == True`.
- **Aave cost (same periods):** `n_periods × borrowed_amount × (Aave_APY / 12)` (or use historical Aave rates if available).

Then: **Borrower net cost vs Aave** = Aave interest − our total liquidation cost (positive = borrower better off with our product).

### 2. Lender: premium yield vs Aave supply APY

- **Our product:** Lender receives **100% of option premiums** (yield = premium / collateral).
- **Aave:** Lender receives **supply APY** (e.g. 2–5% variable).
- Comparison: `net_yield_pct` (after liquidations from lender’s perspective, if any) vs Aave supply APY. (Existing aggregation script does this.)

### 3. Using probability ITM and actual liquidations

- **Probability ITM** (per trade): From your IV-based model; defines the “cap” risk ex ante.
- **Actual liquidation:** Binary per period (option expired ITM or not).
- We compare:
  - **Ex ante:** e.g. “We target 6% prob ITM” → expect ~6% of periods to liquidate (over long run).
  - **Ex post:** Realized % of periods liquidated and total liquidation cost.
  - **Vs Aave:** Over the same periods, Aave would have charged interest every period; we charge 0% and only “charge” on liquidation events. So the comparison is: **total liquidation cost (and frequency) vs total Aave interest.**

---

## Data we use

- **Baseline / detailed CSVs** with: `probability_itm`, `is_liquidated`, `liquidation_depth`, `liquidation_depth_pct`, `entry_spot`, `premium`, etc.
- **Same data** as in your existing borrower cost analysis; we just make the **probability ITM** and **actual liquidation** explicit and compare to dynamic-rate (Aave) in one table.

---

## Scripts

1. **`analyze_borrower_costs_vs_aave.py`**  
   Already compares total liquidation cost vs Aave interest (0% + premiums to lender). Uses the same data; no change to the model.

2. **`compare_prob_itm_and_liquidations_vs_aave.py`**  
   - Reads all baselines and detailed CSVs that have `probability_itm` and `is_liquidated`.
   - Per (ticker, strategy): **mean probability ITM** (ex-ante), **realized liquidation rate** and **total liquidation cost** (ex-post), **Aave interest** over the same number of periods (on **borrowed amount** only).
   - Output: **`results/prob_itm_and_liquidations_vs_aave.csv`** — same probability ITM and actual liquidation data, compared to dynamic-rate lending. **`net_borrower_benefit_vs_aave`** > 0 means borrower is better off with our product (0% rate + liquidation cost &lt; Aave interest).
   - Note: Baseline files have multiple rows per expiration (e.g. 3 entry days); detailed files (one row per expiration) give a cleaner borrower-cost comparison. The script uses “one row = one period” for consistency.

3. **`aggregate_product_vs_aave_by_stock.py`**  
   Lender view: net yield vs Aave supply APY by stock/strategy/year.

---

## Stock-by-stock

Each stock has a different risk profile (vol, how often the cap hits). So we keep the comparison **stock by stock** (and per strategy: 3%, 6%, 0.08% ITM):

- **Probability ITM** and **realized liquidation rate** by stock/strategy.
- **Total liquidation cost** vs **Aave interest** over the same history.
- Conclusion: For this stock, is the **0% rate + looping benefit** (with our cap/liquidation risk) better or worse than dynamic-rate lending for the borrower? And for the lender (premiums vs Aave supply)?
