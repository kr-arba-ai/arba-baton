"""에이전트가 여는 웹 주소 검사(SSRF 방지).

공개된 인터넷 주소만 연다. 이름을 IP로 바꿔 확인한 뒤 바로 그 IP로 접속하므로, 확인과 접속 사이에 이름이 가리키는 곳을
내부망으로 바꾸는 수법(DNS rebinding)이 통하지 않는다. 다른 곳으로 넘기는 응답(redirect)도 매번 다시 확인한다.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass

import httpx

MAX_BYTES = 4_000_000
MAX_HOPS = 5


class BlockedAddress(ValueError):
    """열지 않는 주소."""


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    media_type: str
    charset: str | None
    body: bytes
    truncated: bool


async def _public_ip(host: str, port: int) -> str:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise BlockedAddress(f"주소를 찾을 수 없습니다: {host}") from error
    addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    for address in addresses:
        real = getattr(address, "ipv4_mapped", None) or address
        if not real.is_global or real.is_multicast:
            raise BlockedAddress(f"내부망 주소는 열지 않습니다: {host}")
    return str(next((a for a in addresses if a.version == 4), addresses[0]))


async def fetch(url: str, *, timeout: float = 20) -> Page:
    current = httpx.URL(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        for _ in range(MAX_HOPS + 1):
            if current.scheme not in ("http", "https") or not current.host:
                raise BlockedAddress("http와 https 주소만 열 수 있습니다")
            port = current.port or (443 if current.scheme == "https" else 80)
            ip = await _public_ip(current.host, port)
            request = client.build_request(
                "GET",
                current.copy_with(host=ip),
                headers={
                    "Host": current.netloc.decode("ascii"),
                    "User-Agent": "Mozilla/5.0 (compatible; baton-agent)",
                    "Accept": "text/html,application/xhtml+xml,application/json,text/*;q=0.9,*/*;q=0.5",
                },
                extensions={"sni_hostname": current.raw_host.decode("ascii")},
            )
            response = await client.send(request, stream=True)
            try:
                if response.is_redirect and (target := response.headers.get("location")):
                    current = current.join(target)
                    continue
                body = bytearray()
                async for block in response.aiter_bytes():
                    body += block
                    if len(body) > MAX_BYTES:
                        break
                media, _, _ = response.headers.get("content-type", "").partition(";")
                return Page(
                    str(current),
                    response.status_code,
                    media.strip().lower(),
                    response.charset_encoding,
                    bytes(body[:MAX_BYTES]),
                    len(body) > MAX_BYTES,
                )
            finally:
                await response.aclose()
    raise BlockedAddress("다른 주소로 너무 여러 번 넘어갑니다")
