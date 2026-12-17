"""Real Postgres checks. CI provides a disposable Postgres service."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from server import database, main, provider
from server.lessons import get_lesson


@pytest.fixture
def client(monkeypatch, tmp_path):
    connection_url = os.getenv("TUTOR_TEST_DATABASE_URL")
    if not connection_url:
        pytest.skip("TUTOR_TEST_DATABASE_URL is needed for real Postgres checks")
    monkeypatch.setenv("TUTOR_DATABASE_URL", connection_url)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TUTOR_PILOT_PASSWORD", raising=False)
    monkeypatch.setenv("TUTOR_PROVIDER_CONFIG_PATH", str(tmp_path / "provider.json"))
    with TestClient(main.app) as client:
        yield client


def test_postgres_persistence_revision_ratings_activity_and_delete(client):
    s = main.create_session(get_lesson("neural-networks"), "neural-networks")
    before = main.load(s["id"])
    before["description"] = "Persisted on Postgres"
    main.save(before)
    assert main.load(s["id"])["description"] == "Persisted on Postgres"
    stale = deepcopy(s);stale["_revision"] = 0
    with pytest.raises(Exception) as error:
        main.save(stale)
    assert error.value.status_code == 409
    progress = client.patch(f"/api/sessions/{s['id']}/progress", json={"value": "mastered", "expected_revision": 0})
    assert progress.status_code == 200
    assert client.get(f"/api/sessions/{s['id']}/progress").json()["value"] == "mastered"
    heartbeat = client.post(f"/api/sessions/{s['id']}/heartbeat", json={"seconds": 5})
    assert heartbeat.status_code == 200, heartbeat.text
    assert client.get(f"/api/sessions/{s['id']}").json()["studied_seconds"] == 5
    with TestClient(main.app) as restarted:
        assert restarted.get(f"/api/sessions/{s['id']}").json()["description"] == "Persisted on Postgres"
    assert client.delete(f"/api/sessions/{s['id']}").status_code == 204


def test_postgres_concurrent_launch_is_idempotent(client):
    connection_id = uuid.uuid4().hex * 2
    integration = {"connection_id": connection_id, "context_hash": "test", "task_id": "task"}
    def create(_):
        return main.create_session(get_lesson("neural-networks"), "neural-networks", integration=integration)["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(create, range(4)))
    assert len(set(ids)) == 1
    assert client.delete(f"/api/sessions/{ids[0]}").status_code == 204


def test_import_preserves_local_sessions_and_refuses_overwrite(client, monkeypatch, tmp_path):
    import psycopg
    from psycopg.conninfo import make_conninfo
    from psycopg import sql
    from server.migrate_postgres import migrate
    # This entire database is disposable. The random schema isolates import from
    # sample rows inserted by the other Postgres tests.
    base_url = os.environ["TUTOR_DATABASE_URL"]
    schema = "tutor_test_" + uuid.uuid4().hex
    with psycopg.connect(base_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        monkeypatch.delenv("TUTOR_DATABASE_URL")
        monkeypatch.delenv("DATABASE_URL", raising=False)
        source = tmp_path / "local.db"
        monkeypatch.setattr(main, "DB_PATH", source)
        main.init_db(seed=False)
        session = main.create_session(get_lesson("neural-networks"), "neural-networks")
        session["description"] = "Local progress to import"
        main.save(session)
        monkeypatch.setenv("TUTOR_DATABASE_URL", make_conninfo(base_url, options="-c search_path=" + schema))
        counts = migrate(source)
        assert counts["sessions"] == 1
        assert main.load(session["id"])["description"] == "Local progress to import"
        with pytest.raises(RuntimeError, match="not empty"):
            migrate(source)
        assert main.load(session["id"])["description"] == "Local progress to import"
    finally:
        assert schema.startswith("tutor_test_")
        with psycopg.connect(base_url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
