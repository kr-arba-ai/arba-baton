"""시험용 MCP 서버(stdio): 읽기만 하는 도구 하나와 값을 바꾸는 도구 하나."""

from fastmcp import FastMCP

mcp = FastMCP("시험용 도구")
seats: list[str] = []


@mcp.tool(annotations={"readOnlyHint": True})
def list_seats() -> list[str]:
    """예약한 자리를 모두 본다."""
    return seats


@mcp.tool
def book_seat(name: str) -> str:
    """자리를 예약한다."""
    seats.append(name)
    return f"{name} 자리를 예약했습니다"


if __name__ == "__main__":
    mcp.run(show_banner=False)
