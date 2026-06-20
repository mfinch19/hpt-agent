#!/usr/bin/env python3
"""
Fetch CMS Medicare Inpatient data by provider + DRG.
Dataset: Medicare Inpatient Hospitals by Provider & Service (CY2024)
UUID: 690ddc6c-2767-4618-b277-420ffb2bf27c
"""
import argparse
import json
import sys
import urllib.request
import urllib.parse
from pathlib import Path

DATASET_UUID = "690ddc6c-2767-4618-b277-420ffb2bf27c"
API_BASE = f"https://data.cms.gov/data-api/v1/dataset/{DATASET_UUID}/data-viewer"
REPO_ROOT = Path(__file__).resolve().parents[2]


def fetch_medicare(provider_ids: list[str], drg: str) -> dict:
    """
    Returns {provider_id: {hospital_name, city, discharge_count,
                            avg_billed, avg_total_paid, avg_medicare_paid}}
    """
    # Download the full CSV and filter locally — the API filter doesn't
    # support multi-value provider ID queries cleanly.
    csv_url = (
        "https://data.cms.gov/sites/default/files/2026-04/"
        "828defb5-c9e6-4442-8c1b-f27bc0799daf/MUP_INP_RY26_P03_V10_DY24_PrvSvc.CSV"
    )
    cache_path = REPO_ROOT / "state" / "medicare_inpatient_cy2024.csv"

    if not cache_path.exists():
        print("Downloading CMS Medicare Inpatient CSV (~38MB)...", file=sys.stderr)
        urllib.request.urlretrieve(csv_url, cache_path)
        print("Done.", file=sys.stderr)

    import csv

    results = {}
    provider_set = set(provider_ids)

    with open(cache_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["DRG_Cd"] != drg:
                continue
            pid = row["Rndrng_Prvdr_CCN"]
            if pid not in provider_set:
                continue
            results[pid] = {
                "hospital_name": row["Rndrng_Prvdr_Org_Name"],
                "city": row["Rndrng_Prvdr_City"],
                "state": row["Rndrng_Prvdr_State_Abrvtn"],
                "discharge_count": int(float(row["Tot_Dschrgs"])),
                "avg_billed": float(row["Avg_Submtd_Cvrd_Chrg"]),
                "avg_total_paid": float(row["Avg_Tot_Pymt_Amt"]),
                "avg_medicare_paid": float(row["Avg_Mdcr_Pymt_Amt"]),
            }

    return results


def fetch_top_drgs_for_metro(provider_ids: list[str], top_n: int = 10) -> list[dict]:
    """
    Returns top N DRGs by total discharge volume across the given providers.
    """
    import csv
    from collections import defaultdict

    cache_path = REPO_ROOT / "state" / "medicare_inpatient_cy2024.csv"
    if not cache_path.exists():
        csv_url = (
            "https://data.cms.gov/sites/default/files/2026-04/"
            "828defb5-c9e6-4442-8c1b-f27bc0799daf/MUP_INP_RY26_P03_V10_DY24_PrvSvc.CSV"
        )
        print("Downloading CMS Medicare Inpatient CSV (~38MB)...", file=sys.stderr)
        urllib.request.urlretrieve(csv_url, cache_path)
        print("Done.", file=sys.stderr)

    drg_totals: dict[str, dict] = defaultdict(lambda: {"count": 0, "desc": ""})
    provider_set = set(provider_ids)

    with open(cache_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["Rndrng_Prvdr_CCN"] not in provider_set:
                continue
            drg = row["DRG_Cd"]
            drg_totals[drg]["count"] += int(float(row["Tot_Dschrgs"]))
            drg_totals[drg]["desc"] = row["DRG_Desc"]

    ranked = sorted(drg_totals.items(), key=lambda x: -x[1]["count"])
    return [{"drg": drg, "desc": info["desc"], "total_discharges": info["count"]}
            for drg, info in ranked[:top_n]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metro", help="Metro name (looks up providers from config)")
    parser.add_argument("--providers", help="Comma-separated CMS provider IDs")
    parser.add_argument("--drg", required=True, help="DRG code e.g. 470")
    parser.add_argument("--top-drgs", action="store_true",
                        help="Instead of one DRG, rank top DRGs by volume")
    args = parser.parse_args()

    if args.metro:
        config_path = REPO_ROOT / "config" / "metros.json"
        metros = json.loads(config_path.read_text())
        hospitals = metros.get(args.metro, [])
        provider_ids = [h["cms_provider_id"] for h in hospitals]
    elif args.providers:
        provider_ids = [p.strip() for p in args.providers.split(",")]
    else:
        parser.error("Provide --metro or --providers")

    if args.top_drgs:
        results = fetch_top_drgs_for_metro(provider_ids)
    else:
        results = fetch_medicare(provider_ids, args.drg)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
