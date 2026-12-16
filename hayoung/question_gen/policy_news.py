"""정책브리핑 정책뉴스 API(문화체육관광부, data.go.kr 15095335) 클라이언트.

API 제약(2026-12-08 실측):
- 조회는 날짜 범위로만 가능(키워드 검색 없음). startDate~endDate 차이는 최대 3일.
- 하루 7~8건 정도. 응답은 XML. 공공누리 제1유형(출처 표시).
그래서 최근 N일 치를 모아 캐시해 두고, 키워드·카테고리로 로컬에서 골라낸다.

반환 형식은 fake_news.search_news와 같다: {"query", "articles": [{title, summary, press, date, url}]}
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
ENDPOINT = "https://apis.data.go.kr/1371000/policyNewsService2/policyNewsList2"
# 컨테이너에서는 코드 폴더에 쓸 수 없어(root 소유) 쓸 수 있는 자리를 NEWS_CACHE로 준다(12-16)
CACHE = Path(os.environ.get("NEWS_CACHE") or HERE / "news_cache.json")
CACHE_TTL = 3600  # 1시간
SOURCE = "대한민국 정책브리핑(www.korea.kr)"
LICENSE = "공공누리 제1유형(출처표시)"

# 카테고리별 관련 부처와 키워드(로컬 필터용 초안)
CATEGORY_HINTS = {
    "사회": {"ministries": ["행정안전부", "고용노동부", "보건복지부", "국토교통부", "성평등가족부", "교육부", "법무부",
                          "재정경제부", "기획예산처", "금융위원회", "공정거래위원회", "중소벤처기업부", "국가보훈부"],
            "keywords": ["청소년", "청년", "학교", "교육", "노동", "복지", "주택", "인구", "지역", "범죄", "안전", "법", "임금", "물가"]},
    "과학": {"ministries": ["과학기술정보통신부", "기후에너지환경부", "산업통상부", "질병관리청", "우주항공청"],
            "keywords": ["AI", "인공지능", "반도체", "로봇", "기후", "환경", "에너지", "우주", "데이터", "디지털", "전기차", "미세먼지"]},
    "철학": {"ministries": ["개인정보보호위원회", "국가인권위원회"],
            "keywords": ["개인정보", "인권", "안전권", "생명", "윤리", "공정", "차별", "AI", "인문"]},
    "예체능": {"ministries": ["문화체육관광부", "국가유산청"],
             "keywords": ["문화", "예술", "체육", "스포츠", "관광", "유산", "음악", "미술", "영화", "콘텐츠", "게임"]},
}


def _key():
    k = os.environ.get("POLICY_NEWS_KEY")
    if k:
        return k
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("POLICY_NEWS_KEY="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("POLICY_NEWS_KEY가 없습니다(.env 또는 환경 변수).")


def _clean(s, limit=None):
    s = re.sub(r"<br\s*/?>|</p>", "\n", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\n\s*\n+", "\n", html.unescape(s)).strip()
    return s[:limit] if limit else s


def _fetch_range(start, end):
    q = urllib.parse.urlencode({"serviceKey": _key(), "startDate": start.strftime("%Y%m%d"),
                                "endDate": end.strftime("%Y%m%d")})
    with urllib.request.urlopen(f"{ENDPOINT}?{q}", timeout=30) as r:
        root = ET.fromstring(r.read())
    code = root.findtext(".//resultCode")
    if code not in ("0", "00"):
        raise RuntimeError(f"정책브리핑 API 오류: {code} {root.findtext('.//resultMsg')}")
    out = []
    for it in root.findall(".//NewsItem"):
        d = it.findtext("ApproveDate") or ""  # MM/DD/YYYY HH:MM:SS
        try:
            date = dt.datetime.strptime(d[:10], "%m/%d/%Y").date().isoformat()
        except ValueError:
            date = d[:10]
        out.append({
            "id": it.findtext("NewsItemId"),
            "title": _clean(it.findtext("Title")),
            "subtitle": _clean(it.findtext("SubTitle1")),
            "body": _clean(it.findtext("DataContents")),
            "ministry": (it.findtext("MinisterCode") or "").strip(),
            "date": date,
            "url": (it.findtext("OriginalUrl") or "").strip(),
            "kogl": (it.findtext("KoglType") or "").strip(),
        })
    return out


def fetch_recent(days=14, today=None, use_cache=True):
    """최근 days일 치 기사를 모은다(3일 제약 때문에 4일 단위로 나눠 호출, 1시간 캐시)."""
    today = today or dt.date.today()
    if os.environ.get("NEWS_OFFLINE") == "1":  # 실험용: 키 없이 저장된 스냅샷만 사용
        return json.loads(CACHE.read_text(encoding="utf-8"))["items"]
    if use_cache and CACHE.exists():
        c = json.loads(CACHE.read_text(encoding="utf-8"))
        if c.get("days") >= days and c.get("today") == today.isoformat() and time.time() - c["fetched"] < CACHE_TTL:
            return c["items"]
    items, end = {}, today
    start_limit = today - dt.timedelta(days=days - 1)
    try:
        while end >= start_limit:
            start = max(end - dt.timedelta(days=3), start_limit)
            for a in _fetch_range(start, end):
                items[a["id"]] = a
            end = start - dt.timedelta(days=1)
    except Exception as e:  # API 실패(키 없음·네트워크·API 오류) → 마지막으로 저장된 news_cache.json으로 대체
        if not CACHE.exists():
            raise
        # 오류 내용에 요청 주소(키 포함)가 섞일 수 있으므로 종류만 남긴다. stdout은 MCP 통신용이라 stderr로.
        print(f"[policy_news] API 실패({type(e).__name__}) → news_cache.json으로 대체", file=sys.stderr, flush=True)
        return json.loads(CACHE.read_text(encoding="utf-8"))["items"]
    items = sorted(items.values(), key=lambda a: a["date"], reverse=True)
    # 임시 파일에 쓴 뒤 교체: 서버가 둘 떠서 동시에 써도 캐시가 깨지지 않게
    tmp = CACHE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"today": today.isoformat(), "days": days, "fetched": time.time(), "items": items},
                              ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, CACHE)
    return items


def _score(a, query, category):
    text = f"{a['title']} {a['subtitle']} {a['body'][:600]}"
    s = 0.0
    for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", query or ""):
        if w in ("최신", "이슈", "뉴스", "논제", "추천", "기반", "요즘", "최근", "관련", "주제"):
            continue
        s += 3 * text.count(w)
    h = CATEGORY_HINTS.get(category)
    if h:
        if a["ministry"] in h["ministries"]:
            s += 2
        s += sum(1 for k in h["keywords"] if k in text)
    return s


def search_news(query="", category="자유주제", k=5, days=14, with_score=False, **_):
    """search_news 도구 구현(가짜 뉴스 도구와 같은 반환 형식)."""
    items = fetch_recent(days)
    # 최근 3일 → 7일 → days(14)일 순서로: 가까운 기간에서 카테고리(또는 검색어)에 맞는 기사(점수>0)를 먼저,
    # 그 안에서는 점수·날짜 순. 맞는 기사가 모자라면 다음 기간 것을 뒤에 잇고, 점수 0인 기사는 맨 뒤.
    today = dt.date.today()

    def tier(a):
        if _score(a, query, category) <= 0:
            return 99
        age = (today - dt.date.fromisoformat(a["date"][:10])).days
        return next((i for i, w in enumerate((3, 7)) if age < w), 2)

    ranked = sorted(items, key=lambda a: (-tier(a), _score(a, query, category), a["date"]), reverse=True)
    if category == "자유주제" and not (query or "").strip():
        ranked = items
    out = []
    for a in ranked[:k]:
        out.append({
            "title": a["title"],
            "summary": (a["subtitle"] + " " + _clean(a["body"], 300)).strip(),
            "press": f"{SOURCE} · {a['ministry']}" if a["ministry"] else SOURCE,
            "date": a["date"],
            "url": a["url"],
            **({"score": _score(a, query, category)} if with_score else {}),
        })
    return {"query": query, "source": SOURCE, "license": LICENSE, "articles": out}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for cat in ["자유주제", "사회", "과학", "철학", "예체능"]:
        r = search_news("최신 이슈", cat)
        print(f"== {cat}")
        for a in r["articles"]:
            print(f"  {a['date']} [{a['press']}] {a['title']}")
