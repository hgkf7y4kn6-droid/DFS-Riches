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


def test_project_adds_payout_and_next_tier():
    t = [{"tier": "Gold", "rows": [{"finish": 1}, {"finish": 2}, {"finish": 3}]}]
    f.project(t)
    assert t[0]["rows"][0]["payout"] == "$675" and t[0]["rows"][1]["payout"] == "$250" and t[0]["rows"][2]["payout"] is None
    assert t[0]["rows"][0]["move"]["next_tier"] == "Platinum" and t[0]["rows"][2]["move"]["label"] == "3G"


def test_foundry_endpoint_is_master_only(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)

    async def user(authorization):
        return "someone"

    async def is_master(user_id):
        return user_id == "master"
    monkeypatch.setattr(main, "_user", user)
    monkeypatch.setattr(main.accounts, "is_master", is_master)
    assert client.get("/api/foundry").status_code == 403

    async def master(authorization):
        return "master"
    monkeypatch.setattr(main, "_user", master)
    r = client.get("/api/foundry")
    assert r.status_code == 200
    body = r.json()
    assert body["alloy"]["remaining"] == 6 and len(body["distribution"]) == 5
    assert body["leagues"] == [] and body["leagues_missing"] == f.TIERS      # no Sleeper ids configured yet
