create extension if not exists vector with schema extensions;

create table if not exists public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  display_name text check (char_length(display_name) <= 30),
  memory_enabled boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null default 'New chat',
  is_temporary boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists conversations_user_idx on public.conversations (user_id, updated_at desc);

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'system', 'tool')),
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists messages_conversation_idx on public.messages (conversation_id, created_at);
create index if not exists messages_user_idx on public.messages (user_id);

create table if not exists public.memories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  memory_id text not null,
  session_id text,
  created_at timestamptz not null default now(),
  memory_type text not null check (memory_type in ('episodic', 'semantic', 'procedural')),
  event_type text,
  topic text,
  slot text,
  importance real not null default 5 check (importance between 0 and 10),
  text text not null,
  status text not null default 'active' check (status in ('active', 'archived', 'consolidated')),
  supersedes text,
  superseded_by text,
  valid_to timestamptz,
  source_ids text[] not null default '{}',
  consolidated_into text,
  access_count integer not null default 0,
  last_accessed timestamptz,
  source_url text,
  synthetic boolean not null default false,
  embedding extensions.vector(1536),
  unique (user_id, memory_id)
);
create index if not exists memories_user_idx on public.memories (user_id, status);
create index if not exists memories_embedding_idx on public.memories
  using hnsw (embedding extensions.vector_cosine_ops);

create table if not exists public.memory_audit (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  at timestamptz not null default now(),
  action text not null,
  memory_id text,
  detail text
);
create index if not exists memory_audit_user_idx on public.memory_audit (user_id, at);

create table if not exists public.quiz_attempts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  conversation_id uuid references public.conversations (id) on delete set null,
  topic text not null,
  question text not null,
  choices jsonb not null default '[]'::jsonb,
  given_answer text,
  correct_answer text,
  is_correct boolean not null,
  source_ids text[] not null default '{}',
  created_at timestamptz not null default now()
);
create index if not exists quiz_attempts_user_idx on public.quiz_attempts (user_id, created_at desc);

create table if not exists public.usage (
  user_id uuid not null references auth.users (id) on delete cascade,
  day date not null default current_date,
  messages integer not null default 0 check (messages >= 0),
  input_tokens bigint not null default 0 check (input_tokens >= 0),
  output_tokens bigint not null default 0 check (output_tokens >= 0),
  primary key (user_id, day)
);

alter table public.profiles enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.memories enable row level security;
alter table public.memory_audit enable row level security;
alter table public.quiz_attempts enable row level security;
alter table public.usage enable row level security;

drop policy if exists "own profile" on public.profiles;
create policy "own profile" on public.profiles
  for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

drop policy if exists "own conversations" on public.conversations;
create policy "own conversations" on public.conversations
  for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

drop policy if exists "own messages" on public.messages;
create policy "own messages" on public.messages
  for all to authenticated
  using (user_id = (select auth.uid()))
  with check (
    user_id = (select auth.uid())
    and exists (
      select 1 from public.conversations c
      where c.id = conversation_id and c.user_id = (select auth.uid())
    )
  );

drop policy if exists "own memories" on public.memories;
create policy "own memories" on public.memories
  for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

drop policy if exists "read own audit" on public.memory_audit;
create policy "read own audit" on public.memory_audit
  for select to authenticated
  using (user_id = (select auth.uid()));

drop policy if exists "add own audit" on public.memory_audit;
create policy "add own audit" on public.memory_audit
  for insert to authenticated
  with check (user_id = (select auth.uid()));

drop policy if exists "own quiz attempts" on public.quiz_attempts;
create policy "own quiz attempts" on public.quiz_attempts
  for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

drop policy if exists "read own usage" on public.usage;
create policy "read own usage" on public.usage
  for select to authenticated
  using (user_id = (select auth.uid()));

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (user_id, display_name)
  values (new.id, nullif(left(new.raw_user_meta_data ->> 'display_name', 30), ''))
  on conflict (user_id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

create or replace function public.match_memories(
  query_embedding extensions.vector(1536),
  match_count integer default 20,
  min_similarity double precision default 0.2
)
returns table (
  memory_id text,
  session_id text,
  created_at timestamptz,
  memory_type text,
  event_type text,
  topic text,
  slot text,
  importance real,
  text text,
  source_ids text[],
  access_count integer,
  last_accessed timestamptz,
  source_url text,
  synthetic boolean,
  similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
  select m.memory_id, m.session_id, m.created_at, m.memory_type, m.event_type, m.topic, m.slot,
         m.importance, m.text, m.source_ids, m.access_count, m.last_accessed, m.source_url,
         m.synthetic, 1 - (m.embedding <=> query_embedding) as similarity
  from public.memories m
  where m.user_id = (select auth.uid())
    and m.status = 'active'
    and (m.valid_to is null or m.valid_to > now())
    and m.embedding is not null
    and 1 - (m.embedding <=> query_embedding) >= min_similarity
  order by m.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 100);
$$;

create or replace function public.increment_usage(
  p_messages integer default 1,
  p_input_tokens bigint default 0,
  p_output_tokens bigint default 0
)
returns public.usage
language plpgsql
security definer
set search_path = ''
as $$
declare
  uid uuid := auth.uid();
  result public.usage;
begin
  if uid is null then
    raise exception 'not signed in';
  end if;
  if p_messages < 0 or p_input_tokens < 0 or p_output_tokens < 0 then
    raise exception 'usage can only go up';
  end if;
  insert into public.usage (user_id, day, messages, input_tokens, output_tokens)
  values (uid, current_date, p_messages, p_input_tokens, p_output_tokens)
  on conflict (user_id, day) do update
    set messages = public.usage.messages + excluded.messages,
        input_tokens = public.usage.input_tokens + excluded.input_tokens,
        output_tokens = public.usage.output_tokens + excluded.output_tokens
  returning * into result;
  return result;
end;
$$;

create or replace function public.delete_my_data()
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  uid uuid := auth.uid();
begin
  if uid is null then
    raise exception 'not signed in';
  end if;
  delete from public.quiz_attempts where user_id = uid;
  delete from public.messages where user_id = uid;
  delete from public.conversations where user_id = uid;
  delete from public.memories where user_id = uid;
  delete from public.memory_audit where user_id = uid;
end;
$$;

create or replace function public.delete_my_account()
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  uid uuid := auth.uid();
begin
  if uid is null then
    raise exception 'not signed in';
  end if;
  delete from auth.users where id = uid;
end;
$$;

revoke execute on function public.handle_new_user() from public, anon, authenticated;
revoke execute on function public.match_memories(extensions.vector, integer, double precision) from public, anon;
revoke execute on function public.increment_usage(integer, bigint, bigint) from public, anon;
revoke execute on function public.delete_my_data() from public, anon;
revoke execute on function public.delete_my_account() from public, anon;
grant execute on function public.match_memories(extensions.vector, integer, double precision) to authenticated;
grant execute on function public.increment_usage(integer, bigint, bigint) to authenticated;
grant execute on function public.delete_my_data() to authenticated;
grant execute on function public.delete_my_account() to authenticated;
