"""Best contests: the cheapest-to-play NFL contests in DraftKings' lobby -- GPPs and cash games.

Two public (unauthenticated, undocumented) DraftKings endpoints:
  - GET www.draftkings.com/lobby/getcontests?sport=NFL
        Every upcoming NFL contest: entry fee "a", field size "m", prize pool
        "po", max entries per user "mec", payout template "tmpl", gameType and
        attr flags (IsDoubleUp, League, Multiplier, ...). Rake is 1 - po / (a * m).
  - GET api.draftkings.com/contests/v1/contests/{id}
        One contest's payout table (payoutSummary). Contests built from the
        same template share it, so it's fetched once per template and gives
        the share of the field that gets paid and the first-place prize.

Listed: salary-cap Classic and Showdown contests on any slate (main, early,
Sun-Mon, full-week Thu-Mon, single-game Showdown) --
  GPPs        tournaments, boosters (multipliers), leagues and qualifiers
              (ticket and seat prizes count at face value, as DraftKings'
              prize pool does);
  cash games  50/50s, Double Ups and Triple Ups. DraftKings flags 50/50s and
              Double Ups alike (IsDoubleUp + IsFiftyfifty), so the name tells
              them apart; Triple Ups are multipliers named "Triple Up".
Not listed: head-to-heads, free contests, or Beginner / Casual contests (closed
to experienced players). The user picks any mix of max-entries groups, fee
groups and kinds; the 15 best of those are listed, scored with the user's
weights on low rake, share of the field paid, first prize for the fee and
field size. Cash games are scored against cash games and GPPs against GPPs (a
Double Up always pays far more of its field than any tournament), then merged
by score. Cash games are scored on rake and field size only, bigger better
(CASH_BIG_FIELD_POINTS: a few sharp players can't take most of the paying
spots); share paid and first prize trade off against each other by design.
"""
from __future__ import annotations

import asyncio
import math
import re
import time
from datetime import datetime, timezone
from typing import Any

from app.cache import cached_fetch
from app.config import DK_BASE
from app.dk_client import _get_json

LOBBY_URL = "https://www.draftkings.com/lobby/getcontests?sport=NFL"
TTL_LOBBY = 60 * 10
TTL_PAYOUTS = 60 * 60 * 12  # a template's payout table doesn't change

GPP_GAME_TYPES = {"Classic", "Showdown Captain Mode"}
NOT_GPP_ATTRS = {"IsDoubleUp", "IsFiftyfifty"}
# Beginner and Casual contests: only newer / less experienced players can enter.
RESTRICTED_ATTRS = {"IsBeginner", "IsCasual"}
CASH_ATTRS = {"IsDoubleUp", "IsFiftyfifty"}
# Shown on each row: (attr flag, label), first match wins.
KINDS = [("IsQualifier", "Qualifier"), ("Multiplier", "Booster"), ("League", "League")]
CASH_KINDS = ["50/50", "Double Up", "Triple Up"]
CONTEST_KINDS = ["Tournament", "Booster", "League", "Qualifier", *CASH_KINDS]
FIFTY_RE = re.compile(r"\b50\s*[-/]\s*50\b")
TRIPLE_RE = re.compile(r"\btriple[\s-]*up\b", re.IGNORECASE)
TOP_N = 15
PAYOUT_CONCURRENCY = 8
# How much each percentile counts in a contest's score (score_contests), in points the user
# can set from 0 to MAX_WEIGHT; each counts for its share of the total. Field size starts off.
WEIGHTS = {"rake": 4, "paid": 3, "payout": 3, "field": 0}
MAX_WEIGHT = 10
# Cash games are scored on rake (the user's rake points) and field size, bigger better (more room for error: a
# few sharp players can't take most of the paying spots), at these points. Share paid and first prize are left
# out for them: a 50/50 pays more people less and a Triple Up fewer people more, the same value once rake is set.
# The user's "small field" points apply to tournaments only.
CASH_BIG_FIELD_POINTS = 8

# Letter grade for GPPs (grade_contests): each GPP is ranked as a percentile against the other GPPs on its slate, scored on
# these factors and cut at these scores (lowest score for each grade; below is F).
#  Classic: fitted to DraftKings' Week 10 Main Slate grade sheet (56 contests, 53 graded the same; the old three-factor fit
#   got 37): a small field, few max entries, a flat (not top-heavy) payout and low rake. Share paid adds nothing once rake is in.
#  Showdown: fitted to DraftKings' Thursday-night sheet (28 contests, 27 the same) on field, entries and payout shape only;
#   rake carries no weight there.
# Nothing on either sheet reached an A; its cut is a guess above the best B.
GRADE_WEIGHTS = {"field": 2.0, "top": 1.0, "entries": 2.0, "rake": 2.0}
GRADE_CUTS = [("A", 85.0), ("B", 65.8), ("C", 43.6), ("D", 26.4)]
SHOWDOWN_GRADE_WEIGHTS = {"field": 2.0, "top": 1.0, "entries": 1.0}
SHOWDOWN_GRADE_CUTS = [("A", 85.0), ("B", 65.5), ("C", 50.0), ("D", 38.5)]

# Double Ups are graded on their own, not against each other, so a grade means the same on every slate: a bigger Double Up
# grades higher (more room for error: a few sharp players can't take most of the paying spots), and so does a higher payout
# ratio (prize pool / total entry fees = 1 - rake). The ratio is worked out per contest from its fee and field, so it doesn't
# move with contest size. Each factor runs 0-1 between these anchors (the fields and ratios DraftKings lists); the score is
# their weighted mean, dominated by size, so the biggest Double Ups grade B whatever their ratio and smaller or lower-ratio ones grade lower.
DOUBLE_UP_FIELD = (11, 5000)            # entries: this small scores 0, this big 1 (on a log scale)
DOUBLE_UP_RATIO = (0.870, 0.912)        # payout ratio: the lowest and the highest DraftKings lists
DOUBLE_UP_WEIGHTS = {"field": 0.85, "ratio": 0.15}     # size matters far more: it is the room for error
DOUBLE_UP_CUTS = [("B", 62.0), ("C", 45.0), ("D", 25.0)]      # a Double Up never grades above B

# (id, label, lowest, highest max entries per user)
ENTRY_GROUPS = [
    ("se", "Single entry", 1, 1),
    ("2-10", "2–10 max", 2, 10),
    ("20", "20 max", 11, 20),
    ("150", "150 max", 21, 150),
]
# (id, label, lowest fee inclusive, highest fee exclusive)
FEE_GROUPS = [
    ("under1", "Under $1", 0.0, 1.0),
    ("1-5", "$1–$5", 1.0, 5.01),
    ("6-10", "$6–$10", 5.01, 10.01),
    ("11-25", "$11–$25", 10.01, 25.01),
    ("over25", "Over $25", 25.01, float("inf")),
]

_DATE_RE = re.compile(r"/Date\((\d+)\)/")


def _start_utc(value: str | None) -> str | None:
    m = _DATE_RE.match(value or "")
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).isoformat() if m else None


def _salary_cap_paid(c: dict) -> bool:
    """A paid Classic / Showdown contest of more than two entries, open to everyone."""
    return (
        c.get("gameType") in GPP_GAME_TYPES
        and not RESTRICTED_ATTRS & set(c.get("attr") or {})
        and (c.get("m") or 0) > 2
        and (c.get("a") or 0) > 0
        and (c.get("po") or 0) > 0
    )


def is_gpp(c: dict) -> bool:
    return _salary_cap_paid(c) and not NOT_GPP_ATTRS & set(c.get("attr") or {}) and not TRIPLE_RE.search(c.get("n") or "")


def is_cash(c: dict) -> bool:
    """A 50/50, Double Up or Triple Up."""
    return _salary_cap_paid(c) and (bool(CASH_ATTRS & set(c.get("attr") or {})) or
                                    ("Multiplier" in (c.get("attr") or {}) and bool(TRIPLE_RE.search(c.get("n") or ""))))


def entry_group(max_entries: int) -> str | None:
    return next((gid for gid, _, lo, hi in ENTRY_GROUPS if lo <= max_entries <= hi), None)


def fee_group(fee: float) -> str | None:
    return next((gid for gid, _, lo, hi in FEE_GROUPS if lo <= fee < hi), None)


def _kind(attr: dict, name: str = "") -> str:
    if CASH_ATTRS & set(attr):
        return "50/50" if FIFTY_RE.search(name) else "Double Up"
    if "Multiplier" in attr and TRIPLE_RE.search(name):
        return "Triple Up"
    return next((label for flag, label in KINDS if flag in attr), "Tournament")


def _slate(group: dict | None, game_type: str | None) -> str:
    """The draft group's slate, e.g. "Main", "Thu-Mon", "Early Only", "SEA @ DEN"."""
    suffix = ((group or {}).get("ContestStartTimeSuffix") or "").strip(" ()")
    return suffix or ("Main" if game_type == "Classic" else "")


def _row(c: dict, groups: dict[int, dict] | None = None) -> dict:
    fee, size, pool = float(c["a"]), int(c["m"]), float(c["po"])
    return {
        "id": c["id"],
        "name": (c.get("n") or "").strip(),
        "game_type": c.get("gameType"),
        "entry_fee": fee,
        "max_entries": int(c.get("mec") or 1),
        "field_size": size,
        "entries": int(c.get("nt") or 0),
        "prize_pool": pool,
        "rake": round(1 - pool / (fee * size), 4),
        "guaranteed": (c.get("attr") or {}).get("IsGuaranteed") == "true",
        "kind": _kind(c.get("attr") or {}, c.get("n") or ""),
        "slate": _slate((groups or {}).get(c.get("dg")), c.get("gameType")),
        "start_utc": _start_utc(c.get("sd")),
        "start_label": c.get("sdstring") or "",
        "draft_group_id": c.get("dg"),
        "template_id": c.get("tmpl"),
        "paid_places": None,
        "paid_pct": None,
    }


def is_free_cash(c: dict) -> bool:
    """A free contest whose prizes include cash (not only tickets or crowns)."""
    return ((c.get("a") or 0) == 0 and (c.get("po") or 0) > 0 and "Cash" in (c.get("pd") or {})
            and not RESTRICTED_ATTRS & set(c.get("attr") or {}))


def _free_row(c: dict, groups: dict[int, dict]) -> dict:
    return {
        "id": c["id"],
        "name": (c.get("n") or "").strip(),
        "game_type": c.get("gameType"),
        "prize_pool": float(c["po"]),
        "cash": (c.get("pd") or {}).get("Cash"),
        "field_size": int(c.get("m") or 0),
        "entries": int(c.get("nt") or 0),
        "max_entries": int(c.get("mec") or 1),
        "slate": _slate(groups.get(c.get("dg")), c.get("gameType")),
        "start_utc": _start_utc(c.get("sd")),
    }


async def _lobby() -> dict[str, list[dict]]:
    """The lobby trimmed to what the cards use: {"contests": [GPPs and cash games], "free": [...]}."""
    async def fetch() -> dict[str, list[dict]]:
        data = await _get_json(LOBBY_URL)
        groups = {g.get("DraftGroupId"): g for g in data.get("DraftGroups") or []}
        lobby = data.get("Contests", [])
        return {
            "contests": [_row(c, groups) for c in lobby if is_gpp(c) or is_cash(c)],
            "free": [_free_row(c, groups) for c in lobby if is_free_cash(c)],
        }

    return await cached_fetch("dk_lobby_nfl_v5", TTL_LOBBY, fetch)


async def free_contests() -> dict[str, Any]:
    """Free NFL contests that pay cash, soonest first."""
    rows = sorted((await _lobby())["free"], key=lambda r: (r["start_utc"] or "", -r["prize_pool"]))
    return {"contests": rows, "updated_at": datetime.now(timezone.utc).isoformat()}


def payout_summary(detail: dict) -> dict:
    """The last paid finishing position and the first-place prize (cash plus tickets or
    seats at face value) from a contest's payout table."""
    tiers = (detail.get("contestDetail") or {}).get("payoutSummary") or []
    places = [t.get("maxPosition") or 0 for t in tiers]
    first = next((t for t in tiers if t.get("minPosition") == 1), None)
    top = sum(p.get("value") or 0 for p in (first or {}).get("payoutDescriptions") or [])
    return {"paid_places": max(places) if places else None, "top_prize": float(top) if top else None}


# Payout tables by template id: (fetched at, summary). Kept here rather than in
# app.cache's small LRU, since a ranking reads hundreds of them.
_PAYOUTS: dict[int, tuple[float, dict]] = {}


async def _payout(contest_id: int, template_id: int, sem: asyncio.Semaphore) -> dict:
    hit = _PAYOUTS.get(template_id)
    if hit and time.time() - hit[0] < TTL_PAYOUTS:
        return hit[1]

    async def fetch() -> dict:
        async with sem:
            detail = await _get_json(f"{DK_BASE}/contests/v1/contests/{contest_id}?format=json")
        return payout_summary(detail)

    try:
        summary = await cached_fetch(f"dk_payout_v2_tmpl_{template_id}", TTL_PAYOUTS, fetch, memory=False)
    except Exception:
        return {"paid_places": None, "top_prize": None}  # ranked as the worst on these two
    _PAYOUTS[template_id] = (time.time(), summary)
    return summary


async def _with_payouts(rows: list[dict]) -> list[dict]:
    templates = {r["template_id"]: r["id"] for r in rows}
    sem = asyncio.Semaphore(PAYOUT_CONCURRENCY)
    found = dict(zip(templates, await asyncio.gather(*(_payout(cid, t, sem) for t, cid in templates.items()))))
    out = []
    for r in rows:
        p = found[r["template_id"]]
        places, top = p["paid_places"], p["top_prize"]
        out.append({**r, "paid_places": places, "top_prize": top,
                    "paid_pct": round(min(places / r["field_size"], 1.0), 4) if places else None,
                    "top_multiple": round(top / r["entry_fee"], 1) if top else None})
    return out


def _pct_ranks(values: list[float]) -> list[float]:
    """Each value's percentile (0-1) among values, higher = better; ties share their average rank."""
    if len(values) < 2:
        return [1.0] * len(values)
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 / (len(values) - 1)
        i = j + 1
    return ranks


def _scaled(values: list[float]) -> list[float]:
    """Each value's place (0-1) between the lowest and the highest, higher = better; all equal -> 0.5."""
    lo, hi = min(values), max(values)
    return [0.5] * len(values) if hi == lo else [(v - lo) / (hi - lo) for v in values]


def normalize_weights(weights: dict[str, float] | None) -> dict[str, float]:
    """Each factor's share (0-1) of the user's points; WEIGHTS when none are given or all are 0."""
    points = {k: max(0.0, float((weights or {}).get(k, 0))) for k in WEIGHTS}
    if not any(points.values()):
        points = {k: float(v) for k, v in WEIGHTS.items()}
    total = sum(points.values())
    return {k: v / total for k, v in points.items()}


def score_contests(rows: list[dict], weights: dict[str, float] | None = None) -> list[dict]:
    """Ranks contests on low rake, a big share of the field paid, a big first-place prize
    for the entry fee and a small field, each as a percentile among the same family (cash games
    against cash games, GPPs against GPPs), weighted by weights (points per factor; WEIGHTS by
    default), then merges them. Score is 0-100; ties go to the lower rake."""
    families: dict[bool, list[dict]] = {}
    for r in rows:
        families.setdefault(r.get("kind") in CASH_KINDS, []).append(r)
    scored = [r for cash, fam in families.items() for r in _score_family(fam, weights, cash)]
    return sorted(scored, key=lambda r: (-r["score"], r["rake"], -r["prize_pool"]))


def _score_family(rows: list[dict], weights: dict[str, float] | None, cash: bool = False) -> list[dict]:
    """Tournaments: the user's weights, a smaller field better. Cash games: the user's rake points (the default
    when they're 0) and CASH_BIG_FIELD_POINTS for a bigger field."""
    if not rows:
        return []
    shares = normalize_weights(weights)
    if cash:
        rake = max(0.0, float((weights or {}).get("rake", 0))) or float(WEIGHTS["rake"])
        points = {"rake": rake, "paid": 0.0, "payout": 0.0, "field": float(CASH_BIG_FIELD_POINTS)}
        shares = {k: v / sum(points.values()) for k, v in points.items()}
    metrics = {
        "rake": [-r["rake"] for r in rows],
        "paid": [r["paid_pct"] or 0.0 for r in rows],
        "payout": [math.log10(r["top_multiple"]) if r["top_multiple"] else 0.0 for r in rows],
        "field": [math.log10(max(r["field_size"], 1)) if cash else -r["field_size"] for r in rows],
    }
    # Cash games differ by small amounts (13.0% vs 12.7% rake is nearly a tie), so they're scored on where each
    # value falls between the lowest and highest (field size on a log scale); tournaments on percentiles.
    rank = _scaled if cash else _pct_ranks
    ranks = {k: rank(v) for k, v in metrics.items() if shares[k]}
    return [{**r, "score": round(100 * sum(shares[k] * ranks[k][i] for k in ranks), 1)} for i, r in enumerate(rows)]


def _unit(value: float, lo: float, hi: float) -> float:
    return min(1.0, max(0.0, (value - lo) / (hi - lo)))


def double_up_grade(r: dict) -> tuple[str, float]:
    """(grade, score 0-100) for a Double Up from its field size and payout ratio (see DOUBLE_UP_*)."""
    field = _unit(math.log10(max(r["field_size"], 1)), math.log10(DOUBLE_UP_FIELD[0]), math.log10(DOUBLE_UP_FIELD[1]))
    ratio = _unit(r["prize_pool"] / (r["entry_fee"] * r["field_size"]), *DOUBLE_UP_RATIO)
    score = 100 * (DOUBLE_UP_WEIGHTS["field"] * field + DOUBLE_UP_WEIGHTS["ratio"] * ratio) / sum(DOUBLE_UP_WEIGHTS.values())
    return next((g for g, cut in DOUBLE_UP_CUTS if score >= cut), "F"), round(score, 1)


def grade_contests(rows: list[dict]) -> list[dict]:
    """Adds "grade" (A-F) and "grade_score" (0-100) to each row; None for 50/50s and Triple Ups. GPPs are ranked only against
    GPPs of the same type on the same slate (the grade sheet compares one game's contests); Double Ups get an absolute grade."""
    groups: dict[tuple[str, bool], list[dict]] = {}
    graded: dict[int, tuple[str, float]] = {}
    for r in rows:
        if r.get("kind") == "Double Up":
            graded[id(r)] = double_up_grade(r)
        elif r.get("kind") not in CASH_KINDS:
            groups.setdefault((r.get("slate") or "", r.get("game_type") == "Showdown Captain Mode"), []).append(r)
    for (_slate_name, showdown), group in groups.items():
        weights, cuts = (SHOWDOWN_GRADE_WEIGHTS, SHOWDOWN_GRADE_CUTS) if showdown else (GRADE_WEIGHTS, GRADE_CUTS)
        total = sum(weights.values())
        ranks = {
            "field": _pct_ranks([-math.log(max(r["field_size"], 1)) for r in group]),
            "top": _pct_ranks([-(r["top_prize"] or 0.0) / r["prize_pool"] for r in group]),
            "entries": _pct_ranks([-r["max_entries"] for r in group]),
        }
        if weights.get("rake"):
            ranks["rake"] = _pct_ranks([r["prize_pool"] / (r["entry_fee"] * r["field_size"]) for r in group])   # a higher ratio = lower rake
        for i, r in enumerate(group):
            score = 100 * sum(w * ranks[k][i] for k, w in weights.items()) / total
            graded[id(r)] = (next((g for g, cut in cuts if score >= cut), "F"), round(score, 1))
    return [{**r, "grade": graded[id(r)][0] if id(r) in graded else None,
             "grade_score": graded[id(r)][1] if id(r) in graded else None} for r in rows]


GUARANTEED_CHOICES = ("any", "yes", "no")     # prize pool: any contest, only guaranteed ones, only the ones that are not
MIN_GRADES = ("any", "A", "B", "C", "D")      # the lowest grade to list ("B" = A or B); any = no grade filter
SORTS = ("score", "grade")                    # best overall score (the user's weights) or the A-F grade
_GRADE_ORDER = {g: i for i, (g, _) in enumerate(GRADE_CUTS)}      # A = 0 ... D = 3; F and cash games (None) rank after


def select(rows: list[dict], entries: frozenset[str], fees: frozenset[str], exclude: frozenset[str],
           guaranteed: str = "any", min_grade: str = "any") -> list[dict]:
    """Contests in the chosen max-entries and fee groups (empty = all), minus excluded kinds, and (guaranteed = "yes" / "no")
    only the contests whose prize pool is / is not guaranteed, and (min_grade) only those graded at least that well
    (50/50s and Triple Ups are ungraded, so a grade filter leaves them out)."""
    return [r for r in rows
            if r["kind"] not in exclude
            and (guaranteed == "any" or bool(r["guaranteed"]) == (guaranteed == "yes"))
            and (min_grade == "any" or _GRADE_ORDER.get(r.get("grade") or "", 99) <= _GRADE_ORDER[min_grade])
            and (eg := entry_group(r["max_entries"])) and (not entries or eg in entries)
            and (fg := fee_group(r["entry_fee"])) and (not fees or fg in fees)]


def base_name(row: dict) -> str:
    """The contest's name without its slate, e.g. "NFL Showdown Satellite to $20 ... (SEA @ DEN)"
    -> "NFL Showdown Satellite to $20 ..."."""
    suffix = f" ({row['slate']})"
    name = row["name"]
    return name[: -len(suffix)] if row["slate"] and name.endswith(suffix) else name


def collapse_copies(rows: list[dict], draft_group_id: int | None = None) -> list[dict]:
    """DraftKings lists many copies of some contests: the same contest (name, fee, field, prize
    pool and payouts -- template ids can differ) repeated on one slate and offered again on others. Keeps one row per
    contest -- the fullest copy, so the closest to running -- with "copies" counting them all and
    "slates" naming every slate it's on, soonest first. With draft_group_id (the slate picked in the app),
    a contest with a copy on that slate keeps that slate's fullest copy and is flagged "on_selected_slate"."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (base_name(r), r["entry_fee"], r["field_size"], r["prize_pool"], r.get("paid_places"), r.get("top_prize"))
        groups.setdefault(key, []).append(r)
    out = []
    for g in groups.values():
        slates = list(dict.fromkeys(r["slate"] for r in sorted(g, key=lambda r: (r["start_utc"] or "", r["slate"]))))
        on_slate = [r for r in g if draft_group_id is not None and r.get("draft_group_id") == draft_group_id]
        best = max(on_slate or g, key=lambda r: r["entries"])
        out.append({**best, "title": base_name(best) if len(slates) > 1 else best["name"],
                    "copies": len(g), "slates": slates, "on_selected_slate": bool(on_slate)})
    return out


async def warm_payouts() -> None:
    """Fetches every listed GPP's payout table so the first ranking doesn't wait on them."""
    try:
        await _with_payouts((await _lobby())["contests"])
    except Exception:
        pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def upcoming(rows: list[dict]) -> list[dict]:
    """Contests that haven't locked: the lobby is cached for minutes, so a slate that just kicked off drops out here."""
    now = _now()
    return [r for r in rows if not r["start_utc"] or datetime.fromisoformat(r["start_utc"]) > now]


def by_grade(scored: list[dict]) -> list[dict]:
    """Best grade first (ties: the higher grade score, then the higher overall score); Fs and ungraded 50/50s and Triple Ups last."""
    return sorted(scored, key=lambda r: (_GRADE_ORDER.get(r.get("grade") or "", 99), -(r.get("grade_score") or 0), -(r.get("score") or 0)))


def prioritize(scored: list[dict]) -> list[dict]:
    """The selected slate's contests first (best first), then the rest -- a stable sort keeps each part's order."""
    return sorted(scored, key=lambda r: not r.get("on_selected_slate"))


async def best_contests(entries: frozenset[str] = frozenset(), fees: frozenset[str] = frozenset(),
                        exclude: frozenset[str] = frozenset(), weights: dict[str, float] | None = None,
                        draft_group_id: int | None = None, guaranteed: str = "any", min_grade: str = "any",
                        sort: str = "score", only_slate: bool = False) -> dict[str, Any]:
    """The TOP_N best contests (score_contests, with the user's weights) across the chosen
    max-entries groups, fee groups and contest kinds, on slates that haven't started. With
    draft_group_id (the slate picked in the app), that slate's contests come first; with only_slate, only that
    slate's contests are listed (and scored against each other) -- none when it has no upcoming contests."""
    # Graded before the filters, so a contest's grade doesn't change with the fee / entry / kind boxes ticked.
    rows = select(grade_contests(collapse_copies(
        await _with_payouts(upcoming((await _lobby())["contests"])), draft_group_id)), entries, fees, exclude, guaranteed, min_grade)
    if only_slate and draft_group_id is not None:
        rows = [r for r in rows if r["on_selected_slate"]]
    on_slate = sum(1 for r in rows if r["on_selected_slate"])
    return {
        "entry_groups": [{"id": gid, "label": label, "min": lo, "max": hi} for gid, label, lo, hi in ENTRY_GROUPS],
        "fee_groups": [{"id": gid, "label": label} for gid, label, _, _ in FEE_GROUPS],
        "kinds": CONTEST_KINDS,
        "default_weights": WEIGHTS,
        "max_weight": MAX_WEIGHT,
        "weights": normalize_weights(weights),
        "selected": {"entries": sorted(entries), "fees": sorted(fees), "excluded": sorted(exclude), "guaranteed": guaranteed,
                     "min_grade": min_grade, "sort": sort},
        "matching": len(rows),
        "selected_slate": ({"draft_group_id": draft_group_id, "matching": on_slate, "only": only_slate}
                           if draft_group_id is not None else None),
        "contests": prioritize((by_grade if sort == "grade" else list)(score_contests(rows, weights)))[:TOP_N],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
