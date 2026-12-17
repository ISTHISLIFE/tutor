import base64
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from server import ai, database, hosting, main, provider


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setenv("TUTOR_PROVIDER_CONFIG_PATH", str(tmp_path / "provider.json"))
    monkeypatch.setenv("TUTOR_PILOT_PASSWORD", "private-pilot-test-password")
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "private-server-token")
    monkeypatch.setenv("TUTOR_API_KEY", "")
    with TestClient(main.app) as client:
        yield client


def basic(password="private-pilot-test-password"):
    return {"Authorization": "Basic " + base64.b64encode(("pilot:" + password).encode()).decode()}


def test_pilot_blocks_all_private_reads_and_requires_correct_password(client):
    for route in ["/", "/api/sessions", "/api/provider", "/docs", "/openapi.json"]:
        result = client.get(route)
        assert result.status_code == 401
        assert result.headers["cache-control"] == "no-store"
    assert client.get("/api/sessions", headers=basic("wrong")).status_code == 401
    assert client.get("/api/sessions", headers=basic()).status_code == 200
    assert client.get("/api/sessions", headers={"Authorization": "Basic !!!"}).status_code == 401


def test_bridge_token_only_grants_integration_routes(client):
    token = {"Authorization": "Bearer private-server-token"}
    assert client.get("/api/integration/provider", headers=token).status_code == 200
    assert client.get("/api/provider", headers=token).status_code == 401
    assert client.get("/api/integration/provider", headers=basic()).status_code == 401


def test_pilot_rejects_cross_site_browser_writes(client):
    result = client.post("/api/sessions", headers={**basic(), "sec-fetch-site": "cross-site"}, json={"topic": "Neural networks"})
    assert result.status_code == 403


def test_vercel_requires_durable_storage_and_private_access(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        hosting.validate()
    monkeypatch.setenv("TUTOR_DATABASE_URL", "postgresql://test.invalid/test")
    monkeypatch.setenv("TUTOR_PILOT_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="PILOT_PASSWORD"):
        hosting.validate()
    monkeypatch.setenv("TUTOR_PILOT_PASSWORD", "long-disposable-test-password")
    hosting.validate()


def test_hosted_provider_uses_env_and_never_writes_local_keys(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("TUTOR_API_KEY", "environment-fake-key")
    monkeypatch.setenv("TUTOR_API_PROTOCOL", "responses")
    monkeypatch.setenv("TUTOR_FRAME_ANCESTORS", "https://roadmap.example.com")
    response = client.get("/api/provider", headers=basic())
    assert response.json()["read_only"] is True
    assert response.json()["protocol"] == "responses"
    assert "environment-fake-key" not in response.text
    assert "frame-ancestors https://roadmap.example.com" in response.headers["content-security-policy"]
    result = client.put("/api/provider", headers=basic(), json={"api_base": "https://api.openai.com/v1", "model": "test-model", "api_key": "fake-new-key"})
    assert result.status_code == 403
    assert not provider.path().exists()


@pytest.mark.parametrize("value", ["*", "https://example.com/", "http://example.com", "https://user:secret@example.com"])
def test_frame_ancestors_are_explicit_https_origins(monkeypatch, value):
    monkeypatch.setenv("TUTOR_FRAME_ANCESTORS", value)
    with pytest.raises(RuntimeError):
        hosting.ancestors()


def test_vercel_refuses_sqlite_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        with database.connect(tmp_path / "test.db"):
            pass
    assert not (tmp_path / "test.db").exists()
