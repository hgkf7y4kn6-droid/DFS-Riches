"""Defensive starters by snap share (app.game_model.starter_shares / def_out_played)."""
from app import game_model as gm


def _week(dl: dict, lb: dict, db: dict) -> dict:
    return {"DL": dl, "LB": lb, "DB": db}


def _dsnaps(weeks: dict[int, dict]) -> dict:
    out = {u: {} for u in gm.DEF_UNITS}
    out["CB"] = {}
    for w, units in weeks.items():
        for u, players in units.items():
            out[u][(w, "MIN")] = players
    return out


# 60 defensive snaps a game: three linemen, an edge rusher listed as OLB, two inside linebackers, a rotational
# rusher (20 snaps, a third) and two part-timers.
FULL = _week({"dt1": 50, "dt2": 40, "de1": 45, "dt3": 10},
             {"edge": 48, "ilb1": 60, "ilb2": 55, "rot": 20, "spec": 12},
             {"cb1": 60, "cb2": 58, "s1": 60, "s2": 59})


def test_edge_rusher_listed_as_olb_is_a_front_seven_starter():
    ds = _dsnaps({1: FULL, 2: FULL, 3: FULL})
    st = gm.starter_shares(ds, "MIN", 4)
    assert "edge" in st["LB"]                       # no fixed two-linebacker cap
    assert set(st["LB"]) == {"edge", "ilb1", "ilb2", "rot"}   # a third of the snaps: a rotational starter
    assert set(st["DL"]) == {"dt1", "dt2", "de1"}
    assert "dt3" not in st["DL"] and "spec" not in st["LB"]  # under a quarter of the snaps: not starters


def test_front_seven_is_capped_at_seven_highest_share():
    many = _week({f"d{i}": 50 + i for i in range(6)}, {f"l{i}": 40 + i for i in range(4)}, {"s1": 60})
    st = gm.starter_shares(_dsnaps({1: many, 2: many, 3: many}), "MIN", 4)
    front = {**st["DL"], **st["LB"]}
    assert len(front) == gm.FRONT7_MAX
    # the six linemen (50-55 of 55 snaps) and the busiest linebacker (43) make it; the other three (40-42) don't
    assert all(f"d{i}" in front for i in range(6)) and "l3" in front


def test_a_starter_who_left_early_counts_as_out():
    hurt = _week({"dt1": 50, "dt2": 40, "de1": 45}, {"edge": 12, "ilb1": 60, "ilb2": 55, "rot": 20}, {"cb1": 60, "cb2": 58, "s1": 60, "s2": 59})
    ds = _dsnaps({1: FULL, 2: FULL, 3: FULL, 4: hurt})
    assert gm.def_out_played(ds, "MIN", 4) == {"DL": 0, "LB": 1, "DB": 0}    # 12 of 60 snaps: under half his usual 80%


def test_a_starter_who_played_most_of_the_game_is_not_out():
    light = _week({"dt1": 50, "dt2": 40, "de1": 45}, {"edge": 30, "ilb1": 60, "ilb2": 55, "rot": 20}, {"cb1": 60, "cb2": 58, "s1": 60, "s2": 59})
    ds = _dsnaps({1: FULL, 2: FULL, 3: FULL, 4: light})
    assert gm.def_out_played(ds, "MIN", 4) == {"DL": 0, "LB": 0, "DB": 0}    # 30 of 60: half the snaps, still played


def test_no_snap_counts_yet_means_nobody_out():
    ds = _dsnaps({1: FULL, 2: FULL, 3: FULL})
    assert gm.def_out_played(ds, "MIN", 9) == {"DL": 0, "LB": 0, "DB": 0}
