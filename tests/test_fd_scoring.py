from app import fd_scoring, projections


def test_fanduel_is_half_ppr_with_heavier_fumble_penalty():
    line = {"rec": 6, "rec_yd": 70, "rec_td": 0.5, "fum_lost": 0.1}
    dk = projections.dk_points_from_line(line, "WR")
    assert fd_scoring.fd_points_from_line(line, "WR") == round(dk - 3.0 - 0.1, 2)


def test_quarterbacks_and_defenses_score_the_same_but_for_fumbles():
    qb = {"pass_yd": 280, "pass_td": 2, "pass_int": 0.8, "rush_yd": 20}
    assert fd_scoring.fd_points_from_line(qb, "QB") == projections.dk_points_from_line(qb, "QB")
    dst = {"sack": 2.5, "int": 1, "pts_allow": 20}
    assert fd_scoring.fd_points_from_line(dst, "DST") == projections.dk_points_from_line(dst, "DST")
    assert fd_scoring.ratio(dst, "DST") == 1.0


def test_ratio_is_fanduel_over_draftkings_and_none_without_a_line():
    slot = {"rec": 8, "rec_yd": 80, "rec_td": 0.4}
    r = fd_scoring.ratio(slot, "WR")
    assert r == round((projections.dk_points_from_line(slot, "WR") - 4) / projections.dk_points_from_line(slot, "WR"), 4)
    assert r < fd_scoring.ratio({"rec": 3, "rec_yd": 80, "rec_td": 0.4}, "WR") < 1
    assert fd_scoring.ratio(None, "WR") is None and fd_scoring.ratio({}, "WR") is None
    assert fd_scoring.ratio({"rec": 0}, "WR") is None
