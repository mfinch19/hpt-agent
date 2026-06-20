#!/usr/bin/env python3
"""
Fetch negotiated rates from hospital machine-readable files (MRFs) for a given DRG.

Supported formats:
  - endeavor_json   : Endeavor Health CMS-schema JSON
  - para_hcfs_csv   : Para HCFS CSV (used by Rush)
"""
import argparse
import csv
import hashlib
import io
import json
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "state" / "mrf_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Payers we care about — map raw name fragments to canonical labels
PAYER_MAP = {
    "AETNA": {
        "MCR": "Aetna Medicare Adv",
        "MEDICARE": "Aetna Medicare Adv",
        "MMAI": "Aetna Medicare Adv",
        "ADV": "Aetna Medicare Adv",
        "_DEFAULT": "Aetna Commercial",
    },
    "BCBS": {
        "MCR": "BCBS Medicare Adv",
        "MEDICARE": "BCBS Medicare Adv",
        "MMAI": "BCBS Medicare Adv",
        "PPO": "BCBS PPO",
        "HMO": "BCBS HMO",
        "_DEFAULT": "BCBS Other",
    },
    "BLUE": {
        "MCR": "BCBS Medicare Adv",
        "MEDICARE": "BCBS Medicare Adv",
        "PPO": "BCBS PPO",
        "HMO": "BCBS HMO",
        "_DEFAULT": "BCBS Other",
    },
    "90 DEGREES": {
        "_DEFAULT": "BCBS Other",
    },
    "CIGNA": {
        "MCR": "Cigna Medicare Adv",
        "MEDICARE": "Cigna Medicare Adv",
        "_DEFAULT": "Cigna Commercial",
    },
    "UHC": {
        "MCR": "UHC Medicare Adv",
        "MEDICARE": "UHC Medicare Adv",
        "CORE": "UHC Core/Navigate",
        "NAVIGATE": "UHC Core/Navigate",
        "_DEFAULT": "UHC Commercial",
    },
    "UNITED": {
        "MCR": "UHC Medicare Adv",
        "MEDICARE": "UHC Medicare Adv",
        "CORE": "UHC Core/Navigate",
        "_DEFAULT": "UHC Commercial",
    },
    "HUMANA": {
        "MCR": "Humana Medicare Adv",
        "MEDICARE": "Humana Medicare Adv",
        "MMAI": "Humana Medicare Adv",
        "_DEFAULT": "Humana Commercial",
    },
}


def normalize_payer(payer_name: str, plan_name: str = "") -> str | None:
    combined = (payer_name + " " + plan_name).upper()
    for prefix, subtypes in PAYER_MAP.items():
        if prefix in combined:
            for keyword, label in subtypes.items():
                if keyword == "_DEFAULT":
                    continue
                if keyword in combined:
                    return label
            return subtypes["_DEFAULT"]
    return None


def cache_path_for(url: str, content_type: str = "") -> Path:
    url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
    url_lower = url.lower().split("?")[0]
    if url_lower.endswith(".json") or "json" in content_type:
        suffix = ".json"
    else:
        suffix = ".csv"
    return CACHE_DIR / f"{url_hash}{suffix}"


_HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}


def download(url: str) -> Path:
    # Check both possible extensions since content-type determines the real one
    for suffix in (".json", ".csv"):
        candidate = CACHE_DIR / f"{hashlib.md5(url.encode()).hexdigest()[:12]}{suffix}"
        if candidate.exists():
            print(f"  [cache hit] {candidate.name}", file=sys.stderr)
            return candidate

    print(f"  Downloading {url[:80]}...", file=sys.stderr)
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req) as resp:
        content_type = resp.headers.get("Content-Type", "")
        data = resp.read()

    path = cache_path_for(url, content_type)
    path.write_bytes(data)
    print(f"  Saved to {path.name} ({path.stat().st_size // 1024 // 1024}MB)", file=sys.stderr)
    return path


# ── Format parsers ────────────────────────────────────────────────────────────

def parse_endeavor_json(path: Path, drg: str) -> dict[str, float]:
    """Returns {canonical_payer: rate} for the given DRG."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)

    for item in data.get("standard_charge_information", []):
        codes = item.get("code_information", [])
        is_target = any(
            c.get("code") == drg and c.get("type", "").upper() in ("MS-DRG", "MSDRG", "DRG")
            for c in codes
        )
        if not is_target:
            continue

        # Use first standard_charges entry (the contracted rates block)
        sc = item["standard_charges"][0]
        rates: dict[str, float] = {}
        for p in sc.get("payers_information", []):
            rate = p.get("standard_charge_dollar")
            if rate is None:
                continue
            label = normalize_payer(p.get("payer_name", ""), p.get("plan_name", ""))
            if label:
                # Keep the highest rate if multiple plans map to the same label
                rates[label] = max(rates.get(label, 0), float(rate))

        # Also capture gross + cash if present
        if sc.get("gross_charge"):
            rates["_gross"] = float(sc["gross_charge"])
        if sc.get("discounted_cash"):
            rates["_cash"] = float(sc["discounted_cash"])

        return rates

    return {}


def parse_para_hcfs_csv(path: Path, drg: str) -> dict[str, float]:
    """Returns {canonical_payer: rate} for the given DRG."""
    rates: dict[str, float] = {}
    gross = cash = None

    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        headers = None
        for i, row in enumerate(reader):
            if i < 2:
                continue
            if i == 2:
                headers = row
                continue
            if headers is None:
                continue

            d = dict(zip(headers, row))

            # Find row where any code|X|type == MS-DRG and code|X == drg
            matched = False
            for j in range(1, 5):
                if d.get(f"code|{j}|type", "").upper() in ("MS-DRG", "MSDRG", "DRG"):
                    if d.get(f"code|{j}") == drg:
                        matched = True
                        break
            if not matched:
                continue

            payer = d.get("payer_name", "")
            plan = d.get("plan_name", "")
            rate_str = d.get("standard_charge|negotiated_dollar", "")

            if rate_str:
                label = normalize_payer(payer, plan)
                if label:
                    rate = float(rate_str)
                    rates[label] = max(rates.get(label, 0), rate)

            # Grab gross + cash once
            if gross is None and d.get("standard_charge|gross"):
                gross = float(d["standard_charge|gross"])
            if cash is None and d.get("standard_charge|discounted_cash"):
                cash = float(d["standard_charge|discounted_cash"])

    if gross:
        rates["_gross"] = gross
    if cash:
        rates["_cash"] = cash

    return rates


PARSERS = {
    "endeavor_json": parse_endeavor_json,
    "para_hcfs_csv": parse_para_hcfs_csv,
}


def fetch_mrf_for_metro(metro: str, drg: str) -> dict[str, dict[str, float]]:
    config_path = REPO_ROOT / "config" / "metros.json"
    metros = json.loads(config_path.read_text())
    hospitals = metros.get(metro, [])

    results = {}
    for h in hospitals:
        name = h["name"]
        url = h["mrf_url"]
        fmt = h["mrf_format"]
        print(f"\n{name} ({fmt})", file=sys.stderr)

        if fmt not in PARSERS:
            print(f"  Unknown format: {fmt}", file=sys.stderr)
            continue

        try:
            path = download(url)
            rates = PARSERS[fmt](path, drg)
            results[name] = rates
            print(f"  {len(rates)} payer rates found", file=sys.stderr)
        except Exception as e:
            print(f"  ERROR: {e}", file=sys.stderr)
            results[name] = {}

    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metro", required=True)
    parser.add_argument("--drg", required=True)
    args = parser.parse_args()

    results = fetch_mrf_for_metro(args.metro, args.drg)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
