"""뉴스 MCP 클라이언트 — 백엔드가 한 번 연결해 두고 문제생성 LLM과 훈장님 에이전트가 함께 쓴다.

사용 예 (백엔드 시작 시 한 번):
    news = NewsMCP()
    await news.start()                      # news_mcp_server.py를 stdio로 한 번 띄운다
    specs = await news.tool_specs()         # LLM 프롬프트에 넣을 tools 정의(OpenAI 형식)
    res = await news.call("search_news", {"query": "인공지능", "category": "과학", "k": 3})
    ...
    await news.close()                      # 백엔드 종료 시

- 문제생성: 학생이 '최신 뉴스에서 추천'을 고르면 백엔드가 바로 news.search(...)를 부르고
  결과를 프롬프트에 넣는다(LLM 판단 불필요).
- 훈장님: tool_specs()를 모델에 주고, 모델이 tool_calls를 내면 news.call(이름, 인자)로 실행해
  결과를 role="tool" 메시지로 돌려준다.
"""
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

SERVER = Path(__file__).with_name("news_mcp_server.py")


class NewsMCP:
    def __init__(self, python=sys.executable, server=SERVER):
        # MCP stdio는 PATH 등 일부 환경 변수만 넘긴다 → 뉴스 설정(오프라인 모드·키)은 직접 넘김
        env = {**get_default_environment(),
               **{k: os.environ[k] for k in ("NEWS_OFFLINE", "POLICY_NEWS_KEY", "NEWS_CACHE") if k in os.environ}}
        self._params = StdioServerParameters(command=python, args=[str(server)], cwd=str(Path(server).parent), env=env)
        self._stack = None
        self.session = None

    async def start(self):
        self._stack = AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(self._params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        return self

    async def close(self):
        if self._stack:
            await self._stack.aclose()
        self._stack = self.session = None

    async def __aenter__(self):
        return await self.start()

    async def __aexit__(self, *exc):
        await self.close()

    async def tool_specs(self):
        """MCP 도구 목록을 LLM용 tools 정의(OpenAI function 형식, gen_data.py와 같은 형식)로 바꾼다."""
        tools = (await self.session.list_tools()).tools
        return [{"type": "function",
                 "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
                for t in tools]

    async def call(self, name, arguments):
        """모델이 낸 tool_call을 실행하고 결과(dict)를 돌려준다. 실패하면 {'error': ...}."""
        if isinstance(arguments, str):
            arguments = json.loads(arguments or "{}")
        res = await self.session.call_tool(name, arguments)
        text = "".join(getattr(c, "text", "") for c in res.content)
        if res.is_error:
            return {"error": text}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"text": text}

    async def search(self, query="", category="자유주제", k=5):
        return await self.call("search_news", {"query": query, "category": category, "k": k})


if __name__ == "__main__":
    import asyncio

    async def _demo():
        sys.stdout.reconfigure(encoding="utf-8")
        async with NewsMCP() as news:
            print("tools:", [s["function"]["name"] for s in await news.tool_specs()])
            # 두 기능이 같은 연결을 동시에 써도 되는지 확인
            q, t = await asyncio.gather(
                news.search(category="사회", k=5),                        # 문제생성: 최신 뉴스 논제 추천
                news.call("search_news", '{"query": "청소년 SNS", "k": 2}'),  # 훈장님: 모델의 tool_call
            )
            for name, r in [("문제생성", q), ("훈장님", t)]:
                print(f"== {name}: {len(r.get('articles', []))}건", r.get("error", ""))
                for a in r.get("articles", []):
                    print(f"   {a['date']} {a['title']}")

    asyncio.run(_demo())
