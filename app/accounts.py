"""User accounts: Clerk sign-in and saved data that follows the user between
devices.

Auth      The app sends Clerk's session token (a short-lived RS256 JWT) as
          `Authorization: Bearer <token>`. It's verified against the Clerk
          instance's public JWKS, found from the publishable key, so the
          server needs no secret to know who is calling.

Storage   Each user's saved data is a few JSON documents ("keys"):
            saved_lineups  builder lineups saved per season:week:slate
            submissions    logged contest entries (balance card, P/L)
            pool_tags      Prioritize / Neutral / Fade calls per pool
            settings       small preferences (matchup-rank mode, ...)
          Primary store: Neon Postgres (DATABASE_URL), one row per user and
          key, with no size worries. Clerk user metadata (CLERK_SECRET_KEY)
          always gets a compact profile (what's stored, counts, last sync)
          and, when no database is configured, holds the data itself --
          trimmed to Clerk's ~8 KB metadata limit.

Master    Accounts whose verified email is in MASTER_EMAILS, whose id is in
          MASTER_USER_IDS, or with Clerk public metadata {"role": "master"},
          keep everything forever. Other accounts keep
          saved lineups and pool tags for the last RETAIN_WEEKS weeks (contest
          entries are always kept), which keeps the free database small.

Writes are last-write-wins per key by the client's `updated_at`.
"""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timezone
from typing import Any

import httpx
import jwt

from app.config import DEFAULT_CLERK_PUBLISHABLE_KEY

KEYS = ("saved_lineups", "submissions", "pool_tags", "settings", "prefs")
MAX_BYTES = 512 * 1024              # per key, for regular accounts
MASTER_MAX_BYTES = 8 * 1024 * 1024
RETAIN_WEEKS = 6
METADATA_BUDGET = 7000              # bytes of Clerk private metadata we allow ourselves
CLERK_API = "https://api.clerk.com/v1"
USER_CACHE_SECONDS = 120
JWKS_MIN_REFRESH_SECONDS = 60


class AuthError(Exception):
    pass


# ----------------------------------------------------------------- config
def production_mode() -> bool:
    return bool(_secret() or _database_url())


def config_warnings() -> list[str]:
    """Settings a production server should have, for the startup log. REQUIRE_LIVE_CLERK=1 turns the
    development-key warning into a refusal (every sign-in fails until a live publishable key is set)."""
    out = []
    if production_mode():
        if publishable_key().startswith("pk_test_"):
            out.append("Clerk publishable key is a development (pk_test_) key: set CLERK_PUBLISHABLE_KEY to the live one")
        if not authorized_parties():
            out.append("CLERK_AUTHORIZED_PARTIES is unset: sessions from any origin of this Clerk instance are accepted")
    return out


def publishable_key() -> str:
    return os.environ.get("CLERK_PUBLISHABLE_KEY") or DEFAULT_CLERK_PUBLISHABLE_KEY


def frontend_api(pk: str | None = None) -> str:
    """The Clerk instance host encoded in a publishable key
    ("pk_test_" + base64("related-cougar-2190.clerk.accounts.dev$"))."""
    pk = pk or publishable_key()
    encoded = pk.split("_", 2)[-1]
    host = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    return host.rstrip("$")


def _secret() -> str | None:
    return os.environ.get("CLERK_SECRET_KEY") or None


def _database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def config_status() -> dict:
    """Which account settings this server's environment provides (Render's
    Environment tab in production): booleans only, never the values."""
    return {
        "clerk_secret_key": _secret() is not None,
        "database_url": _database_url() is not None,
        "master_emails": bool(os.environ.get("MASTER_EMAILS", "").strip()),
        "authorized_parties": sorted(authorized_parties()),
        "clerk_instance": frontend_api(),
        "storage": storage_mode(),
    }


def storage_mode() -> str:
    if _database_url():
        return "neon"
    return "clerk" if _secret() else "none"


# ------------------------------------------------------------------- auth
_JWKS: dict[str, Any] = {"at": 0.0, "keys": {}}


async def _signing_key(kid: str):
    # Refresh hourly, or for a key id we haven't seen (Clerk rotated keys) --
    # but at most once a minute, so forged tokens can't make us hammer Clerk.
    age = time.time() - _JWKS["at"]
    if age > 3600 or (kid not in _JWKS["keys"] and age > JWKS_MIN_REFRESH_SECONDS):
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"https://{frontend_api()}/.well-known/jwks.json")
            resp.raise_for_status()
        _JWKS["keys"] = {k["kid"]: jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(k)) for k in resp.json()["keys"]}
        _JWKS["at"] = time.time()
    key = _JWKS["keys"].get(kid)
    if key is None:
        raise AuthError("unknown signing key")
    return key


async def verify(authorization: str | None) -> str:
    """The Clerk user id behind `Authorization: Bearer <session token>`."""
    return (await verify_claims(authorization))["sub"]


async def verify_claims(authorization: str | None) -> dict:
    """The verified claims of `Authorization: Bearer <session token>` (sub, and a "plan" claim when the
    Clerk session token is customized to carry one)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError("sign in required")
    token = authorization.split(" ", 1)[1].strip()
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        claims = jwt.decode(token, await _signing_key(kid), algorithms=["RS256"], leeway=30,
                            options={"verify_aud": False, "require": ["exp", "sub"]})
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError(f"invalid session: {exc}") from exc
    if os.environ.get("REQUIRE_LIVE_CLERK") == "1" and publishable_key().startswith("pk_test_"):
        raise AuthError("server is using a development Clerk key")
    if claims.get("iss") and frontend_api() not in claims["iss"]:
        raise AuthError("session from another Clerk instance")
    allowed = authorized_parties()
    if allowed and claims.get("azp") and claims["azp"].rstrip("/") not in allowed:
        raise AuthError("session issued for another site")
    return claims


def authorized_parties() -> set[str]:
    """Origins (e.g. https://dfsriches.com) whose Clerk sessions this server
    accepts, from CLERK_AUTHORIZED_PARTIES -- Clerk's production guard against
    tokens minted on other sites. Unset: any origin of this Clerk instance.
    Native app sessions carry no origin (azp) and are always accepted."""
    return {o.strip().rstrip("/") for o in os.environ.get("CLERK_AUTHORIZED_PARTIES", "").split(",") if o.strip()}


# ------------------------------------------------------------- clerk API
async def _clerk(method: str, path: str, body: dict | None = None) -> dict | None:
    secret = _secret()
    if not secret:
        return None
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.request(method, f"{CLERK_API}{path}", json=body,
                                    headers={"Authorization": f"Bearer {secret}"})
        resp.raise_for_status()
        return resp.json()


_USERS: dict[str, tuple[float, dict]] = {}


async def clerk_user(user_id: str) -> dict:
    hit = _USERS.get(user_id)
    if hit and time.time() - hit[0] < USER_CACHE_SECONDS:
        return hit[1]
    user = await _clerk("GET", f"/users/{user_id}") or {}
    _USERS[user_id] = (time.time(), user)
    return user


async def is_master(user_id: str) -> bool:
    ids = {u.strip() for u in os.environ.get("MASTER_USER_IDS", "").split(",") if u.strip()}
    if user_id in ids:
        return True
    try:
        user = await clerk_user(user_id)
    except Exception:
        return False
    if (user.get("public_metadata") or {}).get("role") == "master":
        return True
    emails = {e.strip().lower() for e in os.environ.get("MASTER_EMAILS", "").split(",") if e.strip()}
    verified = {(e.get("email_address") or "").lower() for e in user.get("email_addresses") or []
                if (e.get("verification") or {}).get("status") == "verified"}
    return bool(emails & verified)


# ------------------------------------------------------------------ plans
# Tiers, lowest first: Pro, then Hall of Fame (everything in Pro plus the features below), then Admin (masters).
PLANS = ("free", "pro", "hof", "admin")
RANK = {plan: i for i, plan in enumerate(PLANS)}
PLAN_LABEL = {"free": "Free", "pro": "Pro", "hof": "Hall of Fame", "admin": "Admin"}
# The plan a feature needs when it's locked. Pro features are everything not listed; these came after Pro was set and are
# Hall of Fame only: uploading FanDuel slates and ownership, and entering player news.
FEATURE_TIER = {"fanduel": "hof", "news": "hof", "uploads": "hof"}
# Pro features. Free: projections, slates, the builder, one saved lineup.
PRO_FEATURES = ("optimal", "ownership", "leverage", "multiple_lineups", "big_picture", "alerts", "props", "fanduel", "news", "uploads")
# Locked for free accounts now: the projected optimal lineups (and "Build for me", which makes them), and
# player props (prop medians and ladder chances, app.prop_pricer), and the FanDuel view (app.fd_scoring), and
# entering player news (app.news_overrides), and uploading expected ownership (app.ownership_store).
DEFAULT_GATED = ("optimal", "props", "fanduel", "news", "uploads")


def gated_features() -> tuple[str, ...]:
    """The Pro features locked for free accounts: PRO_GATING=1 (or "all") locks every one, 0 (or "none")
    none, a comma list ("optimal,ownership") those; unset, DEFAULT_GATED."""
    raw = os.environ.get("PRO_GATING")
    if raw is None:
        return DEFAULT_GATED
    raw = raw.strip().lower()
    if raw in ("1", "all", "true"):
        return PRO_FEATURES
    if raw in ("", "0", "none", "false"):
        return ()
    return tuple(f for f in (x.strip() for x in raw.split(",")) if f in PRO_FEATURES)


def pro_gating() -> bool:
    return bool(gated_features())


# Promotion: every account that joined before PROMO_PRO_JOINED_BEFORE (end of 2026, Eastern) is Pro until
# PROMO_PRO_UNTIL (through January 2027, Eastern) unless it already has a better plan. Worked out per request from
# the Clerk account's created_at, so nothing is written to the account and it simply stops applying.
PROMO_PRO_JOINED_BEFORE = os.environ.get("PROMO_PRO_JOINED_BEFORE", "2027-01-01T05:00:00+00:00")
PROMO_PRO_UNTIL = os.environ.get("PROMO_PRO_UNTIL", "2027-02-01T05:00:00+00:00")


def promo_pro_open(now: datetime | None = None) -> bool:
    return (now or datetime.now(timezone.utc)) < datetime.fromisoformat(PROMO_PRO_UNTIL)


async def _base_plan(user_id: str, claims: dict | None) -> str:
    claimed = (claims or {}).get("plan")
    if claimed in PLANS:
        return claimed
    try:
        user = await clerk_user(user_id)
    except Exception:
        return "free"
    value = (user.get("public_metadata") or {}).get("plan")
    return value if value in ("free", "pro", "hof") else "free"


async def plan_info(user_id: str, claims: dict | None = None) -> tuple[str, str | None]:
    """(plan, promo_until): free / pro / hof / admin, and when a promotional Pro ends (None when the plan is the
    account's own). Masters are admin; otherwise the session token's "plan" claim (Clerk session token
    customization: {"plan": "{{user.public_metadata.plan}}"}) and, without one, the account's public_metadata.plan
    (looked up and cached), else free; a free account that joined before PROMO_PRO_JOINED_BEFORE is Pro until
    PROMO_PRO_UNTIL."""
    if await is_master(user_id):
        return "admin", None
    base = await _base_plan(user_id, claims)
    if RANK[base] >= RANK["pro"] or not promo_pro_open():
        return base, None
    try:
        created_ms = (await clerk_user(user_id)).get("created_at") or 0
    except Exception:
        return base, None
    if created_ms and created_ms < datetime.fromisoformat(PROMO_PRO_JOINED_BEFORE).timestamp() * 1000:
        return "pro", PROMO_PRO_UNTIL
    return base, None


async def plan(user_id: str, claims: dict | None = None) -> str:
    return (await plan_info(user_id, claims))[0]


# The Foundry league tracker is for Pro and Hall of Fame members (and Admin), whatever PRO_GATING says.
FOUNDRY_MIN_PLAN = "pro"


def required_plan(feature: str) -> str:
    return FEATURE_TIER.get(feature, "pro")


def entitled(plan_name: str, feature: str) -> bool:
    return feature not in gated_features() or RANK.get(plan_name, 0) >= RANK[required_plan(feature)]


# Accounts created before this get Pro (the founding accounts); masters stay Admin either way.
FOUNDING_PRO_BEFORE = os.environ.get("FOUNDING_PRO_BEFORE", "2026-10-21T21:00:00+00:00")


async def grant_founding_pro() -> dict:
    """Sets public_metadata.plan = "pro" on every Clerk account created before FOUNDING_PRO_BEFORE that
    has no plan yet. Idempotent (accounts with a plan are skipped), so it runs at each server start.
    Clerk deep-merges metadata, so a master's role stays (and is_master keeps them Admin)."""
    if not _secret():
        return {"skipped": "no CLERK_SECRET_KEY"}
    cutoff_ms = datetime.fromisoformat(FOUNDING_PRO_BEFORE).timestamp() * 1000
    users: list[dict] = []
    while True:                                   # oldest first, a page at a time, so accounts past the first 100 are not missed
        page = await _clerk("GET", f"/users?limit=100&offset={len(users)}&order_by=created_at") or []
        users += page
        if len(page) < 100:
            break
    granted, already = [], 0
    for u in users:
        if (u.get("created_at") or 0) >= cutoff_ms:
            continue
        if (u.get("public_metadata") or {}).get("plan") in ("pro", "free", "hof"):
            already += 1
            continue
        await _clerk("PATCH", f"/users/{u['id']}/metadata", {"public_metadata": {"plan": "pro"}})
        _USERS.pop(u["id"], None)
        granted.append(u["id"])
    return {"granted": len(granted), "already_had_a_plan": already, "accounts_checked": len(users)}


# Every account that exists when Hall of Fame launches is a Hall of Fame member; later sign-ups start Free (or Pro).
HALL_OF_FAME_BEFORE = os.environ.get("HALL_OF_FAME_BEFORE", "2026-12-07T00:00:00+00:00")


async def grant_hall_of_fame() -> dict:
    """Sets public_metadata.plan = "hof" on every Clerk account created before HALL_OF_FAME_BEFORE, once each: the account
    is marked (hof_granted) so a plan someone later sets by hand is never overwritten at the next start. Masters stay
    Admin whatever their plan says."""
    if not _secret():
        return {"skipped": "no CLERK_SECRET_KEY"}
    cutoff_ms = datetime.fromisoformat(HALL_OF_FAME_BEFORE).timestamp() * 1000
    users: list[dict] = []
    while True:
        page = await _clerk("GET", f"/users?limit=100&offset={len(users)}&order_by=created_at") or []
        users += page
        if len(page) < 100:
            break
    granted, already = 0, 0
    for u in users:
        meta = u.get("public_metadata") or {}
        if (u.get("created_at") or 0) >= cutoff_ms:
            continue
        if meta.get("hof_granted"):
            already += 1
            continue
        await _clerk("PATCH", f"/users/{u['id']}/metadata", {"public_metadata": {"plan": "hof", "hof_granted": True}})
        _USERS.pop(u["id"], None)
        granted += 1
    return {"granted": granted, "already_granted": already, "accounts_checked": len(users)}


# ----------------------------------------------------------- retention
def _week_of(key: str) -> tuple[int, int] | None:
    """(season, week) from a "season:week:..." pool/slate key."""
    parts = key.split(":")
    try:
        return int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return None


def prune(key: str, value: Any, master: bool) -> Any:
    """Regular accounts keep the last RETAIN_WEEKS weeks of saved lineups and
    pool tags; masters keep everything; contest entries are never pruned."""
    if master or key not in ("saved_lineups", "pool_tags") or not isinstance(value, dict):
        return value
    weeks = sorted({w for k in value if (w := _week_of(k))})
    keep = set(weeks[-RETAIN_WEEKS:])
    return {k: v for k, v in value.items() if _week_of(k) in keep or _week_of(k) is None}


def validate(key: str, value: Any, master: bool) -> None:
    if key not in KEYS:
        raise ValueError(f"unknown key {key!r}")
    size = len(json.dumps(value, separators=(",", ":")))
    if size > (MASTER_MAX_BYTES if master else MAX_BYTES):
        raise ValueError(f"{key} is too large ({size // 1024} KB)")


# ------------------------------------------------------------------ store
SCHEMA = """
create table if not exists user_data (
    user_id    text        not null,
    key        text        not null,
    value      jsonb       not null,
    updated_at timestamptz not null,
    primary key (user_id, key)
)
"""
_SCHEMA_READY = {"done": False}


async def _connect():
    import psycopg

    conn = await psycopg.AsyncConnection.connect(_database_url(), autocommit=True, connect_timeout=15)
    if not _SCHEMA_READY["done"]:
        await conn.execute(SCHEMA)
        _SCHEMA_READY["done"] = True
    return conn


async def _db_load(user_id: str) -> dict[str, dict]:
    conn = await _connect()
    async with conn:
        cur = await conn.execute("select key, value, updated_at from user_data where user_id = %s", (user_id,))
        rows = await cur.fetchall()
    return {k: {"value": v, "updated_at": ts.isoformat()} for k, v, ts in rows}


async def _db_save(user_id: str, key: str, value: Any, updated_at: datetime) -> dict:
    from psycopg.types.json import Jsonb

    conn = await _connect()
    async with conn:
        cur = await conn.execute(
            """insert into user_data (user_id, key, value, updated_at) values (%s, %s, %s, %s)
               on conflict (user_id, key) do update set value = excluded.value, updated_at = excluded.updated_at
               where user_data.updated_at <= excluded.updated_at
               returning value, updated_at""",
            (user_id, key, Jsonb(value), updated_at))
        row = await cur.fetchone()
        if row is None:     # a newer copy is already stored: return it
            cur = await conn.execute("select value, updated_at from user_data where user_id = %s and key = %s",
                                     (user_id, key))
            row = await cur.fetchone()
    return {"value": row[0], "updated_at": row[1].isoformat()}


def _compact(key: str, value: Any) -> Any:
    """What fits in Clerk metadata when it's the only store: the latest week
    of lineups and pool tags, the 40 newest contest entries."""
    if key in ("saved_lineups", "pool_tags") and isinstance(value, dict):
        weeks = sorted({w for k in value if (w := _week_of(k))})
        return {k: v for k, v in value.items() if weeks and _week_of(k) == weeks[-1]}
    if key == "submissions" and isinstance(value, list):
        return value[:40]
    return value


async def _meta_load(user_id: str) -> dict[str, dict]:
    user = await clerk_user(user_id)
    return ((user.get("private_metadata") or {}).get("dfsriches") or {}).get("data") or {}


async def _meta_write(user_id: str, data: dict | None, profile: dict) -> None:
    body = {"dfsriches": {"profile": profile, **({"data": data} if data is not None else {})}}
    await _clerk("PATCH", f"/users/{user_id}/metadata", {"private_metadata": body})
    _USERS.pop(user_id, None)


def _profile(docs: dict[str, dict], master: bool) -> dict:
    def count(d):
        v = d.get("value")
        return len(v) if isinstance(v, (list, dict)) else 1
    return {"storage": storage_mode(), "master": master, "synced_at": datetime.now(timezone.utc).isoformat(),
            "counts": {k: count(d) for k, d in docs.items()},
            "settings": (docs.get("settings") or {}).get("value")}


# -------------------------------------------------------------------- api
async def load(user_id: str, claims: dict | None = None) -> dict:
    master = await is_master(user_id)
    plan_name, plan_until = await plan_info(user_id, claims)
    mode = storage_mode()
    docs = await _db_load(user_id) if mode == "neon" else await _meta_load(user_id) if mode == "clerk" else {}
    return {"user_id": user_id, "master": master, "storage": mode, "data": docs,
            "plan": plan_name, "plan_until": plan_until, "pro_gating": pro_gating(), "pro_features": list(gated_features()),
            "feature_tiers": {f: required_plan(f) for f in gated_features()}}


async def delete_account(user_id: str) -> dict:
    """Deletes everything stored for the user: their synced documents (Neon rows and the Clerk metadata
    copy) and, when the server has CLERK_SECRET_KEY, the Clerk account itself (otherwise the app deletes
    it through Clerk's own user.delete())."""
    out = {"deleted_data": False, "deleted_account": False}
    if storage_mode() == "neon":
        conn = await _connect()
        async with conn:
            await conn.execute("delete from user_data where user_id = %s", (user_id,))
        out["deleted_data"] = True
    if _secret():
        try:
            await _clerk("DELETE", f"/users/{user_id}")
            out["deleted_account"] = True
            out["deleted_data"] = True          # the metadata copy goes with the account
        except Exception:
            await _meta_write(user_id, {}, {})
            out["deleted_data"] = True
    _USERS.pop(user_id, None)
    return out


async def save(user_id: str, key: str, value: Any, updated_at: str | None) -> dict:
    master = await is_master(user_id)
    validate(key, value, master)
    value = prune(key, value, master)
    ts = datetime.fromisoformat(updated_at.replace("Z", "+00:00")) if updated_at else datetime.now(timezone.utc)
    mode = storage_mode()
    if mode == "neon":
        stored = await _db_save(user_id, key, value, ts)
        try:   # compact profile on the Clerk account (best effort)
            docs = await _db_load(user_id)
            await _meta_write(user_id, None, _profile(docs, master))
        except Exception:
            pass
        return stored
    if mode == "clerk":
        docs = await _meta_load(user_id)
        current = docs.get(key)
        if current and current["updated_at"] > ts.isoformat():
            return current
        docs[key] = {"value": _compact(key, value), "updated_at": ts.isoformat()}
        while len(json.dumps(docs)) > METADATA_BUDGET and docs.get("submissions", {}).get("value"):
            docs["submissions"]["value"] = docs["submissions"]["value"][:-5]
        await _meta_write(user_id, docs, _profile(docs, master))
        return docs[key]
    raise RuntimeError("account storage isn't configured (set DATABASE_URL or CLERK_SECRET_KEY)")
