---
name: select-target
description: "Selects the metro and procedure for today's pricing analysis. Use at the start of every daily run to decide what to analyze."
---

Reads state/rotation.json to pick the next metro, queries CMS Medicare data
to rank DRGs by volume, excludes recently used DRGs, and returns candidates.

The final DRG pick (biggest commercial spread) happens after MRF fetch.

Output: {metro, hospitals, candidate_drgs: [{drg, desc, total_discharges}]}

Run standalone:
  python skills/select-target/select_target.py
