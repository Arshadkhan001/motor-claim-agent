-- Run this whole file once in Supabase: SQL Editor -> New query -> Run

-- 1. Profiles (one row per user, holds the role) ------------------------------
create table if not exists public.profiles (
  id uuid primary key references auth.users on delete cascade,
  email text,
  role text not null default 'customer' check (role in ('customer', 'reviewer')),
  created_at timestamptz not null default now()
);

create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, email) values (new.id, new.email) on conflict do nothing;
  return new;
end; $$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- 2. Policies (demo "insurance records" the agent checks claims against) -------
create table if not exists public.policies (
  policy_number text primary key,
  holder_name text not null,
  vehicle_reg text not null,
  coverage text not null check (coverage in ('comprehensive', 'third_party')),
  start_date date not null,
  end_date date not null,
  sum_insured numeric not null
);

insert into public.policies values
  ('MP-1001', 'Arshad Khan',  'MH28AB1234', 'comprehensive', '2026-01-01', '2026-12-31', 500000),
  ('MP-1002', 'Demo User',    'MH12CD5678', 'third_party',   '2026-03-01', '2027-02-28', 300000),
  ('MP-1003', 'Expired Demo', 'MH14EF9012', 'comprehensive', '2025-01-01', '2025-12-31', 400000)
on conflict do nothing;

-- 3. Claims ---------------------------------------------------------------------
create table if not exists public.claims (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  description text not null,
  status text not null default 'processing'
    check (status in ('processing', 'approved', 'needs_review', 'rejected')),
  extracted jsonb,          -- what the LLM read from the documents
  rule_results jsonb,       -- list of {rule, passed, detail}
  ai_confidence numeric,
  ai_reason text,           -- plain-language reason for the decision
  approved_amount numeric,
  reviewer_id uuid references auth.users,
  reviewer_note text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.claim_documents (
  id uuid primary key default gen_random_uuid(),
  claim_id uuid not null references public.claims on delete cascade,
  file_path text not null,
  file_name text not null,
  mime_type text not null,
  created_at timestamptz not null default now()
);

-- Audit trail: every agent step is logged here
create table if not exists public.claim_events (
  id bigserial primary key,
  claim_id uuid not null references public.claims on delete cascade,
  step text not null,
  detail jsonb,
  created_at timestamptz not null default now()
);

create index if not exists claims_user_idx on public.claims (user_id, created_at desc);
create index if not exists claims_status_idx on public.claims (status);

-- 4. Row Level Security (defence in depth; the backend uses the service key) ----
alter table public.profiles enable row level security;
alter table public.policies enable row level security;
alter table public.claims enable row level security;
alter table public.claim_documents enable row level security;
alter table public.claim_events enable row level security;

drop policy if exists "own profile" on public.profiles;
drop policy if exists "own claims" on public.claims;
drop policy if exists "own documents" on public.claim_documents;
drop policy if exists "own events" on public.claim_events;
create policy "own profile" on public.profiles for select using (auth.uid() = id);
create policy "own claims" on public.claims for select using (auth.uid() = user_id);
create policy "own documents" on public.claim_documents for select
  using (exists (select 1 from public.claims c where c.id = claim_id and c.user_id = auth.uid()));
create policy "own events" on public.claim_events for select
  using (exists (select 1 from public.claims c where c.id = claim_id and c.user_id = auth.uid()));
-- policies table: no policy on purpose -> browser can't read it, only the backend can.
grant usage on schema public to service_role;
grant select, insert, update, delete on public.profiles, public.policies,
  public.claims, public.claim_documents, public.claim_events to service_role;
grant usage, select on sequence public.claim_events_id_seq to service_role;
insert into public.profiles (id, email) select id, email from auth.users
on conflict (id) do nothing;

-- 5. Private storage bucket for proof files -------------------------------------
insert into storage.buckets (id, name, public) values ('claim-docs', 'claim-docs', false)
on conflict do nothing;

-- Make yourself a reviewer AFTER you have logged in once:
-- update public.profiles set role = 'reviewer' where email = 'you@example.com';
