"""A backfield split set by hand when news changes who leads it: Sleeper's lines still carry last week's roles.

data/backfield_overrides.json: for a season and week, {team, starter, partner, carry_share, target_share, note}. The two backs'
projected rushing and receiving lines are pooled, then split again: the starter takes carry_share of the carry-driven stats
(carries, rushing yards, touchdowns, first downs, fumbles) and target_share of the target-driven ones (targets, receptions,
receiving yards, touchdowns), the partner the rest. The pool itself is Sleeper's, so the team's projected volume doesn't change,
only who gets it.

The shares are Seattle's own, measured rather than guessed (2026 Weeks 1-15, the top two backs by carries plus targets each week):
the lead back took 67.8% of the pair's carries (236 of 348) but 47.3% of their targets (26 of 55) -- the second back is the one
catching passes.

If Sleeper's line already gives the starter at least that share of the carries (it has caught up with the news), nothing changes.
"""
from __future__ import annotations

import json
import logging

from app import matching, sleeper_client
from app.cache import memoize_async
from app.config import BACKFIELD_OVERRIDES_PATH

log = logging.getLogger(__name__)

_CARRY = ("rush_", "fum")
_TARGET = ("rec", "bonus_rec")


def _driver(key: str) -> str | None:
    if key.startswith(_TARGET):
        return "target"
    if key.startswith(_CARRY):
        return "carry"
    return None


def entries(season: int, week: int) -> list[dict]:
    try:
        data = json.loads(BACKFIELD_OVERRIDES_PATH.read_text())
    except (OSError, ValueError):
        return []
    return data.get(str(season), {}).get(str(week), [])


def split(starter: dict, partner: dict, carry_share: float, target_share: float) -> tuple[dict, dict] | None:
    """The two stat lines re-split, or None if the starter already has at least `carry_share` of the pair's carries."""
    s, p = starter.get("stats") or {}, partner.get("stats") or {}
    carries = (s.get("rush_att") or 0) + (p.get("rush_att") or 0)
    if carries <= 0 or (s.get("rush_att") or 0) >= carry_share * carries:
        return None
    new_s, new_p = dict(s), dict(p)
    for key in set(s) | set(p):
        driver = _driver(key)
        if driver is None:
            continue
        pool = (s.get(key) or 0) + (p.get(key) or 0)
        share = carry_share if driver == "carry" else target_share
        new_s[key] = round(pool * share, 3)
        new_p[key] = round(pool - new_s[key], 3)
    return {**starter, "stats": new_s}, {**partner, "stats": new_p}


@memoize_async(600)
async def _index() -> matching.SleeperNameIndex:
    return matching.SleeperNameIndex(await sleeper_client.get_players())


async def apply(lines: dict[str, dict], season: int, week: int) -> dict[str, dict]:
    """`lines` with each backfield override for the week applied (a new dict; the argument isn't changed)."""
    rows = entries(season, week)
    if not rows or not lines:
        return lines
    out = dict(lines)
    index = await _index()
    for r in rows:
        pos = r.get("position", "RB")
        a, b = index.find(r["starter"], r["team"], pos), index.find(r["partner"], r["team"], pos)
        if not a or not b or a not in out or b not in out:
            log.warning("backfield override for %s/%s skipped: not in Sleeper's lines", r["starter"], r["partner"])
            continue
        if (moved := split(out[a], out[b], r["carry_share"], r["target_share"])) is not None:
            out[a], out[b] = moved
    return out
