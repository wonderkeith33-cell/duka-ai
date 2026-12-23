-- Duka AI database schema (run in Supabase SQL editor)

create table if not exists businesses (
    id uuid primary key default gen_random_uuid(),
    phone_number_id text unique not null,
    business_name text not null,
    business_type text,
    opening_hours text,
    price_list text,
    location text,
    tone_of_voice text,
    owner_phone text,
    daily_summary_enabled boolean default false,
    daily_summary_time text default '19:00',
    booking_reminders_enabled boolean default false,
    price_list_photos_enabled boolean default false,
    offers_enabled boolean default false,
    offers_monthly_limit integer default 1,
    daily_summary_last_sent date,
    created_at timestamptz default now()
);

-- Add columns for databases created before the extra features.
alter table businesses add column if not exists offers_monthly_limit integer default 1;
alter table businesses add column if not exists daily_summary_last_sent date;

create table if not exists customers (
    id uuid primary key default gen_random_uuid(),
    business_id text not null,
    phone text not null,
    opted_in_offers boolean default false,
    created_at timestamptz default now(),
    unique (business_id, phone)
);

create table if not exists orders (
    id uuid primary key default gen_random_uuid(),
    business_id text not null,
    customer_phone text not null,
    details text,
    amount numeric,
    status text default 'pending',
    checkout_request_id text,
    mpesa_receipt text,
    created_at timestamptz default now()
);

create table if not exists bookings (
    id uuid primary key default gen_random_uuid(),
    business_id text not null,
    customer_phone text not null,
    service text,
    booking_time text,
    status text default 'pending',
    reminder_day_before_sent boolean default false,
    reminder_two_hours_sent boolean default false,
    created_at timestamptz default now()
);

-- Price list with photos (extra feature)
create table if not exists products (
    id uuid primary key default gen_random_uuid(),
    business_id text not null,
    name text not null,
    price numeric not null,
    description text,
    photo_url text,
    created_at timestamptz default now()
);

-- Offers (extra feature)
create table if not exists offers (
    id uuid primary key default gen_random_uuid(),
    business_id text not null,
    message text not null,
    sent_count integer default 0,
    monthly_limit integer default 1,
    created_at timestamptz default now()
);

-- Offer recipients tracking
create table if not exists offer_recipients (
    id uuid primary key default gen_random_uuid(),
    offer_id uuid references offers(id) on delete cascade,
    customer_phone text not null,
    sent_at timestamptz default now()
);

-- Meta message IDs already handled, to skip repeated webhook deliveries
create table if not exists processed_messages (
    message_id text primary key,
    business_id text,
    created_at timestamptz default now()
);

-- Failed WhatsApp sends, so the owner can see them
create table if not exists failed_messages (
    id uuid primary key default gen_random_uuid(),
    business_id text,
    to_phone text,
    reason text,
    created_at timestamptz default now()
);
