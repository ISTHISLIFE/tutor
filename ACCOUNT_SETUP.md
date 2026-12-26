# User accounts

Atlas uses Supabase Auth for Google, GitHub, and email/password accounts. Each account has its own `public.workspaces` row, protected by the existing owner-based row-level security policies in `supabase/migrations/001_workspaces.sql`. Authentication tokens stay in host-only HttpOnly cookies; the service-role key is never used by the app.

Use the same Supabase project for Atlas and Tutor. Tutor keeps lessons and progress in its existing external PostgreSQL database, scoped to the verified Supabase user ID. The bridge sends the user's access token server-to-server along with the integration secret. Neither a session ID nor the integration secret alone grants browser access to a lesson.

## Enable providers

1. In Supabase **Authentication → URL Configuration**, set the Site URL to the deployed roadmap origin and allow these exact redirect URLs:
   - `https://YOUR-ROADMAP/api/auth`
   - `https://YOUR-TUTOR/api/auth/callback`
2. In **Authentication → Sign In / Providers → Google**, enable Google after entering your Google OAuth web client ID and secret. Create the client in [Google Auth Platform](https://console.cloud.google.com/auth/clients). The authorized redirect URI is `https://YOUR-PROJECT.supabase.co/auth/v1/callback` (Supabase's callback, not either app's callback). Use only the `openid`, email and profile scopes. Add intended testers to Google's Audience while the OAuth application is in testing mode.
3. Optionally enable GitHub with a GitHub OAuth App whose authorization callback is the same Supabase callback. This is separate from the Vercel GitHub App used for deployments.
4. Keep email confirmation enabled. Configure **custom SMTP** in Supabase for delivery to arbitrary users; Supabase's built-in mail delivery is intended for testing and restricts recipients and volume. The default confirmation template using `{{ .ConfirmationURL }}` works with the PKCE flow. The older custom template using `{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=email` also remains supported.
5. Leave `ATLAS_PILOT_EMAILS` and `TUTOR_PILOT_EMAILS` unset for public registration. Set them to matching comma-separated invitation lists if returning to a private pilot.

Only providers enabled in Supabase appear as available sign-in buttons. Provider credentials belong in Supabase, never in Git or browser code. Google and GitHub share the same user database as email/password; use the same verified email on both apps.

## Tutor environment

Set `TUTOR_AUTH=supabase`, `TUTOR_ORIGIN` to the exact tutor origin, and the same `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` used by Atlas. Keep the existing `DATABASE_URL` and bridge token. Local development remains independent and retains its existing local account/storage behavior.

For an existing shared tutor database, set `TUTOR_LEGACY_OWNER_ID` to the Supabase user ID who owns that data before the first account-enabled deployment. The schema migration assigns old sessions and ratings to that user. Without an explicit owner, old shared sessions remain inaccessible to new accounts. No existing sessions are deleted.

Each website has its own secure session cookie. Sign in with the same account on both. If the browser blocks cookies or OAuth inside the embedded tutor, use **Open tutor in a new tab to sign in**, then reopen it from Atlas.

## Verification

Run `npm test`, `npm run check`, and `npm run build` in Atlas. Run `python -m pytest server/tests -q` and `npm run build` in Tutor. The account tests cover per-user lesson ownership, access to guessed session IDs, progress changes, sign-out/sign-in persistence, CSRF checks, account changes between tabs, PKCE callbacks, and owner-authenticated bridge requests. Verify an actual Google redirect after entering the Google credentials; local provider mocks cannot verify Google consent configuration.

## Shared development account

The optional username `dev` / password `a` signs into a dedicated shared sandbox on both websites. Configure `DEV_ACCOUNT_EMAIL` and `DEV_ACCOUNT_PASSWORD` on both servers with the email and strong managed password of that separate Supabase account. The short development password is translated only on the server; normal account password rules remain in effect. Without these environment variables, the hosted development login is disabled. Everyone using this login shares the sandbox's roadmap and tutor progress.
