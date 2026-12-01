-- Authorized students table: Admin/Sub-Admin enrolls student email here;
-- Backend verifies Google OAuth login against this table.
create table if not exists public.authorized_students (
  id uuid primary key default gen_random_uuid(),
  email text not null unique,
  login_id text not null unique,
  full_name text not null,
  phone text,
  roll_number text,
  department text,
  admission_details jsonb not null default '{}'::jsonb,
  enrolled_by uuid,
  claimed_user_id uuid,
  claimed_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists idx_authorized_students_email on public.authorized_students (email);
