---
name: build-table
description: "Formats negotiated + Medicare data into the monospaced comparison table and computes the headline spread. Use as the final formatting step."
---

Input: merged JSON with mrf_rates + medicare_data + drg metadata.
Output: formatted monospaced table (stdout) + headline numbers.

Run standalone:
  python skills/build-table/build_table.py --input output/merged.json
  python skills/build-table/build_table.py --metro chicago --drg 470
