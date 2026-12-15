"""파이프라인 단계가 함께 쓰는 도구(킷이 써 둔 것, 고치지 않습니다).
저장소(RustFS)에서 표 받기와 올리기, 흐름 설정 읽기, 허용 범위 검사, 단계 시간 맞추기, 계보 파일 쓰기."""
import datetime
import hashlib
import io
import json
import os
import pathlib
import re
import subprocess
import time

import boto3
import pandas as pd
import yaml
from botocore.exceptions import ClientError

킷 = pathlib.Path(__file__).resolve().parent.parent
올린_것 = []          # 이번 실행이 저장소에 올린 표의 주소(올린 차례대로). 실행.py가 끝에 읽어 결과의 행 수를 찍는다


def 저장소():
    """넷째 날의 오브젝트 저장소(RustFS). 주소와 열쇠는 도구/저장소.py와 같다."""
    return boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT", "http://localhost:9000"),
                        aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID", "mlops"),
                        aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY", "mlops2026"), region_name="us-east-1")


def 주소(틀: str, 달: str) -> str:
    """'s3://…/year={연}/month={월}/…' 틀의 {연}·{월} 자리를 달(2018-07)로 채운다."""
    if not re.fullmatch(r"\d{4}-\d{2}", str(달)):
        raise ValueError(f"달은 2018-07 처럼 씁니다(받은 값: {달})")
    연, 월 = 달.split("-")
    return 틀.format(연=연, 월=월)


def _나누기(주소: str):
    버킷, _, 키 = 주소.removeprefix("s3://").partition("/")
    return 버킷, 키


def 표받기(주소: str) -> pd.DataFrame:
    """저장소의 파일 하나를 받아 표로 읽는다(.parquet 또는 .csv)."""
    버킷, 키 = _나누기(주소)
    try:
        몸 = 저장소().get_object(Bucket=버킷, Key=키)["Body"].read()
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404", "NoSuchBucket"):
            raise FileNotFoundError(f"저장소에 {주소} 가 없습니다. python 도구/저장소.py 목록 s3://{버킷}/ 으로 키를 봅니다") from None
        raise
    if 키.endswith(".parquet"):
        return pd.read_parquet(io.BytesIO(몸))
    return pd.read_csv(io.BytesIO(몸), encoding="utf-8-sig")


def 표올리기(표: pd.DataFrame, 주소: str) -> int:
    """표를 저장소의 그 키에 올린다. 같은 키가 있으면 덮어쓴다. 올린 바이트 수를 돌려준다."""
    버킷, 키 = _나누기(주소)
    통 = io.BytesIO()
    if 키.endswith(".parquet"):
        표.to_parquet(통, index=False)
    else:
        표.to_csv(통, index=False, encoding="utf-8-sig")
    저장소().put_object(Bucket=버킷, Key=키, Body=통.getvalue())
    올린_것.append(주소)
    return len(통.getvalue())


def 이어붙이기(주소: str, 표: pd.DataFrame) -> pd.DataFrame:
    """저장소의 그 키에 이미 있는 표 뒤에 새 표를 이어 붙여 돌려준다(저장 방식이 덧붙이기일 때). 있던 것이 없으면 새 표 그대로."""
    try:
        있던 = 표받기(주소)
    except FileNotFoundError:
        return 표
    return pd.concat([있던, 표], ignore_index=True)


def 설정읽기(설정파일: str) -> dict:
    """흐름의 설정 파일(파이프라인/수요_설정.yaml)을 읽고, 값이 쓸 수 있는 것인지 본다."""
    try:
        설정 = yaml.safe_load(open(킷 / 설정파일, encoding="utf-8")) or {}
    except yaml.YAMLError:
        raise ValueError(f"설정 파일 {설정파일}을 읽지 못했습니다. 줄마다 '이름: 값' 꼴인지, 쌍점(:) 뒤에 빈칸이 있는지 봅니다") from None
    if not isinstance(설정, dict):
        raise ValueError(f"설정 파일 {설정파일}을 읽지 못했습니다. 줄마다 '이름: 값' 꼴인지 봅니다")
    for 이름 in ("받기_재시도", "재시도_대기_초", "받기_시간제한_초"):
        if not isinstance(설정.get(이름), int) or isinstance(설정.get(이름), bool) or 설정[이름] < 0:
            raise ValueError(f"설정 파일 {설정파일}의 '{이름}'에는 0이나 그보다 큰 숫자를 적습니다(지금 값: {설정.get(이름)})")
    if 설정.get("저장_방식") not in ("덮어쓰기", "덧붙이기"):
        raise ValueError(f"설정 파일 {설정파일}의 '저장_방식'에는 덮어쓰기 또는 덧붙이기를 적습니다(지금 값: {설정.get('저장_방식')})")
    return 설정


def 범위읽기(범위파일: str) -> dict:
    범위 = yaml.safe_load(open(킷 / 범위파일, encoding="utf-8")) or {}
    빈칸 = [열 for 열, r in 범위.items() if not isinstance(r, dict) or r.get("최소") is None or r.get("최대") is None]
    if 빈칸:
        raise ValueError(f"허용 범위 파일 {범위파일}에 비어 있는 칸이 있습니다: {', '.join(빈칸)}. 최소와 최대에 숫자를 채운 뒤 다시 실행합니다")
    return 범위


def 범위밖(표: pd.DataFrame, 범위: dict):
    """열마다 허용 범위 밖인 행을 센다. (범위 밖 값이 하나라도 있는 행 수, {열: 행 수})를 돌려준다."""
    밖 = pd.Series(False, index=표.index)
    열별 = {}
    for 열, r in 범위.items():
        if 열 not in 표.columns:
            raise ValueError(f"받은 표에 '{열}' 열이 없습니다")
        v = pd.to_numeric(표[열], errors="coerce")
        m = (v < r["최소"]) | (v > r["최대"]) | v.isna()
        if m.any():
            열별[열] = int(m.sum())
        밖 |= m
    return int(밖.sum()), 열별


def 시간맞추기(시작: float, 초: float):
    """단계를 시작한 때부터 정해 둔 초가 찰 때까지 기다린다. 수업 데이터는 작아서 계산이 금방 끝난다.
    운영 데이터 크기에서 걸릴 시간을 흉내 내려고 쓴다(수요_단계.py의 '걸리는_초')."""
    남은 = 초 - (time.time() - 시작)
    if 남은 > 0:
        time.sleep(남은)


def _지문(경로: pathlib.Path) -> str:
    return hashlib.md5(경로.read_bytes()).hexdigest()[:8]


def _킷커밋() -> str:
    try:
        return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(킷), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=5).stdout.strip() or "(모름)"
    except Exception:  # noqa: BLE001
        return "(모름)"


def 계보쓰기(결과: str, 원본: str, 규칙파일: list, 행수: int) -> str:
    """결과 파일 옆에 계보 파일(lineage.json)을 올린다: 이 결과가 어느 원본과 어느 규칙에서, 어느 실행으로 만들어졌는지.
    규칙 파일은 내용의 지문(md5 앞 여덟 자리)과 함께 적는다. 커밋하지 않고 고친 규칙도 지문이 달라진다."""
    try:
        from prefect.runtime import flow_run
        실행이름, 흐름이름 = flow_run.name or "(Prefect 밖에서 실행)", flow_run.flow_name or ""
    except Exception:  # noqa: BLE001
        실행이름, 흐름이름 = "(Prefect 밖에서 실행)", ""
    계보 = {"결과": 결과, "원본": 원본,
          "규칙": {f: _지문(킷 / f) for f in 규칙파일 if (킷 / f).exists()},
          "킷_커밋": _킷커밋(), "흐름": 흐름이름, "실행_이름": 실행이름,
          "만든_시각": datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"), "행_수": int(행수)}
    버킷, 키 = _나누기(결과)
    계보키 = 키.rsplit("/", 1)[0] + "/lineage.json"      # 키에는 영문 소문자만 쓴다(넷째 날의 키 규칙). lineage는 계보
    저장소().put_object(Bucket=버킷, Key=계보키, Body=json.dumps(계보, ensure_ascii=False, indent=1).encode("utf-8"))
    return f"s3://{버킷}/{계보키}"
