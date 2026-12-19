"""Find The Foundry's five Sleeper leagues from a manager's Sleeper username and write data/foundry/leagues.json.

    python -m scripts.foundry_discover <sleeper username> [season]

Matches the user's NFL leagues whose name mentions Foundry and a tier (Platinum, Gold, Silver, Bronze, Copper);
a manager only sits in one tier, so a commissioner/league-link account (or a second pass with another username)
is needed for the rest. Existing ids are kept.
"""
from __future__ import annotations

import json
import sys

import httpx

from app import foundry
from app.config import SLEEPER_BASE


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    username, season = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "2026")
    with httpx.Client(timeout=20) as client:
        user = client.get(f"{SLEEPER_BASE}/v1/user/{username}").json()
        leagues = client.get(f"{SLEEPER_BASE}/v1/user/{user['user_id']}/leagues/nfl/{season}").json()
    path = foundry.DATA_DIR / "leagues.json"
    data = json.loads(path.read_text()) if path.exists() else {"season": int(season), "leagues": {}}
    found = 0
    for lg in leagues:
        name = (lg.get("name") or "").lower()
        for tier in foundry.TIERS:
            if tier.lower() in name and "foundry" in name:
                data["leagues"][tier] = lg["league_id"]
                found += 1
                print(f"{tier}: {lg['league_id']}  ({lg['name']})")
    path.write_text(json.dumps(data, indent=1) + "\n")
    print(f"{found} Foundry league(s) found for {username}; wrote {path}")


if __name__ == "__main__":
    main()
