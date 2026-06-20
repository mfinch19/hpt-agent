# Daily Hospital Pricing Analysis — Orchestration Playbook

You are running the daily hospital price transparency analysis. Follow these steps in order.

## Step 1 — Select today's target

Run the select-target skill to pick the metro and candidate DRGs:

```bash
python skills/select-target/select_target.py
```

Save the output. You now have:
- `metro`: which city we're analyzing today
- `hospitals`: list of hospital objects with name, city, mrf_url, mrf_format, cms_provider_id
- `candidate_drgs`: ranked list of [{drg, desc, total_discharges}]

## Step 2 — Pick the DRG

From `candidate_drgs`, pick the top DRG (index 0) unless you have reason to skip it (e.g. the desc is too clinical to tweet accessibly). Common accessible DRGs: hip/knee replacement (470/469), spinal fusion (453/460), heart failure (291/292), COPD (190/191), sepsis (871/872), pneumonia (193/194).

Set `CHOSEN_DRG` and `DRG_DESC` for use in later steps.

## Step 3 — Fetch Medicare data

```bash
python skills/fetch-medicare/fetch_medicare.py \
  --metro $METRO --drg $CHOSEN_DRG
```

This gives average total paid and discharge counts per hospital from CMS Medicare FFS claims (CY2024).

## Step 4 — Fetch MRF rates

```bash
python skills/fetch-mrf/fetch_mrf.py \
  --metro $METRO --drg $CHOSEN_DRG
```

Downloads and parses each hospital's machine-readable file. Rates are cached in `state/mrf_cache/`. Expect 30s–5min on first run, instant on re-runs.

## Step 5 — Merge

Build a merged dict combining MRF rates + Medicare data:

```python
merged = {
    "metro": metro,
    "drg": chosen_drg,
    "drg_desc": drg_desc,
    "mrf_rates": mrf_results,          # {hospital_name: {payer: rate}}
    "medicare": medicare_results,       # {provider_id: {hospital_name, discharge_count, avg_total_paid, avg_medicare_paid}}
    "hospital_order": [h["name"] for h in hospitals],
}
```

Save to `output/merged_{metro}_{drg}_{date}.json`.

## Step 6 — Build table and draft tweet

```bash
python skills/build-table/build_table.py --input output/merged_{metro}_{drg}_{date}.json
```

This outputs:
- A monospaced comparison table (the subtweet)
- The headline spread (biggest same-payer cross-hospital ratio)
- Draft tweet copy

## Step 7 — Find the real insight

Do not just take the biggest ratio at face value. Actively look for multiple angles in the data, then validate each one before writing.

**Look for:**
- Same payer, different hospitals, big spread (the core story)
- Same hospital system, two locations, different rates (intra-system angle — more surprising)
- Cash price lower than a major commercial plan (counterintuitive, worth flagging)
- One hospital consistently higher than all others across every payer (outlier story)
- A major payer missing entirely at one hospital (coverage gap)
- Medicare average paid well above or below contracted rates (context)

**Rigorously check each finding before using it:**

1. **Are the rates actually comparable?** Some payers use per-diem contracts (daily rate regardless of DRG), percentage-of-billed-charges, or bundled episode payments. A $4K rate for a major diagnosis is a red flag — it may be a per-diem or carve-out, not a DRG rate. If a rate is below Medicare's average paid for that DRG, exclude it from the headline and flag it with †.

2. **Is the payer actually the same product?** "BCBS HMO" and "BCBS PPO" are different products. "BCBS All Commercial Plans" and "BCBS Medicare Advantage" are very different. Only compare like-for-like: commercial vs. commercial, or MA vs. MA. Don't claim the same payer pays differently if the plans are different products.

3. **Is the spread big enough to be meaningful?** Below 1.3x, it's probably noise or rounding. 1.4x+ is worth noting. 1.7x+ is a lead finding. 2x+ is the headline.

4. **Is the sample large enough?** If a hospital has <11 Medicare discharges for that DRG, CMS suppresses the data. Note this. If only one payer appears at one hospital for that DRG, the "spread" isn't really a spread.

5. **For intra-system comparisons:** verify the two hospitals are actually part of the same parent system and not just similarly named. Check metros.json.

After validating, pick the most interesting finding that survives scrutiny. That's your tweet.

## Step 7b — Write tweet copy

Read `voice.md`. The `build_table` output gives you a starting point with labeled angles — use them as raw material, not finished copy. The tweet structure should match the finding:
- Big cross-hospital spread → lead with the number
- Intra-system variation → lead with the surprise ("same company, different prices")
- Counterintuitive cash price → lead with the inversion
- Always end with what it means for the patient

Do not use the same opening sentence twice across runs.

## Step 8 — Save output

Write final output to `output/daily_{metro}_{drg}_{date}.json`:

```json
{
  "date": "YYYY-MM-DD",
  "metro": "...",
  "drg": "...",
  "drg_desc": "...",
  "tweet": "...",
  "table": "...",
  "headline": {
    "payer": "...",
    "low_h": "...", "low_r": 0,
    "high_h": "...", "high_r": 0,
    "ratio": 0.0
  }
}
```

Print the tweet and table to stdout so `run_daily.sh` can capture them.

---

## Data notes

**MRF rates** are contracted rates — the total allowed amount (insurer + patient cost-share combined) that the hospital agreed to accept per payer for this DRG. One number per payer-hospital-procedure. Source: hospital MRFs (CMS 45 CFR §180.50).

**Medicare data** is actual FFS claims — what Medicare and patients together actually paid, averaged over all Medicare cases in CY2024. Not directly comparable to contracted rates (different population, different cost-sharing structure) but useful as a floor/anchor.

**UHC Core/Navigate** rates at some hospitals reflect bundled/episode payment arrangements and are flagged with † in the table — exclude from headline spread.

**Cash prices**: when available (`_cash` field), displayed in a separate row. At Rush, the discounted cash price for DRG 470 was *lower* than BCBS PPO — note this if it recurs.
