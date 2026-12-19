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
def placements(winners: list[dict] | None, losers: list[dict] | None = None, playoff_teams: int = 6) -> dict[int, int]:
    """roster_id -> final place from the finished games of Sleeper's playoff brackets. In the winners bracket a game
    with place `p` decides p (winner) and p+1 (loser); the consolation bracket (the bottom four) does the same
    below the playoff teams, so its place 1 is 7th. Unfinished games are skipped."""
    out: dict[int, int] = {}
    for bracket, offset in ((winners, 0), (losers, playoff_teams)):
        for m in bracket or []:
            p, w, l = m.get("p"), m.get("w"), m.get("l")
            if p and w and l:
                out[int(w)] = int(p) + offset
                out[int(l)] = int(p) + offset + 1
    return out


def standings(users: list[dict], rosters: list[dict], winners: list[dict] | None = None,
              losers: list[dict] | None = None, playoff_teams: int = 6) -> list[dict]:
    """League table sorted the Foundry way (wins, then points for). Places already decided by the playoff and
    consolation games take exactly that spot; everyone else fills the remaining spots in regular-season order.
    `decided` says whether a team's spot is final."""
    names = {u["user_id"]: u.get("metadata", {}).get("team_name") or u.get("display_name") or "Unknown" for u in users}
    rows = []
    for r in rosters:
        s = r.get("settings") or {}
        rows.append({"roster_id": r.get("roster_id"), "owner_id": r.get("owner_id"),
                     "team": names.get(r.get("owner_id"), "Unassigned"),
                     "wins": s.get("wins", 0), "losses": s.get("losses", 0), "ties": s.get("ties", 0),
                     "points_for": round(s.get("fpts", 0) + s.get("fpts_decimal", 0) / 100, 2)})
    rows.sort(key=lambda x: (-x["wins"], -x["points_for"]))
    for i, row in enumerate(rows, 1):
        row["seed"] = i
    decided = placements(winners, losers, playoff_teams)
    slots: list[dict | None] = [None] * len(rows)
    for row in rows:
        place = decided.get(row["roster_id"])
        if place and 1 <= place <= len(rows) and slots[place - 1] is None:
            slots[place - 1] = row
            row["decided"] = True
        else:
            row["decided"] = False
    rest = iter(r for r in rows if not r["decided"])
    ordered = [slot or next(rest) for slot in slots]
    for i, row in enumerate(ordered, 1):
        row["finish"] = i
    return ordered


async def _get(client: httpx.AsyncClient, path: str) -> Any:
    r = await client.get(f"{SLEEPER_BASE}/v1{path}", timeout=20)
    r.raise_for_status()
    return r.json()


async def fetch_league(league_id: str) -> dict:
    async with httpx.AsyncClient() as client:
        league, users, rosters, winners, losers = await asyncio.gather(
            _get(client, f"/league/{league_id}"), _get(client, f"/league/{league_id}/users"),
            _get(client, f"/league/{league_id}/rosters"), _get(client, f"/league/{league_id}/winners_bracket"),
            _get(client, f"/league/{league_id}/losers_bracket"))
    return {"league": league, "users": users, "rosters": rosters, "winners": winners, "losers": losers}


async def raw_league(league_id: str, past: bool = False) -> dict:
    """A league's Sleeper data; seasons that are over don't change, so they're kept a week."""
    return await cache.cached_fetch(f"foundry_{league_id}", 7 * 86400 if past else 900, lambda: fetch_league(league_id))


def table_from(raw: dict) -> list[dict]:
    pt = ((raw.get("league") or {}).get("settings") or {}).get("playoff_teams") or 6
    return standings(raw["users"], raw["rosters"], raw["winners"], raw.get("losers"), pt)


async def league_table(tier: str, league_id: str) -> dict:
    raw = await raw_league(league_id)
    return {"tier": tier, "league_id": league_id, "name": (raw.get("league") or {}).get("name"),
            "status": (raw.get("league") or {}).get("status"), "rows": table_from(raw)}


async def season_chain(tier: str, league_id: str) -> list[dict]:
    """This tier's league for every season since formation, oldest first: [{tier, season, status, rows}].
    Follows each league's previous_league_id."""
    chain, lid, current = [], league_id, True
    while lid and lid != "0" and len(chain) < 12:
        raw = await raw_league(lid, past=not current)
        lg = raw.get("league") or {}
        chain.append({"tier": tier, "season": int(lg.get("season") or 0), "status": lg.get("status"), "league_id": lid,
                      "name": lg.get("name"), "rows": table_from(raw),
                      "users": {u["user_id"]: u.get("display_name") or "Unknown" for u in raw["users"]}})
        lid, current = lg.get("previous_league_id"), False
    return chain[::-1]


def _norm(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def manager_histories(seasons: list[dict], current_season: int, alloy: dict | None = None) -> list[dict]:
    """One record per manager in a current-season league, built from every season's leagues (all tiers), matched
    by Sleeper user: each season's tier, team, record and final finish, plus all-time totals and the moves
    between tiers. A season's finish is only counted once its league is complete (`status`)."""
    by_user: dict[str, list[dict]] = {}
    for lg in seasons:
        done = lg["status"] == "complete"
        for row in lg["rows"]:
            uid = row.get("owner_id")
            if not uid:
                continue
            by_user.setdefault(uid, []).append({
                "season": lg["season"], "tier": lg["tier"], "team": row["team"], "wins": row["wins"], "losses": row["losses"],
                "ties": row["ties"], "points_for": row["points_for"], "seed": row["seed"],
                "finish": row["finish"] if done or row["decided"] else None, "final": done})
    alloy_by_team = {}
    for r in (alloy or {}).get("alive", []):
        alloy_by_team[(_norm(r["team"]), r["tier"])] = f"alive (#{r['place']})"
    for r in (alloy or {}).get("eliminated", []):
        alloy_by_team[(_norm(r["team"]), r["tier"])] = f"out in Week {r['week']}"
    out = []
    for lg in (x for x in seasons if x["season"] == current_season):
        for row in lg["rows"]:
            uid = row.get("owner_id")
            if not uid:
                continue
            hist = sorted(by_user[uid], key=lambda h: h["season"])
            w = sum(h["wins"] for h in hist)
            l = sum(h["losses"] for h in hist)
            t = sum(h["ties"] for h in hist)
            tiers = [TIERS.index(h["tier"]) for h in hist]
            steps = [b - a for a, b in zip(tiers, tiers[1:])]
            out.append({
                "user_id": uid, "name": lg["users"].get(uid, "Unknown"), "team": row["team"], "tier": lg["tier"],
                "seasons": hist, "wins": w, "losses": l, "ties": t,
                "win_pct": round(w / (w + l + t), 3) if w + l + t else None,
                "points_for": round(sum(h["points_for"] for h in hist), 1),
                "titles": sum(1 for h in hist if h["finish"] == 1), "runner_ups": sum(1 for h in hist if h["finish"] == 2),
                "promotions": sum(1 for d in steps if d < 0), "relegations": sum(1 for d in steps if d > 0),
                "tiers_climbed": -sum(d for d in steps if d < 0), "tiers_dropped": sum(d for d in steps if d > 0),
                "alloy_2026": alloy_by_team.get((_norm(row["team"]), TIER_LETTER[lg["tier"]]))})
    out.sort(key=lambda m: (TIERS.index(m["tier"]), -(m["win_pct"] or 0)))
    return out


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
    tables, errors, chains = [], {}, []
    results = await asyncio.gather(*(season_chain(t, leagues[t]) for t in TIERS if t in leagues), return_exceptions=True)
    for tier, res in zip([t for t in TIERS if t in leagues], results):
        if isinstance(res, Exception):      # one league's failure shouldn't blank the rest
            errors[tier] = type(res).__name__
            continue
        chains.append(res)
        cur = res[-1]
        tables.append({"tier": tier, "league_id": cur["league_id"], "name": cur["name"], "status": cur["status"], "rows": cur["rows"]})
    project(tables)
    alloy = load_alloy()
    seasons = [lg for chain in chains for lg in chain]
    current = max((lg["season"] for lg in seasons), default=0)
    managers = manager_histories(seasons, current, alloy) if seasons else []
    for t in tables:      # the table rows are shared with the history; drop what the app doesn't need
        for row in t["rows"]:
            row.pop("owner_id", None)
    return {
        "tiers": TIERS, "teams_per_league": TEAMS_PER_LEAGUE, "payouts": PAYOUTS, "rankings": RANKINGS,
        "distribution": distribution(), "alloy": alloy, "leagues": tables,
        "managers": managers, "first_season": min((lg["season"] for lg in seasons), default=None),
        "leagues_missing": [t for t in TIERS if t not in leagues], "league_errors": errors,
    }
