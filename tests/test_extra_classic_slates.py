"""Every multi-game Classic group DraftKings posts beyond the Sunday Main / Afternoon / Thanksgiving / Full Week ones (a Christmas
Friday slate, Saturday, Sat-Sun, Sun-Mon, Primetime, Early Only) is its own Classic slate, named by DraftKings' suffix."""
from datetime import datetime, timezone

import pytest

from app import dk_client, slates
from app.models import Game, WeekSchedule
from scripts.record_draft_groups import merge_discovery

pytestmark = pytest.mark.anyio


def _t(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


# Christmas week: Thu night, Fri x3 (1:00, 4:30, 8:15 pm ET), Sat x2, Sunday 1:00 x2 + a 4:25 game
KICKS = [(_t(25, 1, 15), "THU_NIGHT"), (_t(25, 18), "FRI_EARLY"), (_t(25, 21, 30), "FRI_LATE"), (_t(26, 1, 15), "FRI_NIGHT"),
         (_t(26, 21, 30), "SAT_LATE"), (_t(27, 1), "SAT_NIGHT"), (_t(27, 18), "SUN_EARLY"), (_t(27, 18), "SUN_EARLY"), (_t(27, 21, 25), "SUN_LATE")]


def _schedule():
    games = [Game(game_id=f"g{i}", season=2026, week=16, away=f"A{i}", home=f"H{i}", kickoff_utc=k, kickoff_et="", day_part=dp)
             for i, (k, dp) in enumerate(KICKS)]
    return WeekSchedule(season=2026, week=16, games=games, isolated_games=[])


def _group(gid, start, end, n_games, suffix):
    fmt = "%Y-%m-%dT%H:%M:%S.0000000Z"
    return {"draftGroupId": gid, "contestType": {"contestTypeId": dk_client.DK_CLASSIC_CONTEST_TYPE_ID}, "sportId": 1,
            "minStartTime": start.strftime(fmt), "maxStartTime": end.strftime(fmt), "games": [{}] * n_games, "startTimeSuffix": suffix}


GROUPS = [_group(1, _t(25, 1, 15), _t(27, 21, 25), 9, " (Thu-Mon)"),
          _group(2, _t(27, 18), _t(27, 21, 25), 3, None),                       # Sunday Main
          _group(3, _t(25, 18), _t(26, 1, 15), 3, " (Fri)"),
          _group(4, _t(25, 21, 30), _t(26, 1, 15), 2, " (Afternoon)"),
          _group(5, _t(26, 21, 30), _t(27, 1), 2, " (Sat)"),
          _group(6, _t(27, 1), _t(27, 21, 25), 4, " (Sat-Sun)"),
          _group(7, _t(27, 18), _t(27, 18), 2, " (Early Only)"),
          _group(8, _t(25, 18), _t(27, 1), 7, " (Mismatch)")]                     # 5 games in its window, 7 claimed: skipped


async def _discover(monkeypatch, groups=GROUPS, overrides=None):
    async def fetch():
        return groups
    monkeypatch.setattr(dk_client, "_fetch_all_nfl_draft_groups", fetch)
    monkeypatch.setattr(dk_client, "_load_overrides", lambda: overrides or {})
    return await dk_client.discover_draft_groups(_schedule())


async def test_the_christmas_friday_slate_and_the_other_leftover_groups_are_discovered(monkeypatch):
    extra = (await _discover(monkeypatch))["classic_extra"]
    assert {k: v["draft_group_id"] for k, v in extra.items()} == {
        "classic_fri": 3, "classic_fri_afternoon": 4, "classic_sat": 5, "classic_sat_sun": 6, "classic_sun_early_only": 7}
    assert extra["classic_fri"]["label"] == "Classic - Fri (3 games)"
    assert extra["classic_fri_afternoon"]["label"] == "Classic - Fri Afternoon (2 games)"
    assert all(v["source"] == "live" for v in extra.values())


async def test_the_groups_the_main_slates_use_are_not_listed_twice(monkeypatch):
    found = await _discover(monkeypatch)
    used = {found["classic"]["draft_group_id"], found["classic_sunday"]["draft_group_id"]}
    assert used == {1, 2} and not used & {v["draft_group_id"] for v in found["classic_extra"].values()}


def test_names_and_ids():
    d = lambda day, h: _t(day, h)
    assert dk_client.extra_classic_name(" (Primetime)", d(28, 1), d(29, 1)) == "Primetime"          # spans Sunday and Monday night
    assert dk_client.extra_classic_name(" (Afternoon)", d(25, 21), d(26, 1)) == "Fri Afternoon"
    assert dk_client.extra_classic_name(" (Sat-Sun)", d(27, 1), d(28, 1)) == "Sat-Sun"
    assert dk_client.extra_classic_id("Sat-Sun") == "classic_sat_sun"


async def test_the_recorded_friday_group_keeps_its_slate_after_draftkings_drops_it(monkeypatch):
    recorded = {"classic_fri": {"draft_group_id": 3, "label": "Classic - Fri (3 games)", "first_kickoff": _t(25, 18).isoformat(),
                                "last_kickoff": _t(26, 1, 15).isoformat()}}
    found = (await _discover(monkeypatch, groups=[], overrides={"2026": {"16": {"classic_extra": recorded}}}))["classic_extra"]
    assert found["classic_fri"]["draft_group_id"] == 3 and found["classic_fri"]["source"] == "override"


async def test_slates_list_each_extra_slate_with_only_its_games(monkeypatch):
    sched = _schedule()

    async def sched_fn(season, week):
        return sched

    monkeypatch.setattr(slates, "get_week_schedule", sched_fn)
    found = await _discover(monkeypatch)

    async def fake(_s):
        return found
    monkeypatch.setattr(dk_client, "discover_draft_groups", fake)
    _, listed = await (slates.list_slates.__wrapped__(2026, 16) if hasattr(slates.list_slates, "__wrapped__") else slates.list_slates(2026, 16))
    fri = next(s for s in listed if s.slate_id == "classic_fri")
    assert fri.slate_type == "classic" and fri.available and fri.draft_group_id == 3
    assert [g.game_id for g in fri.games] == ["g1", "g2", "g3"]
    assert [g.game_id for g in next(s for s in listed if s.slate_id == "classic_sat").games] == ["g4", "g5"]
    assert next(s for s in listed if s.slate_id == "classic").slate_id == "classic"      # the Full Week slate is still there


def test_recording_stores_the_extra_slates_and_leaves_them_alone_once_recorded():
    live = {"draft_group_id": 3, "label": "Classic - Fri (3 games)", "source": "live", "first_kickoff": "2026-12-25T18:00:00+00:00",
            "last_kickoff": "2026-12-26T01:15:00+00:00"}
    discovery = {"classic": None, "classic_extra": {"classic_fri": live}, "showdown": {}}
    overrides = {}
    report = merge_discovery(overrides, 2026, 16, discovery, lambda g, t: True)
    assert overrides["2026"]["16"]["classic_extra"]["classic_fri"]["draft_group_id"] == 3
    assert "classic_fri: recorded 3" in report
    assert "classic_fri: 3 already recorded" in merge_discovery(overrides, 2026, 16, discovery, lambda g, t: True)
    gone = merge_discovery(overrides, 2026, 16, {"classic": None, "classic_extra": {}, "showdown": {}}, lambda g, t: True)
    assert not any(line.startswith("classic_fri") for line in gone)          # nothing live: the recorded id is kept untouched
    assert overrides["2026"]["16"]["classic_extra"]["classic_fri"]["draft_group_id"] == 3
