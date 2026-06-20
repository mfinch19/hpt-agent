#!/usr/bin/env python3
"""
Build a monospaced comparison table from merged MRF + Medicare data.
Computes headline spread and drafts tweet copy.
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Payer display order
PAYER_ORDER = [
    "Aetna Commercial",
    "BCBS HMO",
    "BCBS Other",
    "BCBS PPO",
    "Cigna Commercial",
    "UHC Commercial",
    "UHC Core/Navigate",
    "Humana Commercial",
    "Aetna Medicare Adv",
    "BCBS Medicare Adv",
    "Cigna Medicare Adv",
    "UHC Medicare Adv",
    "Humana Medicare Adv",
]

# Payers where the rate may not be FFS-comparable — flag with a note
ANOMALY_PAYERS = {"UHC Core/Navigate"}

# Commercial-only payers preferred for headline over Medicare Advantage
COMMERCIAL_PAYERS = {
    "Aetna Commercial", "BCBS HMO", "BCBS Other", "BCBS PPO",
    "Cigna Commercial", "UHC Commercial", "Humana Commercial",
}


def build_table(merged: dict) -> dict:
    """
    merged = {
      "metro": str,
      "drg": str,
      "drg_desc": str,
      "mrf_rates": {hospital: {payer: rate}},
      "medicare": {provider_id: {hospital_name, discharge_count, avg_total_paid, avg_medicare_paid}},
      "hospital_order": [hospital_name, ...]
    }
    Returns {"table": str, "headline": dict, "tweet": str, "subtweet": str}
    """
    hospitals = merged.get("hospital_order", list(merged["mrf_rates"].keys()))
    mrf = merged["mrf_rates"]
    medicare = merged.get("medicare", {})
    drg = merged["drg"]
    drg_desc = merged.get("drg_desc", f"DRG {drg}")
    metro = merged.get("metro", "")

    # Map hospital name -> medicare row (by matching hospital_name field)
    mcr_by_hosp = {}
    for pid, row in medicare.items():
        mcr_by_hosp[row["hospital_name"]] = row
    # Also try matching by our config name
    config_path = REPO_ROOT / "config" / "metros.json"
    metros_cfg = json.loads(config_path.read_text())
    hosp_cfg = {h["name"]: h for h in metros_cfg.get(metro, [])}

    # Collect all payers that appear across hospitals
    all_payers = set()
    for h in hospitals:
        all_payers.update(k for k in mrf.get(h, {}) if not k.startswith("_"))
    ordered_payers = [p for p in PAYER_ORDER if p in all_payers]
    # Append any payers not in PAYER_ORDER
    ordered_payers += sorted(p for p in all_payers if p not in PAYER_ORDER)

    # Column widths
    payer_col = max(len(p) for p in ordered_payers) + 2 if ordered_payers else 20
    hosp_col = 16
    sep = "─"

    # Header
    header_row = f"{'':>{payer_col}}" + "".join(f"{h[:hosp_col-2]:>{hosp_col}}" for h in hospitals)
    divider = sep * (payer_col + hosp_col * len(hospitals))

    lines = [
        f"DRG {drg}: {drg_desc}",
        f"Contracted rates from hospital MRFs | {metro.title()} metro",
        "",
        header_row,
        divider,
    ]

    # Find the headline spread: prefer commercial payers; fall back to all if no commercial overlap
    best_spread = {"payer": None, "low_h": None, "low_r": 0, "high_h": None, "high_r": 0, "ratio": 0}
    best_commercial = {"payer": None, "low_h": None, "low_r": 0, "high_h": None, "high_r": 0, "ratio": 0}
    anomaly_notes = []

    for payer in ordered_payers:
        row_rates = {h: mrf.get(h, {}).get(payer) for h in hospitals}
        valid = {h: r for h, r in row_rates.items() if r is not None}

        row_str = f"{payer:<{payer_col}}"
        for h in hospitals:
            r = row_rates.get(h)
            cell = f"${r:>12,.0f}" if r else f"{'—':>13}"
            row_str += f"{cell:>{hosp_col}}"

        if payer in ANOMALY_PAYERS:
            row_str += "  †"
            anomaly_notes.append(payer)

        lines.append(row_str)

        # Compute spread (exclude anomaly payers from headline)
        if payer not in ANOMALY_PAYERS and len(valid) >= 2:
            lo_h = min(valid, key=valid.get)
            hi_h = max(valid, key=valid.get)
            ratio = valid[hi_h] / valid[lo_h]
            candidate = {
                "payer": payer,
                "low_h": lo_h, "low_r": valid[lo_h],
                "high_h": hi_h, "high_r": valid[hi_h],
                "ratio": ratio,
            }
            if ratio > best_spread["ratio"]:
                best_spread = candidate
            if payer in COMMERCIAL_PAYERS and ratio > best_commercial["ratio"]:
                best_commercial = candidate

    lines.append(divider)

    # Prefer commercial headline; fall back to best overall
    if best_commercial["payer"]:
        best_spread = best_commercial

    # Cash price row
    cash_available = {h: mrf.get(h, {}).get("_cash") for h in hospitals if mrf.get(h, {}).get("_cash")}
    if cash_available:
        row_str = f"{'Uninsured / cash':<{payer_col}}"
        for h in hospitals:
            r = cash_available.get(h)
            cell = f"${r:>12,.0f}" if r else f"{'n/a':>13}"
            row_str += f"{cell:>{hosp_col}}"
        lines.append(row_str)
        lines.append(divider)

    # Medicare footer
    # hospital_providers maps display name -> CMS provider ID for exact lookup
    hospital_providers = merged.get("hospital_providers", {})
    mcr_paid_row = f"{'Medicare avg paid*':<{payer_col}}"
    mcr_count_row = f"{'Medicare cases (2024)*':<{payer_col}}"
    for h in hospitals:
        # Try exact provider ID lookup first, then fall back to name substring
        mcr = None
        pid = hospital_providers.get(h)
        if pid and pid in medicare:
            mcr = medicare[pid]
        else:
            for _pid, mrow in medicare.items():
                mname = mrow.get("hospital_name", "").lower()
                if mname in h.lower() or h.lower() in mname:
                    mcr = mrow
                    break
        if mcr:
            mcr_paid_row += f"  ${mcr['avg_total_paid']:>11,.0f}"
            mcr_count_row += f"{'':>{hosp_col-len(str(mcr['discharge_count']))-2}}{mcr['discharge_count']:>6}{'':>8}"
        else:
            mcr_paid_row += f"{'n/a':>{hosp_col}}"
            mcr_count_row += f"{'n/a':>{hosp_col}}"

    lines.append(mcr_paid_row)
    lines.append(mcr_count_row)
    lines.append("")

    # Notes
    if anomaly_notes:
        lines.append(f"† {', '.join(anomaly_notes)} rate may reflect a bundled/episode")
        lines.append("  payment arrangement, not a comparable FFS contract.")
        lines.append("")

    lines.append("* Actual average payments, Medicare FFS patients only (CMS, CY2024).")
    lines.append("")
    lines.append("Sources")
    lines.append("  Contracted rates: hospital MRFs (CMS 45 CFR §180.50)")
    for h in hospitals:
        cfg = hosp_cfg.get(h, {})
        url = cfg.get("mrf_url", "")
        if url:
            domain = url.split("/")[2]
            lines.append(f"    {h}: {domain}")
    lines.append("  Medicare actuals: data.cms.gov — CMS Inpatient by Provider & Service, CY2024")

    table = "\n".join(lines)

    # Human-friendly payer names for tweet copy
    TWEET_PAYER = {
        "Aetna Commercial": "Aetna", "BCBS HMO": "BCBS", "BCBS Other": "BCBS",
        "BCBS PPO": "BCBS", "Cigna Commercial": "Cigna",
        "UHC Commercial": "United Healthcare", "Humana Commercial": "Humana",
        "Aetna Medicare Adv": "Aetna (Medicare Advantage)",
        "BCBS Medicare Adv": "BCBS (Medicare Advantage)",
        "Cigna Medicare Adv": "Cigna (Medicare Advantage)",
        "UHC Medicare Adv": "United Healthcare (Medicare Advantage)",
        "Humana Medicare Adv": "Humana (Medicare Advantage)",
    }

    # Use short procedure name from merged data if provided
    proc_name = merged.get("drg_desc_short") or drg_desc.lower().split("(")[0].split(" without ")[0].split(" with ")[0].strip()

    # ── Compute tweet angles (raw material, not finished copy) ────────────────
    angles = []
    bs = best_spread

    if bs["payer"]:
        lo_k = round(bs["low_r"] / 1000)
        hi_k = round(bs["high_r"] / 1000)
        payer_display = TWEET_PAYER.get(bs["payer"], bs["payer"])
        angles.append({
            "type": "cross_hospital_same_payer",
            "label": f"{payer_display}: {bs['ratio']:.2f}x spread",
            "detail": (
                f"{payer_display} pays ${lo_k}K at {bs['low_h']} and "
                f"${hi_k}K at {bs['high_h']} for {proc_name} in {metro.title()}."
            ),
            "validated": bs["ratio"] >= 1.3,
            "flag": None if bs["ratio"] >= 1.3 else "spread below 1.3x — verify before using",
        })

    # Intra-system variation: detect hospitals that share a parent name
    system_groups: dict[str, list[str]] = {}
    for h in hospitals:
        words = h.upper().split()
        key = words[0] if words else h
        system_groups.setdefault(key, []).append(h)
    for key, group in system_groups.items():
        if len(group) < 2:
            continue
        for payer in ordered_payers:
            if payer in ANOMALY_PAYERS:
                continue
            vals = {h: mrf.get(h, {}).get(payer) for h in group if mrf.get(h, {}).get(payer)}
            if len(vals) < 2:
                continue
            lo_h = min(vals, key=vals.get)
            hi_h = max(vals, key=vals.get)
            ratio = vals[hi_h] / vals[lo_h]
            if ratio >= 1.2:
                payer_d = TWEET_PAYER.get(payer, payer)
                angles.append({
                    "type": "intra_system",
                    "label": f"Intra-system: {payer_d} {ratio:.2f}x within {key.title()} network",
                    "detail": (
                        f"Same hospital system ({key.title()}), same city, same {payer_d} plan — "
                        f"${round(vals[lo_h]/1000)}K at {lo_h} vs ${round(vals[hi_h]/1000)}K at {hi_h}."
                    ),
                    "validated": True,
                    "flag": None,
                })

    # Cash price anomaly: cash < any commercial plan at same hospital
    for h in hospitals:
        cash = mrf.get(h, {}).get("_cash")
        if not cash:
            continue
        for payer in COMMERCIAL_PAYERS:
            rate = mrf.get(h, {}).get(payer)
            if rate and cash < rate:
                angles.append({
                    "type": "cash_cheaper_than_insured",
                    "label": f"Cash cheaper than {TWEET_PAYER.get(payer, payer)} at {h}",
                    "detail": (
                        f"Uninsured cash price at {h} (${round(cash/1000)}K) is lower than "
                        f"what {TWEET_PAYER.get(payer, payer)} pays (${round(rate/1000)}K) "
                        f"for the same {proc_name}."
                    ),
                    "validated": True,
                    "flag": "Verify: cash price may reflect a different service bundle",
                })

    # Outlier hospital: one hospital's rates are consistently highest across all payers
    hosp_avg = {}
    for h in hospitals:
        rates = [v for k, v in mrf.get(h, {}).items() if not k.startswith("_") and k not in ANOMALY_PAYERS]
        if rates:
            hosp_avg[h] = sum(rates) / len(rates)
    if len(hosp_avg) >= 2:
        hi_hosp = max(hosp_avg, key=hosp_avg.get)
        lo_hosp = min(hosp_avg, key=hosp_avg.get)
        avg_ratio = hosp_avg[hi_hosp] / hosp_avg[lo_hosp]
        if avg_ratio >= 1.3:
            angles.append({
                "type": "consistent_outlier",
                "label": f"{hi_hosp} is {avg_ratio:.2f}x higher on average across all payers",
                "detail": (
                    f"{hi_hosp} averages ${round(hosp_avg[hi_hosp]/1000)}K across all payers "
                    f"vs ${round(hosp_avg[lo_hosp]/1000)}K at {lo_hosp} — "
                    f"higher across the board, not just for one insurer."
                ),
                "validated": avg_ratio >= 1.3,
                "flag": "Verify: average may be skewed by different payer mix at each hospital",
            })

    # Rates below Medicare floor (red flag)
    mcr_avg = None
    for pid, mrow in medicare.items():
        if mcr_avg is None:
            mcr_avg = mrow.get("avg_total_paid", 0)
    anomalous_rates = []
    if mcr_avg:
        for h in hospitals:
            for payer in COMMERCIAL_PAYERS:
                rate = mrf.get(h, {}).get(payer)
                if rate and rate < mcr_avg * 0.9:
                    anomalous_rates.append(
                        f"{h} / {TWEET_PAYER.get(payer, payer)}: ${rate:,.0f} "
                        f"(Medicare avg paid: ${mcr_avg:,.0f}) — likely per-diem or bundled, not DRG"
                    )

    # Build tweet draft based on best angle
    if angles:
        best_angle = next((a for a in angles if a["validated"] and a["type"] == "cross_hospital_same_payer"), None)
        if not best_angle:
            best_angle = next((a for a in angles if a["validated"]), None)
        if best_angle:
            tweet = (
                f"[DRAFT — rewrite per voice.md]\n\n"
                f"Angle: {best_angle['label']}\n\n"
                f"{best_angle['detail']}\n\n"
                f"— {metro.title()} metro, DRG {drg} ({proc_name}), data as of {merged.get('date', 'today')}."
            )
        else:
            tweet = "No validated headline angle found — review the table manually."
    else:
        tweet = "No clear headline spread found — review the table manually."

    return {
        "table": table,
        "headline": best_spread,
        "angles": angles,
        "anomalous_rates": anomalous_rates,
        "tweet": tweet,
        "subtweet": table,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="Path to merged JSON file")
    parser.add_argument("--metro", help="Metro (for standalone label only)")
    parser.add_argument("--drg", help="DRG code (for standalone label only)")
    args = parser.parse_args()

    if args.input:
        merged = json.loads(Path(args.input).read_text())
    else:
        merged = json.loads(sys.stdin.read())

    result = build_table(merged)

    print("\n=== ANGLES (validated findings) ===")
    for a in result.get("angles", []):
        status = "✓" if a["validated"] else "✗"
        print(f"\n{status} [{a['type']}] {a['label']}")
        print(f"  {a['detail']}")
        if a.get("flag"):
            print(f"  ⚠ {a['flag']}")

    if result.get("anomalous_rates"):
        print("\n=== ANOMALOUS RATES (exclude from headline) ===")
        for r in result["anomalous_rates"]:
            print(f"  ⚠ {r}")

    print("\n=== TWEET DRAFT ===")
    print(result["tweet"])
    print("\n=== TABLE (subtweet) ===")
    print(result["table"])


if __name__ == "__main__":
    main()
