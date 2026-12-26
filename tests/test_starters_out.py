"""The starters-out feed: who's out from ESPN, the club reports and breaking news, and which of them start."""
import pytest

from app import game_model, injury_news, news_overrides, starters_out

pytestmark = pytest.mark.anyio


def _snaps():
    """CHI, weeks 8-15. Gordon (CB) played weeks 8-9 at ~65% then was hurt; Phillips filled in weeks 11-13; a backup lineman,
    a starting guard and a starting corner who is healthy."""
    dsnaps = {u: {} for u in game_model.DEF_UNITS}
    dsnaps["CB"] = {}
    for w in range(8, 16):
        db = dsnaps["DB"].setdefault((w, "CHI"), {})
        db["Healthy Starter"] = 60.0
        db["Bench Safety"] = 5.0
        dsnaps["DL"].setdefault((w, "CHI"), {})["Big Tackle"] = 66.0           # the defense's busiest player sets the team's snaps
        if w in (8, 9):
            db["Kyler Gordon"] = 45.0
        if w in (11, 12, 13):
            db["Clark Phillips"] = 40.0
        dsnaps["CB"].setdefault((w, "CHI"), {})["Healthy Starter"] = 60.0
    ol = {(w, "CHI"): {"Jonah Jackson": 62.0, "Spot Starter": 10.0, "Joe Thuney": 62.0} for w in range(8, 16)}
    return ol, dsnaps


def test_a_starter_hurt_for_weeks_is_still_a_starter_but_a_backup_is_not():
    ol, dsnaps = _snaps()
    u = starters_out.usual_shares(ol, dsnaps, "CHI", 16)
    assert u["kyler gordon"]["share"] == pytest.approx(45 / 66, abs=0.01) and starters_out.is_starter(u["kyler gordon"])   # last 3 PLAYED games
    assert starters_out.is_starter(u["clark phillips"])
    assert not starters_out.is_starter(u["bench safety"]) and not starters_out.is_starter(u["spot starter"])
    assert starters_out.is_starter(u["jonah jackson"]) and u["jonah jackson"]["unit"] == "OL"
    assert u["healthy starter"]["position"] == "CB" and u["kyler gordon"]["position"] == "DB"      # CB only where the snap file says so


def test_only_games_before_the_week_count():
    ol, dsnaps = _snaps()
    assert "clark phillips" not in starters_out.usual_shares(ol, dsnaps, "CHI", 11)


async def test_every_feed_counts_and_an_ir_player_the_club_report_calls_out_is_out_either_way(monkeypatch):
    ol, dsnaps = _snaps()

    async def lines(_season):
        return ol, dsnaps

    async def espn():
        return {("CHI", "kyler gordon"): {"code": "OUT", "status": "Out"}, ("CHI", "coby bryant"): {"code": "IR", "status": "IR"},
                ("GB", "someone else"): {"code": "OUT", "status": "Out"}}

    async def reports(teams, week):
        return {"CHI": {"clark phillips": {"name": "Clark Phillips III", "game_status": "Out"},
                        "kyler gordon": {"name": "Kyler Gordon", "game_status": "Out"},
                        "coby bryant": {"name": "Coby Bryant", "game_status": "Out"},
                        "jonah jackson": {"name": "Jonah Jackson", "game_status": "Questionable"},
                        "joe thuney": {"name": "Joe Thuney", "game_status": None}}}

    async def entries(_s, _w):
        return []
    monkeypatch.setattr(game_model, "_line_snaps", lines)
    monkeypatch.setattr(injury_news, "espn_statuses", espn)
    monkeypatch.setattr(injury_news, "practice_reports", reports)
    monkeypatch.setattr(news_overrides, "entries", entries)
    out = (await starters_out.for_teams(2026, 16, ["CHI"]))["CHI"]
    assert [(r["name"], r["status"]) for r in out["starters"]] == [("Kyler Gordon", "Out"), ("Clark Phillips", "Out")]   # most snaps first
    assert out["starters"][0]["sources"] == ["ESPN", "club report"] and out["starters"][1]["sources"] == ["club report"]
    assert [r["name"] for r in out["questionable"]] == ["Jonah Jackson"]
    assert out["others"] == ["Coby Bryant"]                      # no 2026 snaps: shown, but not called a starter
    assert (await starters_out.for_teams(2026, 16, ["GB"]))["GB"]["starters"] == []      # another team's players aren't mixed in


async def test_the_game_model_counts_a_club_report_out_that_espn_does_not_list(monkeypatch):
    seen = {}

    async def reports(teams, week):
        seen["teams"] = list(teams)
        return {}
    monkeypatch.setattr(injury_news, "practice_reports", reports)

    async def lines(season):                     # snaps through week 15 only, so week 16 reads as unplayed whatever today's date
        return _snaps()
    monkeypatch.setattr(game_model, "_line_snaps", lines)
    await game_model.week_games(2026, 16)
    assert {"GB", "CHI"} <= set(seen["teams"])                   # asked for the club reports of the unplayed games
