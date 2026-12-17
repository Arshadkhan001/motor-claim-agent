# Motor Claim AI Agent

Customer uploads a claim description and proof (PDF/image). An LLM reads it, rules check it,
and the claim is **approved automatically** or **sent to a human reviewer**. Everything is saved in Supabase.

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

### 5. Run
Windows PowerShell:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Only if .env does not already exist:
Copy-Item .env.example .env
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
photo or PDF.
- Clean claim under INR 50,000 on MP-1001 -> approved.
- Same on MP-1003, or a missing policy number -> human review.
- A third-party policy claiming own-vehicle damage -> human review.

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
`GET /api/health` checks that the API is running, not that external services are available.

## Demo scope
This is an interview prototype, not a production insurance adjudication system. Policies are
demo records, not tied to verified policyholders. Automatic approval is a demo status, not a payout.
Before real use: verify policy ownership, implement independent damage/amount assessment,
transactional audit/decision writes, durable background jobs, request limits, malware scanning,
and concurrency-safe duplicate prevention. Gemini self-reported confidence is not calibrated risk.
