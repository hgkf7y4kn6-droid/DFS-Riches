from app import foundry as f


def test_rankings_cover_1_to_51_without_the_alloy_cup_slot():
    ranks = sorted(r for t in f.TIERS for r in f.RANKINGS[t])
    assert ranks == [r for r in range(1, 52) if r != f.AC_RANK]


def test_ideal_distribution_matches_the_charter():
    rows = f.distribution()
    assert [len(r) for r in rows] == [10] * 5
    # who lands in each league (the charter draws them in a staircase; here each league is in ranking order)
    assert set(rows[0]) == {"1P", "2P", "3P", "4P", "1G", "2G", "3G", "1S", "2S", "1B"}
    assert set(rows[1]) == {"5P", "6P", "7P", "4G", "5G", "3S", "4S", "2B", "3B", "1C"}
    assert set(rows[4]) == {"10G", "9S", "10S", "8B", "9B", "10B", "7C", "8C", "9C", "10C"}


def test_alloy_champion_from_5th_in_gold_shifts_everyone_below():
    champ = ("Gold", 5)
    rows = f.distribution(champ)
    assert [len(r) for r in rows] == [10] * 5
    assert rows[0] == ["1P", "1G", "1S", "1B", "AC", "2P", "3P", "2G", "4P", "3G"]    # the charter's example table
    assert "5G" not in sum(rows, [])
    # 5G's own spot goes to AC; 4S (ranking 19) was already Gold and stays there, 6C (41) is 1 spot up
    assert f.movement("Gold", 5, champ)["next_tier"] == "Platinum"
    assert f.next_tier("Silver", 4, champ) == "Gold"
    assert f.next_tier("Copper", 1, champ) == "Gold"


def test_dynamic_moves_are_up_to_four_tiers():
    assert f.movement("Copper", 1)["moves"] == 3 and f.movement("Copper", 1)["next_tier"] == "Gold"
    assert f.movement("Platinum", 10)["next_tier"] == "Bronze" and f.movement("Platinum", 10)["moves"] == -3
    assert f.movement("Platinum", 1)["next_tier"] == "Platinum"
    assert f.movement("Copper", 10)["next_tier"] == "Copper"
    # the best finish in each tier lands in the tier the ideal table says
    assert [f.movement(t, 1)["next_tier"] for t in f.TIERS] == ["Platinum", "Platinum", "Platinum", "Platinum", "Gold"]


def test_alloy_schedule_goes_50_to_1():
    sched = f.alloy_schedule()
    assert sched[0]["alive"] == 50 and sched[-1]["left"] == 1 and len(sched) == 17
    assert sched[13]["left"] == 6          # six remain after week 14, as the commissioners reported
    assert sum(r["cuts"] for r in sched) == 49


def test_alloy_standings_data():
    a = f.load_alloy()
    assert len(a["alive"]) == 6 == a["remaining"]
    assert len(a["eliminated"]) == 44
    assert {r["place"] for r in a["alive"] + a["eliminated"]} == set(range(1, 51))
    assert a["next_cut"] == 2
    assert sum(a["alive_by_tier"].values()) == 6


def test_standings_order_and_bracket_placements():
    users = [{"user_id": str(i), "display_name": f"m{i}"} for i in range(1, 5)]
    rosters = [{"roster_id": i, "owner_id": str(i), "settings": {"wins": w, "losses": 4 - w, "fpts": pts, "fpts_decimal": 50}}
               for i, w, pts in [(1, 3, 100), (2, 3, 120), (3, 1, 90), (4, 2, 95)]]
    rows = f.standings(users, rosters)
    assert [r["team"] for r in rows] == ["m2", "m1", "m4", "m3"] and rows[0]["points_for"] == 120.5
    # the final decided: roster 1 beat roster 2 for the title, 3 and 4 played for 3rd (4 won)
    bracket = [{"p": 1, "w": 1, "l": 2}, {"p": 3, "w": 4, "l": 3}, {"p": 5, "w": None, "l": None}]
    rows = f.standings(users, rosters, bracket)
    assert [r["team"] for r in rows] == ["m1", "m2", "m4", "m3"] and all(r["decided"] for r in rows)


def test_partly_decided_places_keep_their_exact_spot():
    users = [{"user_id": str(i), "display_name": f"m{i}"} for i in range(1, 5)]
    rosters = [{"roster_id": i, "owner_id": str(i), "settings": {"wins": 4 - i, "losses": i, "fpts": 100 - i}} for i in range(1, 5)]
    # only the 3rd-place game is final (roster 4 won it): it must land 3rd, not jump the unplayed title game
    rows = f.standings(users, rosters, [{"p": 3, "w": 4, "l": 3}, {"p": 1, "w": None, "l": None}])
    assert [r["team"] for r in rows] == ["m1", "m2", "m4", "m3"]
    assert [r["decided"] for r in rows] == [False, False, True, True]


def test_consolation_bracket_places_start_below_the_playoff_teams():
    assert f.placements([{"p": 1, "w": 4, "l": 3}], [{"p": 1, "w": 10, "l": 9}, {"p": 3, "w": 1, "l": 6}], 6) == {
        4: 1, 3: 2, 10: 7, 9: 8, 1: 9, 6: 10}


def _season(season, tier, status, owners):
    """owners: [(user_id, team, wins, finish)] in finish order."""
    rows = [{"owner_id": u, "team": t, "wins": w, "losses": 14 - w, "ties": 0, "points_for": 1000.0 + w, "seed": i, "finish": fin, "decided": status == "complete"}
            for i, (u, t, w, fin) in enumerate(owners, 1)]
    return {"tier": tier, "season": season, "status": status, "rows": rows, "users": {u: f"name_{u}" for u, *_ in owners}}


def test_manager_history_follows_a_manager_across_tiers_and_seasons():
    seasons = [
        _season(2025, "Gold", "complete", [("a", "Ace", 11, 1), ("b", "Bee", 5, 2)]),
        _season(2025, "Platinum", "complete", [("c", "Cat", 9, 1)]),
        _season(2026, "Platinum", "post_season", [("a", "Ace", 10, 1), ("c", "Cat", 6, 2)]),
        _season(2026, "Gold", "post_season", [("b", "Bee", 8, 1)]),
    ]
    alloy = {"alive": [{"place": 2, "team": "Ace", "tier": "P"}], "eliminated": [{"place": 9, "team": "Bee", "tier": "G", "week": 6}]}
    m = {x["user_id"]: x for x in f.manager_histories(seasons, 2026, alloy)}
    assert set(m) == {"a", "b", "c"}
    a = m["a"]
    assert (a["wins"], a["losses"]) == (21, 7) and a["titles"] == 1 and a["promotions"] == 1 and a["relegations"] == 0
    assert [h["tier"] for h in a["seasons"]] == ["Gold", "Platinum"]
    assert a["seasons"][1]["finish"] is None and a["alloy_2026"] == "alive (#2)"     # 2026 isn't over yet
    assert m["c"]["relegations"] == 0 and m["b"]["alloy_2026"] == "out in Week 6" and m["b"]["win_pct"] == round(13 / 28, 3)


def test_project_adds_payout_and_next_tier():
    t = [{"tier": "Gold", "rows": [{"finish": 1}, {"finish": 2}, {"finish": 3}]}]
    f.project(t)
    assert t[0]["rows"][0]["payout"] == "$675" and t[0]["rows"][1]["payout"] == "$250" and t[0]["rows"][2]["payout"] is None
    assert t[0]["rows"][0]["move"]["next_tier"] == "Platinum" and t[0]["rows"][2]["move"]["label"] == "3G"


def test_foundry_endpoint_is_for_pro_hof_and_admin(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    who = {"plan": "free"}

    async def user(authorization):
        return "someone"

    async def claims(authorization):
        return {"sub": "someone"}

    async def plan(user_id, claims=None):
        return who["plan"]
    monkeypatch.setattr(main, "_user", user)
    monkeypatch.setattr(main.accounts, "verify_claims", claims)
    monkeypatch.setattr(main.accounts, "plan", plan)
    monkeypatch.setattr(f, "load_leagues", lambda: {})           # no network: league ids not set
    assert client.get("/api/foundry").status_code == 402          # free accounts are locked out
    for allowed in ("pro", "hof", "admin"):
        who["plan"] = allowed
        r = client.get("/api/foundry")
        assert r.status_code == 200, allowed
    body = r.json()
    assert body["alloy"]["remaining"] == 6 and len(body["distribution"]) == 5
    assert body["leagues"] == [] and body["leagues_missing"] == f.TIERS      # no Sleeper ids configured


def test_production_image_ships_the_foundry_data():
    """The Dockerfile copies data files one by one; the Foundry tab is empty on the server without these."""
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
    assert "COPY data/foundry/ data/foundry/" in text
    assert (f.DATA_DIR / "leagues.json").exists() and (f.DATA_DIR / "alloy_cup_2026.json").exists()
