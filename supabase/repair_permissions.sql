-- Run in this project's Supabase SQL Editor. Safe to rerun; does not delete data.
begin;
grant usage on schema public to service_role;
grant select, insert, update, delete on public.profiles, public.policies,
  public.claims, public.claim_documents, public.claim_events to service_role;
grant usage, select on sequence public.claim_events_id_seq to service_role;

-- Backfill accounts created before the profile trigger was installed.
insert into public.profiles (id, email)
select id, email from auth.users
on conflict (id) do nothing;
commit;
