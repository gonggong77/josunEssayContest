"""데이터 준비: 파일 읽기, 파생 열(시·요일), 규칙(이상치) 적용, 피처와 타깃 나누기.

  python src/준비.py                              params.yaml의 규칙으로 따릉이 학습·검증 파일을 만든다(넷째 날 S4-3, 여섯째 날 학습)
  python src/준비.py --설정 params_수요.yaml       수요 데이터의 규칙으로 data/준비/수요.parquet를 만든다(넷째 날 실습 4)
"""
import argparse
import pathlib
import pandas as pd, yaml


def 읽기(경로: str) -> pd.DataFrame:
    p = pathlib.Path(경로)
    df = pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, parse_dates=["대여일시", "반납일시"])
    return df


def 파생(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["시"] = df["대여일시"].dt.hour
    df["요일"] = df["대여일시"].dt.dayofweek          # 0은 월요일, 6은 일요일
    return df


def 규칙적용(df: pd.DataFrame, 규칙: dict) -> pd.DataFrame:
    전 = len(df)
    df = df[(df["소요시간_분"] >= 규칙["소요시간_최소_분"]) & (df["소요시간_분"] <= 규칙["소요시간_최대_분"])]
    print(f"규칙 적용: {전:,}행에서 {len(df):,}행으로 ({전-len(df):,}행 제외, {(전-len(df))/전:.1%})")
    return df


def 준비(경로: str, params: dict, 규칙적용여부=True):
    df = 파생(읽기(경로))
    if 규칙적용여부:
        df = 규칙적용(df, params["규칙"])
    X = df[params["데이터"]["피처"]]
    y = df[params["데이터"]["타깃"]]
    return X, y


def 예아니오(값, 칸):
    if 값 in ("예", "아니오"):
        return 값 == "예"
    raise SystemExit(f"{칸}에는 예 또는 아니오를 씁니다 (지금 값: {값!r})")


def 수요준비(params: dict):
    """수요 데이터(시간대별 대여건수)에 규칙 세 가지를 차례로 적용해 한 파일로 쓴다. 규칙마다 뺀 행 수를 찍는다."""
    원본, 결과, 규칙 = params["데이터"]["원본"], params["데이터"]["결과"], params["규칙"]
    for 칸 in ("비운영일_빼기", "대여건수_최소", "대여건수_최대", "기간_시작", "기간_끝"):
        if 규칙.get(칸) is None:
            raise SystemExit(f"설정 파일의 '{칸}' 칸이 비어 있습니다. 값을 채운 뒤 다시 칩니다")
    df = pd.read_csv(원본, encoding="utf-8-sig", parse_dates=["일시"])
    print(f"원본: {len(df):,}행 ({원본})")

    def 빼기(df, 남길, 설명):
        남은 = df[남길]
        print(f"  {설명}: {len(df) - len(남은):,}행 제외")
        return 남은

    if 예아니오(규칙["비운영일_빼기"], "비운영일_빼기"):
        df = 빼기(df, df["운영일"] == "예", "비운영일(운영일 아니오) 빼기")
    else:
        print("  비운영일(운영일 아니오) 빼기: 하지 않음")
    lo, hi = 규칙["대여건수_최소"], 규칙["대여건수_최대"]
    df = 빼기(df, (df["대여건수"] >= lo) & (df["대여건수"] <= hi), f"대여건수 {lo:,}건부터 {hi:,}건까지만 남기기")
    시작, 끝 = str(규칙["기간_시작"]), str(규칙["기간_끝"])
    날 = df["일시"].dt.strftime("%Y-%m-%d")
    df = 빼기(df, (날 >= 시작) & (날 <= 끝), f"기간 {시작}부터 {끝}까지만 남기기")
    out = pathlib.Path(결과)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    print(f"남은 행: {len(df):,}행을 {결과}에 썼습니다")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="규칙을 적용해 학습에 쓸 파일을 data/준비/에 만든다")
    ap.add_argument("--설정", default="params.yaml", help="규칙이 든 설정 파일(기본 params.yaml, 실습 4는 params_수요.yaml)")
    a = ap.parse_args()
    params = yaml.safe_load(open(a.설정, encoding="utf-8"))
    if "원본" in params.get("데이터", {}):
        수요준비(params)
    else:
        for 이름 in ["학습", "검증"]:
            X, y = 준비(params["데이터"][이름], params, 규칙적용여부=(이름 == "학습"))
            out = pathlib.Path("data/준비"); out.mkdir(exist_ok=True)
            pd.concat([X, y], axis=1).to_parquet(out / f"{이름}.parquet", index=False)
            print(f"{이름}: {X.shape[0]:,}행, 피처 {X.shape[1]}개를 data/준비/{이름}.parquet에 썼습니다")
