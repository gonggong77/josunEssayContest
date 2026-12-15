"""입력 검사: 허용범위.yaml 기준으로 빠진 열, 숫자가 아닌 값, 범위 밖 값을 찾는다(넷째 날 S4-4, 일곱째 날 예측 API)."""
import pathlib
import yaml

_경로 = pathlib.Path(__file__).resolve().parent.parent / "스키마" / "허용범위.yaml"


class 범위이탈(ValueError):
    pass


def 허용범위(경로=_경로) -> dict:
    return yaml.safe_load(open(경로, encoding="utf-8"))


def 검사(입력: dict, 범위: dict | None = None) -> list[str]:
    """문제 목록을 돌려준다. 비어 있으면 통과."""
    범위 = 범위 or 허용범위()
    문제 = []
    for 열, r in 범위.items():
        if 열 not in 입력:
            문제.append(f"{열}: 값이 빠졌습니다")
            continue
        v = 입력[열]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            문제.append(f"{열}: 숫자여야 합니다 (받은 값 {v!r})")
        elif not (r["최소"] <= v <= r["최대"]):
            문제.append(f"{열}: 허용 범위 {r['최소']}부터 {r['최대']}까지를 벗어났습니다 (받은 값 {v})")
    return 문제


def 검사하고_예외(입력: dict):
    문제 = 검사(입력)
    if 문제:
        raise 범위이탈("; ".join(문제))


if __name__ == "__main__":
    print(검사({"주행거리_m": 2300, "직선거리_km": 1.3, "시": 8, "요일": 0, "기온_C": 99, "강수_mm": 0, "풍속_ms": 1.5}))
