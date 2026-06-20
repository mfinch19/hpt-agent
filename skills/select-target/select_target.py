#!/usr/bin/env python3
"""
Select today's metro + candidate DRGs.
Cycles metros in rotation, ranks DRGs by volume, excludes recent ones.
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXCLUDE_RECENT_N = 5  # don't reuse a DRG for the same metro within this many runs


def select_target(dry_run: bool = False) -> dict:
    config_path = REPO_ROOT / "config" / "metros.json"
    state_path = REPO_ROOT / "state" / "rotation.json"

    metros_cfg = json.loads(config_path.read_text())
    state = json.loads(state_path.read_text())

    metro_list = state["metros"]
    last_idx = state.get("last_index", 0)
    next_idx = (last_idx + 1) % len(metro_list)
    metro = metro_list[next_idx]

    hospitals = metros_cfg.get(metro, [])
    provider_ids = [h["cms_provider_id"] for h in hospitals]

    # Get recently used DRGs for this metro
    recent_drgs = set()
    for entry in reversed(state.get("history", [])):
        if entry.get("metro") == metro:
            recent_drgs.add(str(entry["drg"]))
            if len(recent_drgs) >= EXCLUDE_RECENT_N:
                break

    # Rank DRGs by volume
    sys.path.insert(0, str(REPO_ROOT / "skills" / "fetch-medicare"))
    from fetch_medicare import fetch_top_drgs_for_metro

    top_drgs = fetch_top_drgs_for_metro(provider_ids, top_n=20)

    # Filter out recently used
    candidates = [d for d in top_drgs if d["drg"] not in recent_drgs][:10]

    result = {
        "metro": metro,
        "next_index": next_idx,
        "hospitals": hospitals,
        "provider_ids": provider_ids,
        "candidate_drgs": candidates,
        "excluded_drgs": list(recent_drgs),
    }

    if not dry_run:
        # Advance the index in state
        state["last_index"] = next_idx
        state_path.write_text(json.dumps(state, indent=2))

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="Don't advance rotation state")
    args = parser.parse_args()

    result = select_target(dry_run=args.dry_run)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
