"""허용 범위(스키마) 검사 도구(넷째 날 S4-4, 실습 5). 검사 규칙은 src/스키마.py의 검사()와 같다.

  한 행:   python 도구/스키마검사.py --행 [열=값 …] [--빼기 열] [--범위 스키마/수요_허용범위.yaml]
           값을 주지 않은 열은 정상 예의 값을 쓴다. 숫자가 아닌 값(영하)은 글자로 넣는다.
  파일:    python 도구/스키마검사.py --파일 <CSV나 Parquet> [--범위 …] [--보기 3]
           열마다 범위 밖 행 수를 세고, 범위 밖 행을 열마다 앞에서부터 몇 줄 보인다.
범위 파일을 주지 않으면 스키마/허용범위.yaml(따릉이 소요시간)을 쓴다. 표준 라이브러리, pandas, pyyaml만 쓴다(킷 .venv).
"""
import argparse
import pathlib
import sys

import yaml

킷 = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(킷 / "src"))
from 스키마 import 검사  # noqa: E402

정상예 = {"주행거리_m": 2500, "직선거리_km": 2.1, "시": 8, "요일": 1, "기온_C": -3.2, "강수_mm": 0, "풍속_ms": 1.5, "습도_pct": 40, "대여건수": 500}


def 범위읽기(경로):
    범위 = yaml.safe_load(open(경로, encoding="utf-8")) or {}
    빈칸 = [열 for 열, r in 범위.items() if not isinstance(r, dict) or r.get("최소") is None or r.get("최대") is None]
    if 빈칸:
        raise SystemExit(f"범위 파일 {경로}에 비어 있는 칸이 있습니다: {', '.join(빈칸)}. 최소와 최대에 숫자를 채운 뒤 다시 칩니다")
    return 범위


def 값(글):
    try:
        return int(글)
    except ValueError:
        try:
            return float(글)
        except ValueError:
            return 글


def 한행(a, 범위):
    행 = {열: 정상예.get(열) for 열 in 범위}
    for 쌍 in a.행:
        if "=" not in 쌍:
            raise SystemExit(f"'{쌍}'은 '열=값' 꼴로 씁니다(예: 기온_C=99)")
        열, v = 쌍.split("=", 1)
        행[열] = 값(v)
    for 열 in a.빼기 or []:
        행.pop(열, None)
    print("검사한 행: " + ", ".join(f"{k} {v!r}" if isinstance(v, str) else f"{k} {v}" for k, v in 행.items()))
    문제 = 검사(행, 범위)
    print(f"검사() 결과: {문제}")
    print("통과입니다" if not 문제 else f"문제 {len(문제)}개, 받지 않습니다")


def 파일(a, 범위):
    import pandas as pd
    p = pathlib.Path(a.파일)
    df = pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, encoding="utf-8-sig")
    if "대여일시" in df.columns and ("시" in 범위 or "요일" in 범위) and "시" not in df.columns:
        t = pd.to_datetime(df["대여일시"])
        df["시"], df["요일"] = t.dt.hour, t.dt.dayofweek
        print("시와 요일 열은 대여일시에서 만들었습니다(src/준비.py와 같음)")
    때 = next((c for c in ("일시", "대여일시") if c in df.columns), None)
    print(f"검사: {p} ({len(df):,}행), 허용 범위 {a.범위}")
    밖 = pd.Series(False, index=df.index)
    줄들 = []
    for 열, r in 범위.items():
        if 열 not in df.columns:
            print(f"  {열}: 열이 없습니다")
            continue
        v = pd.to_numeric(df[열], errors="coerce")
        글자 = int((v.isna() & df[열].notna()).sum())
        빈 = int(df[열].isna().sum())
        m = (v < r["최소"]) | (v > r["최대"])
        밖 |= m | (v.isna() & df[열].notna())
        덧 = (f", 숫자가 아닌 값 {글자}행" if 글자 else "") + (f", 빈 값 {빈}행" if 빈 else "")
        print(f"  {열}: {r['최소']}부터 {r['최대']}까지, 범위 밖 {int(m.sum()):,}행{덧}")
        for i in df.index[m]:
            줄들.append((i, 열, df.at[i, 열], r))
    print(f"범위 밖 값이 있는 행: {int(밖.sum()):,}행 (전체 {len(df):,}행)")
    if not 줄들:
        print("범위 밖 행이 없습니다")
        return
    print(f"범위 밖 행(열마다 앞에서 {a.보기}줄까지):")
    본 = {}
    for i, 열, v, r in 줄들:
        본[열] = 본.get(열, 0) + 1
        if 본[열] > a.보기:
            continue
        언제 = str(df.at[i, 때])[:16] if 때 else f"{i + 1}번째 행"
        print(f"  {언제}  {열} {v}  (허용 {r['최소']}부터 {r['최대']}까지)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="허용 범위(스키마) 검사: 한 행이나 파일 전체")
    ap.add_argument("--범위", default="스키마/허용범위.yaml", help="허용 범위 파일(기본 스키마/허용범위.yaml)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--행", nargs="*", help="한 행 검사. 바꿀 값을 '열=값'으로")
    g.add_argument("--파일", help="파일 전체 검사(CSV나 Parquet)")
    ap.add_argument("--빼기", nargs="*", help="한 행 검사에서 뺄 열")
    ap.add_argument("--보기", type=int, default=3, help="열마다 보일 범위 밖 행 수(기본 3)")
    a = ap.parse_args()
    범위 = 범위읽기(a.범위)
    한행(a, 범위) if a.행 is not None else 파일(a, 범위)
