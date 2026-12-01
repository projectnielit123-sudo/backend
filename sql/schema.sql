-- Smart Hostel Management System - Supabase PostgreSQL Schema
-- Excludes YOLOv8 / face embedding storage (to be added in a later phase)

create extension if not exists "uuid-ossp";

-- 1. User Profiles & Roles (linked to Supabase auth.users)
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text unique not null,
  full_name text not null,
  phone text,
  roll_number text unique,
  department text,
  academic_year integer,
  role text not null default 'student' check (role in ('student', 'warden', 'super_admin')),
  approval_status text not null default 'pending' check (approval_status in ('pending', 'approved', 'rejected')),
  face_enrolled boolean not null default false, -- Reserved for future YOLOv8 face enrollment
  warden_permissions jsonb not null default '{}'::jsonb,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 2. Email OTPs for Resend registration verification
create table if not exists public.email_otps (
  id uuid primary key default uuid_generate_v4(),
  email text not null,
  otp_hash text not null,
  purpose text not null default 'registration' check (purpose in ('registration', 'login')),
  expires_at timestamptz not null,
  verified boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists idx_email_otps_email on public.email_otps(email);

-- 3. Rooms (default capacity: 2 students per room)
create table if not exists public.rooms (
  id uuid primary key default uuid_generate_v4(),
  room_number text unique not null,
  floor integer not null default 1,
  capacity integer not null default 2 check (capacity > 0),
  occupied_count integer not null default 0 check (occupied_count >= 0),
  status text not null default 'available' check (status in ('available', 'full', 'maintenance')),
  created_at timestamptz not null default now()
);

-- 4. Room Allocations
create table if not exists public.room_allocations (
  id uuid primary key default uuid_generate_v4(),
  room_id uuid not null references public.rooms(id) on delete cascade,
  student_id uuid not null references public.profiles(id) on delete cascade,
  bed_number integer not null check (bed_number > 0),
  allocated_by uuid references public.profiles(id),
  allocated_at timestamptz not null default now(),
  vacated_at timestamptz,
  is_active boolean not null default true
);

-- 5. Hostel Admission & Monthly Mess Fees
create table if not exists public.fees (
  id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.profiles(id) on delete cascade,
  fee_type text not null check (fee_type in ('hostel_admission', 'mess_monthly')),
  academic_year text,
  billing_month text,
  amount numeric(10, 2) not null check (amount >= 0),
  late_fine numeric(10, 2) not null default 0 check (late_fine >= 0),
  due_date date not null,
  status text not null default 'unpaid' check (status in ('unpaid', 'pending_verification', 'paid', 'overdue')),
  receipt_url text,
  verified_by uuid references public.profiles(id),
  verified_at timestamptz,
  created_at timestamptz not null default now()
);

-- 6. Evening Hostel Attendance (Geolocation + Network check; face_verified reserved for YOLO)
create table if not exists public.evening_attendance (
  id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.profiles(id) on delete cascade,
  attendance_date date not null default current_date,
  session text not null default 'evening',
  status text not null default 'present' check (status in ('present', 'absent', 'flagged')),
  check_in_time timestamptz not null default now(),
  latitude double precision,
  longitude double precision,
  location_verified boolean not null default false,
  network_verified boolean not null default true,
  face_verified boolean not null default false, -- Reserved for future YOLOv8 model
  verification_note text,
  unique (student_id, attendance_date, session)
);

-- 7. Leave & Vacation Requests (Student -> Super Admin Authorization -> Warden Approval)
create table if not exists public.leave_requests (
  id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.profiles(id) on delete cascade,
  leave_type text not null check (leave_type in ('personal', 'vacation', 'medical')),
  reason text not null,
  start_date date not null,
  end_date date not null,
  super_admin_status text not null default 'pending' check (super_admin_status in ('pending', 'authorized', 'rejected')),
  super_admin_id uuid references public.profiles(id),
  warden_status text not null default 'pending' check (warden_status in ('pending', 'approved', 'rejected')),
  warden_id uuid references public.profiles(id),
  status text not null default 'pending' check (status in ('pending', 'authorized', 'approved', 'rejected')),
  created_at timestamptz not null default now()
);

-- 8. Mess Menu
create table if not exists public.mess_menu (
  id uuid primary key default uuid_generate_v4(),
  day_of_week text unique not null check (day_of_week in ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')),
  breakfast text not null default '',
  lunch text not null default '',
  snacks text not null default '',
  dinner text not null default '',
  updated_by uuid references public.profiles(id),
  updated_at timestamptz not null default now()
);

-- 9. Complaints & Infrastructure Maintenance Requests
create table if not exists public.complaints_maintenance (
  id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.profiles(id) on delete cascade,
  room_id uuid references public.rooms(id),
  type text not null check (type in ('complaint', 'maintenance')),
  category text not null check (category in ('room', 'furniture', 'fan_light', 'water', 'washroom', 'wifi', 'electricity', 'other')),
  title text not null,
  description text not null,
  status text not null default 'pending' check (status in ('pending', 'in_progress', 'resolved')),
  resolved_by uuid references public.profiles(id),
  resolved_at timestamptz,
  created_at timestamptz not null default now()
);

-- 10. Visitor Entry & Exit Records
create table if not exists public.visitors (
  id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.profiles(id) on delete cascade,
  visitor_name text not null,
  relation text,
  purpose text,
  entry_time timestamptz not null default now(),
  exit_time timestamptz,
  created_at timestamptz not null default now()
);

-- 11. Hostel Notices
create table if not exists public.notices (
  id uuid primary key default uuid_generate_v4(),
  title text not null,
  content text not null,
  category text not null default 'general' check (category in ('general', 'fees', 'rules', 'urgent')),
  published_by uuid references public.profiles(id),
  created_at timestamptz not null default now()
);

-- 12. Warden Hostel Expenses
create table if not exists public.warden_expenses (
  id uuid primary key default uuid_generate_v4(),
  warden_id uuid not null references public.profiles(id) on delete cascade,
  expense_date date not null default current_date,
  category text not null,
  description text not null,
  amount numeric(10, 2) not null check (amount >= 0),
  receipt_url text,
  created_at timestamptz not null default now()
);

-- Row Level Security (enable RLS on all tables; Backend uses service role key, Frontend uses authenticated user)
alter table public.profiles enable row level security;
alter table public.email_otps enable row level security;
alter table public.rooms enable row level security;
alter table public.room_allocations enable row level security;
alter table public.fees enable row level security;
alter table public.evening_attendance enable row level security;
alter table public.leave_requests enable row level security;
alter table public.mess_menu enable row level security;
alter table public.complaints_maintenance enable row level security;
alter table public.visitors enable row level security;
alter table public.notices enable row level security;
alter table public.warden_expenses enable row level security;

-- Basic read policy for authenticated users on their own profile and public notices/mess_menu
create policy "Users can view own profile" on public.profiles for select using (auth.uid() = id);
create policy "Authenticated users can view notices" on public.notices for select to authenticated using (true);
create policy "Authenticated users can view mess menu" on public.mess_menu for select to authenticated using (true);
