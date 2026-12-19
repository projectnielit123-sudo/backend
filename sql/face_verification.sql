-- Face Verification & Immutable Attendance Migration for Smart Hostel Management System
-- Matches workflow:
--   1. Admin registers student & completes Face Registration
--   2. Only then can student mark daily attendance
--   3. Students cannot edit/overwrite face_descriptor or attendance records

-- 1. Store 128-number face signature on profiles (no raw photos stored)
alter table public.profiles
  add column if not exists face_descriptor jsonb;

-- 2. Store face match distance & request IP on evening_attendance
alter table public.evening_attendance
  add column if not exists face_distance double precision;

alter table public.evening_attendance
  add column if not exists ip text;

-- 3. Prevent non-staff users from registering, editing, or overwriting face_descriptor / face_enrolled
create or replace function public.guard_face_descriptor()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  caller_role text;
begin
  if auth.uid() is not null then
    select role into caller_role from public.profiles where id = auth.uid();
    if coalesce(caller_role, 'student') not in ('warden', 'super_admin') then
      new.face_descriptor := old.face_descriptor;
      new.face_enrolled := old.face_enrolled;
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_guard_face_descriptor on public.profiles;
create trigger trg_guard_face_descriptor
  before update on public.profiles
  for each row
  execute function public.guard_face_descriptor();

-- 4. Prevent non-staff users from editing or deleting attendance records
create or replace function public.prevent_attendance_edit()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  caller_role text;
begin
  if auth.uid() is not null then
    select role into caller_role from public.profiles where id = auth.uid();
    if coalesce(caller_role, 'student') not in ('warden', 'super_admin') then
      raise exception 'Attendance records are read-only and cannot be edited or deleted.';
    end if;
  end if;
  if tg_op = 'DELETE' then
    return old;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_prevent_attendance_edit on public.evening_attendance;
create trigger trg_prevent_attendance_edit
  before update or delete on public.evening_attendance
  for each row
  execute function public.prevent_attendance_edit();
