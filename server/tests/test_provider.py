import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from server import ai, main, provider
from server.lessons import get_lesson


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setenv("TUTOR_PROVIDER_CONFIG_PATH", str(tmp_path / "provider.json"))
    for name in ("TUTOR_API_KEY", "TUTOR_API_BASE", "TUTOR_MODEL", "TUTOR_LOCAL_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    main.init_db(seed=False)
    with TestClient(main.app) as client:
        yield client


def settings(**updates):
    return {"provider": "openai", "api_base": "https://api.openai.com/v1", "model": "test-model", "api_key": "test-key-only", **updates}


def reply(data, status=200):
    return httpx.Response(status, request=httpx.Request("POST", "https://test.invalid/v1/chat/completions"), json={"choices": [{"message": {"content": json.dumps(data)}}]})


def test_defaults_and_environment_fallback_never_return_keys(client, monkeypatch):
    assert client.get("/api/provider").json()["has_api_key"] is False
    monkeypatch.setenv("TUTOR_API_KEY", "environment-test-key")
    monkeypatch.setenv("TUTOR_MODEL", "env-model")
    config = client.get("/api/provider").json()
    assert config["source"] == "environment" and config["configured"] is True
    assert "environment-test-key" not in json.dumps(config)
    assert "api_key" not in config
    assert client.get("/api/status").json()["model"] == "env-model"


def test_save_is_persistent_and_applies_without_restart(client, monkeypatch):
    monkeypatch.setenv("TUTOR_API_KEY", "ignored-env-key")
    result = client.put("/api/provider", json=settings())
    assert result.status_code == 200
    assert result.json()["source"] == "saved" and result.json()["has_api_key"] is True
    assert "test-key-only" not in result.text and "ignored-env-key" not in result.text
    assert provider.get_config().api_key == "test-key-only"
    assert provider.path().exists()
    if os.name == "nt":
        assert "test-key-only" not in provider.path().read_text()
    else:
        assert provider.path().stat().st_mode & 0o777 == 0o600
    assert "test-key-only" not in repr(provider.get_config())
    assert client.get("/api/status").json()["provider_connected"] is True
    assert client.get("/api/status").json()["model"] == "test-model"
    assert client.get("/api/provider").json() == result.json()
    # Recreate the app client: settings are loaded from disk, not process memory.
    with TestClient(main.app) as restarted:
        assert restarted.get("/api/provider").json()["model"] == "test-model"
    assert provider.get_config().api_key == "test-key-only"


def test_blank_key_preserves_existing_key_for_same_endpoint(client):
    assert client.put("/api/provider", json=settings()).status_code == 200
    assert client.put("/api/provider", json=settings(api_key="", model="updated-model", api_base="https://api.openai.com/v1/")).status_code == 200
    assert provider.get_config().api_key == "test-key-only"
    assert provider.get_config().model == "updated-model"
    omitted = settings(model="third-model")
    del omitted["api_key"]
    assert client.put("/api/provider", json=omitted).status_code == 200
    assert provider.get_config().api_key == "test-key-only"


def test_switching_endpoints_cannot_forward_old_credentials(client):
    client.put("/api/provider", json=settings())
    result = client.put("/api/provider", json=settings(provider="custom", api_base="https://another.example/v1", api_key=""))
    assert result.status_code == 422
    assert provider.get_config().api_base == "https://api.openai.com/v1"
    assert provider.get_config().api_key == "test-key-only"
    assert client.put("/api/provider", json=settings(provider="ollama", api_base="http://127.0.0.1:11434/v1", api_key="", local_provider=True)).status_code == 200
    assert provider.get_config().api_key == ""


def test_key_replacement_removal_and_disabling_persist(client, monkeypatch):
    monkeypatch.setenv("TUTOR_API_KEY", "environment-test-key")
    client.put("/api/provider", json=settings())
    client.put("/api/provider", json=settings(api_key="replacement-test-key"))
    assert provider.get_config().api_key == "replacement-test-key"
    disabled = client.put("/api/provider", json=settings(api_key="", enabled=False))
    assert disabled.status_code == 200 and disabled.json()["has_api_key"] is True
    assert not ai.configured()
    removed = client.put("/api/provider", json=settings(api_key="", enabled=False, clear_api_key=True))
    assert removed.status_code == 200 and removed.json()["has_api_key"] is False
    assert provider.get_config().api_key == ""  # Never fall back to the env key.
    assert client.get("/api/status").json()["provider_connected"] is False


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://user:secret@example.com/v1", "https://example.com/v1?key=secret", "https://example.com/v1#fragment", "https://example.com:bad/v1", "https://exa mple.com/v1"])
def test_invalid_provider_urls_are_rejected_without_saving(client, url):
    result = client.put("/api/provider", json=settings(api_base=url))
    assert result.status_code == 422
    assert not provider.path().exists()
    assert "test-key-only" not in result.text


def test_empty_model_and_bad_keys_are_rejected_without_echoing_key(client):
    assert client.put("/api/provider", json=settings(model=" ")).status_code == 422
    invalid_key = "test-key\nheader-injection"
    result = client.put("/api/provider", json=settings(api_key=invalid_key))
    assert result.status_code == 422
    assert "header-injection" not in result.text
    assert not provider.path().exists()


def test_draft_connection_test_uses_json_mode_without_saving(client, monkeypatch):
    def post(url, *, headers, json, timeout):
        assert url == "https://api.openai.com/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-key-only"
        assert json["model"] == "test-model"
        assert json["response_format"] == {"type": "json_object"}
        return reply({"ready": True})
    monkeypatch.setattr(ai.httpx, "post", post)
    response = client.post("/api/provider/test", json=settings())
    assert response.status_code == 200 and response.json()["ok"] is True
    assert "test-key-only" not in response.text
    assert not provider.path().exists()
    assert client.get("/api/status").json()["provider_connected"] is False


def test_saved_credentials_drive_custom_topic_generation_and_chat(client, monkeypatch):
    client.put("/api/provider", json=settings(api_base="https://api.openai.com/v1/chat/completions"))
    lesson = get_lesson("neural-networks")
    lesson["topic"] = "Custom test topic"
    requests = []
    def post(url, *, headers, json, timeout):
        requests.append(json)
        assert url == "https://api.openai.com/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-key-only"
        assert json["model"] == "test-model"
        if "response_format" in json:
            return reply(lesson)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{"message": {"content": "Start with the definition."}}]})
    monkeypatch.setattr(ai.httpx, "post", post)
    created = client.post("/api/sessions", json={"topic": "Custom test topic", "description": "Custom goals"})
    assert created.status_code == 201
    assert created.json()["source"] == "ai"
    assert created.json()["topic"] == "Custom test topic"
    assert "Custom goals" in requests[0]["messages"][-1]["content"]
    assert "test-key-only" not in created.text
    assert "test-key-only" not in client.get(f"/api/sessions/{created.json()['id']}/export").text
    chat = client.post(f"/api/sessions/{created.json()['id']}/chat", json={"content": "Explain this idea"})
    assert chat.status_code == 200
    assert chat.json()["messages"][-1]["content"] == "Start with the definition."
    assert len(requests) == 2


@pytest.mark.parametrize("code", [401, 403, 404, 429, 500])
def test_provider_errors_do_not_expose_keys_or_raw_provider_bodies(client, monkeypatch, code):
    def post(*args, **kwargs):
        return httpx.Response(code, request=httpx.Request("POST", "https://test.invalid"), text="upstream leaked test-key-only")
    monkeypatch.setattr(ai.httpx, "post", post)
    response = client.post("/api/provider/test", json=settings())
    assert response.status_code == 502
    assert "test-key-only" not in response.text and "upstream leaked" not in response.text
    assert not provider.path().exists()


def test_discovery_uses_unsaved_key_without_requiring_or_saving_a_model(client, monkeypatch):
    def get(url, *, headers, timeout):
        assert url == "https://api.openai.com/v1/models"
        assert headers["Authorization"] == "Bearer test-key-only"
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [
            {"id": "z-model", "name": "Zed"}, {"id": "a-model"}, {"id": "z-model", "name": "Zed"},
            {"id": ""}, {"id": 3}, {"id": "invalid\nmodel"}, None,
        ]})
    monkeypatch.setattr(provider.httpx, "get", get)
    draft = settings()
    del draft["model"]
    result = client.post("/api/provider/models", json=draft)
    assert result.status_code == 200
    assert result.json() == {"models": [{"id": "a-model", "name": "a-model"}, {"id": "z-model", "name": "Zed"}]}
    assert "test-key-only" not in result.text
    assert not provider.path().exists()


def test_discovery_uses_saved_key_and_does_not_change_selected_model(client, monkeypatch):
    client.put("/api/provider", json=settings())
    def get(url, *, headers, timeout):
        assert headers["Authorization"] == "Bearer test-key-only"
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [{"id": "another-model"}]})
    monkeypatch.setattr(provider.httpx, "get", get)
    result = client.post("/api/provider/models", json={"api_base": "https://api.openai.com/v1", "api_key": ""})
    assert result.status_code == 200
    assert provider.get_config().model == "test-model"
    assert provider.get_config().api_key == "test-key-only"
    assert client.post("/api/provider/models").status_code == 200


def test_discovery_requires_a_new_key_for_a_different_endpoint(client, monkeypatch):
    client.put("/api/provider", json=settings())
    def unexpected(*args, **kwargs):
        pytest.fail("The saved credential must not be sent to a different endpoint")
    monkeypatch.setattr(provider.httpx, "get", unexpected)
    result = client.post("/api/provider/models", json={"api_base": "https://another.example/v1"})
    assert result.status_code == 422
    assert "test-key-only" not in result.text


def test_local_model_discovery_needs_no_key_or_model(client, monkeypatch):
    def get(url, *, headers, timeout):
        assert url == "http://127.0.0.1:11434/v1/models"
        assert headers["Authorization"] == "Bearer local"
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [{"id": "installed:latest"}]})
    monkeypatch.setattr(provider.httpx, "get", get)
    result = client.post("/api/provider/models", json={"provider": "ollama", "api_base": "http://127.0.0.1:11434/v1", "local_provider": True})
    assert result.status_code == 200
    assert result.json()["models"][0]["id"] == "installed:latest"
    assert not provider.path().exists()


@pytest.mark.parametrize("code", [401, 403, 404, 429, 500])
def test_discovery_errors_are_actionable_and_redacted(client, monkeypatch, code):
    def get(url, **kwargs):
        return httpx.Response(code, request=httpx.Request("GET", url), text="upstream leaked test-key-only")
    monkeypatch.setattr(provider.httpx, "get", get)
    result = client.post("/api/provider/models", json=settings())
    assert result.status_code == 502
    assert "test-key-only" not in result.text and "upstream leaked" not in result.text
    if code == 404:
        assert "manually" in result.json()["detail"]
    assert not provider.path().exists()


@pytest.mark.parametrize("payload,status", [({"data": []}, 200), ({"data": [{"id": "valid-model"}]}, 200), ({"models": []}, 502), ({"data": "invalid"}, 502), ([], 502)])
def test_discovery_handles_empty_and_malformed_catalogs(client, monkeypatch, payload, status):
    monkeypatch.setattr(provider.httpx, "get", lambda url, **kwargs: httpx.Response(200, request=httpx.Request("GET", url), json=payload))
    result = client.post("/api/provider/models", json=settings())
    assert result.status_code == status
    if payload == {"data": []}:
        assert result.json() == {"models": []}


def test_discovery_timeout(client, monkeypatch):
    def get(*args, **kwargs):
        raise httpx.ReadTimeout("test-key-only")
    monkeypatch.setattr(provider.httpx, "get", get)
    result = client.post("/api/provider/models", json=settings())
    assert result.status_code == 504
    assert "test-key-only" not in result.text


@pytest.mark.parametrize("method,route,body", [
    ("get", "/api/integration/provider", None),
    ("put", "/api/integration/provider", settings()),
    ("post", "/api/integration/provider/test", settings()),
    ("post", "/api/integration/completion", {"input": "hello", "instructions": "teach"}),
])
def test_shared_provider_requires_server_token(client, monkeypatch, method, route, body):
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "bridge-test")
    response = client.request(method, route, **({"json": body} if body else {}))
    assert response.status_code == 401


def test_shared_settings_and_completions_use_one_persistent_key(client, monkeypatch):
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "bridge-test")
    headers = {"Authorization": "Bearer bridge-test"}
    saved = client.put("/api/integration/provider", headers=headers, json=settings(protocol="responses"))
    assert saved.status_code == 200
    assert "test-key-only" not in saved.text
    assert saved.json() == client.get("/api/provider").json()
    client.put("/api/provider", json=settings(api_key="", model="from-tutor", protocol="responses"))
    assert client.get("/api/integration/provider", headers=headers).json()["model"] == "from-tutor"
    def post(url, *, headers, json, timeout):
        assert url.endswith("/responses")
        assert headers["Authorization"] == "Bearer test-key-only"
        assert json["model"] == "from-tutor"
        assert json["input"][-1]["content"] == "Explain algebra"
        assert json["store"] is False
        return httpx.Response(200, request=httpx.Request("POST", url), json={"status": "completed", "output": [{"content": [{"type": "output_text", "text": "Start with variables."}]}]})
    monkeypatch.setattr(ai.httpx, "post", post)
    result = client.post("/api/integration/completion", headers=headers, json={"input": "Explain algebra", "instructions": "Teach"})
    assert result.json() == {"answer": "Start with variables."}
    assert provider.get_config().api_key == "test-key-only"


def test_responses_connection_test_is_json_and_does_not_save(client, monkeypatch):
    def post(url, *, headers, json, timeout):
        assert url.endswith("/responses")
        assert json["text"] == {"format": {"type": "json_object"}}
        return httpx.Response(200, request=httpx.Request("POST", url), json={"status": "completed", "output": [{"content": [{"type": "output_text", "text": '{"ready":true}'}]}]})
    monkeypatch.setattr(ai.httpx, "post", post)
    result = client.post("/api/provider/test", json=settings(protocol="responses"))
    assert result.status_code == 200
    assert not provider.path().exists()


@pytest.mark.parametrize("payload", [{"status": "incomplete"}, {"status": "completed", "output": None}, {"status": "completed", "output": [{"content": [{"type": "output_text", "text": 123}]}]}])
def test_responses_malformed_output_returns_safe_error(client, monkeypatch, payload):
    monkeypatch.setattr(ai.httpx, "post", lambda url, **kwargs: httpx.Response(200, request=httpx.Request("POST", url), json=payload))
    response = client.post("/api/provider/test", json=settings(protocol="responses"))
    assert response.status_code == 502
    assert "test-key-only" not in response.text
