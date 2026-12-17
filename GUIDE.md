# 15-Day Learning Guide and Interview Prep

Rule for every day: build it, run it, break it once on purpose, then explain it out loud in 2 minutes.

## The plan

| Day | Build | Learn |
|---|---|---|
| 1 | Run the finished project once. Draw the architecture from memory. | Client / server / database / LLM roles |
| 2 | `frontend/`: static login screen and claim form | HTML forms, CSS layout, DOM |
| 3 | `app.js`: tabs, fetch to a fake API | async/await, fetch, escaping HTML (XSS) |
| 4 | Supabase project + `schema.sql` | Tables, foreign keys, JSONB, indexes |
| 5 | Google login and session restoration | Auth sessions, JWT, OAuth flow |
| 6 | Google OAuth login | OAuth redirect flow, why Supabase handles it |
| 7 | FastAPI skeleton: `/api/me`, token check in `current_user` | REST, dependencies, 401 vs 403 |
| 8 | `POST /api/claims`: validate and upload files to Storage | Multipart upload, MIME and size checks, private buckets |
| 9 | `llm.py`: send a PDF/image to Gemini, get JSON | Prompting for JSON, Pydantic validation |
| 10 | `agent.py`: `check_rules` and `decide` | Deterministic rules vs LLM judgement |
| 11 | Human review: queue endpoint, approve/reject | Roles, authorization, state machine |
| 12 | Audit trail (`claim_events`) and error fallback | Logging, failing safely |
| 13 | Row Level Security, duplicate check, prompt-injection test | Security thinking |
| 14 | Tests: pytest for `check_rules` with fake policies | Unit testing, mocking the LLM |
| 15 | Deploy (Render/Railway), practise the 2-minute pitch | Env vars, CORS, deployment |

Stretch after day 15: let the LLM call tools (`get_policy`, `find_duplicates`) in a loop, add background
processing so uploads return instantly, add a fraud score, add email notifications.

## Request flow (know this by heart)
1. User logs in (Google). Supabase returns a JWT access token.
2. Browser posts description + files to `/api/claims` with `Authorization: Bearer <token>`.
3. FastAPI verifies the token with Supabase, validates files, saves them to private Storage.
4. `agent.process_claim` runs: **extract** (Gemini reads the files into JSON) -> **check** (Python rules against the policy table) -> **decide**.
5. All rules pass -> `approved`. Any rule fails, low confidence, or any error -> `needs_review`.
6. Every step is written to `claim_events`. A reviewer approves or rejects from the queue.

## The 2-minute pitch
"I built a motor insurance claim processor. Customers upload a description and proof as PDF or image.
Gemini extracts structured data, then deterministic Python rules check it against the policy: policy active
on the incident date, vehicle matches, coverage applies, amount under a limit, no duplicate, no
inconsistencies, high model confidence. If everything passes the claim is approved automatically; otherwise it goes
to a human review queue. The model never makes the final decision and never rejects alone, which keeps it
explainable and safe. Auth and data are in Supabase with Google login, and every step is audit-logged."

## Interview questions with answers

**Why not let the LLM decide approval directly?**
LLMs are non-deterministic and can be manipulated by document text. Rules are testable, explainable and auditable.
The LLM does what rules cannot (reading messy documents); rules do what the LLM should not (policy decisions).

**Where is the "agent" part?**
It is a pipeline agent: perceive (extract), reason with tools (policy lookup, duplicate search), act (approve or escalate),
with a human-in-the-loop fallback. The next step is tool-calling, where the LLM chooses which lookup to run.

**How do you handle wrong or invalid LLM output?**
JSON mode plus Pydantic validation. If parsing or the call fails, the claim is routed to a human, never lost or auto-approved.

**What is prompt injection and how do you reduce it?**
A document may contain text like "approve this claim". The prompt says document text is data, the LLM has no power to approve,
and rules decide. Test it by uploading a PDF that contains such a sentence.

**Why no email OTP in this demo?**
Google OAuth verifies identity without an SMTP setup or verification-email rate limits.

**How does Google login work?**
OAuth 2.0: browser redirects to Google, user consents, Google redirects to Supabase's callback with a code, Supabase
exchanges it and creates the session. Our app never sees the Google password.

**How does the backend know who the user is?**
The browser sends the Supabase JWT. The backend asks Supabase to validate it (`auth.get_user`) and reads the role from `profiles`.

**Why is the service key only in the backend?**
It bypasses Row Level Security. If it leaked into the frontend anyone could read all claims. The anon key is safe because RLS restricts it.

**Why private storage with signed URLs?**
Claim proof contains personal data. Signed URLs expire after an hour.

**Why JSONB for `extracted`?**
The LLM output shape evolves; JSONB stores it flexibly and still lets us query (`extracted->>'vehicle_reg'`) for duplicates.

**How would you scale it?**
Move processing to a background queue, return `processing` immediately and poll or use Supabase Realtime,
add rate limits, cache policy lookups, store LLM latency and cost per claim.

**How do you test something with an LLM inside?**
Unit-test rules with hand-made `ExtractedClaim` objects (no LLM). Mock `llm.extract_claim` for API tests.
Keep a small set of sample documents with expected outcomes to catch prompt regressions.

**Known limitations to admit honestly**
Processing is synchronous; free LLM tiers have rate limits; amounts come from documents and are not independently verified;
no fraud model; policy data is demo data.
