"""웹 페이지를 읽는 도구. 제공자가 웹 읽기를 직접 지원하지 않을 때 쓴다."""

from html.parser import HTMLParser
from typing import ClassVar

import httpx
from langchain.tools import tool
from langchain_core.tools import ToolException

from baton.guard.net import BlockedAddress, fetch
from baton.guard.quote import quoted
from baton.workspace import WorkspaceError, to_text

MAX_CHARS = 50_000


class _Reader(HTMLParser):
    """HTML에서 읽을 글만 뽑는다. 링크는 마크다운으로 남긴다."""

    SKIP: ClassVar[set[str]] = {"script", "style", "noscript", "svg", "template", "head", "iframe"}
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

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False
        self._links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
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
        if tag in self.SKIP:
            self._skip = max(self._skip - 1, 0)
        elif tag in self.BREAK:
            self.parts.append("\n")
        elif tag == "a" and self._links:
            href = self._links.pop()
            self.parts.append(f"]({href})" if href.startswith("http") else "]")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self.parts).splitlines())
        return "\n".join(line for line in lines if line and line not in ("-", "[]"))


def html_to_text(html: str) -> tuple[str, str]:
    reader = _Reader()
    reader.feed(html)
    return " ".join(reader.title.split()), reader.text()


@tool(parse_docstring=True)
async def fetch_url(url: str) -> str:
    """공개된 웹 페이지나 PDF를 글로 읽는다.

    Args:
        url: https:// 로 시작하는 주소
    """
    try:
        page = await fetch(url)
    except (BlockedAddress, httpx.InvalidURL) as error:
        raise ToolException(str(error)) from error
    except httpx.HTTPError as error:
        raise ToolException(f"페이지를 열지 못했습니다({type(error).__name__})") from error
    if page.status >= 400:
        raise ToolException(f"페이지가 {page.status}로 답했습니다: {page.url}")
    title = ""
    try:
        if "html" in page.media_type:
            title, text = html_to_text(page.body.decode(page.charset or "utf-8", "replace"))
        else:
            text = to_text(page.body, "file.pdf" if "pdf" in page.media_type else page.url)
    except WorkspaceError as error:
        raise ToolException(str(error)) from error
    cut = "\n… 뒤를 줄였다" if len(text) > MAX_CHARS or page.truncated else ""
    return quoted("web_page", text[:MAX_CHARS] + cut, url=page.url, title=title)
