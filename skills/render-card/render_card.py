#!/usr/bin/env python3
"""
Render a hospital pricing comparison card as a self-contained HTML file.
Open in any browser and screenshot — no external dependencies.
"""
import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Mirrors build-table's ordering / anomaly logic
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
ANOMALY_PAYERS = {"UHC Core/Navigate"}

# Short display labels for the table
PAYER_SHORT = {
    "Aetna Commercial": "Aetna",
    "BCBS HMO": "BCBS HMO",
    "BCBS Other": "BCBS Other",
    "BCBS PPO": "BCBS PPO",
    "Cigna Commercial": "Cigna",
    "UHC Commercial": "UHC",
    "UHC Core/Navigate": "UHC Core/Nav †",
    "Humana Commercial": "Humana",
    "Aetna Medicare Adv": "Aetna MA",
    "BCBS Medicare Adv": "BCBS MA",
    "Cigna Medicare Adv": "Cigna MA",
    "UHC Medicare Adv": "UHC MA",
    "Humana Medicare Adv": "Humana MA",
}


def fmt_dollars(v):
    return f"${v:,.0f}"


def compute_headline(hospitals, mrf):
    all_payers = set()
    for h in hospitals:
        all_payers.update(k for k in mrf.get(h, {}) if not k.startswith("_"))

    ordered = [p for p in PAYER_ORDER if p in all_payers]
    ordered += sorted(p for p in all_payers if p not in PAYER_ORDER)

    best = {"payer": None, "low_h": None, "low_r": 0, "high_h": None, "high_r": 0, "ratio": 0}
    for payer in ordered:
        if payer in ANOMALY_PAYERS:
            continue
        valid = {h: mrf[h][payer] for h in hospitals if mrf.get(h, {}).get(payer)}
        if len(valid) < 2:
            continue
        lo_h = min(valid, key=valid.get)
        hi_h = max(valid, key=valid.get)
        ratio = valid[hi_h] / valid[lo_h]
        if ratio > best["ratio"]:
            best = {
                "payer": payer,
                "low_h": lo_h, "low_r": valid[lo_h],
                "high_h": hi_h, "high_r": valid[hi_h],
                "ratio": ratio,
            }
    return best


def render_card(merged: dict, out_path: Path = None) -> Path:
    hospitals = merged.get("hospital_order", list(merged["mrf_rates"].keys()))
    mrf = merged["mrf_rates"]
    medicare = merged.get("medicare", {})
    drg = merged["drg"]
    drg_desc = merged.get("drg_desc", f"DRG {drg}")
    metro = merged.get("metro", "")
    run_date = merged.get("date", date.today().isoformat())

    # Short procedure name — drop parenthetical qualifiers
    proc_short = drg_desc.split("(")[0].split(" WITHOUT ")[0].split(" WITH ")[0].strip().title()

    # Collect payers
    all_payers = set()
    for h in hospitals:
        all_payers.update(k for k in mrf.get(h, {}) if not k.startswith("_"))
    ordered_payers = [p for p in PAYER_ORDER if p in all_payers]
    ordered_payers += sorted(p for p in all_payers if p not in PAYER_ORDER)

    headline = compute_headline(hospitals, mrf)

    # Medicare lookup by hospital name substring
    def get_mcr(hosp_name):
        for pid, row in medicare.items():
            mname = row.get("hospital_name", "").lower()
            if mname in hosp_name.lower() or hosp_name.lower() in mname:
                return row
        return None

    # Short hospital display names (first two words)
    def short_name(name):
        words = name.split()
        return " ".join(words[:2]) if len(words) > 2 else name

    # ── Build table rows HTML ─────────────────────────────────────────────────
    col_count = len(hospitals)
    rows_html = ""

    has_commercial = any(
        p for p in ordered_payers
        if not any(k in p for k in ("Medicare", "Adv", "MA"))
    )
    last_commercial_idx = -1
    for i, p in enumerate(ordered_payers):
        if not any(k in p for k in ("Medicare", "Adv", "MA")):
            last_commercial_idx = i

    for i, payer in enumerate(ordered_payers):
        is_headline = (payer == headline["payer"])
        is_anomaly = payer in ANOMALY_PAYERS
        is_last_commercial = (i == last_commercial_idx)

        row_class = "row-headline" if is_headline else ""
        border_style = "border-bottom: 2px solid #D1D5DB;" if is_last_commercial else ""

        label = PAYER_SHORT.get(payer, payer)
        cells = f'<td class="payer-label">{label}</td>'

        for h in hospitals:
            rate = mrf.get(h, {}).get(payer)
            if rate is not None:
                display = fmt_dollars(rate)
                cell_class = "rate-cell rate-highlight" if is_headline else "rate-cell"
                if is_headline and h == headline["high_h"]:
                    cell_class += " rate-high"
                elif is_headline and h == headline["low_h"]:
                    cell_class += " rate-low"
            else:
                display = "—"
                cell_class = "rate-cell rate-missing"
            cells += f'<td class="{cell_class}">{display}</td>'

        # Headline annotation column
        if is_headline:
            ratio_str = f"{headline['ratio']:.1f}×"
            annotation = f'<td class="annotation">{ratio_str}</td>'
        else:
            annotation = '<td class="annotation"></td>'

        rows_html += f'<tr class="{row_class}" style="{border_style}">{cells}{annotation}</tr>\n'

    # Cash row
    cash_row_html = ""
    cash_available = {h: mrf.get(h, {}).get("_cash") for h in hospitals if mrf.get(h, {}).get("_cash")}
    if cash_available:
        cells = '<td class="payer-label cash-label">Uninsured / cash</td>'
        for h in hospitals:
            r = cash_available.get(h)
            cells += f'<td class="rate-cell">{fmt_dollars(r) if r else "—"}</td>'
        cells += '<td class="annotation"></td>'
        cash_row_html = f'<tr class="row-cash"><td colspan="{col_count + 2}" style="padding:0;border-top:2px solid #D1D5DB;"></td></tr>'
        cash_row_html += f'<tr class="row-cash">{cells}</tr>'

    # Medicare rows
    mcr_paid_cells = '<td class="payer-label mcr-label">Medicare avg paid <span class="footnote-mark">*</span></td>'
    mcr_count_cells = '<td class="payer-label mcr-label">Medicare cases</td>'
    for h in hospitals:
        mcr = get_mcr(h)
        if mcr:
            mcr_paid_cells += f'<td class="rate-cell mcr-cell">{fmt_dollars(mcr["avg_total_paid"])}</td>'
            mcr_count_cells += f'<td class="rate-cell mcr-cell">{mcr["discharge_count"]:,}</td>'
        else:
            mcr_paid_cells += '<td class="rate-cell mcr-cell">n/a</td>'
            mcr_count_cells += '<td class="rate-cell mcr-cell">n/a</td>'
    mcr_paid_cells += '<td class="annotation"></td>'
    mcr_count_cells += '<td class="annotation"></td>'

    # Column headers
    header_cells = '<th class="col-payer"></th>'
    for h in hospitals:
        header_cells += f'<th class="col-hospital">{short_name(h)}</th>'
    header_cells += '<th class="col-annotation"></th>'

    # Source lines per hospital
    config_path = REPO_ROOT / "config" / "metros.json"
    metros_cfg = json.loads(config_path.read_text())
    hosp_cfg = {h["name"]: h for h in metros_cfg.get(metro, [])}
    source_lines = []
    for h in hospitals:
        cfg = hosp_cfg.get(h, {})
        url = cfg.get("mrf_url", "")
        if url:
            domain = "/".join(url.split("/")[:3])
            source_lines.append(f"{short_name(h)}: <span class='src-url'>{domain}</span>")

    callout_html = ""
    if headline["payer"]:
        lo_k = round(headline["low_r"] / 1000)
        hi_k = round(headline["high_r"] / 1000)
        payer_short = PAYER_SHORT.get(headline["payer"], headline["payer"])
        callout_html = f"""
        <div class="callout">
          <span class="callout-payer">{payer_short}</span> pays
          <span class="callout-lo">${lo_k}K</span> at {short_name(headline['low_h'])}
          and <span class="callout-hi">${hi_k}K</span> at {short_name(headline['high_h'])}
          &mdash; same city, same plan, same procedure.
        </div>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HPT Triage · DRG {drg} · {metro.title()}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}

  body {{
    background: #F3F4F6;
    display: flex;
    justify-content: center;
    align-items: flex-start;
    padding: 40px 20px;
    font-family: -apple-system, 'Helvetica Neue', Arial, sans-serif;
  }}

  .card {{
    background: #FFFFFF;
    width: 780px;
    border-radius: 4px;
    overflow: hidden;
    box-shadow: 0 1px 3px rgba(0,0,0,0.12), 0 4px 16px rgba(0,0,0,0.08);
  }}

  /* ── Header ── */
  .card-header {{
    background: #111827;
    color: #FFFFFF;
    padding: 20px 28px 18px;
    display: flex;
    justify-content: space-between;
    align-items: baseline;
  }}
  .brand {{
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: #9CA3AF;
  }}
  .header-date {{
    font-size: 11px;
    color: #6B7280;
    letter-spacing: 0.05em;
  }}
  .header-title {{
    margin-top: 6px;
    font-size: 20px;
    font-weight: 700;
    line-height: 1.2;
    letter-spacing: -0.02em;
  }}
  .header-sub {{
    margin-top: 4px;
    font-size: 12px;
    color: #9CA3AF;
    letter-spacing: 0.02em;
  }}

  /* ── Callout ── */
  .callout {{
    background: #FFFBEB;
    border-left: 3px solid #F59E0B;
    padding: 12px 28px;
    font-size: 13px;
    color: #374151;
    line-height: 1.5;
  }}
  .callout-payer {{ font-weight: 700; color: #111827; }}
  .callout-lo {{ font-weight: 600; color: #059669; }}
  .callout-hi {{ font-weight: 600; color: #DC2626; }}

  /* ── Table ── */
  .table-wrap {{
    padding: 0 28px 4px;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
  }}

  thead tr {{
    border-bottom: 2px solid #111827;
  }}

  th {{
    padding: 10px 8px 8px;
    text-align: right;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #6B7280;
    white-space: nowrap;
  }}
  th.col-payer {{
    text-align: left;
    width: 38%;
  }}
  th.col-annotation {{
    width: 42px;
    text-align: left;
  }}

  td {{
    padding: 7px 8px;
    vertical-align: middle;
    border-bottom: 1px solid #F3F4F6;
  }}

  .payer-label {{
    text-align: left;
    color: #374151;
    font-size: 12.5px;
    padding-right: 16px;
    white-space: nowrap;
  }}
  .cash-label {{ color: #6B7280; font-style: italic; }}
  .mcr-label {{ color: #6B7280; font-size: 11.5px; }}

  .rate-cell {{
    text-align: right;
    font-family: 'SF Mono', 'Fira Code', Menlo, 'Courier New', monospace;
    font-size: 12.5px;
    color: #111827;
    white-space: nowrap;
  }}
  .rate-missing {{ color: #D1D5DB; }}
  .mcr-cell {{ color: #6B7280; font-size: 11.5px; }}

  /* Headline row */
  .row-headline td {{ background: #FEF3C7; }}
  .row-headline .payer-label {{
    font-weight: 700;
    color: #111827;
  }}
  .rate-high {{ color: #DC2626; font-weight: 700; }}
  .rate-low {{ color: #059669; font-weight: 600; }}

  .annotation {{
    text-align: left;
    padding-left: 6px;
    font-size: 11px;
    font-weight: 700;
    color: #F59E0B;
    white-space: nowrap;
  }}

  .row-cash td {{ background: #F9FAFB; }}

  /* Medicare section divider */
  .mcr-divider td {{
    border-top: 2px solid #D1D5DB;
    padding: 0;
    height: 0;
  }}

  /* ── Footer ── */
  .card-footer {{
    padding: 14px 28px 18px;
    border-top: 1px solid #E5E7EB;
    margin-top: 8px;
  }}
  .footnote {{
    font-size: 10.5px;
    color: #9CA3AF;
    line-height: 1.6;
  }}
  .footnote-mark {{ font-size: 9px; vertical-align: super; }}
  .src-url {{ color: #6B7280; }}

  .footer-rule {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid #F3F4F6;
  }}
  .footer-brand {{
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #D1D5DB;
  }}
  .footer-law {{
    font-size: 10px;
    color: #D1D5DB;
  }}
</style>
</head>
<body>
<div class="card">

  <div class="card-header">
    <div>
      <div class="brand">HPT Triage</div>
      <div class="header-title">DRG {drg} &middot; {proc_short}</div>
      <div class="header-sub">{metro.title()} metro &middot; Contracted payer rates</div>
    </div>
    <div class="header-date">{run_date}</div>
  </div>

  {callout_html}

  <div class="table-wrap">
    <table>
      <thead>
        <tr>{header_cells}</tr>
      </thead>
      <tbody>
        {rows_html}
        {cash_row_html}
        <tr class="mcr-divider"><td colspan="{col_count + 2}"></td></tr>
        <tr>{mcr_paid_cells}</tr>
        <tr>{mcr_count_cells}</tr>
      </tbody>
    </table>
  </div>

  <div class="card-footer">
    <div class="footnote">
      <sup>*</sup> Average total payment (Medicare + patient) per discharge, Medicare FFS patients only (CMS, CY2024).
      Contracted rates are total allowed amounts per payer-hospital agreement, not actual payments.
      {"<br>† UHC Core/Navigate may reflect a bundled/episode payment arrangement, not a comparable FFS contract." if "UHC Core/Navigate" in ordered_payers else ""}
    </div>
    <div class="footer-rule">
      <span class="footer-brand">hpt-triage.com</span>
      <span class="footer-law">Sources: Hospital MRFs (CMS 45 CFR §180.50) &middot; data.cms.gov Medicare Inpatient CY2024</span>
    </div>
  </div>

</div>
</body>
</html>"""

    if out_path is None:
        drg_safe = drg.replace(" ", "_")
        metro_safe = metro.replace(" ", "_")
        out_path = REPO_ROOT / "output" / f"card_{metro_safe}_{drg_safe}_{run_date}.html"

    out_path.write_text(html, encoding="utf-8")
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="Path to merged JSON file (or stdin)")
    parser.add_argument("--output", help="Output HTML path (default: output/card_*.html)")
    parser.add_argument("--open", action="store_true", help="Open in default browser after writing")
    args = parser.parse_args()

    if args.input:
        merged = json.loads(Path(args.input).read_text())
    else:
        merged = json.loads(sys.stdin.read())

    out_path = Path(args.output) if args.output else None
    result_path = render_card(merged, out_path)
    print(f"Card written to: {result_path}")

    if args.open:
        subprocess.run(["open", str(result_path)])


if __name__ == "__main__":
    main()
