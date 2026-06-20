---
name: render-card
description: "Renders the pricing comparison data as a styled HTML card for Twitter screenshots. Use after build-table."
---

Input: merged JSON (same format as build-table).
Output: self-contained HTML file in output/ — open in browser and screenshot.

Run standalone:
  python skills/render-card/render_card.py --input output/merged.json --open
  python skills/render-card/render_card.py --input output/merged.json --output my_card.html

The --open flag launches the card in your default browser immediately.
