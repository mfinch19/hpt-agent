# Hospital Price Transparency Agent

Pulls negotiated payer rates from hospital Machine-Readable Files (MRFs) and CMS Medicare claims data, builds a cross-hospital comparison table for a specific procedure, and drafts tweet copy.

---

## What it does

Each day the agent:
1. Picks a metro + procedure (cycling metros, ranking procedures by Medicare volume)
2. Downloads each hospital's MRF and extracts the contracted rate per payer per DRG
3. Pulls CMS Medicare FFS actuals (discharge count + average paid) for context
4. Builds a monospaced comparison table with headline spread
5. Drafts tweet copy following the voice guide in `voice.md`

---

## Setup

**Requirements**: Python 3.10+, Claude Code CLI (`claude`)

```bash
pip install requests   # only needed if you extend fetch_medicare; stdlib urllib is used by default
```

No other dependencies — all HTTP done with `urllib.request`, all parsing with stdlib `json`/`csv`.

**First run** will download:
- CMS Medicare Inpatient CY2024 CSV (~38MB) → cached at `state/medicare_inpatient_cy2024.csv`
- Hospital MRF files (JSON/CSV, 5MB–200MB per hospital) → cached at `state/mrf_cache/`

---

## Directory layout

```
pricing-agent/
├── CLAUDE.md              ← orchestration playbook (read by Claude Code)
├── run_daily.sh           ← cron entrypoint
├── voice.md               ← tweet tone + structure guide
├── config/
│   └── metros.json        ← hospitals per metro (name, MRF URL, format, CMS provider ID)
├── state/
│   ├── rotation.json      ← metro rotation index + run history
│   └── mrf_cache/         ← downloaded MRF files (keyed by URL hash)
├── output/                ← daily JSON outputs + logs
├── logs/                  ← run logs
└── skills/
    ├── select-target/     ← picks metro + DRG candidates
    ├── fetch-medicare/    ← CMS Medicare FFS data
    ├── fetch-mrf/         ← hospital MRF parsing
    └── build-table/       ← formats table + computes spread + drafts tweet
```

---

## Running manually

**Full analysis (Chicago, DRG 470):**
```bash
cd pricing-agent

# 1. Select target
python skills/select-target/select_target.py --dry-run

# 2. Fetch Medicare data
python skills/fetch-medicare/fetch_medicare.py --metro chicago --drg 470

# 3. Fetch MRF rates
python skills/fetch-mrf/fetch_mrf.py --metro chicago --drg 470 > /tmp/mrf.json

# 4. Build table (needs merged JSON — see CLAUDE.md Step 5 for merge)
python skills/build-table/build_table.py --input output/merged_chicago_470_2026-06-19.json
```

**Run via cron entrypoint:**
```bash
./run_daily.sh             # full run
./run_daily.sh --dry-run   # select target only, don't advance rotation
```

**Schedule (9am CT daily):**
```
0 9 * * * cd /path/to/hpt-triage/pricing-agent && ./run_daily.sh >> logs/run.log 2>&1
```

---

## Adding a metro

Edit `config/metros.json`. For each hospital you need:

```json
{
  "name": "Display Name",
  "city": "City",
  "mrf_url": "https://...",
  "mrf_format": "endeavor_json OR para_hcfs_csv",
  "cms_provider_id": "6-digit CMS provider number"
}
```

Then add the metro key to the `metros` array in `state/rotation.json`.

**Finding MRF URLs**: Search `{hospital name} machine readable file` or check the hospital's `robots.txt` / sitemap. CMS maintains an index at [hospitalpriceindex.cms.gov](https://hospitalpriceindex.cms.gov).

**Finding CMS provider IDs**: Look up at [data.cms.gov](https://data.cms.gov) — search the Medicare Inpatient dataset filtered by hospital name and state.

**Supported MRF formats**:
- `endeavor_json` — CMS-schema JSON with `standard_charge_information` array (used by Endeavor Health)
- `para_hcfs_csv` — Para HCFS CSV with `code|N|type` columns (used by Rush)

To add a new format, add a parser function to `skills/fetch-mrf/fetch_mrf.py` and register it in `PARSERS`.

---

## Known issues / TODOs

- **NorthShore Evanston provider ID**: Currently set to `140010` (same as NW Community) — likely incorrect. Verify against CMS data and update `config/metros.json`.
- **NM / Northwestern Memorial**: Uses percentage-of-billed-charges methodology for DRG rates rather than a fee schedule. No DRG 470 rate found. Needs a custom parser or exclusion.
- **Suppressed Medicare actuals**: CMS suppresses payer-level actual allowed amounts for cases with fewer than 11 discharges — most April 2026 "actual allowed amount" fields show count:0.
- **Stop-loss provisions**: Actual allowed amounts can far exceed the base DRG rate when total charges exceed the stop-loss multiplier (BCBS PPO NW Community: $19K base vs. $86K median actual for triggered cases). The table shows contracted rates, not actuals.

---

## Data sources

| Source | What it contains | Granularity |
|--------|-----------------|-------------|
| Hospital MRFs (CMS 45 CFR §180.50) | Contracted rate per payer per procedure | One rate per payer-hospital-DRG |
| CMS Medicare Inpatient by Provider & Service (CY2024) | Avg total paid, avg Medicare paid, discharge count | Per hospital per DRG, Medicare FFS only |

**Key distinction**: MRF rates are the contracted allowed amount (insurer + patient cost-share combined), not the actual payment and not a distribution. The Medicare data is actual average payments from claims.
