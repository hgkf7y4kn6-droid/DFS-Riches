import logging
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import main, ownership_store
from app.cache import memoize_async


@pytest.fixture
def client(monkeypatch):
    return TestClient(main.app)


def _state(monkeypatch, state, statuses=("in_progress",)):
    async def fake():
        if isinstance(state, Exception):
            raise state
        return state

    async def games(season, week):
        return [{"status": st} for st in statuses]
    monkeypatch.setattr(main, "get_nfl_state", fake)
    monkeypatch.setattr(main.sleeper_client, "get_week_games", games)
    return main.current_season_week.__wrapped__   # bypass the 30-minute memo


@pytest.mark.parametrize("state,expected", [
    ({"season": "2026", "season_type": "regular", "display_week": 3, "week": 3}, (2026, 3)),
    ({"season": "2026", "season_type": "pre", "display_week": 0, "week": 0}, (2026, 1)),
    ({"season": "2025", "season_type": "post", "display_week": 20, "week": 20}, (2025, 18)),
    ({"season": "2025", "season_type": "off", "week": 0}, (2025, 18)),
])
def test_current_week_follows_sleeper_state(monkeypatch, state, expected):
    fn = _state(monkeypatch, state)
    assert asyncio.run(fn()) == expected


def test_current_week_moves_on_once_every_game_is_complete(monkeypatch):
    # Sleeper keeps display_week on the finished week until midweek.
    state = {"season": "2026", "season_type": "regular", "display_week": 5, "week": 6}
    assert asyncio.run(_state(monkeypatch, state, ("complete", "complete"))()) == (2026, 6)
    assert asyncio.run(_state(monkeypatch, state, ("complete", "pre_game"))()) == (2026, 5)


def test_current_week_falls_back_to_config_when_sleeper_fails(monkeypatch):
    fn = _state(monkeypatch, RuntimeError("down"))
    assert asyncio.run(fn()) == (main.DEFAULT_SEASON, main.DEFAULT_WEEK)


def test_web_app_serves_routes_files_and_shell(client, monkeypatch, tmp_path):
    (tmp_path / "_expo").mkdir()
    (tmp_path / "index.html").write_text("home")
    (tmp_path / "cash.html").write_text("cash")
    (tmp_path / "_expo" / "app.js").write_text("js")
    monkeypatch.setattr(main, "WEB_DIR", tmp_path)
    assert client.get("/").text == "home"
    assert client.get("/cash").text == "cash"
    r = client.get("/_expo/app.js")
    assert r.text == "js" and "immutable" in r.headers["cache-control"]
    assert client.get("/no/such/route").text == "home"            # client-side routes get the app shell
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "font.abc123.ttf").write_text("ttf")
    r = client.get("/assets/font.abc123.ttf")
    assert r.text == "ttf" and "immutable" in r.headers["cache-control"]
    assert client.get("/assets/gone.def456.ttf").status_code == 404  # never the shell under a hashed path
    assert client.get("/_expo/static/js/old.js").status_code == 404
    assert client.get("/cash").headers["cache-control"] == "no-cache"
    assert client.get("/../app/main.py").text == "home"           # never outside the build
    assert client.get("/api/nope").status_code == 404



def test_retired_pages_open_the_app_and_nothing_serves_without_a_web_build(client, monkeypatch, tmp_path):
    for old in ("/classic", "/classic/breakdown?season=2025&week=7", "/classic/dfs-model", "/breakdown", "/static/common.js"):
        r = client.get(old, follow_redirects=False)
        assert (r.status_code, r.headers.get("location")) in ((301, "/"), (404, None)), old
    assert client.get("/classic", follow_redirects=False).status_code == 301
    monkeypatch.setattr(main, "WEB_DIR", tmp_path)
    assert client.get("/", follow_redirects=False).status_code == 503


def test_api_rejects_out_of_range_weeks(client, monkeypatch):
    async def master(authorization):
        return "user_master"

    async def is_master(user_id):
        return True
    monkeypatch.setattr(main, "_user", master)
    monkeypatch.setattr(main.accounts, "is_master", is_master)
    assert client.get("/api/week?season=2026&week=0").status_code == 422
    assert client.get("/api/breakdown?season=1800&week=3").status_code == 422
    assert client.post("/api/ownership/source", json={"season": 2026, "week": 3, "slate_id": "../etc",
                                                      "source": "x", "text": "a, 1"}).status_code == 400


def test_memoize_is_bounded_and_expires():
    calls = []

    @memoize_async(ttl_seconds=60, max_entries=3)
    async def f(x):
        calls.append(x)
        return x * 2

    async def run():
        for x in (1, 2, 3, 4):
            await f(x)
        await f(4)           # cached
        await f(1)           # evicted (oldest) -> recomputed
    asyncio.run(run())
    assert calls == [1, 2, 3, 4, 1]


def test_ownership_version_changes_only_on_new_information(monkeypatch, tmp_path):
    monkeypatch.setattr(ownership_store, "OWN_DIR", tmp_path)
    monkeypatch.setattr(ownership_store, "LEARNING_PATH", tmp_path / "learning.json")
    players = [{"key": "josh allen", "name": "Josh Allen", "team": "BUF", "position": "QB", "roster_slot": ""}]
    v0 = ownership_store.data_version()
    ownership_store.append_history(2026, 3, "classic_sunday", {"timestamp": "t"}, {}, None)
    assert ownership_store.data_version() == v0          # history snapshots don't invalidate
    ownership_store.add_observations(2026, 3, "classic_sunday", "source", "gpp",
                                     [{"name": "Josh Allen", "pct": 12.0}], players, source="S")
    assert ownership_store.data_version() != v0


def test_slate_ownership_rejects_unknown_slates(client, monkeypatch):
    async def fake_list(season, week):
        return None, []
    monkeypatch.setattr(main.slates, "list_slates", fake_list)
    assert client.get("/api/slates/nope/ownership?season=2026&week=3").status_code == 404


def test_pages_on_the_render_address_move_to_the_site_domain(client):
    r = client.get("/sign-in?x=1", headers={"host": "dfs-riches.onrender.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://dfsriches.richesdigitalventures.com/sign-in?x=1"
    # The API and health check stay on any host; the site's own domain isn't redirected.
    assert client.get("/healthz", headers={"host": "dfs-riches.onrender.com"}).status_code == 200
    assert client.get("/api/nope", headers={"host": "dfs-riches.onrender.com"}, follow_redirects=False).status_code != 301
    assert client.get("/healthz", headers={"host": "dfsriches.richesdigitalventures.com"}, follow_redirects=False).status_code == 200
    r = client.get("/lineups", headers={"host": "api.richesdigitalventures.com"}, follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://dfsriches.richesdigitalventures.com/lineups"
    assert client.get("/api/nope", headers={"host": "api.richesdigitalventures.com"}, follow_redirects=False).status_code != 301


def test_best_contests_rejects_unknown_kinds(client):
    resp = client.get("/api/contests/best?exclude=Qualifier,Bogus")
    assert resp.status_code == 400 and "Bogus" in resp.json()["detail"]
    assert client.get("/api/contests/best?fees=1-5,cheap").status_code == 400
    assert client.get("/api/contests/best?weights=rake:11").status_code == 400
    assert client.get("/api/contests/best?weights=luck:3").status_code == 400


def test_actual_ownership_from_a_screen_recording(client, monkeypatch, tmp_path):
    async def master(authorization):
        return "user_master"

    async def players(season, week, slate_id):
        return [{"key": "Keenan Allen|TEN|WR", "name": "Keenan Allen", "team": "TEN", "position": "WR", "roster_slot": "",
                 "salary": 4300, "slate_type": "classic"},
                {"key": "Josh Allen|BUF|QB", "name": "Josh Allen", "team": "BUF", "position": "QB", "roster_slot": "",
                 "salary": 7500, "slate_type": "classic"}]
    read = {"frames": 12, "rows": [{"name": "K. Allen", "pct": 16.73, "salary": 4300, "points": 16.2, "game": "TEN 26 @ IND 20"},
                                   {"name": "T. Nobody", "pct": 2.0, "salary": None, "points": None, "game": None}]}
    monkeypatch.setattr(main, "_require_master", master)
    monkeypatch.setattr(main, "_resolver_players", players)
    monkeypatch.setattr(main.ownership_video, "available", lambda: True)
    monkeypatch.setattr(main.ownership_video, "read_video", lambda path: read)
    monkeypatch.setattr(main.ownership_persist, "save_upload", lambda *a: False)
    monkeypatch.setattr(main.ownership_learning, "relearn", lambda: {"slates_with_actuals": 1})
    monkeypatch.setattr(ownership_store, "OWN_DIR", tmp_path)
    url = "/api/ownership/actual/video?season=2026&week=6&slate_id=classic_sunday&contest=cash"
    r = client.post(url, content=b"\x00\x00\x00\x18ftypmp42 fake video bytes", headers={"Content-Type": "video/mp4"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["added"] == 1 and body["unmatched"] == ["T. Nobody"] and body["frames"] == 12
    assert body["players"][0] == {"name": "Keenan Allen", "team": "TEN", "position": "WR", "pct": 16.73, "salary": 4300,
                                  "points": 16.2, "salary_mismatch": False}
    obs = ownership_store.load(2026, 6, "classic_sunday")["observations"]
    assert obs[0]["kind"] == "actual" and obs[0]["contest"] == "cash" and obs[0]["fpts"] == 16.2 and obs[0]["salary"] == 4300
    assert client.post(url, content=b"", headers={"Content-Type": "video/mp4"}).status_code == 400
    assert client.post(url.replace("cash", "bogus"), content=b"x").status_code == 400


def test_an_upload_without_a_slate_goes_to_the_slate_its_data_matches(client, monkeypatch, tmp_path):
    async def master(authorization):
        return "user_master"
    roster = [{"key": "Keenan Allen|IND|WR", "name": "Keenan Allen", "team": "IND", "position": "WR", "roster_slot": "",
               "salary": 4300, "slate_type": "classic"}]

    async def detect(entries, season, week):
        assert (season, week) == (2026, 7) and entries[0]["fpts"] == 16.2
        return {"season": 2026, "week": 6, "slate_id": "classic_sunday", "label": "Main", "slate_type": "classic",
                "score": {"week_evidence": 1.0, "players": 1.0, "coverage": 0.9}}

    async def players_for(season, week, slate_id):
        assert (season, week, slate_id) == (2026, 6, "classic_sunday")
        return roster, {}
    monkeypatch.setattr(main, "_require_master", master)
    monkeypatch.setattr(main.ownership_slate, "for_names", detect)
    monkeypatch.setattr(main.ownership_slate, "players_for", players_for)
    monkeypatch.setattr(main.ownership_persist, "save_upload", lambda *a: False)
    monkeypatch.setattr(main.ownership_learning, "relearn", lambda: {"slates_with_actuals": 1})
    monkeypatch.setattr(ownership_store, "OWN_DIR", tmp_path)
    csv = "Rank,EntryId,EntryName,TimeRemaining,Points,Lineup,,Player,Roster Position,%Drafted,FPTS\n,,,,,,,Keenan Allen,WR,16.73%,16.2\n"
    r = client.post("/api/ownership/actual", json={"season": 2026, "week": 7, "slate_id": "auto", "contest": "cash", "text": csv})
    assert r.status_code == 200, r.text
    assert r.json()["slate"]["week"] == 6 and r.json()["added"] == 1
    assert ownership_store.load(2026, 6, "classic_sunday")["observations"][0]["pct"] == 16.73


def test_api_needs_a_signed_in_account(client, monkeypatch):
    monkeypatch.setenv("REQUIRE_SIGN_IN", "1")

    async def verify_claims(authorization):
        if authorization != "Bearer good":
            raise main.accounts.AuthError("sign in required")
        return {"sub": "user_1"}
    monkeypatch.setattr(main.accounts, "verify_claims", verify_claims)
    r = client.get("/api/slates/nope/ownership?season=2026&week=3")
    assert r.status_code == 401 and "Sign in" in r.json()["detail"]
    assert client.get("/api/nope", headers={"authorization": "Bearer bad"}).status_code == 401
    assert client.get("/api/nope", headers={"authorization": "Bearer good"}).status_code == 404   # through to routing
    assert client.options("/api/week", headers={"origin": f"https://{main.CANONICAL_HOST}", "access-control-request-method": "GET"}).status_code == 200   # preflights skip sign-in
    assert client.get("/healthz").status_code == 200                   # pages and health stay open
    assert client.get("/api/odds").status_code == 401                  # lines and prices need an account
    assert client.get("/api/odds?season=2026&week=7").status_code == 401


def test_pro_features_need_pro_once_gating_is_on(client, monkeypatch):
    monkeypatch.setenv("REQUIRE_SIGN_IN", "1")
    plans = {"Bearer free": "free", "Bearer pro": "pro"}

    async def verify_claims(authorization):
        return {"sub": "u", "plan": plans[authorization]}

    async def not_master(user_id):
        return False
    monkeypatch.setattr(main.accounts, "verify_claims", verify_claims)
    monkeypatch.setattr(main.accounts, "is_master", not_master)
    async def no_slates(season, week):          # hermetic: an unknown slate id 404s without calling Sleeper/DraftKings
        return None, []
    monkeypatch.setattr(main.slates, "list_slates", no_slates)
    url = "/api/slates/nope/ownership?season=2026&week=3"
    monkeypatch.delenv("PRO_GATING", raising=False)                                  # default: optimal lineups and props
    assert client.get(url, headers={"authorization": "Bearer free"}).status_code == 404
    optimal = "/api/slates/nope/optimal?season=2026&week=3"
    assert client.get(optimal, headers={"authorization": "Bearer free"}).status_code == 402
    assert client.post("/api/slates/classic/build", json={"season": 2026, "week": 3},
                       headers={"authorization": "Bearer free"}).status_code == 402      # "Build for me" makes them
    monkeypatch.setenv("PRO_GATING", "1")
    assert client.get(url, headers={"authorization": "Bearer free"}).status_code == 402
    assert client.get("/api/slates/nope/leverage?season=2026&week=3", headers={"authorization": "Bearer free"}).status_code == 402
    assert client.get("/api/slates/nope/leverage?season=2026&week=3", headers={"authorization": "Bearer pro"}).status_code == 404
    assert client.get(url, headers={"authorization": "Bearer pro"}).status_code == 404
    build = client.post("/api/slates/classic/build", json={"season": 2026, "week": 3, "locked": [101]},
                        headers={"authorization": "Bearer pro"})
    assert build.status_code == 400 and "at least 2 players" in build.json()["detail"]   # builds around 2+ picks


def test_props_are_left_out_of_the_model_for_free_accounts(client, monkeypatch):
    monkeypatch.setenv("REQUIRE_SIGN_IN", "1")
    monkeypatch.delenv("PRO_GATING", raising=False)
    plans = {"Bearer free": "free", "Bearer pro": "pro"}

    async def verify_claims(authorization):
        return {"sub": "u", "plan": plans[authorization]}

    async def not_master(user_id):
        return False

    async def model(*args):
        return json.dumps({"available": True, "table": [{"name": "A", "props": {"rec": {"median": 4.5}}}]}).encode()
    monkeypatch.setattr(main.accounts, "verify_claims", verify_claims)
    monkeypatch.setattr(main.accounts, "is_master", not_master)
    monkeypatch.setattr(main, "_dfs_model", model)
    url = "/api/dfs-model?season=2026&week=3&slate_id=props_test"
    assert "props" not in client.get(url, headers={"authorization": "Bearer free"}).json()["table"][0]
    assert client.get(url, headers={"authorization": "Bearer pro"}).json()["table"][0]["props"]["rec"]["median"] == 4.5


def test_deleting_the_account_removes_its_data(client, monkeypatch):
    deleted = []

    async def verify(authorization):
        return "user_9"

    async def delete_account(user_id):
        deleted.append(user_id)
        return {"deleted_data": True, "deleted_account": True}
    monkeypatch.setattr(main.accounts, "verify", verify)
    monkeypatch.setattr(main.accounts, "delete_account", delete_account)
    assert client.delete("/api/me", headers={"authorization": "Bearer x"}).json()["deleted_account"] is True
    assert deleted == ["user_9"]


def test_responses_carry_basic_security_headers(client):
    r = client.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_upstream_failures_do_not_leak_exception_text():
    err = main._upstream_failure("Could not load week", RuntimeError("https://secret.internal/path?key=abc"))
    assert err.status_code == 502 and "secret" not in err.detail and err.detail.startswith("Could not load week")


def test_more_security_headers_and_report_only_csp(client):
    page = client.get("/", headers={"x-forwarded-proto": "https"})
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["strict-transport-security"].startswith("max-age=")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy-report-only"]
    assert "permissions-policy" in page.headers
    assert "strict-transport-security" not in client.get("/healthz").headers        # plain http: no HSTS
    assert "content-security-policy-report-only" not in client.get("/api/nope").headers


def test_cors_is_an_allowlist(client):
    def preflight(origin):
        return client.options("/api/week", headers={"origin": origin, "access-control-request-method": "GET"})
    assert preflight(f"https://{main.CANONICAL_HOST}").headers["access-control-allow-origin"] == f"https://{main.CANONICAL_HOST}"
    assert preflight("https://dfs-riches.onrender.com").headers["access-control-allow-origin"] == "https://dfs-riches.onrender.com"
    assert "access-control-allow-origin" not in preflight("https://evil.example").headers
    assert "access-control-allow-origin" not in preflight("https://someone-else.onrender.com").headers


def test_sign_in_failures_do_not_leak_the_reason(client, monkeypatch, caplog):
    monkeypatch.setenv("REQUIRE_SIGN_IN", "1")
    monkeypatch.setattr(logging.getLogger("dfsriches"), "propagate", True)     # app.metrics detaches it from the root logger

    async def verify_claims(authorization):
        raise main.accounts.AuthError("invalid session: Signature verification failed")
    monkeypatch.setattr(main.accounts, "verify_claims", verify_claims)
    with caplog.at_level("WARNING", logger="dfsriches.security"):
        r = client.get("/api/week", headers={"authorization": "Bearer x"})
    assert r.status_code == 401 and "Signature" not in r.text
    assert "auth_failed" in caplog.text and "Signature verification failed" in caplog.text   # kept for the log


def test_healthz_reveals_no_configuration(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_odds_trigger_needs_the_secret_when_one_is_set(client, monkeypatch):
    monkeypatch.setenv("REQUIRE_SIGN_IN", "1")
    monkeypatch.setenv("ODDS_TRIGGER_SECRET", "abc")
    assert client.get("/api/odds?summary=1").status_code == 401
    assert client.get("/api/odds?summary=1", headers={"x-odds-secret": "nope"}).status_code == 401
    monkeypatch.delenv("ODDS_TRIGGER_SECRET")
    monkeypatch.delenv("RENDER", raising=False)
    assert client.get("/api/odds?summary=1").status_code != 401                  # unset, local machine: open
    monkeypatch.setenv("RENDER", "true")
    assert client.get("/api/odds?summary=1").status_code == 401                  # unset on Render: closed


def test_video_upload_rejects_non_media(client, monkeypatch):
    async def master(authorization):
        return "u"
    monkeypatch.setattr(main, "_require_master", master)
    monkeypatch.setattr(main.ownership_video, "available", lambda: True)
    monkeypatch.setenv("REQUIRE_SIGN_IN", "0")
    r = client.post("/api/ownership/actual/video?season=2026&week=3", content=b"#!/bin/sh\necho hi\n" * 10)
    assert r.status_code == 400 and "isn't a video" in r.json()["detail"]
    assert main.ownership_video.looks_like_media(b"\x00\x00\x00\x18ftypmp42")
    assert main.ownership_video.looks_like_media(b"\x89PNG\r\n\x1a\n....")
    assert not main.ownership_video.looks_like_media(b"MZ\x90\x00")


def test_slate_leverage_rejects_unknown_slates(client, monkeypatch):
    async def fake_list(season, week):
        return None, []
    monkeypatch.setattr(main.slates, "list_slates", fake_list)
    assert client.get("/api/slates/nope/leverage?season=2026&week=3").status_code == 404


def test_showdown_slate_leverage_is_keyed_by_the_slates_own_captain_and_flex_ids(client, monkeypatch):
    from types import SimpleNamespace
    sd = SimpleNamespace(slate_id="showdown_sun_night", slate_type="showdown", available=True)
    main_slate = SimpleNamespace(slate_id="classic_sunday", slate_type="classic", available=True)

    async def fake_list(season, week):
        return None, [main_slate, sd]

    async def fake_model(*a, **k):
        return b"{}"

    async def fake_efficiency(season, week):
        return None, None

    def player(pid, slot, salary, proj, ceil):
        return SimpleNamespace(dk_draftable_id=pid, name="Star", team="SF", opponent="MIN", position="WR", salary=salary,
                               roster_slot=slot, proj_points=proj, ceiling=ceil)

    async def fake_players(season, week, slate_id):
        assert slate_id == "showdown_sun_night"
        return SimpleNamespace(players=[player(1, "CPT", 15000, 30.0, 48.0), player(2, "FLEX", 10000, 20.0, 32.0)])
    monkeypatch.setattr(main.slates, "list_slates", fake_list)
    monkeypatch.setattr(main.slates, "get_slate_players", fake_players)
    monkeypatch.setattr(main, "_dfs_model", fake_model)
    monkeypatch.setattr(main, "_efficiency", fake_efficiency)
    monkeypatch.setitem(main.dfs_model._STATE, (2026, 3, "classic_sunday", "gpp"),
                        {"showdown_ids": {1: {"own": 40.0, "actual": None}, 2: {"own": 80.0, "actual": None}}})
    r = client.get("/api/slates/showdown_sun_night/leverage?season=2026&week=3")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["available"] and body["slate_id"] == "showdown_sun_night" and body["slate_type"] == "showdown"
    assert set(body["players"]) == {"1", "2"}                      # Captain id and Flex id, each its own entry
    assert body["players"]["1"]["slot"] == "CPT" and body["players"]["2"]["slot"] == "FLEX"
    assert body["players"]["1"]["leverage_detail"]["own"] == 40.0 and body["players"]["2"]["leverage_detail"]["own"] == 80.0
