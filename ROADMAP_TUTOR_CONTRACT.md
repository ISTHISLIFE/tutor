# Roadmap ↔ Tutor contract, version 1

Both repositories carry this contract so they can be developed and deployed independently. The roadmap adapter is `src/tutor-integration.mjs`; the tutor exposes the endpoints in `server/main.py` and stores self-ratings through `server/learning_progress.py`. Neither app imports the other's implementation or reads its database.

## Authentication and identity

Every `/api/integration/*` request requires `Authorization: Bearer <TUTOR_INTEGRATION_TOKEN>`. Only trusted servers hold that token. Browser requests go through the roadmap's existing origin/account checks. The browser launch URL contains an opaque session ID and no task description, account credential, or integration token.

The roadmap computes a SHA-256 `connection_id` from contract namespace, deployment/account scope, workspace ID, and shared knowledge-topic ID. Task placement IDs, titles and descriptions do not define shared progress. Explicitly linked placements therefore share a rating; unrelated tasks with matching titles do not. Moving or renaming a task keeps its progress identity. Changing deployment origin, account, workspace ID, or knowledge-topic identity creates a separate connection. Migrating hosts while preserving connections requires an explicit identity migration.

With `TUTOR_AUTH=supabase`, both apps use the same Supabase identity project. Session/progress bridge calls must additionally send `X-Tutor-User-Token: <signed-in-user-access-token>`. Tutor verifies that token with Supabase and scopes all lesson reads, writes and progress to its user ID. The server integration token alone cannot access personal lessons. Shared provider/completion integration calls remain server-only and do not select a user's records. The roadmap adapter forwards the user token exclusively server-to-server; no credential is placed in the launch URL.

Tutor browser APIs require their own HttpOnly Supabase session cookie and enforce lesson ownership. Sign into both sites using the same account; embedded browsers that block third-party cookies should use the standalone tutor sign-in link. Without `TUTOR_AUTH=supabase`, local single-user and optional legacy shared-pilot authentication remain supported. Hosted frame ancestors must explicitly include the roadmap HTTPS origin. See `ACCOUNT_SETUP.md` for the required environment and provider setup.

## Launch or resume

`POST /api/integration/sessions`

```json
{
  "contract_version": 1,
  "connection_id": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "task_id": "placement-42",
  "knowledge_node_id": "topic-42",
  "topic": "Vectors",
  "description": "Explain vector addition geometrically.",
  "progress": "learning"
}
```

`topic` is the saved task title (1–200 characters); `description` is its full learning objective (0–4,000 characters). No truncation or second user submission occurs. A custom description requires a configured tutor AI provider; failure returns 503 rather than substituting unrelated sample content. The generated session preserves the submitted title and description verbatim.

Response (201):

```json
{
  "contract_version": 1,
  "session_id": "opaque-session-id",
  "url": "/?session=opaque-session-id",
  "progress": {"value": "learning", "revision": 0}
}
```

A connection plus identical title/description resumes the same session, including after retries or process restarts. A changed title/description creates a fresh lesson. All sessions for a connection share its self-rating; existing notes and assessment evidence remain attached to their original sessions. Deleting a session clears its launch mapping but keeps connection progress. Reopening can create a replacement session with the retained grade. For legacy callers, `contract_version` defaults to 1 and `connection_id` may be omitted, creating a fresh session per launch.

The roadmap builds the browser URL from its configured `ATLAS_TUTOR_URL` and the validated `session_id`; it does not follow arbitrary URLs supplied in a response. The API origin can differ from the browser origin (for example, FastAPI port 8000 and Vite port 5173).

## Self-ratings

| API value | User-facing label | Roadmap persisted status |
| --- | --- | --- |
| `not_learnt` | Not learnt | `new` |
| `learning` | Learning | `learning` |
| `competent` | Competent | `confident` (legacy name retained for backups) |
| `mastered` | Mastered | `mastered` |

Roadmap learning ratings are the task progress control. A newly chosen Competent or Mastered rating marks the task complete for subject totals and prerequisite unlocking; Not learnt or Learning makes it unfinished. Existing saved completion flags remain readable until a rating is changed. Review dates and tutor assessment classifications remain separate.

`GET /api/integration/progress/{connection_id}` returns:

```json
{"contract_version": 1, "progress": {"value": "learning", "revision": 2}}
```

`PUT /api/integration/progress/{connection_id}` takes:

```json
{"value": "competent", "expected_revision": 2}
```

It returns the same envelope with revision 3. An unknown connection returns 404. A stale expected revision returns 409 without changing the saved rating. Revisions increase monotonically and are independent of lesson/session document revisions so slow AI or note requests cannot overwrite a rating. Self-ratings persist in SQLite and survive process restarts.

Tutor browser UI uses `GET` and `PATCH /api/sessions/{session_id}/progress`; the GET returns `{value, revision}` directly, and PATCH accepts the same edit shape. Session details and summaries also include `progress`. `/api/integration/sessions/{session_id}/results` retains its existing evidence fields and adds `contract_version` and `progress`.

## Roadmap synchronization

`POST /api/tutor-session` on Atlas accepts `{action: "launch" | "sync", topicId, baseRevision, resolution?: "local" | "remote"}`. Atlas verifies its account, origin, saved task and workspace revision before calling the tutor. Responses carry mapped `status`, `{connectionId, value, revision}` as `progress`, a `conflict` flag, and a browser `url` for launch.

The roadmap saves the last synchronized value/revision on the shared knowledge record as `tutorProgress`. A local status different from that value is a durable pending edit. If only the tutor changed, pull its rating. If only Atlas changed, push using the tutor's expected revision. If both changed to different values, preserve both and ask the learner which to keep. Applying a response checks that the task identity and local rating have not changed while the request was in flight. Workspace writes retain their existing optimistic revision checks.

Atlas retries linked progress on focus, task selection, and every 15 seconds when visible and idle. It pauses background polling during text entry and dialogs. Offline/push failures retain the saved local rating for retry; concurrent edits require a choice in task details. Tutor refreshes its rating on focus and every 15 seconds. Synchronization requires the roadmap to be open; there are no outbound webhooks or background workers. A roadmap revision conflict still requires reloading that tab before further saves.

## Compatibility and verification

Version 1 clients accept additive response fields, validate progress enums/revisions, and reject unknown contract versions. Preserve current fields and meanings in compatible releases. A breaking change requires a new contract version and explicit support in both adapters; deploy a server supporting the old and new versions before updating clients. Do not couple repository heads or silently merge incompatible shapes.

Run each repository's tests and build before updates; their CI workflows run these checks independently. To exercise both real servers together, install both repositories' dependencies and run from the roadmap checkout:

```powershell
npm run test:integration -- C:/path/to/tutor
```

This uses disposable JSON/SQLite files, random tokens and loopback ports, with sample lessons and no real model calls. It verifies launch/resume, both rating directions, conflicts, process restart persistence, changed task context, and provider errors. Run it against the two revisions intended for deployment. Back up existing workspace and tutor data before upgrading.


## Shared provider settings (additive v1 extension)

All routes require the same server-only Bearer integration token:

- `GET /api/integration/provider`: credential-free provider metadata.
- `PUT /api/integration/provider`: persist Tutor ProviderSettings, including `protocol` (`chat` or `responses`). An omitted/blank `api_key` retains the key only for the same endpoint; `clear_api_key` explicitly removes it.
- `POST /api/integration/provider/test`: check draft settings without saving them.
- `POST /api/integration/completion`: `{input, instructions}` returns `{answer}` using the saved provider; no credentials are returned.

Connected local roadmaps use these operations by default. Tutor owns the active shared credential store; edits from either app apply immediately and persist across session and process restarts. `ATLAS_SHARED_AI=false` keeps the standalone roadmap provider. Older tutor versions without these endpoints must be upgraded alongside the roadmap or use that opt-out. These endpoints retain the local single-user access boundary described above.
