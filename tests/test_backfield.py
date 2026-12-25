"""A hand-set backfield split (data/backfield_overrides.json): the pair's pooled Sleeper line is re-split at Seattle's measured shares."""
from pathlib import Path

import pytest

from app import backfield

pytestmark = pytest.mark.anyio


def _line(att, yd, td, tgt, rec, rec_yd, rec_td, **extra):
    return {"name": "x", "team": "SEA", "position": "RB",
            "stats": {"rush_att": att, "rush_yd": yd, "rush_td": td, "rec_tgt": tgt, "rec": rec, "rec_yd": rec_yd, "rec_td": rec_td, "gp": 1.0, **extra}}


MIXON = _line(8.85, 31.16, 0.19, 1.66, 1.25, 9.17, 0.06)
WILSON = _line(13.42, 48.81, 0.28, 1.75, 1.24, 9.9, 0.1, fum_lost=0.06)


def test_the_pool_is_split_at_the_carry_and_target_shares_and_nothing_is_created_or_lost():
    mixon, wilson = backfield.split(MIXON, WILSON, 0.678, 0.473)
    m, w = mixon["stats"], wilson["stats"]
    assert m["rush_att"] == pytest.approx(22.27 * 0.678, abs=0.01) and w["rush_att"] == pytest.approx(22.27 * 0.322, abs=0.01)
    assert m["rec_tgt"] == pytest.approx(3.41 * 0.473, abs=0.01) and w["rec_tgt"] == pytest.approx(3.41 * 0.527, abs=0.01)
    for key in ("rush_att", "rush_yd", "rush_td", "rec_tgt", "rec", "rec_yd", "rec_td"):
        assert m[key] + w[key] == pytest.approx(MIXON["stats"][key] + WILSON["stats"][key], abs=0.01)
    assert m["gp"] == 1.0 and w["gp"] == 1.0                      # keys that aren't volume are left alone
    assert w["fum_lost"] + m["fum_lost"] == pytest.approx(0.06, abs=0.01)
    assert MIXON["stats"]["rush_att"] == 8.85                     # the arguments aren't changed


def test_nothing_changes_once_sleeper_already_gives_the_starter_the_carries():
    caught_up = _line(16.0, 60.0, 0.3, 2.0, 1.5, 11.0, 0.1)
    assert backfield.split(caught_up, _line(6.0, 20.0, 0.1, 1.0, 1.0, 7.0, 0.05), 0.678, 0.473) is None


async def test_apply_swaps_the_two_lines_by_name_and_leaves_everyone_else_alone(monkeypatch):
    class Index:
        def find(self, name, team, pos):
            return {"Joe Mixon": "m", "Emanuel Wilson": "w"}.get(name)

    async def index():
        return Index()
    monkeypatch.setattr(backfield, "_index", index)
    monkeypatch.setattr(backfield, "entries", lambda s, w: [{"team": "SEA", "starter": "Joe Mixon", "partner": "Emanuel Wilson",
                                                             "carry_share": 0.678, "target_share": 0.473}])
    other = _line(5, 20, 0.1, 1, 1, 5, 0)
    lines = {"m": MIXON, "w": WILSON, "o": other}
    out = await backfield.apply(lines, 2026, 16)
    assert out["m"]["stats"]["rush_att"] == pytest.approx(15.1, abs=0.05) and out["w"]["stats"]["rush_att"] == pytest.approx(7.17, abs=0.05) and out["o"] is other
    assert lines["m"]["stats"]["rush_att"] == 8.85                 # the input dict is untouched
    assert await backfield.apply(lines, 2026, 3) is not None


def test_the_recorded_override_is_the_measured_seattle_split_and_ships_in_the_docker_image():
    row = backfield.entries(2026, 16)[0]
    assert (row["starter"], row["partner"], row["carry_share"], row["target_share"]) == ("Joe Mixon", "Emanuel Wilson", 0.678, 0.473)
    assert "data/backfield_overrides.json" in (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
