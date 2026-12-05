"""FanDuel Classic scoring, applied to the same projected stat lines the DraftKings numbers are built from
(app.projections.dk_points_from_line), so the app can show a FanDuel view of its projections.

FanDuel vs DraftKings (offense; defenses score the same on both):
  receptions        0.5 (half PPR) vs 1.0
  fumbles lost      -2 vs -1
  yardage bonuses   none (DraftKings' +3 for 100 rushing / receiving or 300 passing yards; the DraftKings projection
                    here is built from the line without them, so there is nothing to take out)
Passing (0.04/yd, 4/TD, -1/INT), rushing and receiving yards (0.1/yd), TDs (6), 2-point conversions (2) and
return / fumble-recovery TDs (6) are the same on both sites.

FanDuel salaries, ownership and contests are not connected: this only re-scores projections.
"""
from __future__ import annotations

from app import projections

REC_PTS = 0.5                    # FanDuel half PPR (DraftKings 1.0)
FUMBLE_LOST_PTS = -2.0           # DraftKings -1.0
RATIO_BOUNDS = (0.4, 1.15)
POSITION_DEFAULT = {"QB": 0.99, "RB": 0.93, "WR": 0.86, "TE": 0.85, "DST": 1.0}    # typical ratio, when a slate has no lines to measure       # a sanity band on how far FanDuel can sit from DraftKings for one player


def fd_points_from_line(stats: dict, position: str) -> float:
    """A projected stat line scored with FanDuel's rules."""
    dk = projections.dk_points_from_line(stats, position)
    if position in ("DST", "DEF"):
        return dk
    g = lambda k: float(stats.get(k) or 0)  # noqa: E731
    return round(dk - (1.0 - REC_PTS) * g("rec") - (abs(FUMBLE_LOST_PTS) - 1.0) * g("fum_lost"), 2)


def ratio(stats: dict | None, position: str) -> float | None:
    """FanDuel points / DraftKings points for a player's projected line: the factor that moves any of his DraftKings
    projections (final, floor, median, ceiling) to FanDuel. None without a line (nothing to re-score)."""
    if not stats:
        return None
    dk = projections.dk_points_from_line(stats, position)
    if dk <= 0:
        return None
    lo, hi = RATIO_BOUNDS
    return round(min(hi, max(lo, fd_points_from_line(stats, position) / dk)), 4)
