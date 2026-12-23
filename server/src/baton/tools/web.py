"""웹 페이지를 읽는 도구. 제공자가 웹 읽기를 직접 지원하지 않을 때 쓴다."""

from html.parser import HTMLParser
from typing import ClassVar

import httpx
from langchain.tools import tool
from langchain_core.tools import ToolException

from baton.guard.net import BlockedAddress, Page, fetch
from baton.guard.quote import quoted
from baton.workspace import WorkspaceError, to_text

MAX_CHARS = 50_000


class Unreadable(ValueError):
    """열거나 읽지 못한 주소."""


class _Reader(HTMLParser):
    """HTML에서 읽을 글만 뽑는다. 링크는 마크다운으로 남긴다. `body_only`면 메뉴처럼 본문이 아닌 것도 뺀다."""

    SKIP: ClassVar[set[str]] = {"script", "style", "noscript", "svg", "template", "head", "iframe"}
    AROUND: ClassVar[set[str]] = {"nav", "footer", "aside", "button"}
    BODY: ClassVar[set[str]] = {"main", "article"}
    BREAK: ClassVar[set[str]] = {
        "p",
        "div",
        "section",
        "article",
        "li",
        "tr",
        "br",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "pre",
        "blockquote",
        "table",
    }

    def __init__(self, *, body_only: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored = self.SKIP | self.AROUND if body_only else self.SKIP
        self._body_only = body_only
        self.parts: list[str] = []
        self._body: list[str] = []  # 본문이라고 표시한 곳의 글
        self._depth = self._start = 0
        self.title = ""
        self._skip = 0
        self._in_title = False
        self._links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag in self.BODY:
            self._depth += 1
            if self._depth == 1:
                self._start = len(self.parts)
        if tag in self._ignored:
            self._skip += 1
        elif tag in self.BREAK:
            self.parts.append("\n" + ("#" * int(tag[1]) + " " if tag[0] == "h" and tag[1:].isdigit() else "- " if tag == "li" else ""))
        elif tag == "a":
            self._links.append(dict(attrs).get("href") or "")
            self.parts.append("[")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in self._ignored:
            self._skip = max(self._skip - 1, 0)
        elif tag in self.BREAK:
            self.parts.append("\n")
        elif tag == "a" and self._links:
            href = self._links.pop()
            self.parts.append(f"]({href})" if href.startswith("http") else "]")
        if tag in self.BODY and self._depth:
            self._depth -= 1
            if not self._depth:
                self._body += self.parts[self._start :]

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        body = _lines(self._body) if self._body_only else ""
        return body if len(body) >= 200 else _lines(self.parts)


def _lines(parts: list[str]) -> str:
    lines = (" ".join(line.split()) for line in "".join(parts).splitlines())
    return "\n".join(line for line in lines if line and line not in ("-", "[]"))


def html_to_text(html: str, *, body_only: bool = False) -> tuple[str, str]:
    reader = _Reader(body_only=body_only)
    reader.feed(html)
    return " ".join(reader.title.split()), reader.text()


async def read_page(url: str, *, body_only: bool = False) -> tuple[Page, str, str]:
    """(받은 페이지, 제목, 글). 열지 못하거나 글이 아니면 `Unreadable`."""
    try:
        page = await fetch(url)
    except (BlockedAddress, httpx.InvalidURL) as error:
        raise Unreadable(str(error)) from error
    except httpx.HTTPError as error:
        raise Unreadable(f"페이지를 열지 못했습니다({type(error).__name__})") from error
    if page.status >= 400:
        raise Unreadable(f"페이지가 {page.status}로 답했습니다: {page.url}")
    try:
        if "html" in page.media_type:
            return page, *html_to_text(page.body.decode(page.charset or "utf-8", "replace"), body_only=body_only)
        return page, "", to_text(page.body, "file.pdf" if "pdf" in page.media_type else page.url)
    except WorkspaceError as error:
        raise Unreadable(str(error)) from error


@tool(parse_docstring=True)
async def fetch_url(url: str) -> str:
    """공개된 웹 페이지나 PDF를 글로 읽는다.

    Args:
        url: https:// 로 시작하는 주소
    """
    try:
        page, title, text = await read_page(url)
    except Unreadable as error:
        raise ToolException(str(error)) from error
    cut = "\n… 뒤를 줄였다" if len(text) > MAX_CHARS or page.truncated else ""
    return quoted("web_page", text[:MAX_CHARS] + cut, url=page.url, title=title)
