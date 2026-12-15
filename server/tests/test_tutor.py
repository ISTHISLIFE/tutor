import copy

import pytest
from fastapi.testclient import TestClient

from server import ai, main
from server.lessons import LESSONS, get_lesson


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setenv("TUTOR_PROVIDER_CONFIG_PATH", str(tmp_path / "provider.json"))
    monkeypatch.setattr(ai, "configured", lambda: False)
    main.init_db(seed=False)
    with TestClient(main.app) as client:
        yield client


def create(client, topic="Neural networks"):
    response = client.post("/api/sessions", json={"topic": topic})
    assert response.status_code == 201, response.text
    return response.json()


def test_sample_lessons_follow_the_same_validated_schema():
    for lesson in LESSONS.values():
        ai.Lesson.model_validate(lesson)


def test_creation_and_persistence_never_leak_answer_keys(client):
    s = create(client)
    q = s["questions"][0]
    assert "correct" not in q and "explanation" not in q and "hint" not in q
    assert "exam_bank" not in s and "question_bank" not in s
    loaded = client.get(f"/api/sessions/{s['id']}").json()
    assert loaded == s
    assert client.get("/api/sessions").json()[0]["topic"] == "Neural networks"


def test_practice_feedback_is_graded_server_side_and_cannot_be_overwritten(client):
    s = create(client)
    path = f"/api/sessions/{s['id']}/questions/{s['questions'][0]['id']}"
    answered = client.post(path + "/answer", json={"option": 1}).json()
    assert answered["correct"] == 1
    assert answered["questions"][0]["answer"] == {"option": 1, "correct": True, "assisted": False, "timestamp": answered["questions"][0]["answer"]["timestamp"]}
    assert client.post(path + "/answer", json={"option": 0}).status_code == 409
    assert client.post(path + "/answer", json={"option": 9}).status_code == 422


@pytest.mark.parametrize("kind", ["hint", "solution", "chat"])
def test_assistance_is_recorded_separately(client, kind):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    qid = s["questions"][0]["id"]
    if kind == "chat":
        assert client.post(base + "/chat", json={"content": "Give me a hint"}).status_code == 200
    else:
        assert client.post(base + f"/questions/{qid}/{kind}").status_code == 200
    result = client.post(base + f"/questions/{qid}/answer", json={"option": 1}).json()
    assert result["questions"][0]["answer"]["assisted"] is True
    assert result["assisted"] == 1


def test_practice_questions_are_unique_and_difficulty_adapts(client):
    s = create(client)
    prompts = []
    base = f"/api/sessions/{s['id']}"
    for index in range(6):
        q = s["questions"][-1]
        prompts.append(q["prompt"])
        correct = main.load(s["id"])["questions"][-1]["correct"]
        s = client.post(base + f"/questions/{q['id']}/answer", json={"option": correct}).json()
        if index == 2:
            assert s["difficulty"] == "Advanced"
        if index < 5:
            s = client.post(base + "/questions", json={}).json()
    assert len(set(prompts)) == 6
    assert client.post(base + "/questions", json={}).status_code == 409


def test_explicit_note_edit_persists_and_chat_does_not_change_notes(client):
    s = create(client, "Python")
    base = f"/api/sessions/{s['id']}"
    section = s["sections"][0]
    body = {"content": "# My explanation\n\nPython names refer to objects."}
    changed = client.patch(base + f"/notes/{section['id']}", json=body).json()
    assert changed["sections"][0]["content"] == body["content"]
    after_chat = client.post(base + "/chat", json={"content": "Explain functions"}).json()
    assert after_chat["sections"] == changed["sections"]
    assert len(after_chat["messages"]) == 2
    assert client.get(base + "/export").json()["session"]["sections"] == changed["sections"]


def test_assessment_is_unseen_and_locks_all_study_tools(client):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    active = client.post(base + "/assessments").json()
    assert active["sections"] == [] and active["messages"] == [] and active["questions"] == []
    for q in active["active_assessment"]["questions"]:
        assert q["prompt"] not in {q["prompt"] for q in s["questions"]}
        assert not ({"correct", "explanation", "hint", "answer"} & q.keys())
    assert client.post(base + "/chat", json={"content": "help"}).status_code == 409
    assert client.post(base + "/questions", json={}).status_code == 409
    assert client.get(base + "/export").status_code == 409
    qid = s["questions"][0]["id"]
    assert client.post(base + f"/questions/{qid}/hint").status_code == 409
    assert client.post(base + f"/questions/{qid}/solution").status_code == 409
    assert client.post(base + f"/questions/{qid}/answer", json={"option": 1}).status_code == 409
    assert client.patch(base + f"/notes/{s['sections'][0]['id']}", json={"content": "test"}).status_code == 409
    # Resuming returns exactly the same unseen question IDs.
    assert client.post(base + "/assessments").json()["active_assessment"]["id"] == active["active_assessment"]["id"]


@pytest.mark.parametrize("correct_dimensions,score,classification", [([], 0, "Not confident"), ([0, 1, 3], 70, "Competent"), ([0, 1, 2, 3], 100, "Master")])
def test_weighted_assessment_results_and_submit_integrity(client, correct_dimensions, score, classification):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    active = client.post(base + "/assessments").json()["active_assessment"]
    assessment_path = base + f"/assessments/{active['id']}"
    assert client.post(assessment_path + "/submit").status_code == 422
    private = main.load(s["id"])["active_assessment"]
    for i, q in enumerate(private["questions"]):
        option = q["correct"] if i in correct_dimensions else (q["correct"] + 1) % 4
        r = client.put(assessment_path + f"/answers/{q['id']}", json={"option": option})
        assert r.status_code == 200
        assert "correct" not in r.json()["active_assessment"]["questions"][i]
    result = client.post(assessment_path + "/submit").json()
    assert result["result"]["score"] == score
    assert result["result"]["classification"] == classification
    assert result["result"]["confidence"] == "Limited"
    assert len(result["result"]["questions"]) == 4
    assert result["session"]["active_assessment"] is None
    assert result["session"]["sections"]
    assert client.post(assessment_path + "/submit").status_code == 404
    assert client.post(base + "/assessments").status_code == 409
    assert client.get(base).json()["assessments"][0]["score"] == score


def test_assessment_can_be_resumed_after_reload_and_cancelled(client):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    active = client.post(base + "/assessments").json()["active_assessment"]
    aid, qid = active["id"], active["questions"][0]["id"]
    client.put(base + f"/assessments/{aid}/answers/{qid}", json={"option": 3})
    assert client.get(base).json()["active_assessment"]["answers"][qid] == 3
    assert client.delete(base + f"/assessments/{aid}").status_code == 204
    assert client.get(base).json()["sections"]


def test_heartbeat_survives_overlapping_session_save(client):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    stale = main.load(s["id"])
    assert client.post(base + "/heartbeat", json={"seconds": 30}).json()["studied_seconds"] == 30
    main.save(stale)
    assert main.load(s["id"])["studied_seconds"] == 30
    assert client.post(base + "/heartbeat", json={"seconds": 30}).json()["studied_seconds"] == 60
    assert client.get("/api/sessions").json()[0]["studied_seconds"] == 60
    assert client.post(base + "/heartbeat", json={"seconds": 100}).status_code == 422


def test_stale_state_updates_are_rejected_instead_of_losing_work(client):
    s = create(client)
    first = main.load(s["id"])
    stale = copy.deepcopy(first)
    main.save(first)
    with pytest.raises(main.HTTPException) as error:
        main.save(stale)
    assert error.value.status_code == 409


def test_no_provider_never_fabricates_custom_topic_content(client):
    r = client.post("/api/sessions", json={"topic": "Organic chemistry"})
    assert r.status_code == 503
    assert client.get("/api/sessions").json() == []
    assert client.post("/api/sessions", json={"topic": "Python", "description": "Advanced decorators only"}).status_code == 503
    assert client.post("/api/sessions", json={"topic": "  "}).status_code == 422


def test_roadmap_integration_is_authenticated_and_exports_evidence(client, monkeypatch):
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "test-secret")
    payload = {"topic": "Python", "task_id": "task-42", "knowledge_node_id": "knowledge-3"}
    assert client.post("/api/integration/sessions", json=payload).status_code == 401
    headers = {"Authorization": "Bearer test-secret"}
    r = client.post("/api/integration/sessions", json=payload, headers=headers)
    assert r.status_code == 201
    sid = r.json()["session_id"]
    assert client.get(f"/api/integration/sessions/{sid}/results").status_code == 401
    result = client.get(f"/api/integration/sessions/{sid}/results", headers=headers).json()
    assert result["task_id"] == "task-42" and result["knowledge_node_id"] == "knowledge-3"
    assert result["assessments"] == []


@pytest.mark.parametrize("value", ["not_learnt", "learning", "competent", "mastered"])
def test_self_ratings_persist_independently_of_assessments(client, value):
    s = create(client)
    path = f"/api/sessions/{s['id']}/progress"
    assert client.get(path).json() == {"value": "not_learnt", "revision": 0}
    rated = client.patch(path, json={"value": value, "expected_revision": 0})
    assert rated.status_code == 200
    assert rated.json() == {"value": value, "revision": 1}
    reloaded = client.get(f"/api/sessions/{s['id']}").json()
    assert reloaded["progress"] == rated.json()
    assert reloaded["assessments"] == []
    assert client.get("/api/sessions").json()[0]["progress"] == rated.json()
    assert client.patch(path, json={"value": "learning", "expected_revision": 0}).status_code == 409
    assert client.patch(path, json={"value": "unknown", "expected_revision": 1}).status_code == 422


def test_connected_launch_preserves_context_resumes_and_shares_ratings(client, monkeypatch):
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "test-secret")
    monkeypatch.setattr(ai, "configured", lambda: True)
    submitted = []
    def generate(topic, description):
        submitted.append((topic, description))
        return get_lesson(next(iter(LESSONS)))
    monkeypatch.setattr(ai, "generate_lesson", generate)
    headers = {"Authorization": "Bearer test-secret"}
    payload = {"contract_version": 1, "connection_id": "a" * 64, "topic": "A task 🧭 " + "x" * 190,
               "description": "Detailed context\n" + "x" * 3983, "task_id": "node-42", "knowledge_node_id": "topic-42", "progress": "competent"}
    first = client.post("/api/integration/sessions", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    first = first.json()
    sid = first["session_id"]
    assert first["contract_version"] == 1
    assert first["progress"] == {"value": "competent", "revision": 0}
    assert first["url"] == f"/?session={sid}"
    session = client.get(f"/api/sessions/{sid}").json()
    assert session["topic"] == payload["topic"] and session["description"] == payload["description"]
    assert [m["role"] for m in session["messages"]] == ["user", "assistant"]
    assert payload["description"] in session["messages"][0]["content"]
    assert session["sections"][0]["content"] in session["messages"][1]["content"]
    assert session["questions"][0]["hint_used"] is False
    assert client.get(f"/api/sessions/{sid}").json()["messages"] == session["messages"]
    assert submitted == [(payload["topic"].strip(), payload["description"])]
    second = client.post("/api/integration/sessions", json=payload, headers=headers).json()
    assert second == first and len(submitted) == 1
    path = "/api/integration/progress/" + payload["connection_id"]
    assert client.get(path).status_code == 401
    assert client.put(path, json={"value": "learning", "expected_revision": 0}).status_code == 401
    assert client.get(path, headers=headers).json()["progress"] == first["progress"]
    assert client.patch(f"/api/sessions/{sid}/progress", json={"value": "mastered", "expected_revision": 0}).status_code == 200
    assert client.get(path, headers=headers).json()["progress"] == {"value": "mastered", "revision": 1}
    stale = client.put(path, json={"value": "learning", "expected_revision": 0}, headers=headers)
    assert stale.status_code == 409
    pushed = client.put(path, json={"value": "learning", "expected_revision": 1}, headers=headers).json()["progress"]
    assert pushed == {"value": "learning", "revision": 2}
    # Updated task context starts a fresh lesson but keeps the shared self-rating.
    third = client.post("/api/integration/sessions", json={**payload, "description": "New scope"}, headers=headers).json()
    assert third["session_id"] != sid and third["progress"] == pushed
    assert client.get(f"/api/sessions/{sid}/progress").json() == pushed
    # Another account/workspace has an independent connection identity.
    other = client.post("/api/integration/sessions", json={**payload, "connection_id": "b" * 64}, headers=headers).json()
    assert other["progress"] == first["progress"]
    evidence = client.get(f"/api/integration/sessions/{sid}/results", headers=headers).json()
    assert evidence["progress"] == pushed and evidence["assessments"] == []
    # Deleting/recreating a lesson retains the connection's progress.
    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    recreated = client.post("/api/integration/sessions", json=payload, headers=headers).json()
    assert recreated["session_id"] != sid and recreated["progress"] == pushed


def test_connected_failures_do_not_create_partial_sessions(client, monkeypatch):
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "test-secret")
    headers = {"Authorization": "Bearer test-secret"}
    payload = {"topic": "Python", "description": "Custom task", "task_id": "t", "connection_id": "c" * 64}
    assert client.post("/api/integration/sessions", json=payload, headers=headers).status_code == 503
    assert client.post("/api/integration/sessions", json={**payload, "contract_version": 2}, headers=headers).status_code == 422
    assert client.post("/api/integration/sessions", json={**payload, "description": "x" * 4001}, headers=headers).status_code == 422
    assert client.get("/api/sessions").json() == []
    assert client.get("/api/integration/progress/" + "c" * 64, headers=headers).status_code == 404


def test_concurrent_launches_are_idempotent(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv("TUTOR_INTEGRATION_TOKEN", "test-secret")
    headers = {"Authorization": "Bearer test-secret"}
    payload = {"topic": "Python", "task_id": "t", "connection_id": "d" * 64, "progress": "competent"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post("/api/integration/sessions", json=payload, headers=headers), range(4)))
    assert all(r.status_code == 201 for r in responses)
    assert len({r.json()["session_id"] for r in responses}) == 1
    assert all(r.json()["progress"] == {"value": "competent", "revision": 0} for r in responses)
    assert len(client.get("/api/sessions").json()) == 1


def test_a_slow_session_save_cannot_overwrite_a_new_self_rating(client):
    s = create(client)
    old = main.load(s["id"])
    path = f"/api/sessions/{s['id']}/progress"
    assert client.patch(path, json={"value": "mastered", "expected_revision": 0}).status_code == 200
    old["sections"][0]["content"] += "\nA note edited earlier."
    main.save(old)
    assert client.get(path).json() == {"value": "mastered", "revision": 1}


def test_older_connected_lessons_start_once_without_overwriting_chat_or_assessment(client):
    s = create(client)
    old = main.load(s["id"])
    old["integration"] = {"task_id": "old-task"}
    main.save(old)
    first = client.get(f"/api/sessions/{s['id']}").json()
    assert len(first["messages"]) == 2
    assert first["questions"][0]["hint_used"] is False
    assert client.get(f"/api/sessions/{s['id']}").json()["messages"] == first["messages"]
    # A genuine conversation is retained, including a concurrent chat update.
    current = main.load(s["id"])
    current["messages"] = [{"id": "existing", "role": "user", "content": "Keep this", "timestamp": main.now()}]
    main.save(current)
    assert client.get(f"/api/sessions/{s['id']}").json()["messages"] == current["messages"]
    current["messages"] = []
    main.save(current)
    exam = client.post(f"/api/sessions/{s['id']}/assessments").json()
    assert client.get(f"/api/sessions/{s['id']}").json()["messages"] == []
    assert main.load(s["id"])["messages"] == []
    client.delete(f"/api/sessions/{s['id']}/assessments/{exam['active_assessment']['id']}")
    assert len(client.get(f"/api/sessions/{s['id']}").json()["messages"]) == 2


def test_starting_old_connected_chat_preserves_a_concurrent_edit(client):
    s = create(client)
    old = main.load(s["id"])
    old["integration"] = {"task_id": "old-task"}
    main.save(old)
    stale = main.load(s["id"])
    latest = main.load(s["id"])
    latest["messages"] = [{"id": "concurrent", "role": "user", "content": "A newer message", "timestamp": main.now()}]
    main.save(latest)
    assert main.start_connected_conversation(stale)["messages"] == latest["messages"]


def test_deletion_removes_saved_session_and_activity(client):
    s = create(client)
    base = f"/api/sessions/{s['id']}"
    client.post(base + "/heartbeat", json={"seconds": 30})
    assert client.delete(base).status_code == 204
    assert client.get(base).status_code == 404
    assert client.get("/api/sessions").json() == []


def test_ai_adapter_validates_structured_output_and_rejects_duplicates(client, monkeypatch):
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "completion", lambda *args, **kwargs: get_lesson("python-fundamentals"))
    s = create(client, "Python loops")
    assert s["source"] == "ai"
    duplicate = main.load(s["id"])["questions"][0]
    monkeypatch.setattr(ai, "completion", lambda *args, **kwargs: duplicate)
    assert client.post(f"/api/sessions/{s['id']}/questions", json={}).status_code == 502
    monkeypatch.setattr(ai, "completion", lambda *args, **kwargs: {"topic": "Incomplete"})
    assert client.post("/api/sessions", json={"topic": "Anything"}).status_code == 502
