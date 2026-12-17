# Motor Claim AI Agent

Customer uploads a claim description and proof (PDF/image). An LLM reads it, rules check it,
and the claim is **approved automatically** or **sent to a human reviewer**. Claim records and private
proof files are saved in Supabase. This is an interview prototype; approval does not issue a payment.

```
Browser (HTML/CSS/JS) --token--> FastAPI (Python) --> Supabase (Auth, Postgres, Storage)
                                      |
                                      +--> Gemini (free tier) reads PDFs and images
```

## Setup (about 30 minutes)

### 1. Supabase
1. Create a free project at supabase.com.
2. SQL Editor -> paste `supabase/schema.sql` -> Run.
3. Project Settings -> API: copy the Project URL, `anon` key and `service_role` key.

### 2. Authentication settings
The app uses **Continue with Google** only. No SMTP or verification emails are needed.
Authentication -> URL Configuration -> Site URL: `http://localhost:8000`.
If you previously enabled anonymous sign-ins, disable them in Supabase.

### 3. Google login
1. console.cloud.google.com -> APIs & Services -> Credentials -> Create OAuth client ID (Web application).
2. Authorized redirect URI: `https://YOUR-REF.supabase.co/auth/v1/callback`.
3. Supabase -> Authentication -> Providers -> Google -> paste Client ID and Secret -> enable.
4. Authentication -> URL Configuration -> add `http://localhost:8000` to Redirect URLs.

### 4. Free LLM
Get a key at https://aistudio.google.com/apikey. Free-tier limits and model names change, so check the
current model name and set `GEMINI_MODEL` in `.env` if needed.
The current application default is `gemini-3.5-flash-lite`. Your account must have access to that model;
creating a key does not guarantee unlimited or free access to every model.

### 5. Run
Windows PowerShell:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Preserve existing credentials:
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Fill in .env privately, then:
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```
Open http://localhost:8000.
Use the base Supabase URL (no `/rest/v1/`). `SUPABASE_ANON_KEY` is the public anon/publishable
key; `SUPABASE_SERVICE_KEY` must be the private service-role/secret key from the same project.
Restart the server after editing `.env`. Do not open the HTML file directly or use Live Server.

### Existing database: fix login permissions
If login reports database permission errors, run [repair_permissions.sql](supabase/repair_permissions.sql)
in your project's Supabase SQL Editor. This grants only the backend service role access and
backfills missing profiles; it does not delete claims or grant anonymous access.

### 6. Become a reviewer
Log in once, then in the Supabase SQL Editor:
```sql
update public.profiles set role = 'reviewer' where email = 'you@example.com';
```
Log out and in again. A "Review queue" tab appears.

## Try it
Demo policies are seeded: `MP-1001` (comprehensive, MH28AB1234), `MP-1002` (third party, MH12CD5678),
`MP-1003` (expired). Write a description that names a policy, vehicle, date and amount and attach any
readable, fictional proof document: PDF, JPG, PNG or WEBP (1–5 files, each non-empty and at most 5 MB).
The incident date must fall within the seeded policy dates and must not be in the future.
- A claim up to INR 50,000 on MP-1001 can be approved only when **all** checks pass, including confidence and duplicate checks.
- Same on MP-1003, or a missing policy number -> human review.
- A third-party policy claiming own-vehicle damage -> human review.

### Confirm a complete demo
1. Sign in with Google, submit a description and matching test PDF, and wait for the result.
2. In Supabase's `claim_events`, filter by the new claim ID. Successful assessment records
   `submitted -> extract_started -> extracted -> rules_checked -> decision`.
3. Check `claims` for the extracted data, rules and final status; check `claim_documents` for file metadata.
   Uploaded files are in the private `claim-docs` Storage bucket under `user-id/claim-id/filename`.
4. Refresh the app and confirm the result persists in **My claims**.
5. With a reviewer account, decide a demo claim in **Review queue** and verify its saved status.

`needs_review` alone does not prove AI extraction succeeded: provider failures also route to review.
Old error events remain as history; a configuration fix does not automatically reprocess old claims.

## Deploy on Render
Create a **Python Web Service** connected to your GitHub repository. Keep the repository root as
the service root so both `backend/` and `frontend/` are included.

| Setting | Value |
|---|---|
| Root Directory | Leave blank |
| Build Command | `pip install -r backend/requirements.txt` |
| Start Command | `python -m uvicorn main:app --app-dir backend --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/api/health` |

Add `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_KEY`, `GEMINI_API_KEY`, and
`GEMINI_MODEL` in Render's environment settings. Do not commit `.env` or use `--reload` online.
Optional settings are `AUTO_APPROVE_LIMIT` (default `50000`) and `MIN_CONFIDENCE` (default `0.75`).

After deployment:
1. Set Supabase **Authentication -> URL Configuration -> Site URL** to your actual HTTPS deployment URL.
2. Add that URL to Supabase **Redirect URLs**. Keep `http://localhost:8000` there for local testing if needed.
3. Keep Google's authorized redirect URI pointing to `https://YOUR-REF.supabase.co/auth/v1/callback`,
   not the Render website. Google returns to Supabase, which returns to your deployed app.
4. If Google's audience settings restrict access to test users, add the demo users there.
5. Repeat the complete demo checks on the deployed site, including another browser/account.

Render free instances may sleep when idle, delaying the first page load. Stored claims and files
remain in Supabase. See [Render's FastAPI guide](https://render.com/docs/deploy-fastapi) and
[free-instance limits](https://render.com/docs/free) for current hosting details.

## Troubleshooting
| Symptom | What to check |
|---|---|
| `No module named uvicorn` | Install dependencies and run Uvicorn using the same virtual-environment Python shown above. |
| Profile/database permission error | Check the backend key role, then apply `supabase/repair_permissions.sql`. Do not grant anonymous access as a workaround. |
| Gemini 400/401/403 | Check the key, project access, restrictions, and document format. |
| Gemini 404 | Check `GEMINI_MODEL`; the configured model may be retired or unavailable to your account. |
| Gemini 429 | Check AI Studio quota/rate limits. Repeated submissions do not restore quota. |
| Gemini 500/502/503/504 | The app attempts extraction up to three times with backoff, then saves the claim for review. |

New Gemini `agent_error` events include a safe reason, model and status code without exposing the
API key or raw provider response. Restart the local backend after changing `.env`; update Render's
environment settings and redeploy for hosted configuration changes.

## Folder map
| Path | Job |
|---|---|
| `frontend/` | The website (no build step) |
| `backend/main.py` | HTTP routes, login check, upload validation |
| `backend/agent.py` | The agent: extract -> rules -> decide |
| `backend/llm.py` | The only file that calls the LLM |
| `backend/db.py` | All Supabase calls |
| `backend/schemas.py` | Data shapes (Pydantic) |
| `supabase/schema.sql` | Tables, security, storage bucket |

Never commit `.env` and never put the `service_role` key in the frontend.

## Verification
From the project root, using the virtual environment above:
```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
node --test frontend/tests/auth.test.cjs
```
Tests use fake credentials and mocked external services; they do not send email or call Gemini.
The suite contains 18 backend tests and 3 frontend tests. Node.js is needed for the frontend tests,
but not to serve the website. Automated checks do not replace the live demo checks above.
`GET /api/health` checks that the API is running, not that external services are available.

## Demo scope
This is an interview prototype, not a production insurance adjudication system. Policies are
demo records, not tied to verified policyholders. Automatic approval is a demo status, not a payout.
Before real use: verify policy ownership, implement independent damage/amount assessment,
transactional audit/decision writes, durable background jobs, request limits, malware scanning,
and concurrency-safe duplicate prevention. Gemini self-reported confidence is not calibrated risk.
