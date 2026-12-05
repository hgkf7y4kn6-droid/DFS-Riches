"""FanDuel's player-list CSV (the "Download players list" file of a FanDuel NFL contest) as slate rows.

FanDuel has no public salary feed, so a Pro account uploads the file. Columns used: Id ("{contest}-{player}"), Position
(QB RB WR TE D), First Name / Nickname / Last Name, FPPG, Salary, Game ("NE@LAC"), Team, Opponent, Injury Indicator
(Q, D, O, IR) and Roster Position. Rows come out shaped like app.dk_client.parse_draftables' so the rest of the app reads
them unchanged; defenses are "DST" like DraftKings'. Single Game (MVP / STAR) lists are refused: Classic only.
"""
from __future__ import annotations

import csv
import io
import re

TEAM_FIX = {"JAC": "JAX", "WSH": "WAS", "LA": "LAR", "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SD": "LAC",
            "OAK": "LV", "STL": "LAR", "SL": "LAR"}
POSITIONS = {"QB": "QB", "RB": "RB", "WR": "WR", "TE": "TE", "D": "DST", "DEF": "DST", "DST": "DST"}
INJURY = {"Q": "Q", "D": "D", "O": "O", "OUT": "O", "IR": "IR", "NA": "O"}
MAX_ROWS = 2500


def team(abbr: str) -> str:
    t = (abbr or "").strip().upper()
    return TEAM_FIX.get(t, t)


def _norm(h: str) -> str:
    return re.sub(r"[^a-z]", "", (h or "").lower())


def parse_players_csv(text: str) -> dict:
    """{"rows": [...], "games": [(away, home)], "players": n}. ValueError if it isn't a FanDuel NFL Classic player list."""
    text = text.lstrip("﻿")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise ValueError("The file is empty") from exc
    col = {_norm(h): i for i, h in enumerate(header)}
    for need in ("id", "position", "salary", "team"):
        if need not in col:
            raise ValueError(f"This isn't a FanDuel player list: no '{need.title()}' column (use FanDuel's \"Download players list\")")
    get = lambda r, k: (r[col[k]].strip() if k in col and col[k] < len(r) else "")  # noqa: E731
    rows, games, seen = [], {}, set()
    for r in reader:
        if not r or not any(r):
            continue
        if len(rows) >= MAX_ROWS:
            raise ValueError("That file is too large to be one slate")
        if get(r, "rosterposition").upper() in ("MVP", "STAR", "PRO") or get(r, "tier"):
            raise ValueError("Single Game (MVP) lists aren't supported yet: upload a Classic slate")
        pos = POSITIONS.get(get(r, "position").upper())
        if pos is None:
            continue                                   # kickers and anything else FanDuel lists
        try:
            salary = int(float(get(r, "salary").replace("$", "").replace(",", "")))
        except ValueError:
            continue
        if salary <= 0:
            continue
        fd_id = get(r, "id")
        m = re.search(r"(\d+)$", fd_id)
        if not m or fd_id in seen:
            continue
        seen.add(fd_id)
        tm, opp = team(get(r, "team")), team(get(r, "opponent"))
        game = get(r, "game").upper().replace(" ", "")
        if "@" in game:
            away, _, home = game.partition("@")
            away, home = team(away), team(home)
            games[(away, home)] = True
            opp = opp or (home if tm == away else away if tm == home else "")
        else:
            away = home = ""
        name = get(r, "lastname") if pos == "DST" else (f"{get(r, 'firstname')} {get(r, 'lastname')}".strip() or get(r, "nickname"))
        if pos == "DST" and not name:
            name = get(r, "nickname")
        try:
            fppg = float(get(r, "fppg")) if get(r, "fppg") else None
        except ValueError:
            fppg = None
        status = get(r, "injuryindicator").upper()
        rows.append({"draftable_id": int(m.group(1)), "player_dk_id": int(m.group(1)), "fd_id": fd_id, "name": name,
                     "team": tm, "opponent": opp, "position": pos, "roster_slot": "", "salary": salary,
                     "game_info": f"{away}@{home}" if away else "", "injury": INJURY.get(status, "Healthy") if status else "Healthy",
                     "dk_fppg": fppg})
    if len(rows) < 60:
        raise ValueError("Too few players for an NFL Classic slate")
    if sum(1 for x in rows if x["position"] == "QB") < 4 or sum(1 for x in rows if x["position"] == "DST") < 4:
        raise ValueError("That list has too few QBs or defenses for a Classic slate")
    return {"rows": rows, "games": list(games), "players": len(rows)}
