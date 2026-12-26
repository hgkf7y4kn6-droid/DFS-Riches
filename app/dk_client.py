"""Client for DraftKings' public (unauthenticated, undocumented) contest and
salary endpoints.

Two endpoints matter:
  - GET /draftgroups/v1/
        Lists every "Upcoming" draft group across all sports. For NFL
        (sportId 1) each entry carries a contestType.contestTypeId, a
        games[] list (their count tells us classic full-slate vs. a
        single-game Showdown), and a start-time window we match against the
        real schedule pulled from Sleeper. contestTypeId 96 is DraftKings'
        standard "Showdown Captain Mode" (CPT slot at 1.5x salary/points +
        5 FLEX slots) -- confirmed by inspecting roster slot ids on a known
        Showdown draft group. This listing only contains contests that
        haven't started yet, so once a slate's games kick off its
        draftGroupId disappears from here.
  - GET /draftgroups/v1/draftgroups/{id}/draftables
        The actual player pool + salaries for one draft group. Keeps
        serving already-started/completed slates by id even after they
        vanish from the listing above, which is why app/config.py and
        data/dk_overrides.json carry a manual id fallback for slates that
        already started before this app's discovery ran.
"""
from __future__ import annotations

import asyncio

import json
import re
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.cache import cached_fetch
from app.config import (
    ET,
    DK_BASE,
    DK_CLASSIC_CONTEST_TYPE_ID,
    DK_OVERRIDES_PATH,
    DK_SHOWDOWN_CPT_SLOT_IDS,
    DK_SHOWDOWN_GAME_TYPE_ID,
    TTL_DK_DISCOVERY,
    TTL_DK_DRAFTABLES,
)
from app.models import WeekSchedule

_HEADERS = {"User-Agent": "DFSRiches/1.0 (+https://github.com/)"}

# DraftKings' public contestType.contestTypeId for Showdown Captain Mode.
DK_SHOWDOWN_CONTEST_TYPE_ID = DK_SHOWDOWN_GAME_TYPE_ID

SUNDAY_DAY_PARTS = {"SUN_EARLY", "SUN_LATE"}
AFTERNOON_DAY_PART = "SUN_LATE"          # the 4:05 / 4:25 ET kickoffs: DraftKings' "Afternoon Only" slate
THURSDAY_DAY_PARTS = {"THU_EARLY", "THU_LATE", "THU_NIGHT"}     # a Thursday with two or more games (Thanksgiving) has its own Classic slate


def full_week_label(week: int, n_games: int) -> str:
    return f"Full Week {week} Slate ({n_games} games)"


def sunday_label(n_games: int) -> str:
    return f"Classic - Sunday Main ({n_games} games)"


def is_thanksgiving(first_kickoff: datetime) -> bool:
    """The fourth Thursday of November, in Eastern time."""
    from zoneinfo import ZoneInfo
    local = first_kickoff.astimezone(ZoneInfo("America/New_York"))
    return local.month == 11 and local.weekday() == 3 and 22 <= local.day <= 28


def thursday_label(n_games: int, thanksgiving: bool) -> str:
    return f"Classic - {'Thanksgiving' if thanksgiving else 'Thursday'} ({n_games} games)"


def afternoon_label(n_games: int) -> str:
    return f"Classic - Sunday Afternoon Only ({n_games} games)"


_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def extra_classic_name(suffix: str | None, first_kickoff: datetime, last_kickoff: datetime) -> str:
    """The short name of a Classic slate DraftKings posts under a suffix such as "(Fri)", "(Afternoon)" or "(Sat-Sun)": the
    suffix, led by the weekday when the suffix doesn't start with one and every game falls on that one day ("Fri Afternoon",
    "Sun Early Only"; "Primetime" spans Sunday and Monday night, so it stays as DraftKings names it)."""
    text = (suffix or "").strip().strip("()").strip()
    first, last = first_kickoff.astimezone(ET), last_kickoff.astimezone(ET)
    if text.split("-")[0].split(" ")[0] in _WEEKDAYS or first.date() != last.date():
        return text
    return f"{_WEEKDAYS[first.weekday()]} {text}".strip()


def extra_classic_id(name: str) -> str:
    return "classic_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


async def _get_json(url: str) -> Any:
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, headers=_HEADERS, timeout=30)
        resp.raise_for_status()
        return await asyncio.to_thread(resp.json)


async def _fetch_all_nfl_draft_groups() -> list[dict]:
    async def fetch() -> list[dict]:
        data = await _get_json(f"{DK_BASE}/draftgroups/v1/")
        return [d for d in data.get("draftGroups", []) if d.get("sportId") == 1]

    return await cached_fetch("dk_draft_groups_nfl", TTL_DK_DISCOVERY, fetch)


def _load_overrides() -> dict:
    if not DK_OVERRIDES_PATH.exists():
        return {}
    with DK_OVERRIDES_PATH.open() as f:
        return json.load(f)


def _parse_dk_timestamp(value: str) -> datetime | None:
    """DraftKings timestamps look like '2026-09-15T00:15:00.0000000Z' -- 7
    fractional-second digits, which datetime.fromisoformat can't parse
    (it accepts at most 6). Truncate before parsing."""
    try:
        if "." in value:
            head, _, frac_and_zone = value.partition(".")
            frac = frac_and_zone.rstrip("Z")[:6]
            value = f"{head}.{frac}+00:00" if frac else f"{head}+00:00"
        else:
            value = value.rstrip("Z") + "+00:00"
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _iso(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _team_pair_from_suffix(suffix: str | None) -> tuple[str, str] | None:
    if not suffix:
        return None
    # "(DET @ CAR)", or "(IND vs WAS)" for neutral-site international games
    text = suffix.strip(" ()")
    sep = "@" if "@" in text else " vs " if " vs " in text else None
    if sep is None:
        return None
    away, _, home = text.partition(sep)
    if not away.strip() or " " in home.strip() or " " in away.strip():
        return None
    return away.strip().upper(), home.strip().upper()


async def discover_draft_groups(schedule: WeekSchedule) -> dict[str, Any]:
    """Returns {"classic": {...}, "classic_sunday": {...}, "showdown": {day_part: {...}}}
    where each leaf is {"draft_group_id": int, "label": str, "source": "live"|"override"}
    or {"draft_group_id": None, "label": str, "source": "unavailable"}. "classic"
    is the full-week (Thu-Mon) group; "classic_sunday" is DraftKings' Sunday
    Main group, whose leaf also carries its first/last kickoff (ISO UTC).
    """
    result: dict[str, Any] = {"classic": None, "classic_sunday": None, "classic_afternoon": None, "classic_thursday": None, "classic_extra": {}, "showdown": {}}

    try:
        nfl_groups = await _fetch_all_nfl_draft_groups()
    except Exception:
        nfl_groups = []

    total_games = len(schedule.games)

    # Restrict candidates to draft groups whose window actually overlaps
    # this week's kickoffs -- game-count alone can coincidentally match an
    # unrelated future slate (e.g. a multi-week "Sit & Go" contest).
    if schedule.games:
        week_start = min(g.kickoff_utc for g in schedule.games) - timedelta(hours=12)
        week_end = max(g.kickoff_utc for g in schedule.games) + timedelta(hours=12)
    else:
        week_start = week_end = None

    def _in_week_window(group: dict) -> bool:
        if week_start is None:
            return False
        start = _parse_dk_timestamp(group.get("minStartTime", ""))
        return start is not None and week_start <= start <= week_end

    # --- Classic: the live "Upcoming" Classic salary-cap group whose game
    # count matches the number of games we know about this week from Sleeper.
    classic_candidates = [
        g for g in nfl_groups
        if total_games > 0
        and (g.get("contestType") or {}).get("contestTypeId") == DK_CLASSIC_CONTEST_TYPE_ID
        and len(g.get("games") or []) == total_games
        and _in_week_window(g)
    ]
    if classic_candidates:
        best = max(classic_candidates, key=lambda g: len(g.get("games") or []))
        result["classic"] = {
            "draft_group_id": best["draftGroupId"],
            "label": full_week_label(schedule.week, total_games),
            "source": "live",
        }

    # --- Classic Sunday: DraftKings' Sunday Main -- the largest Classic
    # group whose games all kick off on Sunday before the night game (the
    # suffix-less 1:00 + 4:05/4:25 group; "Early Only"/"Afternoon" are subsets).
    sunday_games = [g for g in schedule.games if g.day_part in SUNDAY_DAY_PARTS]
    if sunday_games:
        sun_first = min(g.kickoff_utc for g in sunday_games)
        sun_last = max(g.kickoff_utc for g in sunday_games)
        sunday_candidates = []
        for g in nfl_groups:
            if (g.get("contestType") or {}).get("contestTypeId") != DK_CLASSIC_CONTEST_TYPE_ID:
                continue
            start = _parse_dk_timestamp(g.get("minStartTime", ""))
            end = _parse_dk_timestamp(g.get("maxStartTime", ""))
            if start and end and sun_first <= start and end <= sun_last and len(g.get("games") or []) > 1:
                sunday_candidates.append((g, start, end))
        if sunday_candidates:
            best, start, end = max(sunday_candidates, key=lambda c: len(c[0].get("games") or []))
            result["classic_sunday"] = {
                "draft_group_id": best["draftGroupId"],
                "label": sunday_label(len(best.get("games") or [])),
                "source": "live",
                "first_kickoff": start.isoformat(),
                "last_kickoff": end.isoformat(),
            }

    # --- Classic Sunday Afternoon Only: the largest Classic group whose games all kick off in the
    # Sunday late window (4:05/4:25 ET). It needs at least two such games and has to differ from the
    # Main slate (a Sunday with no early games has no separate afternoon slate).
    late_games = [g for g in schedule.games if g.day_part == AFTERNOON_DAY_PART]
    if len(late_games) > 1 and len(late_games) < len(sunday_games):
        late_first = min(g.kickoff_utc for g in late_games)
        late_last = max(g.kickoff_utc for g in late_games)
        afternoon_candidates = []
        for g in nfl_groups:
            if (g.get("contestType") or {}).get("contestTypeId") != DK_CLASSIC_CONTEST_TYPE_ID:
                continue
            start = _parse_dk_timestamp(g.get("minStartTime", ""))
            end = _parse_dk_timestamp(g.get("maxStartTime", ""))
            if start and end and late_first <= start and end <= late_last and len(g.get("games") or []) > 1:
                afternoon_candidates.append((g, start, end))
        if afternoon_candidates:
            best, start, end = max(afternoon_candidates, key=lambda c: len(c[0].get("games") or []))
            result["classic_afternoon"] = {
                "draft_group_id": best["draftGroupId"],
                "label": afternoon_label(len(best.get("games") or [])),
                "source": "live",
                "first_kickoff": start.isoformat(),
                "last_kickoff": end.isoformat(),
            }

    # --- Classic Thursday (Thanksgiving): the largest Classic group whose games all kick off on the Thursday. It needs at
    # least two Thursday games, so an ordinary Thursday-night week (one game, a Showdown) has none.
    thursday_games = [g for g in schedule.games if g.day_part in THURSDAY_DAY_PARTS]
    thu_label = None
    if len(thursday_games) > 1:
        thu_first = min(g.kickoff_utc for g in thursday_games)
        thu_last = max(g.kickoff_utc for g in thursday_games)
        thu_label = thursday_label(len(thursday_games), is_thanksgiving(thu_first))
        thursday_candidates = []
        for g in nfl_groups:
            if (g.get("contestType") or {}).get("contestTypeId") != DK_CLASSIC_CONTEST_TYPE_ID:
                continue
            start = _parse_dk_timestamp(g.get("minStartTime", ""))
            end = _parse_dk_timestamp(g.get("maxStartTime", ""))
            if start and end and thu_first <= start and end <= thu_last and len(g.get("games") or []) > 1:
                thursday_candidates.append((g, start, end))
        if thursday_candidates:
            best, start, end = max(thursday_candidates, key=lambda c: len(c[0].get("games") or []))
            result["classic_thursday"] = {
                "draft_group_id": best["draftGroupId"],
                "label": thursday_label(len(best.get("games") or []), is_thanksgiving(thu_first)),
                "source": "live",
                "first_kickoff": start.isoformat(),
                "last_kickoff": end.isoformat(),
            }

    # --- Every other multi-game Classic group DraftKings posts for the week: Friday and Saturday holiday slates, "Sat-Sun",
    # "Sun-Mon", "Primetime", "Early Only" and so on. Each is a window of the week's kickoffs under DraftKings' own suffix; one whose
    # game count doesn't match the games in its window is skipped rather than guessed at.
    claimed = {leaf["draft_group_id"] for key in ("classic", "classic_sunday", "classic_afternoon", "classic_thursday")
               if (leaf := result[key]) and leaf.get("draft_group_id")}
    for g in nfl_groups:
        if (g.get("contestType") or {}).get("contestTypeId") != DK_CLASSIC_CONTEST_TYPE_ID:
            continue
        if g["draftGroupId"] in claimed or len(g.get("games") or []) < 2 or not _in_week_window(g):
            continue
        start = _parse_dk_timestamp(g.get("minStartTime", ""))
        end = _parse_dk_timestamp(g.get("maxStartTime", ""))
        if not start or not end:
            continue
        in_window = [x for x in schedule.games if start <= x.kickoff_utc <= end]
        if len(in_window) != len(g["games"]):
            continue
        name = extra_classic_name(g.get("startTimeSuffix"), start, end)
        result["classic_extra"][extra_classic_id(name)] = {
            "draft_group_id": g["draftGroupId"],
            "label": f"Classic - {name} ({len(in_window)} games)",
            "source": "live",
            "first_kickoff": start.isoformat(),
            "last_kickoff": end.isoformat(),
        }

    # --- Showdown: one live "Upcoming" Showdown Captain Mode group per
    # isolated game, matched by team pair.
    showdown_by_pair: dict[tuple[str, str], dict] = {}
    for g in nfl_groups:
        contest_type_id = (g.get("contestType") or {}).get("contestTypeId")
        if contest_type_id != DK_SHOWDOWN_CONTEST_TYPE_ID:
            continue
        if len(g.get("games") or []) != 1:
            continue
        if not _in_week_window(g):
            continue
        pair = _team_pair_from_suffix(g.get("startTimeSuffix"))
        if pair:
            showdown_by_pair[pair] = g

    for game in schedule.isolated_games:
        pair = (game.away.upper(), game.home.upper())
        match = showdown_by_pair.get(pair)
        if match:
            result["showdown"][game.day_part] = {
                "draft_group_id": match["draftGroupId"],
                "label": f"Showdown - {game.day_part.replace('_', ' ').title()} ({game.away} @ {game.home})",
                "source": "live",
            }

    # --- Fill gaps from the manual override file (already-started/completed
    # slates that no longer appear in the live "Upcoming" listing).
    overrides = _load_overrides()
    season_overrides = overrides.get(str(schedule.season), {}).get(str(schedule.week), {})

    if result["classic"] is None and "classic" in season_overrides:
        ov = season_overrides["classic"]
        result["classic"] = {
            "draft_group_id": ov["draft_group_id"],
            "label": full_week_label(schedule.week, total_games),
            "source": "override",
        }

    # Once the Sunday Main locks, DraftKings drops it from the lobby and the
    # largest live Sunday group becomes a later subset (the 4-game "Afternoon"
    # slate). So the recorded Main wins when nothing is live, or when the live
    # pick starts after the recorded Main's first kickoff.
    if "classic_sunday" in season_overrides:
        ov = season_overrides["classic_sunday"]
        live = result["classic_sunday"]
        ov_first = _iso(ov.get("first_kickoff"))
        live_first = _iso(live.get("first_kickoff")) if live else None
        if live is None or (ov_first and live_first and live_first > ov_first):
            result["classic_sunday"] = {**ov, "source": "override"}

    # The same goes for the Afternoon and Thursday (Thanksgiving) slates: once their first game kicks off, DraftKings drops the
    # group from the lobby and a later, smaller subset (e.g. Thanksgiving's 2-game afternoon group) becomes the "largest live" one,
    # so the recorded group wins when nothing is live or when the live pick starts after the recorded one's first kickoff.
    for key, games_in_window in (("classic_afternoon", late_games), ("classic_thursday", thursday_games)):
        if key in season_overrides and len(games_in_window) > 1:
            ov, live = season_overrides[key], result[key]
            ov_first = _iso(ov.get("first_kickoff"))
            live_first = _iso(live.get("first_kickoff")) if live else None
            if live is None or (ov_first and live_first and live_first > ov_first):
                result[key] = {**ov, "source": "override"}

    # A recorded extra slate keeps its place once DraftKings drops the group at its first kickoff.
    for slate_id, ov in (season_overrides.get("classic_extra") or {}).items():
        if slate_id not in result["classic_extra"]:
            result["classic_extra"][slate_id] = {**ov, "source": "override"}

    for game in schedule.isolated_games:
        if game.day_part in result["showdown"]:
            continue
        ov = season_overrides.get("showdown", {}).get(game.day_part)
        if ov:
            result["showdown"][game.day_part] = {
                "draft_group_id": ov["draft_group_id"],
                "label": ov.get("label", f"Showdown - {game.day_part}"),
                "source": "override",
            }
        else:
            result["showdown"][game.day_part] = {
                "draft_group_id": None,
                "label": f"Showdown - {game.day_part.replace('_', ' ').title()} ({game.away} @ {game.home})",
                "source": "unavailable",
            }

    if result["classic"] is None:
        result["classic"] = {
            "draft_group_id": None,
            "label": full_week_label(schedule.week, total_games),
            "source": "unavailable",
        }

    if result["classic_afternoon"] is not None:
        result["classic_afternoon"].setdefault("label", afternoon_label(len(late_games)))
    if result["classic_thursday"] is not None:
        result["classic_thursday"].setdefault("label", thu_label or thursday_label(len(thursday_games), False))
    if result["classic_sunday"] is None:
        n_sunday = sum(1 for g in schedule.games if g.day_part in SUNDAY_DAY_PARTS)
        result["classic_sunday"] = {"draft_group_id": None, "label": sunday_label(n_sunday), "source": "unavailable"}

    return result


async def fetch_draftables(draft_group_id: int) -> dict:
    async def fetch() -> dict:
        url = f"{DK_BASE}/draftgroups/v1/draftgroups/{draft_group_id}/draftables"
        return await _get_json(url)

    key = f"dk_draftables_{draft_group_id}"
    return await cached_fetch(key, TTL_DK_DRAFTABLES, fetch)


def parse_draftables(raw: dict, slate_type: str) -> list[dict]:
    """Normalize DraftKings draftables into flat rows regardless of slate
    type. For "showdown" slates, only the standard CPT/FLEX roster slots are
    kept (In-Game H2/Q4 and Snake-draft variants use different slot ids and
    are ignored). Classic slates list every player twice -- once under their
    own position slot and once under the shared FLEX slot, both with
    identical salary/stats -- so those are de-duplicated by playerDkId."""
    rows: list[dict] = []
    seen_player_dk_ids: set[int] = set()
    for d in raw.get("draftables", []):
        salary = d.get("salary")
        if salary is None:
            continue  # snake-draft / no-salary variants

        roster_slot_id = d.get("rosterSlotId")
        if slate_type == "showdown":
            # DraftKings' Showdown Captain Mode uses exactly two roster slot
            # ids per draft group (CPT at 1.5x salary/points, FLEX at base).
            roster_slot = "CPT" if roster_slot_id in DK_SHOWDOWN_CPT_SLOT_IDS else "FLEX"
        else:
            roster_slot = ""
            player_dk_id = d.get("playerDkId")
            if player_dk_id in seen_player_dk_ids:
                continue
            seen_player_dk_ids.add(player_dk_id)

        competition = d.get("competition") or {}
        game_info = competition.get("name", "")
        team = (d.get("teamAbbreviation") or "").upper()
        opponent = ""
        if "@" in game_info:
            away, _, home = game_info.partition("@")
            away, home = away.strip().upper(), home.strip().upper()
            opponent = home if team == away else away if team == home else ""

        dk_fppg = None
        for attr in d.get("draftStatAttributes") or []:
            if attr.get("id") == 90:  # FPPG
                try:
                    dk_fppg = float(attr.get("value"))
                except (TypeError, ValueError):
                    dk_fppg = None

        status = (d.get("status") or "None").strip()
        injury = "Healthy" if status in ("", "None") else status

        rows.append(
            {
                "draftable_id": d.get("draftableId"),
                "player_dk_id": d.get("playerDkId"),
                "name": d.get("displayName", "").strip(),
                "team": team,
                "opponent": opponent,
                "position": d.get("position", ""),
                "roster_slot": roster_slot,
                "salary": int(salary),
                "game_info": game_info,
                "injury": injury,
                "dk_fppg": dk_fppg,
            }
        )
    return rows
