-- Add NIELIT Hostel Admission Form fields & generated student login_id to profiles
alter table public.profiles add column if not exists login_id text unique;
alter table public.profiles add column if not exists admission_details jsonb not null default '{}'::jsonb;
