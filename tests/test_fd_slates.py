"""FanDuel slates uploaded by Pro accounts: the player-list CSV, the site's rules, and graded ownership sources."""
import csv
import io
from collections import Counter
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import fd_client, fd_sources, fd_store, lineup_builder, main, optimizer, ownership_learning, ownership_store, site, slates

HEADER = ["Id", "Position", "First Name", "Nickname", "Last Name", "FPPG", "Played", "Salary", "Game", "Team", "Opponent",
          "Injury Indicator", "Injury Details", "Tier", "Probable Pitcher", "Batting Order", "Roster Position"]
GAMES = [("AAA", "BBB"), ("CCC", "DDD"), ("EEE", "FFF"), ("GGG", "HHH")]


def _csv(tier="", extra_rows=()):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(HEADER)
    n = 0
    for away, home in GAMES:
        for team, opp in ((away, home), (home, away)):
            for pos, count, base in (("QB", 1, 7500), ("RB", 3, 6000), ("WR", 4, 5500), ("TE", 2, 4500), ("D", 1, 4000)):
                for i in range(count):
                    n += 1
                    first, last = (("X", f"{team.title()}s") if pos == "D" else ("First", f"{team}{pos}{i}"))
                    w.writerow([f"9-{n}", pos, first, f"{first} {last}", last, 12.5, 10, base - i * 400, f"{away}@{home}", team, opp,
                                "Q" if (pos, i) == ("WR", 3) else "", "", tier, "", "", pos])
    for r in extra_rows:
        w.writerow(r)
    return out.getvalue()


def test_player_list_becomes_dk_shaped_rows():
    parsed = fd_client.parse_players_csv(_csv())
    assert parsed["players"] == 8 * 11 and set(parsed["games"]) == set(GAMES)
    qb = next(r for r in parsed["rows"] if r["position"] == "QB")
    assert qb["name"] == "First AAAQB0" and qb["salary"] == 7500 and qb["opponent"] == "BBB" and qb["draftable_id"] == int(qb["fd_id"].split("-")[1])
    dst = next(r for r in parsed["rows"] if r["position"] == "DST")
    assert dst["name"].endswith("s") and dst["roster_slot"] == ""
    assert {r["injury"] for r in parsed["rows"]} == {"Healthy", "Q"}


def test_team_codes_follow_the_app_and_bad_files_are_refused():
    fixed = _csv().replace("AAA", "JAC")
    assert ("JAX", "BBB") in fd_client.parse_players_csv(fixed)["games"]
    with pytest.raises(ValueError, match="Single Game"):
        fd_client.parse_players_csv(_csv(tier="MVP"))
    with pytest.raises(ValueError, match="isn't a FanDuel player list"):
        fd_client.parse_players_csv("a,b,c\n1,2,3\n")
    with pytest.raises(ValueError, match="Too few"):
        fd_client.parse_players_csv(",".join(HEADER) + "\n")


def test_site_rules_follow_the_slate():
    assert site.of_slate("fd_main") == "fd" and site.of_slate("classic_sunday") == "dk" and site.of_slate(None) == "dk"
    assert site.cap() == 50_000
    with site.use("fd"):
        assert site.cap() == 60_000 and site.max_per_team() == 4
    assert site.cap() == 50_000 and site.max_per_team() is None


def _pool():
    pool, n = [], 0
    for game, (a, b) in enumerate(GAMES):
        for team, opp in ((a, b), (b, a)):
            for pos, count, base in (("QB", 1, 7500), ("RB", 3, 6000), ("WR", 4, 5500), ("TE", 2, 4500), ("DST", 1, 4000)):
                for i in range(count):
                    n += 1
                    pool.append({"id": n, "name": f"{team}{pos}{i}", "position": pos, "team": team, "opponent": opp,
                                 "salary": base - i * 400, "game": f"{a}@{b}", "proj_points": 10 + (3 if team == "AAA" else 0) - i,
                                 "ceiling": 20, "dk_draftable_id": n, "injury": "Healthy", "dk_fppg": 9.0, "roster_slot": "",
                                 "game_info": f"{a}@{b}", "value": 0})
    return pool


def test_fanduel_optimal_lineup_uses_the_sixty_thousand_cap_and_four_per_team():
    pool = _pool()
    with site.use("fd"):
        lu = optimizer.optimize(pool, "classic", "proj_points")
    assert lu and sum(p["salary"] for p in lu) <= 60_000 and max(Counter(p["team"] for p in lu).values()) <= 4
    assert len(lu) == 9 and [p["position"] for p in lu].count("QB") == 1
    dk = optimizer.optimize(pool, "classic", "proj_points")
    assert sum(p["salary"] for p in dk) <= 50_000 and max(Counter(p["team"] for p in dk).values()) > 4     # DraftKings allows a stack of five


def test_lineup_builder_follows_the_site_too():
    pool = [{**p, "salary": round(p["salary"] * 1.2 / 100) * 100} for p in _pool()]
    values = [p["proj_points"] for p in pool]
    with site.use("fd"):
        lu = lineup_builder.build(pool, values, min_salary=49_000)
    assert lu and 58_800 <= sum(p["salary"] for p in lu) <= 60_000        # a $49k minimum scales with the cap
    assert max(Counter(p["team"] for p in lu).values()) <= 4


def test_ownership_tables_and_contest_downloads_parse():
    assert ownership_store.parse_table("Player,Team,Own%\nJosh Allen,BUF,22.5%\n")[0] == {"name": "Josh Allen", "team": "BUF", "pct": 22.5, "reasoning": ""}
    contest = "Rank,EntryId,Points,Lineup,,Player,Roster Position,%Drafted,FPTS\n1,2,150,x,,Josh Allen,QB,34.5%,22\n2,3,1,y,,Bijan Robinson,RB,41.2%,18\n"
    assert [(e["name"], e["pct"]) for e in ownership_store.parse_table(contest)] == [("Josh Allen", 34.5), ("Bijan Robinson", 41.2)]
    assert ownership_store.parse_table("Josh Allen, 22.5\n")[0]["pct"] == 22.5
    players = [{"key": "k", "name": "Patriots", "team": "NE", "position": "DST", "roster_slot": ""}]
    assert ownership_store.resolve(players, "New England Patriots")["key"] == "k"


# ------------------------------------------------------------------ grading sources
@pytest.fixture
def own_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ownership_store, "OWN_DIR", tmp_path)
    monkeypatch.setattr(ownership_store, "LEARNING_PATH", tmp_path / "learning.json")
    monkeypatch.setattr(ownership_store, "_bump", lambda: None)
    return tmp_path


def _players(n=40):
    return [{"key": f"p{i}|X|WR", "name": f"Player {i}", "team": "AAA", "position": "WR", "roster_slot": "", "salary": 5000}
            for i in range(n)]


def test_sources_are_graded_against_actual_ownership_and_weighted_by_record(own_dir):
    players = _players()
    actual = {p["name"]: 5.0 + i * 0.5 for i, p in enumerate(players)}
    good = {n: v + (1.0 if i % 2 else -1.0) for i, (n, v) in enumerate(actual.items())}      # off by 1 point
    bad = {n: v + (6.0 if i % 2 else -6.0) for i, (n, v) in enumerate(actual.items())}       # off by 6
    text = lambda d: "\n".join(f"{n}, {v}" for n, v in d.items())              # noqa: E731
    sid = "fd_main"
    for name, d in (("Good Labs", good), ("Bad Labs", bad)):
        ownership_store.add_observations(2026, 13, sid, "source", "gpp", ownership_store.parse_table(text(d)), players,
                                         source=fd_sources.tag(name), platform="FanDuel")
    # nothing graded yet: both sources are unscored and weigh the same
    before = fd_sources.report(2026, 13, sid)
    assert {s["grade"] for s in before["sources"]} == {None} and before["sources"][0]["on_slate"]["weight"] == 0.5

    ownership_store.add_observations(2026, 13, sid, "actual", "gpp", ownership_store.parse_table(text(actual)), players,
                                     source="fd_contest", platform="FanDuel")
    learning = ownership_learning.relearn()
    assert learning["fd_slates_with_actuals"] == 1 and learning["slates_with_actuals"] == 0
    assert "behavioral" in learning and not learning.get("calibration", {}).get("x")      # FanDuel fed no DraftKings model

    after = {s["source"]: s for s in fd_sources.report(2026, 13, sid)["sources"]}
    assert after["Good Labs"]["grade"] == "A" and after["Good Labs"]["mae"] == 1.0 and after["Good Labs"]["n"] == 40
    assert after["Bad Labs"]["grade"] == "D" and after["Bad Labs"]["mae"] == 6.0
    assert after["Good Labs"]["on_slate"]["weight"] > 0.75 > 0.25 > after["Bad Labs"]["on_slate"]["weight"]


def test_a_source_uploaded_again_is_weighted_by_its_record(own_dir):
    players = _players()
    sid = "fd_main"
    actual = {p["name"]: 6.0 for p in players}
    ownership_store.add_observations(2026, 12, sid, "source", "gpp", [{"name": p["name"], "pct": 7.0} for p in players], players,
                                     source=fd_sources.tag("Steady"), platform="FanDuel")
    ownership_store.add_observations(2026, 12, sid, "actual", "gpp", [{"name": n, "pct": v} for n, v in actual.items()], players,
                                     source="fd_contest", platform="FanDuel")
    ownership_learning.relearn()
    # the next week the same source is uploaded: its record (mean miss 1 point, +1 bias) is in the index
    again = {s["source"]: s for s in fd_sources.report(2026, 13, sid)["sources"]}["Steady"]
    assert again["scored"] and again["grade"] == "A" and again["bias"] == 1.0 and again["on_slate"] is None


# ------------------------------------------------------------------ the API
@pytest.fixture
def api(monkeypatch, tmp_path, own_dir):
    monkeypatch.setattr(fd_store, "DISK", tmp_path / "fd_slates.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    async def user(request, authorization):
        return "user_pro"

    async def schedule(season, week):
        return SimpleNamespace(games=[SimpleNamespace(away=a, home=h) for a, h in GAMES])

    async def resolver(season, week, slate_id):
        return _players()
    monkeypatch.setattr(main, "_require_fd", user)
    monkeypatch.setattr(slates, "get_week_schedule", schedule)
    monkeypatch.setattr(main, "_resolver_players", resolver)
    return TestClient(main.app)


def test_uploading_a_player_list_creates_the_slate(api):
    r = api.post("/api/fd/slates", json={"season": 2026, "week": 13, "label": "Main", "text": _csv()})
    assert r.status_code == 200 and r.json()["slate_id"] == "fd_main" and r.json()["players"] == 88
    listed = api.get("/api/fd/slates", params={"season": 2026, "week": 13}).json()["slates"]
    assert [(s["slate_id"], s["players"]) for s in listed] == [("fd_main", 88)]
    again = api.post("/api/fd/slates", json={"season": 2026, "week": 13, "label": "Main", "text": _csv()})
    assert len(api.get("/api/fd/slates", params={"season": 2026, "week": 13}).json()["slates"]) == 1       # replaced, not added
    assert again.status_code == 200
    bad = api.post("/api/fd/slates", json={"season": 2026, "week": 13, "text": "nope"})
    assert bad.status_code == 400


def test_a_list_for_other_games_is_refused(api):
    other = _csv().replace("AAA", "ZZA").replace("BBB", "ZZB")
    r = api.post("/api/fd/slates", json={"season": 2026, "week": 13, "text": other.replace("CCC", "ZZC").replace("DDD", "ZZD")
                                         .replace("EEE", "ZZE").replace("FFF", "ZZF").replace("GGG", "ZZG").replace("HHH", "ZZH")})
    assert r.status_code == 400 and "schedule" in r.json()["detail"]


def test_ownership_upload_matches_players_and_reports_source_grades(api):
    players = _players()
    text = "Player,Own%\n" + "\n".join(f"{p['name']},{5 + i}" for i, p in enumerate(players)) + "\nNobody Known,9\n"
    r = api.post("/api/fd/ownership", json={"season": 2026, "week": 13, "slate_id": "fd_main", "kind": "source",
                                            "source": "Labs", "contest": "gpp", "text": text})
    body = r.json()
    assert r.status_code == 200 and body["added"] == 40 and body["unmatched"] == ["Nobody Known"]
    assert body["sources"]["sources"][0]["source"] == "Labs" and body["sources"]["sources"][0]["on_slate"]["players"] == 40
    contest = "Player,%Drafted\n" + "\n".join(f"{p['name']},{6 + i}" for i, p in enumerate(players))
    r = api.post("/api/fd/ownership", json={"season": 2026, "week": 13, "slate_id": "fd_main", "kind": "actual", "text": contest})
    assert r.status_code == 200 and r.json()["learned"]["slates_with_actuals"] == 0
    sources = api.get("/api/fd/sources", params={"season": 2026, "week": 13, "slate_id": "fd_main"}).json()
    assert sources["sources"][0]["grade"] == "A" and sources["sources"][0]["mae"] == 1.0 and sources["actual_uploaded"]
    # a DraftKings slate isn't accepted here, and a source needs a name
    assert api.post("/api/fd/ownership", json={"season": 2026, "week": 13, "slate_id": "classic_sunday", "text": text}).status_code == 400
    assert api.post("/api/fd/ownership", json={"season": 2026, "week": 13, "slate_id": "fd_main", "text": text}).status_code == 400


def test_a_hall_of_fame_member_uploads_expected_draftkings_ownership_under_a_member_name(api, monkeypatch):
    async def member(authorization):
        return "user_member"

    async def not_master(user_id):
        return False

    async def feature(request, name):
        assert name == "uploads"
    monkeypatch.setattr(main, "_user", member)
    monkeypatch.setattr(main.accounts, "is_master", not_master)
    monkeypatch.setattr(main, "_require_feature", feature)
    players = _players()
    text = "Player,Own%\n" + "\n".join(f"{p['name']},{5 + i}" for i, p in enumerate(players))
    body = {"season": 2026, "week": 13, "slate_id": "classic_sunday", "source": "Labs", "text": text}
    r = api.post("/api/ownership/source", json=body)
    assert r.status_code == 200 and r.json()["added"] == 40
    assert [s["source"] for s in r.json()["sources"]["sources"]] == ["Member · Labs"]
    assert {o["source"] for o in ownership_store.load(2026, 13, "classic_sunday")["observations"]} == {"Member · Labs"}
    # a FanDuel slate goes through the FanDuel upload instead
    assert api.post("/api/ownership/source", json={**body, "slate_id": "fd_main"}).status_code == 400
    sources = api.get("/api/ownership/sources", params={"season": 2026, "week": 13, "slate_id": "classic_sunday"}).json()
    assert sources["sources"][0]["source"] == "Member · Labs" and sources["sources"][0]["on_slate"]["players"] == 40
