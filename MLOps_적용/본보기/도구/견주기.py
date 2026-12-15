"""견주기: 지금 쓰는 모델(별칭 champion)과 후보(별칭 challenger)를 같은 달의 데이터로 견준다. make 견주기 [기준=0.5] 가 부른다.

  python 도구/견주기.py                 두 모델의 오차를 나란히 본다
  python 도구/견주기.py --기준 0.5       후보의 오차가 0.5분 넘게 낮으면 통과, 아니면 미달로 판정하고, 그 판정을 후보의 기록에 남긴다
  python 도구/견주기.py --달 2018-09     견줄 달을 바꾼다(주지 않으면 후보가 학습한 달의 다음 달)

견줄 달의 파일은 두 모델이 모두 학습에 쓰지 않은 데이터다. 오차는 실제 소요 시간과 예측의 차이를 평균한 값(MAE, 분)이다.
판정은 make 승인 이 읽는다. 통과 판정이 없는 후보는 승인할 수 없다.
바탕 이미지의 컨테이너에서 돈다(도구/바탕에서.py)."""
import argparse
import datetime
import os
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from 바탕에서 import 다시띄우기  # noqa: E402

킷 = pathlib.Path(__file__).resolve().parent.parent
파일꼴 = "data/시연/따릉이_소요시간_{달}.parquet"
후보별칭, 지금별칭 = "challenger", "champion"
한국시각 = datetime.timezone(datetime.timedelta(hours=9))


def 멈춤(글, 코드=0):
    """한 줄로 알리고 끝낸다. 값이 틀렸거나 빠진 것은 코드 0(make가 실패 줄을 덧붙이지 않게), 환경의 고장은 코드 2."""
    print(글)
    sys.exit(코드)


def 폭(글) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(글))


def 칸(글, 너비: int, 오른쪽=False) -> str:
    글 = str(글)
    빈 = " " * max(너비 - 폭(글), 0)
    return 빈 + 글 if 오른쪽 else 글 + 빈


def 표(머리: list, 줄들: list, 오른쪽=frozenset()) -> str:
    너비 = [max(폭(x) for x in 열) for 열 in zip(머리, *줄들)]
    return "\n".join("  " + "  ".join(칸(x, w, i in 오른쪽) for i, (x, w) in enumerate(zip(줄, 너비))).rstrip() for 줄 in [머리, *줄들])


def 기준맞춤(글):
    """0.5, 0.5분, 0,5 를 모두 0.5 로 읽는다. 주지 않았으면 None."""
    if 글 is None or str(글).strip() == "":
        return None
    try:
        값 = float(str(글).strip().replace("분", "").replace(",", "."))
    except ValueError:
        멈춤(f"기준은 분으로 쓰는 수입니다. 예: make 견주기 기준=0.5  (받은 값: {글})")
    if 값 < 0 or 값 > 60:
        멈춤(f"기준은 0 이상 60 이하의 수입니다. 예: make 견주기 기준=0.5  (받은 값: {글})")
    return 값


def 달맞춤(글):
    수 = re.findall(r"\d+", str(글 or ""))
    if len(수) == 1 and 1 <= int(수[0]) <= 12:
        return f"2018-{int(수[0]):02d}"
    if len(수) >= 2 and len(수[0]) == 4 and 1 <= int(수[1]) <= 12:
        return f"{수[0]}-{int(수[1]):02d}"
    멈춤(f"달은 2018-08 처럼 씁니다(받은 값: {글})")


def 다음달(달: str) -> str:
    해, 월 = int(달[:4]), int(달[5:])
    return f"{해 + 1}-01" if 월 == 12 else f"{해}-{월 + 1:02d}"


def main():
    ap = argparse.ArgumentParser(description="지금 쓰는 모델과 후보를 같은 달의 데이터로 견준다")
    ap.add_argument("--기준", default=None, help="후보의 오차가 이만큼(분) 넘게 낮아야 통과")
    ap.add_argument("--달", default="", help="견줄 달(기본은 후보가 학습한 달의 다음 달)")
    ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    기준 = 기준맞춤(a.기준)
    견줄달 = 달맞춤(a.달) if a.달 else None
    if 견줄달 and not (킷 / 파일꼴.format(달=견줄달)).exists():
        멈춤(f"{견줄달}의 데이터 파일이 없습니다({파일꼴.format(달=견줄달)}). 달을 확인합니다.")
    다시띄우기("compare")

    # ---------------- 여기부터 바탕 이미지의 컨테이너 안
    import contextlib
    import io
    import logging
    import warnings
    warnings.filterwarnings("ignore")
    import mlflow
    import mlflow.sklearn
    import yaml
    from mlflow.exceptions import MlflowException
    from sklearn.metrics import mean_absolute_error
    logging.getLogger("mlflow").setLevel(logging.ERROR)
    sys.path.insert(0, str(킷 / "src"))
    from 준비 import 준비

    os.chdir(킷)
    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    이름 = os.environ.get("REGISTERED_MODEL") or params["추적"]["등록이름"]
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
    c = mlflow.MlflowClient()

    def 별칭으로(별칭):
        try:
            return c.get_model_version_by_alias(이름, 별칭)
        except MlflowException:
            return None

    지금, 후보 = 별칭으로(지금별칭), 별칭으로(후보별칭)
    if 지금 is None:
        멈춤(f"모델 레지스트리의 {이름}에 지금 쓰는 모델(별칭 {지금별칭})이 없습니다. make 모델목록 으로 버전을 봅니다.")
    if 후보 is None or 후보.version == 지금.version:
        멈춤(f"견줄 후보(별칭 {후보별칭})가 없습니다. 지금 쓰는 모델은 버전 {지금.version}입니다.\n"
            "  후보는 다시 학습하면 생깁니다: make 재학습 달=2018-07")

    def 기록(v):
        """그 버전을 만든 실행의 기록에서 (학습한 달, 데이터 번호)."""
        p = c.get_run(v.run_id).data.params if v.run_id else {}
        달 = re.search(r"\d{4}-\d{2}", p.get("학습파일", ""))
        번호 = p.get("학습파일_번호") or v.tags.get("데이터_번호") or "-"
        return (달.group(0) if 달 else "-"), 번호

    (지금달, 지금번호), (후보달, 후보번호) = 기록(지금), 기록(후보)
    견줄달 = 견줄달 or 후보.tags.get("견줄_달") or (다음달(후보달) if 후보달 != "-" else "2018-08")
    파일 = 파일꼴.format(달=견줄달)
    if not pathlib.Path(파일).exists():
        멈춤(f"{견줄달}의 데이터 파일이 없습니다({파일}). 견줄 달을 정해 다시 칩니다. 예: make 견주기 달=2018-08")
    with contextlib.redirect_stdout(io.StringIO()):
        X, y = 준비(파일, params, 규칙적용여부=False)
    오차 = {}
    for v in (지금, 후보):
        try:
            모델 = mlflow.sklearn.load_model(f"models:/{이름}/{v.version}")
        except Exception as e:  # noqa: BLE001
            멈춤(f"모델 버전 {v.version}의 파일을 읽지 못했습니다: {str(e).splitlines()[0][:160]}\n  저장소가 켜져 있는지 봅니다: make 시작 스택=공용", 2)
        오차[v.version] = float(mean_absolute_error(y, 모델.predict(X)))
    차이 = round(오차[지금.version] - 오차[후보.version], 3)

    print(f"지금 쓰는 모델과 후보를 {견줄달} 데이터({len(X):,}건)로 견줍니다. 두 모델이 모두 학습에 쓰지 않은 달입니다.")
    오차머리 = f"{견줄달} 오차(분)"
    print(표(["", "모델 버전", "별칭", "학습한 달", "데이터 번호", "실행 번호", 오차머리],
            [["지금 쓰는 모델", 지금.version, 지금별칭, 지금달, 지금번호, (지금.run_id or "-")[:8], f"{오차[지금.version]:.3f}"],
             ["후보", 후보.version, 후보별칭, 후보달, 후보번호, (후보.run_id or "-")[:8], f"{오차[후보.version]:.3f}"]], 오른쪽={1, 6}))
    if 차이 > 0:
        print(f"차이: 후보의 오차가 {차이:.3f}분 낮습니다.")
    elif 차이 < 0:
        print(f"차이: 후보의 오차가 {-차이:.3f}분 높습니다.")
    else:
        print("차이: 두 모델의 오차가 같습니다.")
    if 기준 is None:
        print("기준을 정해 판정하려면: make 견주기 기준=0.5   (후보의 오차가 0.5분 넘게 낮아야 통과. 수는 내가 정합니다)")
        return
    통과 = 차이 > 기준
    print(f"기준: 후보의 오차가 {기준:g}분 넘게 낮아야 통과")
    if 통과:
        print(f"판정: 통과  (차이 {차이:.3f}분이 기준 {기준:g}분보다 큽니다)")
    else:
        print(f"판정: 미달  (차이 {차이:.3f}분이 기준 {기준:g}분을 넘지 못했습니다)")
    if 후보.tags.get("승인자"):
        print(f"이 후보(모델 버전 {후보.version})는 이미 승인되었습니다({후보.tags['승인자']}, {후보.tags.get('승인_때', '-')}). 남아 있는 판정 기록은 바꾸지 않았습니다.")
        return
    때 = datetime.datetime.now(한국시각).strftime("%Y-%m-%d %H:%M")
    for 키, 값 in {"판정": "통과" if 통과 else "미달", "판정_기준_분": f"{기준:g}", "판정_차이_분": f"{차이:.3f}", "판정_지금_버전": 지금.version,
                 "판정_견준_달": 견줄달, "판정_지금_오차": f"{오차[지금.version]:.3f}", "판정_후보_오차": f"{오차[후보.version]:.3f}", "판정_때": 때}.items():
        c.set_model_version_tag(이름, 후보.version, 키, str(값))
    print(f"이 판정을 후보(모델 버전 {후보.version})의 기록에 남겼습니다.")
    if 통과:
        print("다음 걸음: 사람이 이름을 적어 승인합니다.  make 승인 이름=홍길동   (홍길동 자리에 내 이름)")
    else:
        print("미달인 후보는 승인할 수 없습니다. 기준을 다시 정해 판정하려면 같은 명령의 수를 바꿉니다.  예: make 견주기 기준=0")


if __name__ == "__main__":
    main()
