-- Hostel Database Management Schema (ER Diagram: Admin, SubAdmin, Student)
-- Matches the hand-drawn ER diagram for Users, Admin, SubAdmin, Hostels, Students, Rooms, Allocation, Payments, Complaints

create extension if not exists "uuid-ossp";

-- 1. Users
create table if not exists public.users (
  user_id uuid primary key default uuid_generate_v4(),
  username text unique not null,
  password_hash text not null,
  email text unique not null,
  role text not null check (role in ('Admin', 'SubAdmin', 'Student')),
  created_at timestamptz not null default now(),
  status text not null default 'active'
);

-- 2. Admin
create table if not exists public.admin (
  admin_id uuid primary key default uuid_generate_v4(),
  user_id uuid not null unique references public.users(user_id) on delete cascade,
  first_name text not null,
  last_name text not null,
  phone text,
  super_admin_status boolean not null default true
);

-- 3. Hostels
create table if not exists public.hostels (
  hostel_id uuid primary key default uuid_generate_v4(),
  hostel_name text not null,
  hostel_type text not null check (hostel_type in ('Boys', 'Girls')),
  total_rooms integer not null default 0 check (total_rooms >= 0),
  address text
);

-- 4. SubAdmin
create table if not exists public.sub_admin (
  subadmin_id uuid primary key default uuid_generate_v4(),
  user_id uuid not null unique references public.users(user_id) on delete cascade,
  first_name text not null,
  last_name text not null,
  phone text,
  assigned_hostel_id uuid references public.hostels(hostel_id) on delete set null,
  permissions jsonb not null default '{}'::jsonb
);
create index if not exists idx_sub_admin_hostel on public.sub_admin(assigned_hostel_id);

-- 5. Students
create table if not exists public.students (
  student_id uuid primary key default uuid_generate_v4(),
  user_id uuid not null unique references public.users(user_id) on delete cascade,
  first_name text not null,
  last_name text not null,
  phone text,
  email text unique not null,
  enrollment_no text unique not null,
  course text,
  branch text,
  parent_name text,
  parent_phone text,
  status text not null default 'pending'
);

-- 6. Rooms (extends existing public.rooms if already present)
alter table public.rooms add column if not exists hostel_id uuid references public.hostels(hostel_id) on delete cascade;
alter table public.rooms add column if not exists room_type text default 'Double';
alter table public.rooms add column if not exists current_occupancy integer not null default 0 check (current_occupancy >= 0);
alter table public.rooms add column if not exists price_per_month numeric(10, 2) not null default 0 check (price_per_month >= 0);
create index if not exists idx_rooms_hostel on public.rooms(hostel_id);

-- 7. Allocation
create table if not exists public.allocation (
  allocation_id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.students(student_id) on delete cascade,
  room_id uuid not null references public.rooms(id) on delete cascade,
  allocated_by uuid references public.users(user_id) on delete set null,
  allocation_date date not null default current_date,
  lease_start date,
  lease_end date,
  status text not null default 'active'
);
create index if not exists idx_allocation_student on public.allocation(student_id);
create index if not exists idx_allocation_room on public.allocation(room_id);

-- 8. Payments
create table if not exists public.payments (
  payment_id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.students(student_id) on delete cascade,
  allocation_id uuid references public.allocation(allocation_id) on delete set null,
  amount numeric(10, 2) not null check (amount >= 0),
  payment_date timestamptz not null default now(),
  payment_method text,
  transaction_id text unique,
  status text not null default 'Pending' check (status in ('Paid', 'Pending'))
);
create index if not exists idx_payments_student on public.payments(student_id);
create index if not exists idx_payments_allocation on public.payments(allocation_id);

-- 9. Complaints
create table if not exists public.complaints (
  complaint_id uuid primary key default uuid_generate_v4(),
  student_id uuid not null references public.students(student_id) on delete cascade,
  description text not null,
  status text not null default 'Pending' check (status in ('Pending', 'Resolved')),
  resolved_by uuid references public.users(user_id) on delete set null,
  created_at timestamptz not null default now()
);
create index if not exists idx_complaints_student on public.complaints(student_id);

-- Enable RLS on all new tables
alter table public.users enable row level security;
alter table public.admin enable row level security;
alter table public.hostels enable row level security;
alter table public.sub_admin enable row level security;
alter table public.students enable row level security;
alter table public.allocation enable row level security;
alter table public.payments enable row level security;
alter table public.complaints enable row level security;
