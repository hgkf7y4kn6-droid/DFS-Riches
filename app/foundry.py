"""The Foundry: a 50-team promotion and relegation fantasy league on Sleeper (admin-only pilot).

Rules come from the 2026 Foundry League Charter:

* Five 10-team leagues (Platinum, Gold, Silver, Bronze, Copper). Every finishing position (1st-10th in each
  league), plus the Alloy Cup champion, has a Foundry Ranking 1-51. Rankings 1-10 are next season's Platinum,
  11-20 Gold, and so on ("dynamic" promotion and relegation: teams move zero to four tiers).
* The Alloy Cup champion is guaranteed Platinum: the table reserves ranking 5 ("AC") and, once the champion is
  known, their own finishing position is removed and everyone below it moves up one spot.
* The Alloy Cup is a best-ball guillotine across all 50 teams: 4 cut a week in weeks 1-4, 3 in weeks 5-12,
  2 in weeks 13-16 and 1 in week 17.

Live league standings come from Sleeper's public API once the five league ids are filled in
(data/foundry/leagues.json); the Alloy Cup standings are the commissioners' report (data/foundry/alloy_cup_*.json).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx

from app import cache
from app.config import SLEEPER_BASE

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "foundry"
TIERS = ["Platinum", "Gold", "Silver", "Bronze", "Copper"]
TIER_LETTER = {"Platinum": "P", "Gold": "G", "Silver": "S", "Bronze": "B", "Copper": "C"}
LETTER_TIER = {v: k for k, v in TIER_LETTER.items()}
TEAMS_PER_LEAGUE = 10
AC_RANK = 5                      # the Alloy Cup champion's reserved Foundry Ranking

# Foundry Ranking by finishing position (index 0 = 1st), straight from the charter's table.
RANKINGS: dict[str, list[int]] = {
    "Platinum": [1, 6, 7, 9, 13, 17, 21, 26, 31, 36],
    "Gold": [2, 8, 10, 14, 18, 23, 28, 33, 38, 42],
    "Silver": [3, 11, 15, 19, 24, 29, 34, 39, 43, 46],
    "Bronze": [4, 16, 20, 25, 30, 35, 40, 44, 47, 49],
    "Copper": [12, 22, 27, 32, 37, 41, 45, 48, 50, 51],
}

PAYOUTS: dict[str, dict[str, str]] = {
    "Platinum": {"1st": "$975 + Ring", "2nd": "$375"},
    "Gold": {"1st": "$675", "2nd": "$250"},
    "Silver": {"1st": "$500", "2nd": "$125"},
    "Bronze": {"1st": "$375", "2nd": "$75"},
    "Copper": {"1st": "$300", "2nd": "$50"},
    "Alloy Cup": {"Winner": "$200 + Platinum League"},
}

# Teams cut each week of the 17-week Alloy Cup.
ALLOY_CUTS = {**{w: 4 for w in range(1, 5)}, **{w: 3 for w in range(5, 13)}, **{w: 2 for w in range(13, 17)}, 17: 1}


def position_label(tier: str, finish: int) -> str:
    """The charter's shorthand: finishing 5th in Gold is "5G"."""
    return f"{finish}{TIER_LETTER[tier]}"


def ranking(tier: str, finish: int) -> int:
    """Foundry Ranking (1-51) of a finishing position (finish 1-10)."""
    return RANKINGS[tier][finish - 1]


def _ladder() -> dict[int, str]:
    return {RANKINGS[t][i]: position_label(t, i + 1) for t in TIERS for i in range(TEAMS_PER_LEAGUE)}


def distribution(champion: tuple[str, int] | None = None) -> list[list[str]]:
    """Next season's leagues as lists of position labels, Platinum first.

    Without a champion this is the charter's ideal table (ranking 5 left empty). With one (tier, finish), their
    own position is removed, "AC" holds ranking 5 and everyone below the removed position moves up one spot."""
    ladder = _ladder()
    ranks = sorted(set(ladder) | {AC_RANK})
    if champion is None:
        ranks = [r for r in ranks if r != AC_RANK]
    else:
        ranks = [r for r in ranks if r != ranking(*champion)]
    labels = ["AC" if r == AC_RANK else ladder[r] for r in ranks]
    return [labels[i:i + TEAMS_PER_LEAGUE] for i in range(0, len(labels), TEAMS_PER_LEAGUE)]


def next_tier(tier: str, finish: int, champion: tuple[str, int] | None = None) -> str:
    """The league a team starts next season in, given where it finishes (and the Alloy Cup champion, if known)."""
    label = position_label(tier, finish)
    for i, row in enumerate(distribution(champion)):
        if label in row:
            return TIERS[i]
    return "Out"   # the champion's own spot is replaced by AC (Platinum); handled by callers


def movement(tier: str, finish: int, champion: tuple[str, int] | None = None) -> dict:
    """Where a finish leads: the next tier and how many tiers that moves the team (positive = promoted)."""
    if champion == (tier, finish):
        nxt = "Platinum"
    else:
        nxt = next_tier(tier, finish, champion)
    return {"label": position_label(tier, finish), "rank": ranking(tier, finish), "next_tier": nxt,
            "moves": TIERS.index(tier) - TIERS.index(nxt)}


def alloy_schedule() -> list[dict]:
    """Stage table for the 17 weeks: teams alive going into the week, cuts, and who's left after."""
    rows, alive = [], 50
    for week in range(1, 18):
        cuts = ALLOY_CUTS[week]
        rows.append({"week": week, "alive": alive, "cuts": cuts, "left": alive - cuts})
        alive -= cuts
    return rows


def load_alloy() -> dict | None:
    path = DATA_DIR / "alloy_cup_2026.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    sched = alloy_schedule()
    through = data.get("through_week", 0)
    data["schedule"] = sched
    data["remaining"] = sched[through - 1]["left"] if 1 <= through <= 17 else 50
    data["next_cut"] = ALLOY_CUTS.get(through + 1)
    by_tier: dict[str, int] = {}
    for row in data.get("alive", []):
        name = LETTER_TIER.get(row["tier"], row["tier"])
        by_tier[name] = by_tier.get(name, 0) + 1
    data["alive_by_tier"] = by_tier
    return data


def load_leagues() -> dict[str, str]:
    path = DATA_DIR / "leagues.json"
    if not path.exists():
        return {}
    ids = json.loads(path.read_text()).get("leagues") or {}
    return {t: str(ids[t]).strip() for t in TIERS if str(ids.get(t) or "").strip()}


# ------------------------------------------------------------------ Sleeper standings
def placements(bracket: list[dict]) -> dict[int, int]:
    """roster_id -> final place from a finished Sleeper playoff bracket: a game with place `p` decides p (winner)
    and p+1 (loser). Unfinished games are skipped."""
    out: dict[int, int] = {}
    for m in bracket or []:
        p, w, l = m.get("p"), m.get("w"), m.get("l")
        if p and w and l:
            out[int(w)] = int(p)
            out[int(l)] = int(p) + 1
    return out


def standings(users: list[dict], rosters: list[dict], winners: list[dict] | None = None) -> list[dict]:
    """League table sorted the Foundry way (wins, then points for). Once the winners bracket has decided places
    1-6 those override the regular-season order; the rest keep their regular-season order until the consolation
    games are final. `final` says whether every spot is decided."""
    names = {u["user_id"]: u.get("metadata", {}).get("team_name") or u.get("display_name") or "Unknown" for u in users}
    rows = []
    for r in rosters:
        s = r.get("settings") or {}
        rows.append({"roster_id": r.get("roster_id"), "team": names.get(r.get("owner_id"), "Unassigned"),
                     "wins": s.get("wins", 0), "losses": s.get("losses", 0), "ties": s.get("ties", 0),
                     "points_for": round(s.get("fpts", 0) + s.get("fpts_decimal", 0) / 100, 2)})
    rows.sort(key=lambda x: (-x["wins"], -x["points_for"]))
    for i, row in enumerate(rows, 1):
        row["seed"] = i
    decided = placements(winners or [])
    if decided:
        rows.sort(key=lambda x: (decided.get(x["roster_id"], 100 + x["seed"])))
    for i, row in enumerate(rows, 1):
        row["finish"] = i
        row["decided"] = row["roster_id"] in decided
    return rows


async def _get(client: httpx.AsyncClient, path: str) -> Any:
    r = await client.get(f"{SLEEPER_BASE}/v1{path}", timeout=20)
    r.raise_for_status()
    return r.json()


async def fetch_league(league_id: str) -> dict:
    async with httpx.AsyncClient() as client:
        users, rosters, winners, league = await asyncio.gather(
            _get(client, f"/league/{league_id}/users"), _get(client, f"/league/{league_id}/rosters"),
            _get(client, f"/league/{league_id}/winners_bracket"), _get(client, f"/league/{league_id}"))
    return {"users": users, "rosters": rosters, "winners": winners, "league": league}


async def league_table(tier: str, league_id: str) -> dict:
    raw = await cache.cached_fetch(f"foundry_{league_id}", 900, lambda: fetch_league(league_id))
    rows = standings(raw["users"], raw["rosters"], raw["winners"])
    return {"tier": tier, "league_id": league_id, "name": (raw.get("league") or {}).get("name"),
            "status": (raw.get("league") or {}).get("status"), "rows": rows}


def project(tables: list[dict], champion: tuple[str, int] | None = None) -> None:
    """Add payout and next-season placement to each row of each league table, in place."""
    for t in tables:
        pay = PAYOUTS[t["tier"]]
        for row in t["rows"]:
            row["move"] = movement(t["tier"], row["finish"], champion)
            row["payout"] = pay.get("1st") if row["finish"] == 1 else pay.get("2nd") if row["finish"] == 2 else None


async def build() -> dict:
    """Everything the Foundry tab shows."""
    leagues = load_leagues()
    tables, errors = [], {}
    for tier in TIERS:
        if tier not in leagues:
            continue
        try:
            tables.append(await league_table(tier, leagues[tier]))
        except Exception as exc:   # one league's failure shouldn't blank the rest
            errors[tier] = type(exc).__name__
    project(tables)
    return {
        "tiers": TIERS, "teams_per_league": TEAMS_PER_LEAGUE, "payouts": PAYOUTS, "rankings": RANKINGS,
        "distribution": distribution(), "alloy": load_alloy(), "leagues": tables,
        "leagues_missing": [t for t in TIERS if t not in leagues], "league_errors": errors,
    }
