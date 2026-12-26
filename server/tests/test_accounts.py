from types import SimpleNamespace as NS
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from server import accounts, ai, main

ORIGIN = "https://tutor.example.com"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    monkeypatch.setenv("TUTOR_AUTH", "supabase")
    monkeypatch.setenv("TUTOR_ORIGIN", ORIGIN)
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "bridge-fixture")
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.com")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "accounts.db")
    monkeypatch.setattr(ai, "configured", lambda: False)
    monkeypatch.setattr(accounts, "providers", lambda: ["google", "github"])

    def verified(token):
        if token not in ("alice-access", "bob-access"):
            raise HTTPException(401, "Sign in.")
        name = token.split("-")[0]
        return NS(id=name, email=name + "@example.com")

    monkeypatch.setattr(accounts, "verified", verified)

    class Auth:
        admin = NS(sign_out=lambda *args: None)

        def __init__(self, storage=None):
            self.storage = storage

        def sign_in_with_password(self, body):
            name = body["email"].split("@")[0]
            return NS(user=verified(name + "-access"), session=NS(access_token=name + "-access", refresh_token=name + "-refresh", expires_in=3600))

        def sign_up(self, body):
            return NS(session=None)

        def refresh_session(self, token):
            return self.sign_in_with_password({"email": token.split("-")[0] + "@example.com"})

        def sign_in_with_oauth(self, body):
            assert body["options"]["redirect_to"] == ORIGIN + "/api/auth/callback"
            self.storage.set_item("tutor-auth-code-verifier", "verifier-fixture")
            return NS(url="https://auth.example.com/auth/v1/authorize?provider=google")

        def exchange_code_for_session(self, body):
            assert body == {"auth_code": "code-fixture", "code_verifier": "verifier-fixture"}
            return self.sign_in_with_password({"email": "alice@example.com"})

    monkeypatch.setattr(accounts, "client", lambda storage=None: Auth(storage))
    with TestClient(main.app, base_url=ORIGIN) as alice, TestClient(main.app, base_url=ORIGIN) as bob:
        yield alice, bob


def signin(client, name):
    result = client.post("/api/auth/change", headers={"origin": ORIGIN}, json={"action": "sign-in", "email": name + "@example.com", "password": "password-fixture"})
    assert result.status_code == 200, result.text
    assert all("HttpOnly" in cookie and "Secure" in cookie for cookie in result.headers.get_list("set-cookie"))
    return result


def test_user_isolation_and_sign_out_persistence(setup):
    alice, bob = setup
    assert alice.get("/api/auth/config").json()["providers"] == ["google", "github"]
    assert alice.get("/api/sessions").status_code == 401
    signin(alice, "alice")
    signin(bob, "bob")
    session = alice.post("/api/sessions", headers={"origin": ORIGIN}, json={"topic": "Neural networks"}).json()
    sid = session["id"]
    assert bob.get("/api/sessions").json() == []
    for suffix in ("", "/export", "/progress"):
        assert bob.get("/api/sessions/" + sid + suffix).status_code == 404
    for method, suffix, body in [("PATCH", "/progress", {"value": "mastered", "expected_revision": 0}), ("POST", "/chat", {"content": "Explain"}), ("POST", "/heartbeat", {"seconds": 10}), ("DELETE", "", None)]:
        result = bob.request(method, "/api/sessions/" + sid + suffix, headers={"origin": ORIGIN}, json=body)
        assert result.status_code == 404
    assert alice.patch(f"/api/sessions/{sid}/progress", headers={"origin": ORIGIN}, json={"value": "competent", "expected_revision": 0}).status_code == 200
    assert alice.post("/api/auth/change", headers={"origin": ORIGIN}, json={"action": "sign-out"}).status_code == 200
    assert alice.get("/api/sessions").status_code == 401
    signin(alice, "alice")
    assert alice.get(f"/api/sessions/{sid}/progress").json()["value"] == "competent"
    assert len(alice.get("/api/sessions").json()) == 1


def test_bridge_requires_both_server_token_and_verified_owner(setup):
    alice, bob = setup
    bridge = {"authorization": "Bearer bridge-fixture"}
    payload = {"topic": "Neural networks", "task_id": "task-a", "connection_id": "a" * 64}
    assert alice.post("/api/integration/sessions", headers=bridge, json=payload).status_code == 401
    headers = {**bridge, "x-tutor-user-token": "alice-access"}
    result = alice.post("/api/integration/sessions", headers=headers, json=payload)
    assert result.status_code == 201, result.text
    sid = result.json()["session_id"]
    signin(alice, "alice")
    assert alice.get("/api/sessions/" + sid).status_code == 200
    other = {**bridge, "x-tutor-user-token": "bob-access"}
    assert bob.get("/api/integration/progress/" + "a" * 64, headers=other).status_code == 404
    assert bob.get(f"/api/integration/sessions/{sid}/results", headers=other).status_code == 404
    assert bob.post("/api/integration/sessions", headers=other, json=payload).status_code == 404


def test_origin_account_changes_and_pkce(setup):
    alice, bob = setup
    assert alice.post("/api/auth/change", headers={"origin": "https://attacker.example"}, json={"action": "sign-in"}).status_code == 403
    signin(alice, "alice")
    assert alice.get("/api/sessions", headers={"x-tutor-account": "bob"}).status_code == 409
    assert alice.post("/api/auth/session", headers={"origin": ORIGIN, "x-tutor-account": "bob"}).status_code == 409
    assert alice.get("/api/auth/callback?code=code-fixture").status_code == 400
    result = alice.post("/api/auth/change", headers={"origin": ORIGIN}, json={"action": "oauth", "provider": "google", "session": "a" * 32})
    assert result.status_code == 200
    assert "HttpOnly" in result.headers["set-cookie"]
    result = alice.get("/api/auth/callback?code=code-fixture", follow_redirects=False)
    assert result.status_code == 303
    assert result.headers["location"] == "/?session=" + "a" * 32
    assert alice.get("/api/auth/session").json()["account"]["id"] == "alice"


def test_development_login_maps_only_to_its_configured_account(setup, monkeypatch):
    alice, _ = setup
    monkeypatch.setenv("DEV_ACCOUNT_EMAIL", "alice@example.com")
    monkeypatch.setenv("DEV_ACCOUNT_PASSWORD", "strong-managed-password")
    response = alice.post("/api/auth/change", headers={"origin": ORIGIN}, json={"action": "sign-in", "email": "dev", "password": "wrong"})
    assert response.status_code == 401
    response = alice.post("/api/auth/change", headers={"origin": ORIGIN}, json={"action": "sign-in", "email": "dev", "password": "a"})
    assert response.status_code == 200
    assert response.json()["account"]["id"] == "alice"
    assert "strong-managed-password" not in response.text


def test_old_shared_data_is_not_given_to_new_users(tmp_path, monkeypatch):
    monkeypatch.delenv("TUTOR_AUTH", raising=False)
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "old.db")
    with main.connect() as db:
        db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, data TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0)")
        db.execute("INSERT INTO sessions VALUES ('private', '{}', 0)")
    monkeypatch.setenv("TUTOR_AUTH", "supabase")
    monkeypatch.delenv("TUTOR_LEGACY_OWNER_ID", raising=False)
    main.init_db(seed=False)
    with main.connect() as db:
        assert db.execute("SELECT owner_id FROM sessions").fetchone()[0] == "legacy"
