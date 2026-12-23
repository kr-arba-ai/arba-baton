-- 작업(run) 하나가 LangGraph 스레드 하나다. runs.id 를 그대로 thread_id 로 쓴다.
create table runs (
    id            text primary key,
    title         text not null,
    status        text not null default 'queued'
                  check (status in ('queued', 'running', 'waiting', 'paused', 'done', 'failed', 'cancelled')),
    phase         text not null default '',
    model         text not null,
    options       jsonb not null default '{}',
    plan          jsonb,
    report        text not null default '',
    error         text not null default '',
    vault         jsonb not null default '{}', -- 가린 개인정보의 표식과 원래 값
    turn          int not null default 1,
    source        text not null default 'web' check (source in ('web', 'api', 'mcp', 'eval')),
    parent_id     text references runs (id) on delete set null,
    forked_from   jsonb,
    model_calls   int not null default 0,
    input_tokens  bigint not null default 0,
    cached_tokens bigint not null default 0,
    output_tokens bigint not null default 0,
    cost_usd      numeric(14, 6) not null default 0,
    created_at    timestamptz not null default now(),
    started_at    timestamptz,
    finished_at   timestamptz,
    updated_at    timestamptz not null default now()
);
create index runs_created_idx on runs (created_at desc);
create index runs_status_idx on runs (status) where status in ('queued', 'running', 'waiting', 'paused');

-- 한 작업 안에서 사용자가 이어서 보낸 요청들. 첫 요청은 n = 1.
create table turns (
    run_id      text not null references runs (id) on delete cascade,
    n           int not null,
    message     text not null,
    files       jsonb not null default '[]',
    plan        jsonb,
    report      text not null default '',
    created_at  timestamptz not null default now(),
    finished_at timestamptz,
    primary key (run_id, n)
);

-- 화면을 빨리 그리기 위한 단계별 요약. 실행의 진짜 상태는 LangGraph 체크포인트에 있다.
create table steps (
    run_id      text not null references runs (id) on delete cascade,
    id          text not null,
    turn        int not null default 1,
    position    int not null default 0,
    title       text not null,
    role        text not null,
    instruction text not null default '',
    after       text[] not null default '{}',
    outputs     text[] not null default '{}',
    done_when   text not null default '',
    status      text not null default 'pending'
                check (status in ('pending', 'running', 'done', 'failed', 'skipped', 'cancelled')),
    attempt     int not null default 0,
    model       text not null default '',
    output      text not null default '',
    error       text not null default '',
    problems    jsonb not null default '[]', -- 끝내기는 했지만 확인에서 남은 문제
    started_at  timestamptz,
    finished_at timestamptz,
    primary key (run_id, id)
);

-- 화면에 실시간으로 보내고 나중에 다시 볼 수 있게 남기는 기록. seq 는 작업마다 1부터 센다.
create table events (
    run_id     text not null references runs (id) on delete cascade,
    seq        bigint not null,
    kind       text not null,
    step_id    text,
    data       jsonb not null default '{}',
    created_at timestamptz not null default now(),
    primary key (run_id, seq)
);

-- 사람의 답을 기다리는 일. key 가 같으면 같은 요청이다(재시작 뒤에도 두 번 묻지 않는다).
create table approvals (
    id         text primary key,
    run_id     text not null references runs (id) on delete cascade,
    step_id    text,
    key        text not null,
    kind       text not null check (kind in ('plan', 'tool', 'question', 'budget')),
    title      text not null,
    detail     jsonb not null default '{}',
    status     text not null default 'pending' check (status in ('pending', 'decided', 'cancelled')),
    decision   jsonb,
    created_at timestamptz not null default now(),
    decided_at timestamptz,
    unique (run_id, key)
);
create index approvals_pending_idx on approvals (created_at) where status = 'pending';

-- 모델 호출 한 번이 한 줄. request 에는 앞 호출 뒤에 새로 추가된 메시지만 넣는다.
create table model_calls (
    id              text primary key,
    run_id          text references runs (id) on delete cascade,
    step_id         text,
    node            text not null default '',
    role            text not null default '',
    model           text not null,
    status          text not null check (status in ('ok', 'error', 'cancelled')),
    error           text not null default '',
    input_tokens    int not null default 0,
    cached_tokens   int not null default 0,
    output_tokens   int not null default 0,
    thinking_tokens int not null default 0,
    cost_usd        numeric(14, 6), -- 단가를 모르는 모델이면 비어 있다
    first_token_ms  int,
    duration_ms     int not null default 0,
    request         jsonb not null default '[]',
    response        jsonb not null default '{}',
    created_at      timestamptz not null default now()
);
create index model_calls_run_idx on model_calls (run_id, created_at);
create index model_calls_created_idx on model_calls (created_at);

-- 에이전트(역할). 화면에서 고칠 수 있다.
create table agents (
    id          text primary key,
    name        text not null,
    summary     text not null,
    prompt      text not null,
    model       text not null default '',
    effort      text not null default '',
    tools       text[] not null default '{}',
    enabled     boolean not null default true,
    builtin     boolean not null default false,
    position    int not null default 100,
    updated_at  timestamptz not null default now()
);

create table settings (
    key        text primary key,
    value      jsonb not null,
    updated_at timestamptz not null default now()
);

create table mcp_servers (
    id         text primary key,
    name       text not null unique check (name ~ '^[a-z][a-z0-9_]{0,30}$'),
    config     jsonb not null,
    enabled    boolean not null default true,
    trust      text not null default 'ask' check (trust in ('ask', 'readonly', 'always')),
    tools      jsonb not null default '[]',
    error      text not null default '',
    checked_at timestamptz,
    created_at timestamptz not null default now()
);

-- 지식: 문서를 조각으로 나누고, 낱말 빈도를 따로 두어 BM25 를 SQL 로 계산한다.
create table documents (
    id          text primary key,
    title       text not null,
    source      text not null default '',
    media_type  text not null default 'text/plain',
    size        int not null default 0,
    checksum    text not null,
    status      text not null default 'indexing' check (status in ('indexing', 'ready', 'failed')),
    error       text not null default '',
    chunk_count int not null default 0,
    created_at  timestamptz not null default now()
);
create unique index documents_checksum_idx on documents (checksum);

create table chunks (
    id              bigint generated always as identity primary key,
    document_id     text not null references documents (id) on delete cascade,
    position        int not null,
    heading         text not null default '',
    content         text not null,
    token_count     int not null,
    embedding_model text
);
create index chunks_document_idx on chunks (document_id, position);

create table chunk_terms (
    chunk_id bigint not null references chunks (id) on delete cascade,
    term     text not null,
    count    int not null,
    primary key (term, chunk_id)
);
create index chunk_terms_chunk_idx on chunk_terms (chunk_id);

-- 평가: 같은 문제 묶음을 설정을 바꿔 가며 돌려 보고 앞선 결과와 비교한다.
create table eval_sets (
    id          text primary key,
    name        text not null,
    description text not null default '',
    created_at  timestamptz not null default now()
);

create table eval_cases (
    id       text primary key,
    set_id   text not null references eval_sets (id) on delete cascade,
    position int not null default 0,
    name     text not null,
    goal     text not null,
    checks   jsonb not null default '[]'
);
create index eval_cases_set_idx on eval_cases (set_id, position);

create table eval_runs (
    id          text primary key,
    set_id      text not null references eval_sets (id) on delete cascade,
    label       text not null default '',
    model       text not null,
    options     jsonb not null default '{}',
    status      text not null default 'running' check (status in ('running', 'done', 'cancelled')),
    created_at  timestamptz not null default now(),
    finished_at timestamptz
);
create index eval_runs_set_idx on eval_runs (set_id, created_at desc);

create table eval_results (
    eval_run_id text not null references eval_runs (id) on delete cascade,
    case_id     text not null references eval_cases (id) on delete cascade,
    trial       int not null default 1, -- 같은 문제를 여러 번 돌릴 때 몇 번째인지
    run_id      text references runs (id) on delete set null,
    status      text not null default 'pending' check (status in ('pending', 'running', 'passed', 'failed', 'error')),
    score       real not null default 0,
    checks      jsonb not null default '[]',
    cost_usd    numeric(14, 6) not null default 0,
    duration_ms int not null default 0,
    primary key (eval_run_id, case_id, trial)
);
