"""가짜 뉴스 도구 (기준선 실험용).

실제 뉴스 API를 고르기 전까지 쓰는 자리 표시자다. 반환 형식(title, summary, press, date, url)은
실제 API를 붙일 때도 MCP 안에서 이 형식으로 변환해 그대로 유지한다.
기사 내용은 모두 실험용 가짜이며 url은 example.com이다.
"""
import zlib

TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "search_news",
        "description": "최신 뉴스 기사를 검색한다. 최신 이슈 기반 논제를 만들 때만 사용한다.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "검색어"},
                "category": {
                    "type": "string",
                    "enum": ["자유주제", "사회", "과학", "철학", "예체능"],
                    "description": "현재 카테고리",
                },
            },
            "required": ["query"],
        },
    },
}

_ARTICLES = {
    "사회": [
        ("청소년 SNS 이용 시간 제한 법안 국회 논의 시작", "만 16세 미만 청소년의 SNS 이용 시간을 하루 2시간으로 제한하는 법안이 발의되어 찬반 논쟁이 이어지고 있다."),
        ("지방 소도시 버스 노선 감축, 주민 이동권 논란", "승객 감소로 버스 노선이 줄면서 고령 주민의 병원·시장 이용이 어려워졌다는 지적이 나왔다."),
        ("고교 내신 절대평가 전환 공청회 열려", "상대평가가 과도한 경쟁을 부른다는 의견과 변별력이 떨어진다는 의견이 맞섰다."),
    ],
    "과학": [
        ("생성형 AI 데이터센터 전력 소비 급증", "AI 서비스 확산으로 데이터센터 전력 사용량이 크게 늘어 탄소 감축 목표와 충돌한다는 분석이 나왔다."),
        ("유전자 편집 작물 표시 의무화 논의", "유전자 편집 작물을 일반 작물과 구분해 표시해야 하는지를 두고 정부와 시민단체 의견이 엇갈렸다."),
        ("민간 달 탐사선 발사 성공", "민간 기업이 만든 달 탐사선이 궤도 진입에 성공하며 우주 개발의 민간 주도 흐름이 주목받고 있다."),
    ],
    "예체능": [
        ("프로축구 비디오 판독 확대, 경기 흐름 논란", "판정 정확도는 높아졌지만 경기가 자주 끊겨 재미가 줄었다는 팬들의 불만도 커졌다."),
        ("AI가 그린 그림 공모전 수상 취소", "AI로 만든 작품이 미술 공모전에서 수상했다가 규정 위반 논란으로 취소되었다."),
        ("학교 예술 수업 시수 축소 추진", "입시 과목 비중을 늘리기 위해 음악·미술 수업 시간을 줄이는 방안에 교사들이 반발했다."),
    ],
}
_ARTICLES["자유주제"] = [_ARTICLES["사회"][0], _ARTICLES["과학"][0], _ARTICLES["예체능"][1]]
_ARTICLES["철학"] = [_ARTICLES["과학"][1], _ARTICLES["예체능"][1], _ARTICLES["사회"][0]]


def search_news(query: str = "", category: str = "자유주제", **_):
    items = _ARTICLES.get(category, _ARTICLES["자유주제"])
    out = []
    for i, (title, summary) in enumerate(items, 1):
        slug = zlib.crc32(title.encode("utf-8")) % 100000
        out.append({
            "title": title,
            "summary": summary,
            "press": "테스트뉴스",
            "date": f"2026-12-0{i}",
            "url": f"https://example.com/news/{slug}",
        })
    return {"query": query, "articles": out}
