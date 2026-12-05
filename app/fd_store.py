"""Uploaded FanDuel slates (app.fd_client), kept across redeploys.

One row per (season, week, slate id): the parsed player rows, who uploaded them and when. Postgres (DATABASE_URL, the
account-sync database) when there is one; otherwise the disk cache. A slate id is "fd_" + a slug of its label, so
uploading the same label again replaces that slate's salaries and injury tags -- ownership data kept against the slate id
(app.ownership_store) stays with it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timezone

from app.config import CACHE_DIR
from app.site import FD_PREFIX

log = logging.getLogger(__name__)

SCHEMA = """
create table if not exists fd_slates (
    season      int         not null,
    week        int         not null,
    slate_id    text        not null,
    label       text        not null,
    uploaded_by text,
    uploaded_at timestamptz not null,
    games       jsonb       not null,
    rows        jsonb       not null,
    primary key (season, week, slate_id)
);
"""
DISK = CACHE_DIR / "fd_slates.json"
READ_TTL = 15
MAX_LABEL = 40

_writes = 0
_read: dict[tuple[int, int], tuple[float, list[dict]]] = {}


def data_version() -> tuple[int]:
    return (_writes,)


def slate_id_for(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")[:24] or "main"
    return FD_PREFIX + slug


def _url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def _connect():
    import psycopg
    conn = psycopg.connect(_url(), autocommit=True, connect_timeout=10)
    conn.execute(SCHEMA)
    return conn


def _disk() -> list[dict]:
    try:
        return json.loads(DISK.read_text())
    except (OSError, ValueError):
        return []


def _load(season: int, week: int) -> list[dict]:
    if _url():
        try:
            with _connect() as conn:
                found = conn.execute("select slate_id, label, uploaded_by, uploaded_at, games, rows from fd_slates "
                                     "where season = %s and week = %s order by uploaded_at", (season, week)).fetchall()
            return [{"season": season, "week": week, "slate_id": r[0], "label": r[1], "uploaded_by": r[2],
                     "uploaded_at": r[3].isoformat(timespec="seconds"), "games": r[4], "rows": r[5]} for r in found]
        except Exception as exc:
            log.warning("fd_store: database read failed: %s", exc)
    return [e for e in _disk() if e["season"] == season and e["week"] == week]


async def slates(season: int, week: int) -> list[dict]:
    hit = _read.get((season, week))
    if hit and time.time() - hit[0] < READ_TTL:
        return hit[1]
    rows = await asyncio.to_thread(_load, season, week)
    _read[(season, week)] = (time.time(), rows)
    return rows


async def get(season: int, week: int, slate_id: str) -> dict | None:
    return next((s for s in await slates(season, week) if s["slate_id"] == slate_id), None)


async def save(season: int, week: int, label: str, games: list, rows: list[dict], by: str | None) -> dict:
    global _writes
    label = (label or "").strip()[:MAX_LABEL] or "Main"
    entry = {"season": season, "week": week, "slate_id": slate_id_for(label), "label": label, "uploaded_by": by,
             "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "games": [list(g) for g in games], "rows": rows}

    def write() -> bool:
        if _url():
            try:
                from psycopg.types.json import Jsonb
                with _connect() as conn:
                    conn.execute(
                        "insert into fd_slates (season, week, slate_id, label, uploaded_by, uploaded_at, games, rows) "
                        "values (%s, %s, %s, %s, %s, %s, %s, %s) on conflict (season, week, slate_id) do update set "
                        "label = excluded.label, uploaded_by = excluded.uploaded_by, uploaded_at = excluded.uploaded_at, "
                        "games = excluded.games, rows = excluded.rows",
                        (season, week, entry["slate_id"], label, by, entry["uploaded_at"], Jsonb(entry["games"]), Jsonb(rows)))
                return True
            except Exception as exc:
                log.warning("fd_store: database write failed, kept on disk: %s", exc)
        kept = [e for e in _disk() if not (e["season"] == season and e["week"] == week and e["slate_id"] == entry["slate_id"])]
        DISK.parent.mkdir(parents=True, exist_ok=True)
        DISK.write_text(json.dumps(kept + [entry]))
        return False

    entry["persisted"] = await asyncio.to_thread(write)
    _writes += 1
    _read.pop((season, week), None)
    return entry
