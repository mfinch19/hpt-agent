---
name: fetch-mrf
description: "Pulls hospital negotiated rates from machine-readable files for a given DRG. Use whenever you need contracted commercial prices by payer."
---

Parses hospital MRFs (CMS 45 CFR §180.50) for a given DRG code.
Handles two formats currently:
  - endeavor_json: Endeavor Health JSON schema (NW Community, Elmhurst, NorthShore)
  - para_hcfs_csv: Para Healthcare Financial Services CSV (Rush)

Input: metro name + DRG (looks up hospitals + MRF URLs from config/metros.json)
Output: {hospital_name: {payer: rate, ...}, ...}

MRFs are cached in state/mrf_cache/ to avoid re-downloading large files.

Run standalone:
  python skills/fetch-mrf/fetch_mrf.py --metro chicago --drg 470
