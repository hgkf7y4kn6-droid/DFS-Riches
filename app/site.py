"""Which DFS site a request is for: DraftKings (the default) or FanDuel.

A FanDuel slate is one a Pro user uploaded from FanDuel's player-list CSV (app.fd_client / app.fd_store); its slate id
starts with "fd_". The rules that differ -- the salary cap and how many players one team may supply -- are read from the
current request's site, set where the request names a slate (the API middleware, or `use`).
"""
from __future__ import annotations

import contextlib
import contextvars

DK, FD = "dk", "fd"
FD_PREFIX = "fd_"
CAPS = {DK: 50_000, FD: 60_000}
MAX_PER_TEAM = {DK: None, FD: 4}             # FanDuel: at most four players from one team
NAMES = {DK: "DraftKings", FD: "FanDuel"}

_current: contextvars.ContextVar[str] = contextvars.ContextVar("dfsriches_site", default=DK)


def of_slate(slate_id: str | None) -> str:
    return FD if slate_id and str(slate_id).startswith(FD_PREFIX) else DK


def current() -> str:
    return _current.get()


def cap() -> int:
    return CAPS[_current.get()]


def max_per_team() -> int | None:
    return MAX_PER_TEAM[_current.get()]


def set_for_slate(slate_id: str | None) -> None:
    """Make the rest of this request use the slate's site (each request has its own context)."""
    _current.set(of_slate(slate_id))


@contextlib.contextmanager
def use(site: str):
    token = _current.set(site)
    try:
        yield
    finally:
        _current.reset(token)
