from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import hmac
import hashlib
import json
import os
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()
from . import ai, provider, learning_progress, database, hosting, accounts
from .lessons import LESSONS, find_lesson, get_lesson

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("TUTOR_DB_PATH", str(ROOT / "data" / "morrow.db")))
WEIGHTS = {"Factual knowledge": 20, "Conceptual understanding": 30, "Practical application": 30, "Independent reasoning": 20}


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


def connect():
    return database.connect(DB_PATH)


def init_db(seed=True):
    with connect() as db:
        database.lock_schema(db)
        db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, data TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS activity (session_id TEXT PRIMARY KEY, seconds INTEGER NOT NULL DEFAULT 0)")
        learning_progress.init(db)
        if isinstance(db, database.PostgresConnection):
            db.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS owner_id TEXT NOT NULL DEFAULT 'legacy'")
        elif "owner_id" not in [row[1] for row in db.execute("PRAGMA table_info(sessions)").fetchall()]:
            db.execute("ALTER TABLE sessions ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'legacy'")
        db.execute("CREATE INDEX IF NOT EXISTS sessions_owner ON sessions(owner_id)")
        legacy_owner = os.getenv("TUTOR_LEGACY_OWNER_ID") if accounts.enabled() else "local"
        if legacy_owner:
            for sid, data in db.execute("SELECT id,data FROM sessions WHERE owner_id='legacy'").fetchall():
                session = json.loads(data)
                if accounts.enabled():
                    old_key = (session.get("integration") or {}).get("connection_id") or "session:" + sid
                    db.execute("INSERT INTO learning_progress (id,value,revision) SELECT ?,value,revision FROM learning_progress WHERE id=? ON CONFLICT(id) DO NOTHING", (legacy_owner + ":" + old_key, old_key))
                db.execute("UPDATE sessions SET owner_id=? WHERE id=? AND owner_id='legacy'", (legacy_owner, sid))
        first_run = db.execute("INSERT INTO metadata VALUES ('initialised', 'true') ON CONFLICT(key) DO NOTHING").rowcount == 1
    if first_run and seed and not accounts.enabled():
        for key in LESSONS:
            create_session(get_lesson(key), key, sample=True)


def load(sid):
    with connect() as db:
        row = db.execute("SELECT data, revision, seconds FROM sessions LEFT JOIN activity ON activity.session_id=sessions.id WHERE id=? AND owner_id=?", (sid, accounts.owner.get())).fetchone()
    if not row:
        raise HTTPException(404, "This learning session could not be found.")
    session = json.loads(row[0])
    session["studied_seconds"] = row[2] if row[2] is not None else session["studied_seconds"]
    session["_revision"] = row[1]
    return session


def save(session):
    revision = session.get("_revision", 0)
    document = {k: v for k, v in session.items() if k != "_revision"}
    document["updated_at"] = now()
    with connect() as db:
        changed = db.execute("UPDATE sessions SET data=?, revision=revision+1 WHERE id=? AND revision=? AND owner_id=?", (json.dumps(document), session["id"], revision, accounts.owner.get())).rowcount
    if not changed:
        raise HTTPException(409, "This session changed in another window. Refresh and try again.")
    session.update(document, _revision=revision + 1)


def opening_messages(session):
    """Start connected tutoring with the introduction already generated for this task."""
    request = f"Help me learn this task: {session['topic']}"
    if session["description"]:
        request += "\n\n" + session["description"]
    introduction = session["sections"][0]["content"]
    response = f"Let's begin **{session['topic']}**.\n\n{introduction}\n\nIn your own words, how would you explain the main idea so far?"
    timestamp = now()
    return [{"id": uid(), "role": "user", "content": request, "timestamp": timestamp},
            {"id": uid(), "role": "assistant", "content": response, "timestamp": timestamp}]


def start_connected_conversation(session):
    # Backfill older connected lessons, without replacing chat or bypassing an exam.
    for _ in range(2):
        if not session.get("integration") or session["messages"] or session["active_assessment"]:
            return session
        session["messages"] = opening_messages(session)
        try:
            save(session)
            return session
        except HTTPException as error:
            if error.status_code != 409:
                raise
            session = load(session["id"])
    return session


def create_session(lesson, key=None, sample=False, integration=None, initial_progress="not_learnt"):
    timestamp = now()
    bank = lesson.pop("practice")
    exam = lesson.pop("exam")
    for q in bank + exam:
        q["id"] = uid()
    first = bank.pop(0)
    session = dict(**lesson, id=uid(), lesson_key=key, sample=sample, source="sample" if key else "ai", created_at=timestamp,
                   updated_at=timestamp, difficulty="Foundational", questions=[first], question_bank=bank, exam_bank=exam,
                   messages=[], assessments=[], active_assessment=None, studied_seconds=0, integration=integration)
    if integration:
        session["messages"] = opening_messages(session)
    with connect() as db:
        # Concurrent launch retries return the same session without orphaning one.
        if integration and integration.get("connection_id"):
            database.lock_launch(db, integration["connection_id"])
            row = db.execute("SELECT session_id FROM connected_sessions WHERE connection_id=? AND context_hash=?", (integration["connection_id"], integration["context_hash"])).fetchone()
            if row:
                return load(row[0])
        db.execute("INSERT INTO sessions (id, data, owner_id) VALUES (?,?,?)", (session["id"], json.dumps(session), accounts.owner.get()))
        if integration and integration.get("connection_id"):
            db.execute("INSERT INTO connected_sessions VALUES (?,?,?)", (integration["connection_id"], integration["context_hash"], session["id"]))
        learning_progress.read(db, learning_progress.key(session), initial_progress)
    return session


def summary(s):
    answers = [q["answer"] for q in s["questions"] if q.get("answer")]
    with connect() as db:
        progress = learning_progress.read(db, learning_progress.key(s))
    return {k: s[k] for k in ("id", "topic", "category", "description", "icon", "color", "source", "sample", "created_at", "updated_at", "difficulty", "studied_seconds")} | {
        "answered": len(answers), "correct": sum(a["correct"] for a in answers),
        "assessments": s["assessments"], "active_assessment": bool(s["active_assessment"]),
        "objectives": s["objectives"], "assisted": sum(a["assisted"] for a in answers), "progress": progress,
    }


def public_question(q, exam=False, finished=False):
    result = {k: q[k] for k in ("id", "prompt", "options", "concept", "difficulty", "dimension")}
    if not exam:
        result.update(hint_used=q.get("hint_used", False), solution_used=q.get("solution_used", False), answer=q.get("answer"))
        if q.get("hint_used"):
            result["hint"] = q.get("hint") or "Eliminate options that conflict with the definition, then test the remaining choices."
    if finished or (not exam and (q.get("answer") or q.get("solution_used"))):
        result.update(correct=q["correct"], explanation=q["explanation"])
    return result


def public_session(s):
    result = summary(s)
    active = s["active_assessment"]
    result.update(scope=s["scope"], prerequisites=s["prerequisites"], sections=[] if active else s["sections"],
                  questions=[] if active else [public_question(q) for q in s["questions"]],
                  messages=[] if active else s["messages"],
                  active_assessment=({"id": active["id"], "started_at": active["started_at"], "questions": [public_question(q, exam=True) for q in active["questions"]], "answers": active["answers"]} if active else None),
                  remaining_sample_questions=len(s["question_bank"]), integration=s.get("integration"))
    return result


def learning_only(s):
    if s["active_assessment"]:
        raise HTTPException(409, "Finish or leave your assessment before using study tools.")


@asynccontextmanager
async def lifespan(app):
    hosting.validate()
    init_db()
    yield


app = FastAPI(title="Morrow Tutor", version="0.1.0", lifespan=lifespan)
app.middleware("http")(hosting.protect)
app.include_router(accounts.router)


class NewSession(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class Answer(BaseModel):
    option: int = Field(ge=0, le=3)


class ChatMessage(BaseModel):
    content: str = Field(min_length=1, max_length=6000)
    question_index: int = 0
    style: str = Field(default="Guided", pattern="^(Guided|Simple|In depth)$")


class NotesEdit(BaseModel):
    content: str = Field(min_length=1, max_length=40000)


class NextQuestion(BaseModel):
    instruction: str = Field(default="", max_length=1000)


class Heartbeat(BaseModel):
    seconds: int = Field(ge=1, le=60)


@app.get("/api/status")
def status():
    return {"provider_connected": ai.configured(), "model": provider.get_config().model if ai.configured() else None,
            "mode": "AI configured" if ai.configured() else "Sample lessons", "version": "0.1.0"}


@app.get("/api/provider")
def provider_settings():
    return provider.public()


@app.put("/api/provider")
def update_provider_settings(body: provider.ProviderSettings):
    return provider.save(body)


@app.post("/api/provider/models")
def available_provider_models(body: provider.ProviderConnection | None = None):
    if os.getenv("VERCEL") and body is not None:
        raise HTTPException(403, "AI settings are managed by this deployment.")
    config = provider.resolve(body, require_model=False) if body is not None else provider.get_config()
    return provider.list_models(config)


@app.post("/api/provider/test")
def test_provider_connection(body: provider.ProviderSettings | None = None):
    if os.getenv("VERCEL") and body is not None:
        raise HTTPException(403, "AI settings are managed by this deployment.")
    config = provider.resolve(body) if body is not None else provider.get_config()
    result = ai.completion([{"role": "user", "content": 'Return a JSON object with "ready" set to true.'}], json_mode=True, provider_config=config)
    if not isinstance(result, dict):
        raise HTTPException(502, "The selected model did not return a JSON object. Select a model with JSON-mode support.")
    return {"ok": True, "model": config.model}


@app.get("/api/sessions")
def sessions():
    with connect() as db:
        rows = db.execute("SELECT data, seconds FROM sessions LEFT JOIN activity ON activity.session_id=sessions.id WHERE owner_id=?", (accounts.owner.get(),)).fetchall()
    items = []
    for data, seconds in rows:
        s = json.loads(data)
        if seconds is not None:
            s["studied_seconds"] = seconds
        items.append(summary(s))
    return sorted(items, key=lambda s: s["updated_at"], reverse=True)


@app.post("/api/sessions", status_code=201)
def new_session(body: NewSession):
    topic = body.topic.strip()
    if not topic:
        raise HTTPException(422, "Enter a topic to get started.")
    key = find_lesson(topic)
    # A custom scope requires an AI provider; never silently ignore the description.
    if body.description.strip() and not ai.configured():
        raise HTTPException(503, "Custom learning goals need an AI provider. Clear the description to try this sample lesson, or connect a provider in Settings.")
    lesson = ai.generate_lesson(topic, body.description) if ai.configured() else get_lesson(key) if key else None
    if lesson is None:
        raise HTTPException(503, "This topic needs an AI provider. Connect one in Settings, or try Neural networks, Python fundamentals, or Linear algebra.")
    return public_session(create_session(lesson, None if ai.configured() else key))


@app.get("/api/sessions/{sid}")
def session(sid: str):
    return public_session(start_connected_conversation(load(sid)))


@app.get("/api/sessions/{sid}/progress")
def session_progress(sid: str):
    s = load(sid)
    with connect() as db:
        return learning_progress.read(db, learning_progress.key(s))


@app.patch("/api/sessions/{sid}/progress")
def rate_session(sid: str, body: learning_progress.ProgressEdit):
    s = load(sid)
    with connect() as db:
        return learning_progress.edit(db, learning_progress.key(s), body)


@app.delete("/api/sessions/{sid}", status_code=204)
def delete_session(sid: str):
    load(sid)
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE id=?", (sid,))
        db.execute("DELETE FROM activity WHERE session_id=?", (sid,))
        db.execute("DELETE FROM connected_sessions WHERE session_id=?", (sid,))


@app.post("/api/sessions/{sid}/heartbeat")
def heartbeat(sid: str, body: Heartbeat):
    s = load(sid)
    # Keep activity separate so a heartbeat cannot invalidate a slow AI request
    # or be overwritten by a note/chat update that began earlier.
    with connect() as db:
        db.execute("INSERT INTO activity (session_id, seconds) VALUES (?,?) ON CONFLICT(session_id) DO UPDATE SET seconds=activity.seconds+?", (sid, s["studied_seconds"] + body.seconds, body.seconds))
        seconds = db.execute("SELECT seconds FROM activity WHERE session_id=?", (sid,)).fetchone()[0]
    return {"studied_seconds": seconds}


@app.post("/api/sessions/{sid}/questions")
def next_question(sid: str, body: NextQuestion):
    s = load(sid)
    learning_only(s)
    if ai.configured():
        q = ai.generate_question(s, body.instruction)
        q["id"] = uid()
    elif s["question_bank"]:
        difficulty = {"Foundational": 0, "Intermediate": 1, "Advanced": 2}
        target = difficulty[s["difficulty"]]
        index = min(range(len(s["question_bank"])), key=lambda i: abs(difficulty[s["question_bank"][i]["difficulty"]] - target))
        q = s["question_bank"].pop(index)
    else:
        raise HTTPException(409, "You’ve completed the sample question bank. Review your answers, take an assessment, or connect AI for more questions.")
    s["questions"].append(q)
    save(s)
    return public_session(s)


def get_question(s, qid):
    q = next((q for q in s["questions"] if q["id"] == qid), None)
    if not q:
        raise HTTPException(404, "Question not found.")
    return q


@app.post("/api/sessions/{sid}/questions/{qid}/answer")
def answer_question(sid: str, qid: str, body: Answer):
    s = load(sid)
    learning_only(s)
    q = get_question(s, qid)
    if q.get("answer"):
        raise HTTPException(409, "This question already has an answer. Try a new question.")
    q["answer"] = {"option": body.option, "correct": body.option == q["correct"], "assisted": bool(q.get("hint_used") or q.get("solution_used")), "timestamp": now()}
    recent = [q["answer"] for q in s["questions"] if q.get("answer")][-3:]
    independent = sum(a["correct"] and not a["assisted"] for a in recent)
    s["difficulty"] = "Advanced" if len(recent) == 3 and independent == 3 else "Intermediate" if independent >= 2 else "Foundational"
    save(s)
    return public_session(s)


@app.post("/api/sessions/{sid}/questions/{qid}/{action}")
def assistance(sid: str, qid: str, action: str):
    if action not in ("hint", "solution"):
        raise HTTPException(404, "Unknown action.")
    s = load(sid)
    learning_only(s)
    q = get_question(s, qid)
    q[f"{action}_used"] = True
    save(s)
    return public_session(s)


@app.patch("/api/sessions/{sid}/notes/{section_id}")
def edit_notes(sid: str, section_id: str, body: NotesEdit):
    s = load(sid)
    learning_only(s)
    section = next((v for v in s["sections"] if v["id"] == section_id), None)
    if not section:
        raise HTTPException(404, "Note section not found.")
    section["content"] = body.content
    save(s)
    return public_session(s)


@app.post("/api/sessions/{sid}/chat")
def send_message(sid: str, body: ChatMessage):
    s = load(sid)
    learning_only(s)
    text = body.content.strip()
    if not text:
        raise HTTPException(422, "Write a message first.")
    q = s["questions"][max(0, min(body.question_index, len(s["questions"]) - 1))]
    # Tutor consultation counts as assistance for the active unanswered question.
    if not q.get("answer"):
        q["hint_used"] = True
    if ai.configured():
        response = ai.chat(s, text, body.question_index, body.style)
    else:
        lowered = text.lower()
        section = next((section for section in s["sections"] if section["title"].lower() in lowered), None)
        if any(word in lowered for word in ("solution", "walk", "answer", "solve")):
            response = f"Let’s work through the current question.\n\n**{q['prompt']}**\n\n{q['explanation']}\n\nThe correct choice is **{q['options'][q['correct']]}**. Can you explain why one of the other options would be wrong?"
        elif section:
            response = f"Let’s revisit **{section['title']}**.\n\n{section['content']}\n\nWhich step would you like to unpack?"
        elif "hint" in lowered:
            response = q.get("hint") or f"Start with the definition of **{q['concept']}** in your study notes. Which options contradict it?"
        else:
            response = f"This sample tutor can walk through the active question or revisit a note section. For open-ended conversation, connect an AI provider in Settings.\n\nFor now, let’s focus on **{q['concept']}**: {q.get('hint') or 'Which option best matches the definition in your notes?'}\n\nWhat is your first thought?"
    s["messages"].extend([{"id": uid(), "role": "user", "content": text, "timestamp": now()}, {"id": uid(), "role": "assistant", "content": response, "timestamp": now()}])
    save(s)
    return public_session(s)


@app.post("/api/sessions/{sid}/assessments")
def start_assessment(sid: str):
    s = load(sid)
    if s["active_assessment"]:
        return public_session(s)
    if s["assessments"]:
        raise HTTPException(409, "This lesson’s assessment has already been completed. Start a new topic session for another assessment; previously seen questions cannot establish independent mastery again.")
    s["active_assessment"] = {"id": uid(), "started_at": now(), "questions": deepcopy(s["exam_bank"]), "answers": {}}
    save(s)
    return public_session(s)


@app.put("/api/sessions/{sid}/assessments/{aid}/answers/{qid}")
def assessment_answer(sid: str, aid: str, qid: str, body: Answer):
    s = load(sid)
    active = s["active_assessment"]
    if not active or active["id"] != aid:
        raise HTTPException(404, "Active assessment not found.")
    if qid not in {q["id"] for q in active["questions"]}:
        raise HTTPException(404, "Assessment question not found.")
    active["answers"][qid] = body.option
    save(s)
    return public_session(s)


@app.delete("/api/sessions/{sid}/assessments/{aid}", status_code=204)
def cancel_assessment(sid: str, aid: str):
    s = load(sid)
    if not s["active_assessment"] or s["active_assessment"]["id"] != aid:
        raise HTTPException(404, "Active assessment not found.")
    s["active_assessment"] = None
    save(s)


@app.post("/api/sessions/{sid}/assessments/{aid}/submit")
def submit_assessment(sid: str, aid: str):
    s = load(sid)
    active = s["active_assessment"]
    if not active or active["id"] != aid:
        raise HTTPException(404, "Active assessment not found.")
    if len(active["answers"]) != len(active["questions"]):
        raise HTTPException(422, "Answer every question before submitting your assessment.")
    results = []
    for q in active["questions"]:
        correct = active["answers"][q["id"]] == q["correct"]
        results.append(public_question(q, exam=True, finished=True) | {"selected": active["answers"][q["id"]], "is_correct": correct, "weight": WEIGHTS[q["dimension"]]})
    score = sum(q["weight"] for q in results if q["is_correct"])
    result = {"id": aid, "score": score, "classification": "Master" if score >= 85 else "Competent" if score >= 60 else "Not confident",
              "confidence": "Limited", "confidence_note": "A short, four-question multiple-choice check gives limited evidence. It does not verify open-ended reasoning or practical performance.",
              "questions": results, "strengths": list(dict.fromkeys(q["concept"] for q in results if q["is_correct"])),
              "weaknesses": list(dict.fromkeys(q["concept"] for q in results if not q["is_correct"])),
              "completed_at": now(), "duration_seconds": max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(active["started_at"])).total_seconds())),
              "studied_seconds": s["studied_seconds"]}
    s["assessments"].append(result)
    s["active_assessment"] = None
    save(s)
    return {"session": public_session(s), "result": result}


@app.get("/api/sessions/{sid}/export")
def export(sid: str):
    s = load(sid)
    learning_only(s)
    return {"version": 1, "exported_at": now(), "session": public_session(s)}


class ConnectedSession(NewSession):
    task_id: str = Field(min_length=1, max_length=200)
    knowledge_node_id: str | None = Field(default=None, max_length=200)
    contract_version: int = Field(default=1, ge=1, le=1)
    connection_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    progress: learning_progress.Level = "not_learnt"


def require_integration(authorization):
    token = os.getenv("TUTOR_INTEGRATION_TOKEN", "")
    if not token or not hmac.compare_digest(authorization or "", f"Bearer {token}"):
        raise HTTPException(401, "A valid integration token is required.")


class SharedCompletion(BaseModel):
    input: str = Field(min_length=1, max_length=200000)
    instructions: str = Field(min_length=1, max_length=30000)


@app.get("/api/integration/provider")
def shared_provider(authorization: str | None = Header(default=None)):
    require_integration(authorization)
    return provider.public()


@app.put("/api/integration/provider")
def save_shared_provider(body: provider.ProviderSettings, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    return provider.save(body)


@app.post("/api/integration/provider/test")
def test_shared_provider(body: provider.ProviderSettings, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    return test_provider_connection(body)


@app.post("/api/integration/completion")
def shared_completion(body: SharedCompletion, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    return {"answer": ai.completion([{"role": "system", "content": body.instructions}, {"role": "user", "content": body.input}])}


@app.post("/api/integration/sessions", status_code=201)
def connected_session(body: ConnectedSession, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    context_hash = hashlib.sha256(json.dumps([body.topic, body.description], ensure_ascii=False).encode()).hexdigest()
    integration = {"task_id": body.task_id, "knowledge_node_id": body.knowledge_node_id}
    if body.connection_id:
        integration.update(connection_id=body.connection_id, context_hash=context_hash)
        with connect() as db:
            row = db.execute("SELECT session_id FROM connected_sessions WHERE connection_id=? AND context_hash=?", (body.connection_id, context_hash)).fetchone()
        if row:
            s = load(row[0])
            return connected_response(s)
    topic = body.topic.strip()
    if not topic:
        raise HTTPException(422, "Enter a topic to get started.")
    if body.description.strip() and not ai.configured():
        raise HTTPException(503, "Custom learning goals need an AI provider. Connect a provider in Tutor Settings, then retry from the roadmap.")
    key = find_lesson(topic)
    lesson = ai.generate_lesson(topic, body.description) if ai.configured() else get_lesson(key) if key else None
    if lesson is None:
        raise HTTPException(503, "This task needs an AI provider. Connect one in Tutor Settings, then retry from the roadmap.")
    # Keep the submitted task context verbatim, even if AI suggests a different title.
    lesson.update(topic=body.topic, description=body.description)
    s = create_session(lesson, None if ai.configured() else key, integration=integration, initial_progress=body.progress)
    return connected_response(s)


def connected_response(s):
    with connect() as db:
        progress = learning_progress.read(db, learning_progress.key(s))
    return {"contract_version": 1, "session_id": s["id"], "url": f"/?session={s['id']}", "progress": progress}


@app.get("/api/integration/progress/{connection_id}")
def connected_progress(connection_id: str, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    with connect() as db:
        if not db.execute("SELECT 1 FROM connected_sessions JOIN sessions ON sessions.id=connected_sessions.session_id WHERE connection_id=? AND owner_id=?", (connection_id, accounts.owner.get())).fetchone():
            raise HTTPException(404, "No connected progress exists yet. Open this task in the tutor first.")
        return {"contract_version": 1, "progress": learning_progress.read(db, learning_progress.owned(connection_id))}


@app.put("/api/integration/progress/{connection_id}")
def update_connected_progress(connection_id: str, body: learning_progress.ProgressEdit, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    with connect() as db:
        if not db.execute("SELECT 1 FROM connected_sessions JOIN sessions ON sessions.id=connected_sessions.session_id WHERE connection_id=? AND owner_id=?", (connection_id, accounts.owner.get())).fetchone():
            raise HTTPException(404, "No connected progress exists yet. Open this task in the tutor first.")
        return {"contract_version": 1, "progress": learning_progress.edit(db, learning_progress.owned(connection_id), body)}


@app.get("/api/integration/sessions/{sid}/results")
def integration_results(sid: str, authorization: str | None = Header(default=None)):
    require_integration(authorization)
    s = load(sid)
    if not s.get("integration"):
        raise HTTPException(404, "No roadmap association for this session.")
    return {"session_id": sid, **s["integration"], "assessments": s["assessments"], "progress": connected_response(s)["progress"], "contract_version": 1}


if (ROOT / "dist").exists():
    app.mount("/assets", StaticFiles(directory=ROOT / "dist" / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(ROOT / "dist" / "index.html")

    @app.get("/favicon.svg")
    def favicon():
        return FileResponse(ROOT / "dist" / "favicon.svg")
