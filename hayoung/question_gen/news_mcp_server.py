"""뉴스 MCP 서버 — 문제생성 LLM과 훈장님 에이전트가 함께 쓰는 search_news 도구.

실행: .venv/Scripts/python news_mcp_server.py   (stdio)
출처: 대한민국 정책브리핑 정책뉴스 API(공공누리 제1유형, 출처 표시 필요).
"""
from typing import Literal

from mcp.server.mcpserver import MCPServer

import policy_news

server = MCPServer(
    name="josun-news",
    instructions="최신 정책 뉴스를 검색한다. 결과를 쓸 때는 기사 제목·출처·링크를 함께 보여 줘야 한다(공공누리 제1유형).",
)


@server.tool(description="최신 뉴스 기사를 검색한다. 최신 이슈 기반 논제를 만들거나 수업에 최근 소식이 필요할 때만 사용한다.")
def search_news(query: str = "",
                category: Literal["자유주제", "사회", "과학", "철학", "예체능"] = "자유주제",
                k: int = 5) -> dict:
    """query: 검색어, category: 현재 카테고리, k: 기사 수(최대 10)."""
    return policy_news.search_news(query=query, category=category, k=max(1, min(k, 10)))


if __name__ == "__main__":
    server.run("stdio")
