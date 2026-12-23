"""위키 글의 저장소.

글 하나를 고치면 낱말, 링크, 근거, 지난 판이 함께 바뀐다. 모두 한 트랜잭션에서 하므로 중간에 멈춰도 어긋나지 않는다.
사람이 고친 글은 모델이 덮어쓰지 못한다. 모델이 새로 쓴 것은 제안으로 남고, 사람이 받아들여야 글이 된다.
"""

from __future__ import annotations

import asyncio
import io
import re
import uuid
import zipfile
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

import orjson
from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import DictRow

from baton.db.pool import Db, clean, js
from baton.domain.wiki import KINDS, cite, key, linked, parts, relink, repair, summary_title
from baton.knowledge.ranking import ALIKE, PAGES, by_words
from baton.knowledge.text import terms

type Connection = AsyncConnection[DictRow]
type Row = dict[str, Any]

_TEXT = "title, kind, summary, aliases, body"
_SOURCE = ("document_id", "position", "title", "heading", "content")
CONFLICT = "**어긋남**"
SHARED, LEAST = 5, 0.3  # 같은 이야기로 볼 만큼 겹치는 낱말의 수와 무게


class WikiError(ValueError):
    """화면에 그대로 보여 줄 수 있는 까닭."""


class Wiki:
    def __init__(self, db: Db):
        self.db = db

    # 읽기 -----------------------------------------------------

    async def pages(self) -> list[Row]:
        return await self.db.rows(
            "select p.id, p.title, p.kind, p.summary, p.aliases, p.version, p.edited, p.proposal is not null as proposed,"
            " p.document_id, p.created_at, p.updated_at,"
            " (select count(*) from wiki_links l where l.target_id = p.id) as links,"
            " (select count(distinct coalesce(s.document_id, s.title)) from wiki_sources s where s.page_id = p.id) as documents"
            " from wiki_pages p order by p.title"
        )

    async def page(self, page_id: str) -> Row | None:
        page = await self.db.row("select * from wiki_pages where id = %s", (page_id,))
        if page is None:
            return None
        near = "select p.id, p.title, p.kind, p.summary from wiki_links l join wiki_pages p on p.id = l.{} where l.{} = %s order by p.title"
        page["sources"] = await self._sources(page_id)
        page["links"] = await self.db.rows(near.format("target_id", "page_id"), (page_id,))
        page["backlinks"] = await self.db.rows(near.format("page_id", "target_id"), (page_id,))
        page["revisions"] = await self.db.rows(
            "select version, title, reason, author, run_id, created_at from wiki_revisions where page_id = %s order by version desc",
            (page_id,),
        )
        return page

    async def revision(self, page_id: str, version: int) -> Row | None:
        return await self.db.row("select * from wiki_revisions where page_id = %s and version = %s", (page_id, version))

    async def _sources(self, page_id: str) -> list[Row]:
        return await self.db.rows(
            "select n, document_id, position, title, heading, content from wiki_sources where page_id = %s order by n", (page_id,)
        )

    async def find(self, title: str) -> Row | None:
        """제목이나 다른 이름으로 찾는다. 근거까지 함께 준다."""
        page_id = (await self._ids(self.db.rows)).get(key(title))
        page = await self.db.row("select * from wiki_pages where id = %s", (page_id,)) if page_id else None
        return page and {**page, "sources": await self._sources(page["id"])}

    async def names(self) -> dict[str, str]:
        """제목과 다른 이름(`key`)에서 그 글의 제목을 찾는 표."""
        rows = await self.db.rows("select title, aliases from wiki_pages order by title")
        return {key(a): r["title"] for r in rows for a in r["aliases"]} | {key(r["title"]): r["title"] for r in rows}

    async def _ids(self, rows: Any) -> dict[str, str]:
        found = await rows("select id, title, aliases from wiki_pages order by title")
        return {key(a): r["id"] for r in found for a in r["aliases"]} | {key(r["title"]): r["id"] for r in found}

    async def search(self, query: str, k: int) -> list[Row]:
        """질문과 가까운 글. 본문과 근거까지 준다."""
        best = await by_words(self.db, PAGES, query, k)
        rows = {r["id"]: r for r in await self.db.rows("select * from wiki_pages where id = any(%s)", (best,))}
        return [{**rows[i], "sources": await self._sources(i)} for i in best if i in rows]

    async def index(self, limit: int, near: str = "") -> list[Row]:
        """모델에게 보여 줄 글 목록. `near`를 주면 그 내용과 가까운 글부터 고른다."""
        best = await by_words(self.db, PAGES, near, limit) if near else []
        rows = await self.db.rows(
            "select title, kind, summary from wiki_pages order by array_position(%s::text[], id) nulls last, updated_at desc limit %s",
            (best, limit),
        )
        return rows

    async def log(self, limit: int = 30) -> list[Row]:
        return await self.db.rows(
            "select id, run_id, document_id, part, title, pages, created_at from wiki_log order by id desc limit %s", (limit,)
        )

    async def troubles(self) -> list[Row]:
        """사람이 봐야 할 것들. 모델을 부르지 않고 코드로 찾는다."""
        rows = await self.db.rows(
            "select p.id, p.title, p.kind, p.body, p.proposal is not null as proposed,"
            " exists(select 1 from wiki_sources s where s.page_id = p.id and s.document_id is null) as gone,"
            " exists(select 1 from wiki_links l where p.id in (l.page_id, l.target_id)) as joined"
            " from wiki_pages p order by p.title"
        )
        names = await self.names()
        found: list[Row] = []
        for row in rows:
            missing = [t for t in linked(row["body"]) if key(t) not in names]
            checks = [
                ("proposal", row["proposed"], "직접 고친 글에 모델이 새 내용을 제안했습니다"),
                ("conflict", CONFLICT in row["body"], "문서끼리 말이 다른 곳이 있습니다"),
                ("gone", row["gone"], "근거로 삼은 문서가 지워지거나 바뀌었습니다"),
                ("broken", bool(missing), f"없는 글로 이어진 곳이 있습니다: {', '.join(missing[:3])}"),
                (
                    "alone",
                    len(rows) > 3 and not row["joined"] and row["kind"] in ("concept", "entity", "howto"),
                    "다른 글과 이어져 있지 않습니다",
                ),
            ]
            found += [{"page_id": row["id"], "title": row["title"], "kind": kind, "text": text} for kind, bad, text in checks if bad]
        order = ["proposal", "conflict", "gone", "broken", "alone"]
        return sorted(found, key=lambda f: order.index(f["kind"]))

    # 정리할 문서 -------------------------------------------------

    async def ask_for(self, ids: Collection[str] | None, *, fresh: bool) -> list[str]:
        """위키에 반영할 문서로 적어 두고 그 이름들을 돌려준다. `ids`가 없으면 아직 반영하지 않은 것 모두.

        `fresh`면 앞서 멈춘 정리가 남긴 차례를 지우고 이번에 고른 것만 남긴다.
        """
        if fresh and ids is not None:
            await self.db.run("update documents set wiki = '' where wiki = 'waiting'")
        rows = await self.db.rows(
            "update documents set wiki_part = case when wiki = 'done' then 0 else wiki_part end, wiki = 'waiting'"
            " where status = 'ready' and chunk_count > 0 and case when %(ids)s::text[] is null then wiki <> 'done' else id = any(%(ids)s) end"
            " returning title",
            {"ids": None if ids is None else list(ids)},
        )
        return [r["title"] for r in rows]

    async def next_part(self) -> Row | None:
        """다음에 읽을 문서와 그 부분. 없으면 None."""
        document = await self.db.row(
            "select id, title, wiki_part from documents where wiki = 'waiting' and status = 'ready' order by created_at, id limit 1"
        )
        if document is None:
            return None
        chunks = await self.db.rows(
            "select position, heading, content from chunks where document_id = %s order by position", (document["id"],)
        )
        pieces = parts(chunks)
        part = min(document["wiki_part"], len(pieces) - 1)
        return {
            "id": document["id"],
            "title": document["title"],
            "part": part,
            "parts": len(pieces),
            "passages": [dict(c) for c in pieces[part]],
        }

    async def alike(self, document_id: str, positions: Sequence[int], k: int) -> list[Row]:
        """위키에 넣은 다른 문서에서 이 조각들과 같은 이야기를 하는 조각."""
        given = {"document": document_id, "positions": list(positions), "shared": SHARED, "least": LEAST, "limit": k}
        return await self.db.rows(ALIKE, given)

    async def give_up(self, document_id: str) -> None:
        """정리하지 못한 문서는 차례에서 뺀다. 그래야 뒤의 문서가 막히지 않는다."""
        await self.db.run("update documents set wiki = '' where id = %s and wiki = 'waiting'", (document_id,))

    async def summary_page(self, document_id: str, title: str) -> str:
        """그 문서의 요약 글 제목. 이름이 같은 다른 문서의 요약 글과 겹치지 않게 한다."""
        if mine := await self.db.value("select title from wiki_pages where document_id = %s", (document_id,)):
            return str(mine)
        rows = await self.db.rows("select title from wiki_pages where document_id is not null or kind <> 'summary'")
        taken, base = {key(r["title"]) for r in rows}, summary_title(title)
        name, n = base, 2
        while key(name) in taken:
            name, n = f"{base} ({n})", n + 1
        return name

    # 쓰기 -----------------------------------------------------

    async def save(self, run_id: str, document: Mapping[str, Any], drafts: Sequence[Row]) -> list[Row]:
        """문서의 한 부분을 읽고 쓴 글들을 저장한다. 다시 불러도 두 번 저장하지 않는다."""
        counts = await asyncio.to_thread(lambda: [_count(d) for d in drafts])
        async with self.db.pool.connection() as conn, conn.transaction():
            cur = await conn.execute("select id from documents where id = %s for update", (document["id"],))
            if await cur.fetchone() is None:
                return []  # 정리하는 동안 문서를 지웠다
            cur = await conn.execute(
                "insert into wiki_log (run_id, document_id, part, title) values (%s, %s, %s, %s)"
                " on conflict (run_id, document_id, part) do nothing returning id",
                (run_id, document["id"], document["part"], document["title"]),
            )
            line = await cur.fetchone()
            if line is None:
                cur = await conn.execute(
                    "select pages from wiki_log where run_id = %s and document_id = %s and part = %s",
                    (run_id, document["id"], document["part"]),
                )
                row = await cur.fetchone()
                return list(row["pages"]) if row else []
            # 쓰다가 빠진 글이나 그 사이에 지운 글로 가는 링크를 푼다
            titles = [*await self._ids(_reader(conn)), *(d["title"] for d in drafts)]
            changes = []
            for draft, count in zip(drafts, counts, strict=True):
                body = repair(draft["body"], {s["n"] for s in draft["sources"]}, titles)
                if change := await self._apply(conn, {**draft, "body": body}, count, run_id):
                    changes.append(change)
            await self._join(conn, [c["id"] for c in changes if c["change"] != "proposed"])
            last = document["part"] + 1 >= document["parts"]
            await conn.execute(
                "update documents set wiki = %s, wiki_part = %s, wiki_at = now() where id = %s",
                ("done" if last else "waiting", 0 if last else document["part"] + 1, document["id"]),
            )
            await conn.execute("update wiki_log set pages = %s where id = %s", (js(changes), line["id"]))
            return changes

    async def _apply(self, conn: Connection, draft: Row, count: Counter[str], run_id: str) -> Row | None:
        """초안 하나를 새 글이나 새 판으로 만든다. 그 사이에 사람이 손댄 글이면 제안으로 남긴다."""
        ids = await self._ids(_reader(conn))
        page_id = draft["page_id"] if draft["page_id"] in ids.values() else ids.get(key(draft["title"]))
        if page_id is None:
            page_id = await self._write(conn, None, draft, count, author="model", reason=draft["reason"], run_id=run_id)
            return {"id": page_id, "title": draft["title"], "kind": draft["kind"], "change": "created"}
        cur = await conn.execute("select * from wiki_pages where id = %s for update", (page_id,))
        page = await cur.fetchone()
        assert page is not None
        change = {"id": page_id, "title": page["title"], "kind": page["kind"], "change": "updated"}
        fresh = {
            **draft,
            "title": page["title"],
            "kind": page["kind"],
            "aliases": _merged(page["aliases"], draft["aliases"], page["title"]),
        }
        if draft["propose"] or page["edited"] or page["version"] != draft["version"]:
            offer = {k: fresh[k] for k in ("title", "kind", "summary", "aliases", "body", "sources", "reason")} | {"run_id": run_id}
            await conn.execute("update wiki_pages set proposal = %s where id = %s", (js(offer), page_id))
            return change | {"change": "proposed"}
        if page["body"] == fresh["body"] and page["summary"] == fresh["summary"]:
            return None
        await self._write(conn, page, fresh, count, author="model", reason=draft["reason"], run_id=run_id)
        return change

    async def _write(
        self,
        conn: Connection,
        page: Mapping[str, Any] | None,
        new: Mapping[str, Any],
        count: Counter[str],
        *,
        author: str,
        reason: str,
        run_id: str | None = None,
        edited: bool = False,
    ) -> str:
        """새 글이나 새 판을 적는다. 글끼리의 링크는 `_join`이 따로 맞춘다."""
        page_id, version = (page["id"], page["version"] + 1) if page else (uuid.uuid4().hex[:12], 1)
        aliases = [a for a in new["aliases"] if key(a) != key(new["title"])]
        text = clean([new["title"], new["kind"], new["summary"], aliases, new["body"]])
        sources = [{"n": s["n"], **{k: s[k] for k in _SOURCE}} for s in clean(list(new["sources"]))]
        document_id = new.get("document_id") or (page and page["document_id"])
        if page is None:
            await conn.execute(
                f"insert into wiki_pages (id, {_TEXT}, document_id, edited, token_count) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (page_id, *text, document_id, edited, count.total()),
            )
        else:
            await conn.execute(
                "update wiki_pages set title = %s, kind = %s, summary = %s, aliases = %s, body = %s, document_id = %s, edited = edited or %s,"
                " token_count = %s, version = %s, proposal = null, updated_at = now() where id = %s",
                (*text, document_id, edited, count.total(), version, page_id),
            )
            await conn.execute("delete from wiki_terms where page_id = %s", (page_id,))
            await conn.execute("delete from wiki_sources where page_id = %s", (page_id,))
        if count:
            await conn.execute(
                "insert into wiki_terms (page_id, term, count) select %s, * from unnest(%s::text[], %s::int[])",
                (page_id, list(count), list(count.values())),
            )
        # 근거 문서가 그 사이에 지워졌을 수 있다. 옮겨 적은 글은 남기고 문서로 가는 길만 비운다
        await conn.execute(
            "insert into wiki_sources (page_id, n, document_id, position, title, heading, content)"
            " select %s, s.n, d.id, s.position, s.title, s.heading, s.content"
            " from jsonb_to_recordset(%s) as s(n int, document_id text, position int, title text, heading text, content text)"
            " left join documents d on d.id = s.document_id",
            (page_id, js(sources)),
        )
        await conn.execute(
            f"insert into wiki_revisions (page_id, version, {_TEXT}, sources, reason, author, run_id)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (page_id, version, *text, js(sources), reason, author, run_id),
        )
        return str(page_id)

    async def _join(self, conn: Connection, changed: Sequence[str]) -> None:
        """바뀐 글과, 그 글의 이름을 이미 적어 둔 글의 링크를 다시 잇는다."""
        if not changed:
            return
        cur = await conn.execute(
            "select p.id, p.body from wiki_pages p where p.id = any(%(ids)s) or exists ("
            " select 1 from wiki_pages c where c.id = any(%(ids)s) and strpos(lower(p.body), '[[' || lower(c.title)) > 0)",
            {"ids": list(changed)},
        )
        bodies = await cur.fetchall()
        ids = await self._ids(_reader(conn))
        for row in bodies:
            targets = {ids[key(t)] for t in linked(row["body"]) if key(t) in ids} - {row["id"]}
            await conn.execute("delete from wiki_links where page_id = %s", (row["id"],))
            await conn.execute("insert into wiki_links (page_id, target_id) select %s, unnest(%s::text[])", (row["id"], sorted(targets)))

    # 사람이 하는 일 ------------------------------------------------

    async def create(
        self,
        *,
        title: str,
        kind: str,
        summary: str,
        aliases: Sequence[str],
        body: str,
        sources: Sequence[Row] = (),
        reason: str,
        run_id: str | None = None,
    ) -> str:
        new = {"title": title, "kind": kind, "summary": summary, "aliases": aliases, "body": body, "sources": sources}
        count = await asyncio.to_thread(_count, new)
        try:
            async with self.db.pool.connection() as conn, conn.transaction():
                if key(title) in await self._ids(_reader(conn)):
                    raise WikiError(f"이미 있는 글입니다: {title}")
                page_id = await self._write(conn, None, new, count, author="person", reason=reason, run_id=run_id, edited=True)
                await self._join(conn, [page_id])
                return page_id
        except UniqueViolation as error:
            raise WikiError(f"이미 있는 글입니다: {title}") from error

    async def edit(self, page_id: str, version: int, new: Mapping[str, Any], reason: str = "직접 고침") -> bool:
        """사람이 고친 것을 새 판으로 적는다. 보고 있던 판이 이미 옛것이면 덮어쓰지 않는다."""
        page = await self.db.row("select * from wiki_pages where id = %s", (page_id,))
        if page is None:
            return False
        aliases = list(new.get("aliases", page["aliases"]))
        title = new.get("title", page["title"])
        if key(title) != key(page["title"]):
            aliases.append(page["title"])  # 옛 제목으로 이어 둔 글들이 끊어지지 않게
        fresh = {**{k: page[k] for k in ("kind", "summary", "body")}, "sources": await self._sources(page_id), **new}
        fresh |= {"title": title, "aliases": list(dict.fromkeys(aliases))}
        count = await asyncio.to_thread(_count, fresh)
        async with self.db.pool.connection() as conn, conn.transaction():
            cur = await conn.execute("select * from wiki_pages where id = %s for update", (page_id,))
            now = await cur.fetchone()
            if now is None:
                return False
            if now["version"] != version:
                raise WikiError("그 사이에 글이 바뀌었습니다. 새로 고쳐 확인한 뒤 다시 저장하세요.")
            if (await self._ids(_reader(conn))).get(key(title), page_id) != page_id:
                raise WikiError(f"같은 이름을 쓰는 글이 있습니다: {title}")
            await self._write(conn, now, fresh, count, author="person", reason=reason, edited=True)
            await self._join(conn, [page_id])
        return True

    async def restore(self, page_id: str, version: int) -> bool:
        old = await self.revision(page_id, version)
        page = await self.db.row("select version from wiki_pages where id = %s", (page_id,))
        if old is None or page is None:
            return False
        text = {k: old[k] for k in ("title", "kind", "summary", "aliases", "body", "sources")}
        return await self.edit(page_id, page["version"], text, reason=f"{version}판으로 되돌림")

    async def accept(self, page_id: str) -> bool:
        """모델의 제안을 새 판으로 받아들인다."""
        page = await self.db.row("select * from wiki_pages where id = %s and proposal is not null", (page_id,))
        if page is None:
            return False
        offer = page["proposal"]
        count = await asyncio.to_thread(_count, offer)
        async with self.db.pool.connection() as conn, conn.transaction():
            cur = await conn.execute("select * from wiki_pages where id = %s and proposal = %s for update", (page_id, js(offer)))
            now = await cur.fetchone()
            if now is None:
                return False  # 그 사이에 다른 제안으로 바뀌었다
            fresh = {
                **offer,
                "title": now["title"],
                "kind": now["kind"],
                "aliases": _merged(now["aliases"], offer["aliases"], now["title"]),
            }
            run_id = await _existing_run(conn, offer.get("run_id"))
            await self._write(conn, now, fresh, count, author="model", reason=offer["reason"], run_id=run_id)
            await self._join(conn, [page_id])
        return True

    async def dismiss(self, page_id: str) -> bool:
        return bool(await self.db.run("update wiki_pages set proposal = null where id = %s and proposal is not null", (page_id,)))

    async def remove(self, page_id: str) -> bool:
        return bool(await self.db.run("delete from wiki_pages where id = %s", (page_id,)))

    # 내보내기 ---------------------------------------------------

    async def export(self) -> bytes:
        """글마다 마크다운 파일 하나. Obsidian 같은 도구에서 그대로 열 수 있다."""
        pages = await self.db.rows("select * from wiki_pages order by title")
        sources = await self.db.rows("select page_id, n, title, heading from wiki_sources order by page_id, n")
        names = _file_names(pages)
        where = {key(a): p["id"] for p in pages for a in p["aliases"]} | {key(p["title"]): p["id"] for p in pages}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
            for page in pages:
                notes = [s for s in sources if s["page_id"] == page["id"]]
                file.writestr(f"wiki/{names[page['id']]}.md", _markdown(page, notes, names, where))
            lines = ["# 목차"]
            for kind, label in KINDS.items():
                if mine := [p for p in pages if p["kind"] == kind]:
                    lines += ["", f"## {label}", "", *(f"- [[{names[p['id']]}|{p['title']}]]: {p['summary']}" for p in mine)]
            file.writestr("index.md", "\n".join(lines) + "\n")
            log = reversed(await self.log(10_000))
            entries = [
                f"## {r['created_at']:%Y-%m-%d %H:%M} {r['title']}\n\n" + "\n".join(f"- {p['title']}" for p in r["pages"]) for r in log
            ]
            file.writestr("log.md", "\n\n".join(["# 바뀐 기록", *entries]) + "\n")
        return out.getvalue()


def _reader(conn: Connection) -> Any:
    async def rows(sql: str, args: Any = None) -> list[Row]:
        cur = await conn.execute(sql, args)
        return await cur.fetchall()

    return rows


async def _existing_run(conn: Connection, run_id: str | None) -> str | None:
    cur = await conn.execute("select id from runs where id = %s", (run_id,))
    row = await cur.fetchone()
    return row["id"] if row else None


def _merged(old: Iterable[str], new: Iterable[str], title: str) -> list[str]:
    found: dict[str, str] = {}
    for name in [*old, *new]:
        if (name := name.strip()) and key(name) != key(title):
            found.setdefault(key(name), name)
    return list(found.values())[:12]


def _count(page: Mapping[str, Any]) -> Counter[str]:
    """찾을 때 쓸 낱말. 제목과 다른 이름에 있는 낱말을 더 무겁게 센다."""
    names = "\n".join([page["title"], *page["aliases"]])
    body = cite(re.sub(r"\[\[|\]\]", " ", page["body"]), lambda _: [])
    return Counter(terms(names) * 3 + terms(page["summary"]) * 2 + terms(body))


def _file_names(pages: Sequence[Row]) -> dict[str, str]:
    """파일 이름에 쓸 수 없는 글자를 바꾼다. 그래서 같아진 이름에는 번호를 붙인다."""
    names: dict[str, str] = {}
    used: set[str] = set()
    for page in pages:
        base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", page["title"]).strip(" .") or page["id"]
        name, n = base, 2
        while name.lower() in used:
            name, n = f"{base} ({n})", n + 1
        used.add(name.lower())
        names[page["id"]] = name
    return names


def _markdown(page: Row, sources: Sequence[Row], names: Mapping[str, str], where: Mapping[str, str]) -> str:
    def text(value: Any) -> str:
        return orjson.dumps(value).decode()  # JSON은 YAML이기도 하다

    head = [
        "---",
        f"title: {text(page['title'])}",
        f"type: {page['kind']}",
        f"aliases: {text(page['aliases'])}",
        f"summary: {text(page['summary'])}",
        f"updated: {page['updated_at']:%Y-%m-%d}",
        f"sources: {text(list(dict.fromkeys(s['title'] for s in sources)))}",
        "---",
    ]
    body = relink(page["body"], lambda title: names.get(where.get(key(title), "")))
    notes = [f"- [{s['n']}] {s['title']}{' › ' + s['heading'] if s['heading'] else ''}" for s in sources]
    return "\n".join([*head, "", f"# {page['title']}", "", body, *(["", "## 근거", "", *notes] if notes else []), ""])
