"""One shared TLS context for every httpx client.

Each `httpx.AsyncClient()` builds its own SSL context, which loads the whole CA bundle from disk and blocks the
event loop for tens of milliseconds -- several times that on the small Render instance -- and a cold page load
makes dozens of clients. httpx documents sharing a context as the fix; the app creates its clients in many places,
so the default-settings context is cached once here instead. Importing this module is what installs it.
"""
from __future__ import annotations

import functools

try:
    from httpx._transports import default as _default

    _original = _default.create_ssl_context

    @functools.lru_cache(maxsize=8)
    def _cached(verify, cert, trust_env):
        return _original(verify=verify, cert=cert, trust_env=trust_env)

    def _create_ssl_context(verify=True, cert=None, trust_env=True):
        try:
            return _cached(verify, cert, trust_env)
        except TypeError:                      # an unhashable argument (e.g. a custom context): no caching
            return _original(verify=verify, cert=cert, trust_env=trust_env)

    _default.create_ssl_context = _create_ssl_context
except Exception:                                # a different httpx layout: keep its default behaviour
    pass
