"""Who's out for a game, from every feed we read, and which of them are starters.

Sources (a player on any one counts; the strongest status wins):
  * ESPN's league-wide injury feed: Out / IR / Doubtful (app.injury_news.espn_statuses). Carries the final inactives on game day.
  * The club sites' injury reports: the game status column (Out / Doubtful / Questionable), up to a day earlier than ESPN.
  * Breaking news a master account entered by hand (app.news_overrides).
A player the club report still lists Out who ESPN now shows on IR is out either way (the report isn't revised when he's moved);
IR players are not on the inactives list, which is why a list of inactives alone misses them.

Starters. The game model's own starters (app.game_model: 25% of snaps over the team's last three games, a missed game counting
zero) drop a starter who has been hurt for a few weeks, and its corner tracking only sees players the snap file labels CB. Here a
starter is judged by how much he plays when he plays: his average snap share over his last three games *played*, within the
team's last eight, offensive linemen 70%+ of offensive snaps, defenders 50%+ of defensive snaps. Skill players are left to
DraftKings and the projections; they appear under "also out". Shown for the card; the game model's own counts are unchanged
except that they now also see the club reports (app.game_model.week_games).
"""
from __future__ import annotations

from app import game_model, injury_news, news_overrides
from app.matching import normalize_name

OL_MIN = 0.70
DEF_MIN = 0.50
LAST_TEAM_GAMES = 8
LAST_PLAYED = 3
OUT_CODES = {"OUT": "Out", "IR": "IR", "D": "Doubtful"}
CLUB = {"Out": "OUT", "Doubtful": "D"}
RANK = {"OUT": 0, "IR": 0, "D": 1, "Q": 2}


def usual_shares(snaps: dict, dsnaps: dict, team: str, week: int) -> dict[str, dict]:
    """{normalized name: {"name", "unit", "position", "share", "games"}} for every lineman and defender who played for `team`
    in its last LAST_TEAM_GAMES games before `week`: his average snap share over the last LAST_PLAYED games he played."""
    weeks = sorted({w for (w, t) in snaps if t == team and w < week} |
                   {w for u in game_model.DEF_UNITS for (w, t) in (dsnaps.get(u) or {}) if t == team and w < week})[-LAST_TEAM_GAMES:]
    history: dict[str, dict] = {}
    for w in weeks:
        line = snaps.get((w, team)) or {}
        top = max(line.values(), default=0.0)
        if top > 0:
            for name, s in line.items():
                if s > 0:
                    h = history.setdefault(normalize_name(name), {"name": name, "unit": "OL", "position": "OL", "shares": []})
                    h["shares"].append(s / top)
        n = game_model._team_snaps(dsnaps, w, team)
        if n > 0:
            for unit in game_model.DEF_UNITS:
                for name, s in ((dsnaps.get(unit) or {}).get((w, team)) or {}).items():
                    if s > 0:
                        corner = name in ((dsnaps.get("CB") or {}).get((w, team)) or {})
                        h = history.setdefault(normalize_name(name), {"name": name, "unit": unit, "position": "CB" if corner else unit, "shares": []})
                        h["shares"].append(s / n)
    out = {}
    for key, h in history.items():
        last = h["shares"][-LAST_PLAYED:]
        out[key] = {"name": h["name"], "unit": h["unit"], "position": h["position"], "share": sum(last) / len(last), "games": len(h["shares"])}
    return out


def is_starter(p: dict) -> bool:
    return p["share"] >= (OL_MIN if p["unit"] == "OL" else DEF_MIN)


async def statuses(season: int, week: int, teams: list[str]) -> dict[tuple[str, str], dict]:
    """{(team, normalized name): {"code": OUT/IR/D/Q, "sources": [...]}} across ESPN, the club reports and manual news."""
    found: dict[tuple[str, str], dict] = {}

    def add(key, code, source, display=None):
        cur = found.get(key)
        if cur is None:
            found[key] = {"code": code, "sources": [source], "display": display}
        else:
            cur["sources"].append(source)
            if RANK.get(code, 9) < RANK.get(cur["code"], 9):
                cur["code"] = code

    for key, e in (await injury_news.espn_statuses()).items():
        if key[0] in teams:
            add(key, e["code"], "ESPN")
    reports = await injury_news.practice_reports(teams, week)
    for team, report in reports.items():
        for norm, e in report.items():
            code = CLUB.get(e.get("game_status")) or ("Q" if e.get("game_status") == "Questionable" else None)
            if code:
                add((team, norm), code, "club report", e.get("name"))
    for key, e in news_overrides.as_news(await news_overrides.entries(season, week)).items():
        if key[0] in teams and e.get("code") in ("OUT", "D", "Q", "IR"):
            add(key, e["code"], "breaking news")
    return found


async def for_teams(season: int, week: int, teams: list[str]) -> dict[str, dict]:
    """{team: {"starters": [...], "questionable": [...], "others": [names]}}: the starters out (or doubtful), starters who are
    only questionable, and everyone else listed out."""
    snaps, dsnaps = await game_model._line_snaps(season)
    found = await statuses(season, week, teams)
    out: dict[str, dict] = {}
    for team in teams:
        usual = usual_shares(snaps, dsnaps, team, week)
        starters, questionable, others = [], [], []
        for (t, norm), s in found.items():
            if t != team:
                continue
            u = usual.get(norm)
            if u and is_starter(u):
                row = {"name": u["name"], "position": u["position"], "unit": u["unit"], "status": OUT_CODES.get(s["code"], "Questionable"),
                       "share": round(u["share"] * 100), "sources": sorted(set(s["sources"]))}
                (questionable if s["code"] == "Q" else starters).append(row)
            elif s["code"] != "Q":
                others.append(u["name"] if u else (s.get("display") or norm.title()))
        starters.sort(key=lambda r: (r["status"] == "Doubtful", -r["share"]))
        out[team] = {"starters": starters, "questionable": sorted(questionable, key=lambda r: -r["share"]), "others": sorted(others)}
    return out
