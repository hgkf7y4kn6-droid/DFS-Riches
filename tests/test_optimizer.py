from datetime import datetime, timedelta, timezone

import pytest

import app.optimal as optimal
from app.models import Game, GameContext, Player, Slate
from app.optimizer import optimize

pytestmark = pytest.mark.anyio


def _p(pid, name, pos, team, salary, proj, *, game="A@B", slot="", injury="Healthy", ceiling=None, opponent=None):
    out = dict(dk_draftable_id=pid, name=name, position=pos, team=team, salary=salary, proj_points=proj, dk_fppg=proj,
               ceiling=ceiling if ceiling is not None else proj * 1.5, roster_slot=slot, game_info=game, injury=injury)
    if opponent is not None:
        out["opponent"] = opponent
    return out


def _classic_pool():
    pool = [
        _p(1, "QB Star", "QB", "A", 8000, 25), _p(2, "QB Cheap", "QB", "C", 5000, 18, game="C@D"),
        _p(3, "RB1", "RB", "A", 9000, 24), _p(4, "RB2", "RB", "C", 6000, 16, game="C@D"),
        _p(5, "RB3", "RB", "B", 4500, 12), _p(6, "RB Out", "RB", "D", 3000, 30, game="C@D", injury="OUT"),
        _p(7, "WR1", "WR", "A", 8500, 22), _p(8, "WR2", "WR", "C", 6500, 17, game="C@D"),
        _p(9, "WR3", "WR", "B", 5000, 13), _p(10, "WR4", "WR", "D", 4000, 11, game="C@D"),
        _p(11, "WR5", "WR", "B", 3000, 7),
        _p(12, "TE1", "TE", "A", 6000, 14), _p(13, "TE2", "TE", "D", 3500, 9, game="C@D"),
        _p(14, "DST A", "DST", "A", 3500, 8), _p(15, "DST C", "DST", "C", 2500, 6, game="C@D"),
    ]
    return pool


def test_classic_lineup_respects_roster_cap_and_injuries():
    lineup = optimize(_classic_pool(), "classic", "proj_points")
    assert len(lineup) == 9
    assert [p["position"] for p in lineup][:7] == ["QB", "RB", "RB", "WR", "WR", "WR", "TE"]
    assert lineup[7]["position"] in ("RB", "WR", "TE") and lineup[8]["position"] == "DST"
    assert sum(p["salary"] for p in lineup) <= 50000
    assert "RB Out" not in {p["name"] for p in lineup}
    assert len({p["dk_draftable_id"] for p in lineup}) == 9


def test_classic_lineup_is_optimal_against_brute_force():
    from itertools import combinations

    pool = [p for p in _classic_pool() if p["injury"] == "Healthy"]
    best = 0
    for combo in combinations(pool, 9):
        pos = [p["position"] for p in combo]
        counts = {k: pos.count(k) for k in ("QB", "RB", "WR", "TE", "DST")}
        if (counts["QB"] == 1 and counts["DST"] == 1 and 2 <= counts["RB"] <= 3 and 3 <= counts["WR"] <= 4
                and 1 <= counts["TE"] <= 2 and sum(p["salary"] for p in combo) <= 50000
                and len({p["game_info"] for p in combo}) >= 2):
            best = max(best, sum(p["proj_points"] for p in combo))
    lineup = optimize(pool, "classic", "proj_points")
    assert sum(p["proj_points"] for p in lineup) == pytest.approx(best)


def test_showdown_lineup_never_uses_one_player_twice_and_uses_both_teams():
    pool = []
    for i, (name, team, sal, proj) in enumerate([
        ("Stud", "A", 12000, 30), ("QB A", "A", 10000, 20), ("WR A", "A", 8000, 15), ("RB A", "A", 7000, 12),
        ("TE A", "A", 5000, 9), ("K A", "A", 4000, 8), ("WR2 A", "A", 3000, 7), ("Backup B", "B", 1000, 3),
    ]):
        pool.append(_p(100 + i, name, "WR", team, int(sal * 1.5), proj * 1.5, slot="CPT"))
        pool.append(_p(200 + i, name, "WR", team, sal, proj, slot="FLEX"))
    lineup = optimize(pool, "showdown", "proj_points")
    assert lineup[0]["roster_slot"] == "CPT" and all(p["roster_slot"] == "FLEX" for p in lineup[1:])
    assert len({p["name"] for p in lineup}) == 6
    assert {p["team"] for p in lineup} == {"A", "B"}
    assert sum(p["salary"] for p in lineup) <= 50000


def test_showdown_build_around_one_teams_players_still_gets_the_other_team_and_never_a_one_team_lineup():
    pool = []
    for i in range(6):
        pool.append(_p(100 + i, f"A{i}", "WR", "A", int(6000 * 1.5), 12 * 1.5, slot="CPT"))
        pool.append(_p(200 + i, f"A{i}", "WR", "A", 6000, 12, slot="FLEX"))
    for i in range(2):
        pool.append(_p(300 + i, f"B{i}", "WR", "B", int(2000 * 1.5), 3 * 1.5, slot="CPT"))
        pool.append(_p(400 + i, f"B{i}", "WR", "B", 2000, 3, slot="FLEX"))
    lineup = optimize(pool, "showdown", "proj_points", locked={100, 201, 202, 203, 204})        # five locked, all team A
    assert {p["team"] for p in lineup} == {"A", "B"} and len(lineup) == 6
    # six locked players from one team can't be completed into a legal lineup
    assert optimize(pool, "showdown", "proj_points", locked={100, 201, 202, 203, 204, 205}) is None


def test_players_without_a_game_this_season_are_never_optimal():
    pool = _classic_pool()
    pool.append(_p(99, "Backup QB", "QB", "C", 4000, 0, game="C@D", ceiling=60))
    lineup = optimize(pool, "classic", "ceiling")
    assert "Backup QB" not in {p["name"] for p in lineup}


def test_optimize_returns_none_when_no_valid_lineup():
    assert optimize([_p(1, "QB", "QB", "A", 8000, 20)], "classic", "proj_points") is None


def _slate(kickoff, final=False):
    game = Game(game_id="g", season=2026, week=3, away="A", home="B", kickoff_utc=kickoff, kickoff_et="",
                day_part="SUN_EARLY", context=GameContext(is_final=final))
    return Slate(slate_id="classic", label="C", slate_type="classic", draft_group_id=1, games=[game], available=True, source="live")


async def test_get_optimal_saves_before_kickoff_and_serves_frozen_copy_after(monkeypatch, tmp_path):
    kickoff = datetime(2026, 9, 27, 17, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(optimal, "OPTIMAL_LINEUPS_PATH", tmp_path / "optimal.json")

    async def fake_list_slates(season, week):
        return None, [_slate(kickoff)]

    players = [Player(**{**p, "opponent": "", "value_per_1k": 0.0}) for p in _classic_pool()]

    class _SP:
        pass

    async def fake_players(season, week, slate_id):
        sp = _SP()
        sp.players = players
        return sp

    monkeypatch.setattr(optimal.slates_module, "list_slates", fake_list_slates)
    monkeypatch.setattr(optimal.slates_module, "get_slate_players", fake_players)

    before = await optimal.get_optimal(2026, 3, "classic", now=kickoff - timedelta(hours=2))
    assert before["status"] == "live"
    assert [lu["metric"] for lu in before["lineups"]] == ["proj_points", "tournament"]
    assert [lu["label"] for lu in before["lineups"]] == ["Safe lineup (high floor)", "Tournament lineup (stacked)"]
    saved = optimal.load_saved(2026, 3, "classic")
    assert saved["lineups"] == before["lineups"]

    players[0] = players[0].model_copy(update={"proj_points": 999.0})  # post-kickoff data must not leak in
    after = await optimal.get_optimal(2026, 3, "classic", now=kickoff + timedelta(hours=1))
    assert after["status"] == "saved"
    assert after["lineups"] == before["lineups"]
    assert after["saved_at"] == saved["saved_at"]


async def test_get_optimal_after_kickoff_without_a_record_returns_none(monkeypatch, tmp_path):
    kickoff = datetime(2026, 9, 27, 17, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(optimal, "OPTIMAL_LINEUPS_PATH", tmp_path / "missing.json")

    async def fake_list_slates(season, week):
        return None, [_slate(kickoff)]

    async def no_stats_yet(season, week):
        return {"players": {}, "dst": {}, "teams": []}

    monkeypatch.setattr(optimal.slates_module, "list_slates", fake_list_slates)
    monkeypatch.setattr(optimal.nc, "get_week_actuals", no_stats_yet)
    result = await optimal.get_optimal(2026, 3, "classic", now=kickoff + timedelta(hours=1))
    assert result == {"status": "none", "saved_at": None, "results_at": None, "lineups": [], "hindsight": None}


def test_slate_complete_needs_every_game_final_and_box_scores_in():
    kickoff = datetime(2026, 9, 27, 17, 0, tzinfo=timezone.utc)
    stats_in = {"players": {}, "dst": {}, "teams": ["A", "B"]}
    assert optimal.slate_complete(_slate(kickoff, final=True), stats_in)
    assert not optimal.slate_complete(_slate(kickoff, final=False), stats_in)
    assert not optimal.slate_complete(_slate(kickoff, final=True), {**stats_in, "teams": ["A"]})


async def test_completed_slate_scores_saved_lineups_and_adds_hindsight(monkeypatch, tmp_path):
    from app.nflverse_client import player_key

    kickoff = datetime(2026, 9, 27, 17, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(optimal, "OPTIMAL_LINEUPS_PATH", tmp_path / "optimal.json")
    pool = _classic_pool()
    players = [Player(**{**p, "opponent": "", "value_per_1k": 0.0}) for p in pool]

    class _SP:
        pass

    async def fake_players(season, week, slate_id):
        sp = _SP()
        sp.players = players
        return sp

    slate_state = {"final": False}

    async def fake_list_slates(season, week):
        return None, [_slate(kickoff, final=slate_state["final"])]

    # Actual week: the OUT-listed RB (never eligible pre-game) goes off for 40.
    actual_pts = {p["name"]: p["proj_points"] for p in pool if p["position"] != "DST"}
    actual_pts["RB Out"] = 40.0
    actuals = {
        "players": {player_key(n, next(p["position"] for p in pool if p["name"] == n)): v for n, v in actual_pts.items()},
        "dst": {"A": 8.0, "C": 6.0},
        "teams": ["A", "B", "C", "D"],
    }

    async def fake_actuals(season, week):
        return actuals

    monkeypatch.setattr(optimal.slates_module, "list_slates", fake_list_slates)
    monkeypatch.setattr(optimal.slates_module, "get_slate_players", fake_players)
    monkeypatch.setattr(optimal.nc, "get_week_actuals", fake_actuals)

    before = await optimal.get_optimal(2026, 3, "classic", now=kickoff - timedelta(hours=1))
    in_progress = await optimal.get_optimal(2026, 3, "classic", now=kickoff + timedelta(hours=1))
    assert in_progress["status"] == "saved" and in_progress["hindsight"] is None

    slate_state["final"] = True
    final = await optimal.get_optimal(2026, 3, "classic", now=kickoff + timedelta(days=1))
    assert final["status"] == "final"
    assert final["saved_at"] == before["saved_at"]
    proj_lineup = final["lineups"][0]
    assert all("actual" in p for p in proj_lineup["players"])
    assert proj_lineup["actual"] == pytest.approx(sum(p["actual"] for p in proj_lineup["players"]))
    hindsight = final["hindsight"]
    assert "RB Out" in {p["name"] for p in hindsight["players"]}
    assert hindsight["actual"] >= proj_lineup["actual"]
    assert hindsight["salary"] <= 50000

    saved = optimal.load_saved(2026, 3, "classic")
    assert saved["results_at"] == final["results_at"] and saved["hindsight"] == hindsight
    slate_state["final"] = False  # already scored: served from the record, not recomputed
    assert (await optimal.get_optimal(2026, 3, "classic", now=kickoff + timedelta(days=2)))["status"] == "final"


def test_hindsight_mode_ignores_pre_game_eligibility():
    pool = _classic_pool()
    for p in pool:
        p["actual"] = p["proj_points"]
    next(p for p in pool if p["name"] == "RB Out")["actual"] = 40.0
    assert "RB Out" not in {p["name"] for p in optimize(pool, "classic", "actual")}
    assert "RB Out" in {p["name"] for p in optimize(pool, "classic", "actual", hindsight=True)}


def test_skill_players_without_a_projected_role_are_never_optimal():
    pool = _classic_pool()
    pool.append(_p(98, "Benched QB", "QB", "C", 4000, 1.0, game="C@D", ceiling=60))   # played earlier, no line now
    assert "Benched QB" not in {p["name"] for p in optimize(pool, "classic", "ceiling")}


async def test_lineups_lock_player_by_player_as_games_kick_off(monkeypatch, tmp_path):
    early = datetime(2026, 9, 27, 17, 0, tzinfo=timezone.utc)
    late = early + timedelta(hours=3, minutes=25)
    monkeypatch.setattr(optimal, "OPTIMAL_LINEUPS_PATH", tmp_path / "optimal.json")
    games = [
        Game(game_id="g1", season=2026, week=3, away="A", home="B", kickoff_utc=early, kickoff_et="", day_part="SUN_EARLY",
             context=GameContext()),
        Game(game_id="g2", season=2026, week=3, away="C", home="D", kickoff_utc=late, kickoff_et="", day_part="SUN_LATE",
             context=GameContext()),
    ]
    slate = Slate(slate_id="classic", label="C", slate_type="classic", draft_group_id=1, games=games, available=True, source="live")

    async def fake_list_slates(season, week):
        return None, [slate]

    players = [Player(**{**p, "opponent": "", "value_per_1k": 0.0}) for p in _classic_pool()]

    class _SP:
        pass

    async def fake_players(season, week, slate_id):
        sp = _SP()
        sp.players = players
        return sp

    monkeypatch.setattr(optimal.slates_module, "list_slates", fake_list_slates)
    monkeypatch.setattr(optimal.slates_module, "get_slate_players", fake_players)

    before = await optimal.get_optimal(2026, 3, "classic", now=early - timedelta(hours=1))
    proj_before = next(lu for lu in before["lineups"] if lu["metric"] == "proj_points")
    early_ids = {r["dk_draftable_id"] for r in proj_before["players"] if r["team"] in ("A", "B")}
    assert early_ids and not any(r.get("locked") for r in proj_before["players"])

    # Between kickoffs: the early game's live numbers move (must not leak in), late-game news arrives.
    by_id = {p.dk_draftable_id: i for i, p in enumerate(players)}
    for pid, proj in ((1, 0.0), (5, 99.0), (10, 40.0)):            # QB Star tanks, RB3 (early) booms, WR4 (late) news
        players[by_id[pid]] = players[by_id[pid]].model_copy(update={"proj_points": proj, "dk_fppg": max(proj, 1.0)})
    mid = await optimal.get_optimal(2026, 3, "classic", now=early + timedelta(hours=1))
    assert mid["status"] == "live" and mid["games_started"] == 1 and mid["locked_players"] > 0
    lu = next(lu for lu in mid["lineups"] if lu["metric"] == "proj_points")
    ids = {r["dk_draftable_id"] for r in lu["players"]}
    assert early_ids <= ids                                          # early-game picks stay, as saved
    locked = [r for r in lu["players"] if r.get("locked")]
    assert {r["dk_draftable_id"] for r in locked} == early_ids
    assert all(r["proj_points"] == next(p for p in proj_before["players"] if p["dk_draftable_id"] == r["dk_draftable_id"])["proj_points"]
               for r in locked)                                      # pre-kickoff numbers, not live ones
    assert 5 not in ids or 5 in early_ids                            # no new early-game player
    assert 10 in ids                                                 # late-game news is picked up

    after = await optimal.get_optimal(2026, 3, "classic", now=late + timedelta(minutes=5))
    assert after["status"] == "saved" and after["lineups"] == mid["lineups"]


def test_locked_players_are_forced_in_even_when_now_ineligible():
    pool = _classic_pool()
    benched = {**pool[1], "proj_points": 0.0}                        # QB Cheap, locked at 0 now
    lineup = optimize([benched] + pool[2:], "classic", "proj_points", locked={2})
    assert lineup and 2 in {p["dk_draftable_id"] for p in lineup}
    assert optimize(pool, "classic", "proj_points", locked={999}) is None   # a lock that isn't in the pool


def test_build_many_makes_distinct_lineups_within_exposure_and_keeps_locks():
    from app.optimizer import build_many

    pool = _classic_pool() + [_p(16, "WR6", "WR", "C", 3200, 8, game="C@D"), _p(17, "RB4", "RB", "D", 3800, 9, game="C@D"),
                              _p(18, "TE3", "TE", "B", 2800, 6), _p(19, "QB Mid", "QB", "B", 6000, 19)]
    lineups = build_many(pool, "classic", "proj_points", 3, locked={7}, excluded={1}, max_exposure=0.67)
    assert len(lineups) == 3
    ids = [{p["dk_draftable_id"] for p in lu} for lu in lineups]
    assert all(7 in s and 1 not in s for s in ids)                   # WR1 locked in, QB Star left out
    assert all(len(a - b) >= 2 for i, a in enumerate(ids) for b in ids[:i])
    counts = {pid: sum(pid in s for s in ids) for s in ids for pid in s}
    assert all(n <= 2 for pid, n in counts.items() if pid != 7)       # 67% of 3 lineups, except the lock
    first = optimize(pool, "classic", "proj_points", locked={7}, excluded={1})
    assert ids[0] == {p["dk_draftable_id"] for p in first}            # best first


def _stack_pool():
    """Two games with enough receivers for a QB double stack and an opposing WR bring-back."""
    pool = []
    i = 1
    for team, opp, game in (("A", "B", "A@B"), ("B", "A", "A@B"), ("C", "D", "C@D"), ("D", "C", "C@D")):
        for pos, n, sal, pts in (("QB", 1, 7000, 20), ("RB", 2, 6200, 13), ("WR", 3, 5700, 12), ("TE", 1, 4500, 8), ("DST", 1, 3000, 7)):
            for k in range(n):
                pool.append(_p(i, f"{team}-{pos}{k}", pos, team, sal - 300 * k, pts - k, game=game, opponent=opp))
                i += 1
    return pool


def test_tournament_lineup_stacks_its_qb_with_two_pass_catchers_and_an_opposing_wr():
    pool = [Player(**{**p, "value_per_1k": 0.0}) for p in _stack_pool()]
    lineup = optimal._tournament(pool, set())
    assert lineup and len(lineup) == 9
    qb = next(p for p in lineup if p.position == "QB")
    assert sum(1 for p in lineup if p.team == qb.team and p.position in ("WR", "TE")) >= 2
    assert any(p.team == qb.opponent and p.position == "WR" for p in lineup)
    rbs = [p.team for p in lineup if p.position == "RB"]
    assert len(rbs) == len(set(rbs))
    locked = next(p for p in pool if p.name == "C-WR2")
    assert locked in optimal._tournament(pool, {locked.dk_draftable_id})


def test_punt_cap_limits_cheap_skill_players():
    pool = _classic_pool() + [_p(20 + k, f"Punt WR{k}", "WR", "B", 3000, 9) for k in range(3)]
    capped = optimize(pool, "classic", "proj_points", max_punts=1)
    assert sum(1 for p in capped if p["position"] != "DST" and p["salary"] < 4500) <= 1


def test_saved_classic_lineups_are_served_under_their_current_names():
    saved = [{"metric": "proj_points", "label": "Optimal - Proj"}, {"metric": "ceiling", "label": "Optimal - Ceiling"}]
    assert [lu["label"] for lu in optimal._relabel(saved)] == ["Safe lineup (high floor)", "Ceiling lineup (retired)"]
    assert optimal._relabel(saved, "showdown") == saved


def test_tournament_lineup_leans_off_the_chalk_when_ownership_is_projected():
    pool = [Player(**{**p, "value_per_1k": 0.0}) for p in _stack_pool()]
    plain = optimal._tournament(pool, set())
    chalk = {p.dk_draftable_id for p in plain if p.position in ("QB", "RB")}
    own = {p.dk_draftable_id: (70.0 if p.dk_draftable_id in chalk else 3.0) for p in pool}
    lean = optimal._tournament(pool, set(), own)
    assert lean and len(lean) == 9 and {p.dk_draftable_id for p in lean} != {p.dk_draftable_id for p in plain}
    assert sum(own[p.dk_draftable_id] for p in lean) < sum(own[p.dk_draftable_id] for p in plain)
    assert optimal._tournament_value(20.0, None) == 20.0 and optimal._tournament_value(20.0, 50.0) == 12.0 and optimal._tournament_value(20.0, 90.0) == 8.0
    out = optimal.build_lineups(pool, "classic", own=own)
    assert out[1]["metric"] == "tournament" and out[1]["note"].startswith("Leverage") and "note" not in out[0]
