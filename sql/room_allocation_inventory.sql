-- Add room_type and issued_items inventory list to room_allocations
alter table public.room_allocations add column if not exists room_type text;
alter table public.room_allocations add column if not exists issued_items jsonb not null default '[]'::jsonb;
