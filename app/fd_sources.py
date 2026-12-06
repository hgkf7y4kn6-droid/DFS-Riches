"""How FanDuel ownership sources are graded and weighted.

A Pro account uploads a source's projected roster ownership for a FanDuel slate (kind "source", named, before lock) and,
after lock, the contest's actual ownership (kind "actual"). app.ownership_learning grades every named source against the
actuals -- mean error in points of ownership, bias, error spread -- and app.ownership_model weights each source by
1 / (its mean error) when it is uploaded again (a source needs MIN_GRADED graded players before it counts as scored;
until then it gets the default error). Sources are stored as "FD · name" so a source's FanDuel record is its own: it
never mixes with the same site's DraftKings numbers, and FanDuel slates feed no other part of the DraftKings models.
"""
from __future__ import annotations

from app import ownership_model as om
from app import site
from app import ownership_store as store

PREFIX = "FD · "
MEMBER = "Member · "          # a DraftKings source uploaded by a Hall of Fame member (masters' sources carry their own names)
MIN_GRADED = 20
GRADES = ((0.02, "A"), (0.03, "B"), (0.045, "C"))          # mean error, as a share of the field


def tag(source: str) -> str:
    s = (source or "").strip()
    return s if s.startswith(PREFIX) else PREFIX + s


def member_tag(source: str) -> str:
    """A member's DraftKings source name: marked, so nobody can borrow the record of a master's source by reusing its name."""
    s = (source or "").strip()
    return s if s.startswith(MEMBER) else MEMBER + s


def grade(stats: dict | None) -> dict:
    """A source's record: {"n", "mae", "bias", "grade", "scored"}; mae and bias in points of ownership."""
    n = (stats or {}).get("n", 0)
    if not stats or n < MIN_GRADED:
        return {"n": n, "mae": None, "bias": None, "grade": None, "scored": False}
    mae = stats["mae"]
    letter = next((g for lim, g in GRADES if mae <= lim), "D")
    return {"n": n, "mae": round(mae * 100, 2), "bias": round(stats["bias"] * 100, 2), "grade": letter, "scored": True}


def report(season: int, week: int, slate_id: str) -> dict:
    """Every source's record on this slate's site, and for those uploaded to this slate their share of the weighted index."""
    fd = site.of_slate(slate_id) == site.FD
    mine = (lambda name: name.startswith(PREFIX)) if fd else (lambda name: not name.startswith(PREFIX))
    learning = store.load_learning()
    records = {name: grade(st) for name, st in (learning.get("sources") or {}).items() if mine(name)}
    data = store.load(season, week, slate_id)
    last: dict[str, dict] = {}
    for o in data["observations"]:
        if o["kind"] == "source" and o.get("source") and mine(o["source"]):
            cur = last.setdefault(o["source"], {"players": set(), "contests": set(), "timestamp": o["timestamp"]})
            cur["players"].add(o["key"])
            cur["contests"].add(o["contest"])
            cur["timestamp"] = max(cur["timestamp"], o["timestamp"])
    weights = {}
    for name in last:
        rec = records.get(name) or grade(None)
        mae = (rec["mae"] / 100) if rec["scored"] else om.SOURCE_SIGMA_DEFAULT * 0.8
        weights[name] = 1 / (mae + om.EPS)
    total = sum(weights.values())
    actual = [o for o in data["observations"] if o["kind"] == "actual"]
    out = []
    for name in sorted(set(records) | set(last), key=lambda n: (-(records.get(n) or {}).get("n", 0), n)):
        rec = records.get(name) or grade(None)
        up = last.get(name)
        out.append({"source": name[len(PREFIX):] if fd else name, **rec,
                    "on_slate": {"players": len(up["players"]), "contests": sorted(up["contests"]), "uploaded_at": up["timestamp"],
                                 "weight": round(weights[name] / total, 3)} if up else None})
    return {"season": season, "week": week, "slate_id": slate_id, "sources": out, "min_graded": MIN_GRADED,
            "actual_uploaded": bool(actual), "actual_players": len({o["key"] for o in actual}),
            "slates_graded": learning.get("fd_slates_with_actuals" if fd else "slates_with_actuals", 0)}
