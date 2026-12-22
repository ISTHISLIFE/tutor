# Deploy the tutor as a separate Vercel project

Production uses **personal Supabase accounts** when `TUTOR_AUTH=supabase`. Lessons and ratings are stored per user in external PostgreSQL. Start with [ACCOUNT_SETUP.md](ACCOUNT_SETUP.md) for Google, GitHub and email configuration. The roadmap and tutor remain independent repositories and Vercel projects. Legacy shared-pilot settings below apply only when personal accounts are disabled.

## Project settings

1. Import this repository into Vercel. Select the **FastAPI** framework, repository root, and Python 3.12. Use the branch containing the deployment preparation commits.
2. Keep the Output Directory unset. `app.py` exports the FastAPI app. `pyproject.toml` installs/builds the React frontend with `npm ci && npm run build`; the backend serves `dist/index.html` and its assets. Do not select the Vite-only preset: the Python API must be deployed too.
3. Add a Postgres database (Neon via Vercel Marketplace, or a separate hosted Postgres database). Use its **pooled connection URL** and a database dedicated to the tutor. Supabase Postgres can also be used with a dedicated database/schema access role. Do not put tutor tables in a browser-exposed schema without restricting access. The tutor uses server credentials, not the roadmap's Supabase publishable key.
4. Add the required environment variables below to the Production environment. Use a separate disposable database/password for Preview. Deploy after configuring them. No local database, API key file or `.env` is uploaded.

| Variable | Value |
| --- | --- |
| `TUTOR_DATABASE_URL` | Hosted Postgres connection URL. `DATABASE_URL` is accepted as a fallback for Marketplace integrations. Required on Vercel; SQLite fallback is deliberately refused. |
| `TUTOR_AUTH` | `supabase` for personal accounts. Configure the shared identity project as described in ACCOUNT_SETUP.md. |
| `TUTOR_PILOT_USER` | Legacy shared-pilot login name; defaults to `pilot`. Ignored in personal account mode. |
| `TUTOR_PILOT_PASSWORD` | Legacy shared-pilot password of at least 24 characters. Required on Vercel only when personal accounts are disabled. Store in Vercel secrets/environment settings and share privately with pilot users. |
| `TUTOR_API_BASE` | Provider API root, e.g. `https://api.openai.com/v1` or `https://openrouter.ai/api/v1`. |
| `TUTOR_API_KEY` | Server-side provider credential. Optional for sample lessons; required for custom topics and AI replies. |
| `TUTOR_MODEL` | Exact provider model ID. |
| `TUTOR_API_PROTOCOL` | `chat` (default) or `responses`. |
| `TUTOR_INTEGRATION_TOKEN` | Optional random server-only token matching the roadmap project; omit for standalone use. |
| `TUTOR_FRAME_ANCESTORS` | Optional exact HTTPS roadmap origin, without a trailing slash; space-separated origins allowed. Empty means no embedding on Vercel. |

The browser prompts for the pilot username and password over HTTPS. All dynamic routes, session reads/writes, provider settings and API documentation require that login. The bridge token grants only `/api/integration/*`, never general tutor browser API access. Vercel refuses startup if durable storage or the pilot password is missing. This login protects one shared workspace; it does not implement separate accounts.

## Independent AI configuration

Set provider credentials in this project's Vercel environment settings. Local Windows-encrypted provider files cannot be used on Vercel. Hosted provider settings are read-only in the browser; saving keys to an ephemeral file is rejected. Redeploy after changing environment variables. These settings persist independently of the roadmap deployment. If both projects should use one provider account, set the same provider credentials separately in both projects.

## Optional roadmap connection

After both sites are deployed:

- Roadmap: `ATLAS_TUTOR_API_URL=https://your-tutor.vercel.app`, `ATLAS_TUTOR_URL=https://your-tutor.vercel.app`, and the matching `TUTOR_INTEGRATION_TOKEN`.
- Tutor: the matching integration token and `TUTOR_FRAME_ANCESTORS=https://your-roadmap.vercel.app`.
- Open the standalone tutor URL and sign in before using the embedded tutor. Use **Open tutor in new tab** in the roadmap panel if your browser blocks embedded authentication or third-party credentials. Both modes use the same saved session and progress.
- Vercel Deployment Protection is an additional independent gate. For protected previews, use the two apps independently unless you have separately configured trusted automation access for server-to-server calls; the integration token does not bypass Vercel's platform protection. Use canonical production URLs for the configured private pilot.

Do not expose this shared tutor to unrelated public users. Per-user accounts, ownership checks and user-bound launch grants remain prerequisites for a public multi-user service.

## Bring existing local progress

The local database stays on your computer. Deployment does not automatically copy it.

1. Back up your SQLite database and stop the local tutor while taking the snapshot.
2. Use a **new empty tutor Postgres database**. Before the first hosted request seeds samples, set `TUTOR_DATABASE_URL` in your local shell to that destination, then run:

```powershell
python -m server.migrate_postgres --source 'C:/path/to/morrow.db'
```

The importer copies sessions, notes/chat inside them, assessments, activity and learning ratings in one transaction. It refuses to overwrite a nonempty destination. API keys are not imported: configure them in Vercel separately. Do not run the importer against the roadmap database. Remove the local database URL override when finished so local development returns to SQLite.

## Verification

```powershell
python -m pip install -r requirements.txt
npm ci
npm test
npm run build
```

CI also runs real Postgres persistence, revision-conflict, activity, rating and concurrent-launch tests against a disposable Postgres 17 service. To run those locally, set `TUTOR_TEST_DATABASE_URL` to a disposable Postgres database before `npm test`. Never use your production database for tests.

After deploying, verify: signed-out access to `/api/sessions` is 401; the pilot login succeeds; a lesson and rating remain after a redeploy; the provider key never appears in responses; and an unchanged roadmap task resumes its saved lesson. Test each site independently before enabling the bridge. Function duration is configured to 300 seconds; model generation still has its own 120-second timeout and does not stream.

Official references: [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [Python runtime](https://vercel.com/docs/functions/runtimes/python), [function duration](https://vercel.com/docs/functions/configuring-functions/duration).

## Personal accounts

See [ACCOUNT_SETUP.md](ACCOUNT_SETUP.md) for Google, GitHub, email confirmation, and per-user database setup. Personal accounts replace the shared tutor Basic-auth pilot when `TUTOR_AUTH=supabase`.
