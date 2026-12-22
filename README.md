# Morrow · AI Tutor

A standalone learning app built from the AI Tutor System outline. The workspace contains Practice, Tutor, and Notes panels, with only Home and Settings outside them. Home creates a topic; Settings contains saved topics, assessments, progress, exports, learning goals, layout controls, and provider preferences. The interface is built with React and TypeScript; FastAPI owns session state: SQLite for local development, hosted PostgreSQL with Supabase accounts for per-user cloud storage. See [ACCOUNT_SETUP.md](ACCOUNT_SETUP.md) for Google, GitHub and email sign-in.

## Run locally

Requires Node.js 22.12+ and Python 3.11+. From this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
npm run dev
```

Open **http://127.0.0.1:5173**. The API runs at **http://127.0.0.1:8000**. No API key is needed for the three sample lessons. The first run creates sample learning spaces for Neural networks, Python fundamentals, and Linear algebra. All activity starts at zero.

To serve a production build from FastAPI:

```powershell
npm run build
npm start
```

Then open **http://127.0.0.1:8000**. Restart the backend after rebuilding the frontend.

## Connect an AI provider

Open **Settings → General → AI provider**. Select OpenAI, OpenRouter, Ollama, or Custom (OpenAI-compatible), then enter the base URL and API key. The model dropdown loads the provider's live `/models` catalog after typing pauses, including when using an existing saved key. Choose a model, then press **Test connection** and **Save**. A local provider can use the no-key option. Changes apply immediately; restarting the app is unnecessary.

**Refresh** reloads the catalog. **Enter ID** supports providers that do not offer model discovery. Changing the URL or credentials cancels outdated catalog requests so models from a previous provider cannot replace the new list. Discovery does not save credentials or change the selected model. A provider's model list may include models without the chat or JSON capabilities required by lessons; use Test connection to verify the selected model.

Testing checks the current form without saving it, including whether the selected model can return JSON. Saving stores the configuration on the server at `data/provider.json` (or `TUTOR_PROVIDER_CONFIG_PATH`). Connected roadmap apps share this provider automatically: save once in either app to update both, including the API format. Settings survive sign-out and server restarts. A blank key retains an existing credential for the same base URL. Changing the endpoint requires a new key; the app never reuses a saved key at a different endpoint. **Remove saved key**, followed by **Save**, removes the credential and disables AI. Turning off **Enable AI** retains the configuration while returning to sample lessons.

The server never returns the saved key to the browser. Windows protects saved keys with the current server account's DPAPI credentials. Other platforms store the key in a file restricted to its owner (mode 0600). Keep this local app and its data directory private. Windows-encrypted settings must be read under the same Windows account.

Environment variables remain available as a fallback when no configuration has been saved through Settings:

```powershell
Copy-Item .env.example .env
```

Edit `.env`, then restart the server when using environment configuration:

```dotenv
TUTOR_API_BASE=https://api.openai.com/v1
TUTOR_API_KEY=your-api-key
TUTOR_MODEL=gpt-4.1-mini
```

Choose Chat Completions or Responses in **API format**. The adapter defaults to the [Chat Completions API](https://developers.openai.com/api/reference/resources/chat), including JSON mode for structured lessons and practice questions. Use any compatible model that supports these features. Provider presets follow the [OpenRouter API](https://openrouter.ai/docs/api-reference/overview) and [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility) documentation. Saving configuration alone does not verify connectivity; use Test connection to check the form.

For a compatible local model, set its `/v1` endpoint, installed model name, and `TUTOR_LOCAL_PROVIDER=true`. If using Docker to reach a host-local provider, use `host.docker.internal` instead of `127.0.0.1`.

With a provider configured, topic creation generates a validated topic profile, notes, practice questions, and a separate assessment. Tutor messages receive topic context, notes, the active practice question, and recent conversation history. New practice questions adapt to recent independent performance and are checked against existing practice and assessment prompts.

Without a provider, sample content is hand-written and tutor replies use explicit lesson templates. Unsupported topics and custom learning goals produce an actionable message; the app does not simulate AI output. Each sample has six practice questions and a four-question assessment.

## What works

- Minimal topic creation form with optional context.
- Saved topics inside Settings, with search, JSON export, and deletion with confirmation.
- Independent scrolling of practice, tutor, and notes; mouse and keyboard panel resizing on desktop; stacked panels on mobile.
- Markdown notes with tables, code, and KaTeX mathematics; collapsible sections, learning objectives, explicit editing, and Markdown download.
- Multiple-choice practice with history navigation, server-side grading, hints, worked solutions, and assisted-versus-independent tracking.
- Contextual tutoring, note discussion, and configurable teaching style.
- Adaptive question selection: two recent independent correct answers move practice to Intermediate; three move it to Advanced. Errors or assistance bring it back toward foundational work.
- Separate unseen assessment questions. The API withholds their answer keys and blocks notes, chat, exports, and practice help while an assessment is active.
- Assessment answers persist across reloads. Submission requires all answers, grades once, and restores study tools.
- Weighted scoring: factual knowledge 20%, conceptual understanding 30%, practical application 30%, independent reasoning 20%. Classifications: Not confident <60%, Competent 60–84%, Master ≥85%.
- Results with per-question feedback, strengths, gaps, and limited-confidence wording. Completed assessments cannot be retaken using already exposed questions in the same session.
- Progress inside Settings with historical results, dimensional accuracy, study time, practice accuracy, and independent answer counts.
- Authenticated roadmap session launch and result polling (see below).
- Home and Settings navigation, keyboard access to saved topics (`Ctrl/Cmd + K`), dialog focus handling, visible focus indicators, and reduced-motion support. No branding, illustrations, slogans, or welcome copy in the interface.

## Persistence and assessment limits

The database lives at `data/morrow.db` (override with `TUTOR_DB_PATH`). Back up the database while the app is stopped. Teaching preferences are stored in browser local storage. Topic notes change only through explicit edits. Session mutations use revision checks to prevent silently overwriting another window's work. Activity is stored separately so it cannot collide with slow AI requests.

Study time accrues every 30 seconds while a workspace tab is visible. It is an activity estimate, not a measure of attention. The last partial interval may not be counted on close. Multiple simultaneously visible tabs can overcount time.

Each assessment contains four multiple-choice questions, one per dimension. Its confidence is explicitly **Limited**: this does not establish verified competency, open-ended reasoning, practical coding ability, or durable retention. Scores reflect the questions actually answered. AI-generated educational content may contain errors; review important material independently.

This is a **single-user MVP**. A separate Vercel private-pilot deployment uses hosted Postgres and a shared pilot login; see [DEPLOYMENT.md](DEPLOYMENT.md). Local mode remains available. It does not include accounts, cross-device sync, multi-user authorization, or production hardening. Bind to localhost. When a cloud provider is enabled, session context is sent to that provider. Keep credentials and the database out of source control.

## Roadmap integration

[Atlas roadmap](https://github.com/ISTHISLIFE/knowledgemap) can now launch a task directly into a prepared tutor lesson. Configure the matching token below on both servers. On Atlas, set `ATLAS_TUTOR_API_URL=http://127.0.0.1:8000` and `ATLAS_TUTOR_URL=http://127.0.0.1:5173` for local development (use port 8000 for both with a production build). Restart both apps after editing `.env`. Configure a provider in Tutor Settings for tasks with custom descriptions.

The **Learning progress** selector beside Home and Settings saves a self-rating: **Not learnt**, **Learning**, **Competent**, or **Mastered**. It is independent of assessment classification and works for standalone topics too. Connected lessons share this rating with their originating roadmap topic. Keep Atlas open for automatic sync; it refreshes on focus and every 15 seconds when visible and idle. Conflicting changes offer a choice in Atlas task details. Tutor refreshes its selector on focus and every 15 seconds.

An unchanged task resumes the same session, including notes and practice. A changed task title or description starts a new session while retaining its shared self-rating. Changing a task description never silently replaces existing lesson notes. Old standalone sessions gain a default **Not learnt** rating when first read. No manual database migration is required; new tables are added on startup.

Connected lessons begin the Tutor conversation automatically with the submitted task and its description, followed by the introduction from the prepared lesson and a guiding question. This reuses generated lesson content without a second AI request. Older connected lessons with empty conversations receive the same opening once when opened; existing chat and active assessments are preserved.

The versioned contract and compatibility rules are in [ROADMAP_TUTOR_CONTRACT.md](ROADMAP_TUTOR_CONTRACT.md). The browser API remains single-user: the integration token authenticates server calls, and does not add user accounts or session authorization. Public multi-user deployment requires those features and user-bound browser launch grants.

Set a high-entropy `TUTOR_INTEGRATION_TOKEN` in `.env`. Trusted local server integrations use it as a Bearer token.

```http
POST /api/integration/sessions
Authorization: Bearer YOUR_TOKEN
Content-Type: application/json

{
  "task_id": "task-42",
  "knowledge_node_id": "knowledge-3",
  "topic": "Neural networks",
  "description": "",
  "contract_version": 1,
  "connection_id": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "progress": "not_learnt"
}
```

The response contains `contract_version`, `session_id`, a relative `url`, and `progress: {value, revision}`. `connection_id` is optional for older clients; omit it for a fresh session per request. When supplied, it must contain exactly 64 lowercase hexadecimal characters. Open the returned URL in Morrow to begin learning. After assessment completion, poll:

```http
GET /api/integration/sessions/{session_id}/results
Authorization: Bearer YOUR_TOKEN
```

The result includes originating identifiers and assessment evidence, score, classification, confidence, strengths, knowledge gaps, timestamps, and study duration. This pull-based contract avoids unsolicited outbound requests and webhook delivery loss. The tutor never accesses the roadmap database. Full per-user association verification and durable authenticated webhooks are future production work.

Interactive API documentation: **http://127.0.0.1:8000/docs**.

## Validation

```powershell
npm test
npm run build
npm audit --omit=dev
```

Tests exercise persistence, hidden answer keys, independent versus assisted practice, adaptive difficulty, note editing, question-bank exhaustion, assessment isolation, weighted scoring, duplicate submission, assessment resume/cancel, overlapping activity updates, stale mutation rejection, provider configuration persistence, key protection and redaction, endpoint switching, draft connection checks, runtime model selection, provider output validation, authenticated integration, and deletion. They use temporary storage and never contact a real model provider.

## Docker

```powershell
docker compose up --build -d
```

Open **http://127.0.0.1:8000**. A named volume persists sessions. Docker packaging is provided; validate it on a Docker-enabled host before deployment.

## Next production milestones

The core learning loop is implemented. The larger product roadmap also calls for token streaming, short-answer and coding rubrics, source-grounded generation, richer misconception tracking, stronger assessment coverage and reliability, note regeneration, cross-device accounts, PostgreSQL/pgvector migration, and reliable per-user webhooks. Those are not implied by the current MVP.

Implementation references: [FastAPI](https://fastapi.tiangolo.com/tutorial/), [Vite](https://vite.dev/guide/), and the [Chat Completions reference](https://developers.openai.com/api/reference/resources/chat).

For a separate Vercel launch, follow [DEPLOYMENT.md](DEPLOYMENT.md). The hosted pilot uses durable Postgres and environment-managed API credentials; it never stores progress in an ephemeral SQLite file.
