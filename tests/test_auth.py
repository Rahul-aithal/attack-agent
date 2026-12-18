"""Researcher login: password hashing, cookie sessions, roles and endpoint gating."""

import pytest
from fastapi.testclient import TestClient

from attack_agent.config import get_settings
from attack_agent.engine.llm import Route, Router
from attack_agent.storage import auth
from tests.fakes import FakeProvider


# ---------------------------------------------------------------- hashing
def test_password_hash_roundtrip_and_salting():
    h1 = auth.hash_password("correct horse")
    h2 = auth.hash_password("correct horse")
    assert h1 != h2 and h1.startswith("scrypt$")  # random salt per hash
    assert auth.verify_password("correct horse", h1)
    assert not auth.verify_password("Correct Horse", h1)
    assert not auth.verify_password("x", "not-a-hash")


# ---------------------------------------------------------------- store
@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("ATTACK_AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/auth.db")
    monkeypatch.setenv("ATTACK_AGENT_OUTPUT_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


def test_authenticate_and_sessions(store):
    auth.create_researcher("Ana", "pw12345", "admin", store)
    assert auth.authenticate("ana", "pw12345", store) == {"username": "ana", "role": "admin"}
    assert auth.authenticate("ana", "wrong", store) is None
    assert auth.authenticate("ghost", "pw12345", store) is None  # unknown user

    token = auth.create_auth_session("ana", "admin", 12, store)
    assert auth.resolve_auth_session(token, store) == {"username": "ana", "role": "admin"}
    auth.delete_auth_session(token, store)
    assert auth.resolve_auth_session(token, store) is None


def test_expired_session_is_rejected_and_pruned(store):
    from datetime import UTC, datetime, timedelta

    from sqlmodel import Session as DBSession

    from attack_agent.storage.models import AuthSession
    from attack_agent.storage.repository import get_engine

    with DBSession(get_engine(store)) as db:
        db.add(AuthSession(token="stale", username="ana", role="admin",
                           expires_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
    assert auth.resolve_auth_session("stale", store) is None  # rejected and pruned
    assert auth.resolve_auth_session("stale", store) is None


def test_seed_admin_only_when_empty(store, monkeypatch):
    monkeypatch.setattr(store, "admin_username", "boss")
    monkeypatch.setattr(store, "admin_password", "s3cret-pw")
    auth.ensure_seed_admin(store)
    assert auth.authenticate("boss", "s3cret-pw", store)["role"] == "admin"
    # a second call does not create duplicates or reset anything
    auth.create_researcher("boss", "changed-pw", "admin", store)
    auth.ensure_seed_admin(store)
    assert auth.authenticate("boss", "changed-pw", store)  # unchanged by the no-op seed


# ---------------------------------------------------------------- endpoints
@pytest.fixture
def client(tmp_path, monkeypatch):
    from attack_agent.api.app import create_app
    from attack_agent.api.manager import SessionManager

    monkeypatch.setenv("ATTACK_AGENT_HEALTH_CACHE_SECONDS", "0")
    monkeypatch.setenv("ATTACK_AGENT_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("ATTACK_AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/api.db")
    monkeypatch.setenv("ATTACK_AGENT_ADMIN_TOKEN", "tok")
    monkeypatch.setenv("ATTACK_AGENT_ADMIN_USERNAME", "boss")
    monkeypatch.setenv("ATTACK_AGENT_ADMIN_PASSWORD", "boss-pw-123")
    monkeypatch.setenv("ATTACK_AGENT_WEB_DIST", str(tmp_path / "nope"))
    get_settings.cache_clear()
    settings = get_settings()
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": FakeProvider("fake")}, roles, settings)
    with TestClient(create_app()) as c:
        c.app.state.manager = SessionManager(settings, router=router)
        yield c
    get_settings.cache_clear()


def test_protected_endpoints_need_auth(client):
    assert client.get("/sessions").status_code == 401
    assert client.get("/auth/me").json() == {"authenticated": False}


def test_login_sets_a_cookie_that_authenticates(client):
    bad = client.post("/auth/login", json={"username": "boss", "password": "nope"})
    assert bad.status_code == 401

    ok = client.post("/auth/login", json={"username": "boss", "password": "boss-pw-123"})
    assert ok.status_code == 200 and ok.json() == {"username": "boss", "role": "admin"}
    assert "aa_session" in client.cookies  # the TestClient keeps the cookie for later calls

    me = client.get("/auth/me").json()
    assert me == {"authenticated": True, "username": "boss", "role": "admin"}
    assert client.get("/sessions").status_code == 200  # cookie now authenticates

    client.post("/auth/logout")
    assert client.get("/auth/me").json()["authenticated"] is False
    assert client.get("/sessions").status_code == 401


def test_roles_gate_admin_only_actions(client):
    # an admin (via the legacy header) can create a plain researcher
    created = client.post("/auth/users", headers={"X-Admin-Token": "tok"},
                          json={"username": "rhea", "password": "rhea-pw-1", "role": "researcher"})
    assert created.status_code == 200 and created.json()["role"] == "researcher"

    rc = TestClient(client.app)
    rc.post("/auth/login", json={"username": "rhea", "password": "rhea-pw-1"})
    assert rc.get("/sessions").status_code == 200           # researchers may view
    assert rc.get("/auth/users").status_code == 403         # but not manage accounts
    assert rc.put("/routing", json={"role": "agent", "routes": ["fake/m"]}).status_code == 403
    assert rc.request("DELETE", "/sessions/none").status_code == 403


def test_admin_token_query_param_is_rejected_on_http(client):
    # the token must not travel in the URL any more (it can leak into logs/history)
    assert client.get("/sessions?admin_token=tok").status_code == 401
    assert client.get("/sessions", headers={"X-Admin-Token": "tok"}).status_code == 200


def test_admin_stream_accepts_a_login_cookie(client):
    client.post("/auth/login", json={"username": "boss", "password": "boss-pw-123"})
    with client.websocket_connect("/admin/stream") as feed:  # cookie carries the auth
        assert feed.receive_json() == {"type": "sessions", "sessions": []}
