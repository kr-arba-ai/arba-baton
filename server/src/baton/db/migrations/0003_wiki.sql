-- 지식에 묻기(ask)와 위키 정리(wiki)도 작업(run)으로 돈다. 줄 서기, 멈추기, 이어 하기, 추적, 비용 기록을 그대로 쓴다.
alter table runs drop constraint runs_source_check;
alter table runs add constraint runs_source_check check (source in ('web', 'api', 'mcp', 'eval', 'wiki', 'ask'));

-- 답에 단 근거. 문서를 나중에 지우거나 바꿔도 그때 본 글을 볼 수 있게 옮겨 적는다.
alter table turns add column sources jsonb not null default '[]';

-- 위키에 반영했는지. 긴 문서는 나눠 읽으므로 다음에 읽을 부분(wiki_part)을 적어 둔다.
alter table documents
    add column wiki      text not null default '' check (wiki in ('', 'waiting', 'done')),
    add column wiki_part int not null default 0,
    add column wiki_at   timestamptz;

-- 위키: 등록한 문서를 모델이 주제별로 정리한 글. 원래 문서는 고치지 않는다.
create table wiki_pages (
    id          text primary key,
    title       text not null,
    kind        text not null check (kind in ('summary', 'concept', 'entity', 'howto', 'answer')),
    summary     text not null default '',
    aliases     text[] not null default '{}',
    body        text not null,
    document_id text references documents (id) on delete set null, -- 문서 요약 글이면 그 문서
    version     int not null default 1,
    edited      boolean not null default false, -- 사람이 고친 글. 모델은 덮어쓰지 못하고 제안만 남긴다
    proposal    jsonb,
    token_count int not null default 0,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
create unique index wiki_pages_title_idx on wiki_pages (lower(title));
create unique index wiki_pages_document_idx on wiki_pages (document_id);

create table wiki_terms (
    page_id text not null references wiki_pages (id) on delete cascade,
    term    text not null,
    count   int not null,
    primary key (term, page_id)
);
create index wiki_terms_page_idx on wiki_terms (page_id);

create table wiki_links (
    page_id   text not null references wiki_pages (id) on delete cascade,
    target_id text not null references wiki_pages (id) on delete cascade,
    primary key (page_id, target_id)
);
create index wiki_links_target_idx on wiki_links (target_id);

-- 글의 근거. 본문의 [n]이 가리키는 원래 문서의 조각을 그대로 옮겨 적는다.
create table wiki_sources (
    page_id     text not null references wiki_pages (id) on delete cascade,
    n           int not null,
    document_id text references documents (id) on delete set null,
    position    int not null,
    title       text not null,
    heading     text not null default '',
    content     text not null,
    primary key (page_id, n)
);
create index wiki_sources_document_idx on wiki_sources (document_id);

create table wiki_revisions (
    page_id    text not null references wiki_pages (id) on delete cascade,
    version    int not null,
    title      text not null,
    kind       text not null,
    summary    text not null default '',
    aliases    text[] not null default '{}',
    body       text not null,
    sources    jsonb not null default '[]',
    reason     text not null default '',
    author     text not null check (author in ('model', 'person')),
    run_id     text references runs (id) on delete set null,
    created_at timestamptz not null default now(),
    primary key (page_id, version)
);

-- 문서의 한 부분을 반영할 때마다 한 줄. 같은 일을 두 번 저장하지 않게 하는 표시도 겸한다.
create table wiki_log (
    id          bigint generated always as identity primary key,
    run_id      text references runs (id) on delete set null,
    document_id text references documents (id) on delete set null,
    part        int not null default 0,
    title       text not null,
    pages       jsonb not null default '[]',
    created_at  timestamptz not null default now(),
    unique (run_id, document_id, part)
);
