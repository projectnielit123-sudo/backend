-- Master Control Settings Migration for Smart Hostel Management System
-- Single-row table holding website branding (name/logo) and default fee configuration.

create table if not exists public.hostel_settings (
  id integer primary key check (id = 1),
  site_name text not null default 'Hostel Console',
  logo_text text not null default 'HS',
  logo_url text,
  monthly_fee numeric(10, 2) not null default 3000 check (monthly_fee >= 0),
  admission_fee numeric(10, 2) not null default 0 check (admission_fee >= 0),
  updated_by uuid references public.profiles(id),
  updated_at timestamptz not null default now()
);

insert into public.hostel_settings (id, site_name, logo_text, monthly_fee, admission_fee)
values (1, 'Hostel Console', 'HS', 3000, 0)
on conflict (id) do nothing;

alter table public.hostel_settings enable row level security;

drop policy if exists "Public can read hostel settings" on public.hostel_settings;
create policy "Public can read hostel settings"
  on public.hostel_settings for select
  using (true);
