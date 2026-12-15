"""다시 학습하기: 그 달의 데이터로 모델을 다시 만들어 모델 레지스트리에 후보(별칭 challenger)로 올린다. make 재학습 달=2018-07 이 부른다.

  python 도구/재학습.py --달 2018-07          7월 데이터로 다시 학습한다(달은 7, 07, 2018-7 로 써도 된다)
  python 도구/재학습.py --달 2018-07 --다시    같은 데이터와 같은 설정의 후보가 이미 있어도 한 번 더 만든다

하는 일
  1. 지금 쓰는 모델(별칭 champion)의 설정값을 그 실행의 기록에서 읽는다. 설정은 그대로 두고 데이터만 바꾼다.
  2. 그 달의 파일로 학습하고, 다음 달의 파일로 오차를 잰다. 실험 기록에 실행 하나가 남는다(src/학습.py 와 같은 꼴의 기록).
  3. 그 실행의 모델을 모델 레지스트리에 올린다. 새 버전 번호가 붙고, 별칭 challenger가 그 버전을 가리킨다. 별칭 champion은 건드리지 않는다.
학습에 쓰는 파일은 data/시연/따릉이_소요시간_<달>.parquet 이다(실제 소요 시간이 붙은 그 달의 데이터).
바탕 이미지의 컨테이너에서 돈다(도구/바탕에서.py). 같은 명령을 다시 쳐도 같은 후보를 또 만들지 않는다."""
import argparse
import os
import pathlib
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from 바탕에서 import 다시띄우기  # noqa: E402

킷 = pathlib.Path(__file__).resolve().parent.parent
파일꼴 = "data/시연/따릉이_소요시간_{달}.parquet"
후보별칭, 지금별칭 = "challenger", "champion"
맞출설정 = (("학습률", float), ("최대깊이", int), ("나무수", int), ("시드", int))      # 지금 쓰는 모델의 실행 기록에서 그대로 가져올 설정값


def 멈춤(글, 코드=0):
    """한 줄로 알리고 끝낸다. 값이 틀렸거나 빠진 것은 코드 0(make가 실패 줄을 덧붙이지 않게), 환경의 고장은 코드 2."""
    print(글)
    sys.exit(코드)


def 달맞춤(글: str) -> str:
    """2018-07, 2018-7, 07, 7, 7월 을 모두 2018-07 로 읽는다."""
    수 = re.findall(r"\d+", str(글 or ""))
    if len(수) == 1 and 1 <= int(수[0]) <= 12:
        return f"2018-{int(수[0]):02d}"
    if len(수) >= 2 and len(수[0]) == 4 and 1 <= int(수[1]) <= 12:
        return f"{수[0]}-{int(수[1]):02d}"
    멈춤(f"달이 필요합니다. 예: make 재학습 달=2018-07  (받은 값: {글 or '없음'})")


def 다음달(달: str) -> str:
    해, 월 = int(달[:4]), int(달[5:])
    return f"{해 + 1}-01" if 월 == 12 else f"{해}-{월 + 1:02d}"


def 칸(글: str, 너비: int) -> str:
    폭 = sum(2 if ord(c) > 0x2E7F else 1 for c in 글)
    return 글 + " " * max(너비 - 폭, 0)


def 줄(이름: str, 값, 풀이: str = ""):
    print(f"  {칸(이름 + ':', 16)}{칸(str(값), 10)}{'  (' + 풀이 + ')' if 풀이 else ''}".rstrip())


def 설정글(m: dict) -> str:
    return f"모델 {m['종류']}, 학습률 {m['학습률']}, 최대깊이 {m['최대깊이']}"


def main():
    ap = argparse.ArgumentParser(description="그 달의 데이터로 다시 학습해 후보로 올린다")
    ap.add_argument("--달", default="")
    ap.add_argument("--다시", action="store_true", help="같은 후보가 이미 있어도 한 번 더 만든다")
    ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    달 = 달맞춤(a.달)
    견줄달 = 다음달(달)
    학습파일, 견줄파일 = 파일꼴.format(달=달), 파일꼴.format(달=견줄달)
    # 컨테이너를 띄우기 전에 볼 수 있는 잘못은 여기서 바로 알린다(띄우는 데 몇 초가 든다)
    if not (킷 / 학습파일).exists():
        멈춤(f"{달}의 데이터 파일이 없습니다({학습파일}). 달을 확인합니다. 예: make 재학습 달=2018-07")
    if not (킷 / 견줄파일).exists():
        멈춤(f"다음 달({견줄달})의 데이터 파일이 없어 오차를 잴 수 없습니다({견줄파일}). 2018-01부터 2018-11까지의 달을 씁니다.")
    다시띄우기("retrain")

    # ---------------- 여기부터 바탕 이미지의 컨테이너 안
    import contextlib
    import io
    import logging
    import time
    import warnings
    warnings.filterwarnings("ignore")
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    import mlflow
    import yaml
    from mlflow.exceptions import MlflowException
    logging.getLogger("mlflow").setLevel(logging.ERROR)
    sys.path.insert(0, str(킷 / "src"))
    import 학습 as 학습모듈

    os.chdir(킷)
    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    이름 = os.environ.get("REGISTERED_MODEL") or params["추적"]["등록이름"]
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
    c = mlflow.MlflowClient()
    try:
        지금 = c.get_model_version_by_alias(이름, 지금별칭)
    except MlflowException:
        멈춤(f"모델 레지스트리의 {이름}에 지금 쓰는 모델(별칭 {지금별칭})이 없습니다.\n"
            "  다섯째 날 주제 19의 차례로 붙입니다: make 모델목록 으로 버전을 보고 make 별칭 버전=1")
    옛설정 = c.get_run(지금.run_id).data.params if 지금.run_id else {}
    m = params["모델"]
    if 옛설정.get("모델") in ("linear", "hgb", "rf"):
        m["종류"] = 옛설정["모델"]
    for 설정, 형 in 맞출설정:
        try:
            m[설정] = 형(float(옛설정[설정]))
        except (KeyError, TypeError, ValueError):
            pass                                      # 그 실행의 기록에 없는 값은 설정 파일의 값을 쓴다
    params["데이터"]["학습"], params["데이터"]["검증"] = 학습파일, 견줄파일
    번호 = 학습모듈.파일번호(학습파일)[:8] if hasattr(학습모듈, "파일번호") else __import__("hashlib").md5(open(학습파일, "rb").read()).hexdigest()[:8]

    # 같은 데이터, 같은 설정으로 만든 후보가 이미 있으면 또 만들지 않는다(모델 버전 번호가 헛되이 늘지 않게)
    try:
        후보 = c.get_model_version_by_alias(이름, 후보별칭)
    except MlflowException:
        후보 = None
    if 옛설정.get("학습파일_번호") == 번호 and not a.다시:
        멈춤(f"지금 쓰는 모델(버전 {지금.version})이 이미 {달} 데이터로 학습한 것입니다(데이터 번호 {번호}). 새로 만들지 않았습니다.\n"
            f"  그래도 한 번 더 만들려면: make 재학습 달={달} 다시=1")
    if 후보 is not None and not a.다시 and 후보.run_id and 후보.version != 지금.version:
        p = c.get_run(후보.run_id).data.params
        같음 = (후보.tags.get("데이터_번호") == 번호 and p.get("모델") == m["종류"]
              and all(str(p.get(설정)) == str(m.get(설정)) for 설정, _ in 맞출설정))
        if 같음:
            print(f"{달} 데이터와 같은 설정으로 다시 학습한 후보가 이미 있습니다. 새로 만들지 않았습니다.")
            줄("데이터 번호", 번호, "학습에 쓴 파일의 번호 앞 여덟 자")
            줄("실행 번호", 후보.run_id[:8], "실험 기록에 남은 그 실행의 번호 앞 여덟 자")
            줄("모델 버전", 후보.version, f"모델 레지스트리 {이름}의 버전. 별칭 {후보별칭}가 이 버전을 가리킵니다")
            print(f"한 번 더 만들려면: make 재학습 달={달} 다시=1   지금 쓰는 모델과 견주려면: make 견주기")
            return

    숨김 = io.StringIO()                               # src/준비.py 와 src/학습.py 가 찍는 줄은 숨기고 아래의 줄만 보인다
    t0 = time.time()
    try:
        with contextlib.redirect_stdout(숨김):
            실행 = 학습모듈.학습(params, f"재학습-{달}", True)
    except SystemExit as e:
        멈춤(str(e) if e.code not in (None, 0) else "학습이 끝나지 않았습니다.", 2)
    except Exception as e:  # noqa: BLE001
        멈춤(f"학습이 끝나지 않았습니다: {str(e).splitlines()[0][:200]}\n  실험 기록 서버와 저장소가 켜져 있는지 봅니다: make 시작 스택=공용", 2)
    전체초 = time.time() - t0
    run = c.get_run(실행)
    if "학습파일_번호" not in run.data.params:        # 학습 도구가 파일의 번호를 남기지 않는 판이면 여기서 남긴다
        c.log_param(실행, "학습파일_번호", 번호)
    c.set_tag(실행, "재학습", f"{달} 데이터로 다시 학습(모델 버전 {지금.version}의 설정 그대로)")
    try:
        with contextlib.redirect_stderr(io.StringIO()):       # 라이브러리가 찍는 영어 두 줄을 숨긴다
            버전 = mlflow.register_model(f"runs:/{실행}/model", 이름).version
    except MlflowException as e:
        멈춤(f"실행 {실행[:8]}의 모델을 모델 레지스트리에 올리지 못했습니다: {str(e).splitlines()[0][:200]}", 2)
    c.set_registered_model_alias(이름, 후보별칭, 버전)
    for 키, 값 in {"학습한_달": 달, "데이터_번호": 번호, "견줄_달": 견줄달}.items():
        c.set_model_version_tag(이름, 버전, 키, 값)

    지표 = run.data.metrics
    행 = re.search(r"규칙 적용: ([\d,]+)행에서 ([\d,]+)행으로", 숨김.getvalue())
    행글 = f"{행.group(1)}행 가운데 규칙에 맞는 {행.group(2)}행" if 행 else f"{int(지표.get('학습행수', 0)):,}행"
    print(f"{달} 데이터로 다시 학습했습니다.")
    줄("학습에 쓴 파일", 학습파일, 행글)
    줄("설정값", f"지금 쓰는 모델(버전 {지금.version})과 같게", 설정글(m))
    줄("데이터 번호", 번호, "학습에 쓴 파일의 번호 앞 여덟 자")
    줄("실행 번호", 실행[:8], "실험 기록에 남은 이번 실행의 번호 앞 여덟 자")
    줄("모델 버전", 버전, f"모델 레지스트리 {이름}에 올렸습니다. 별칭 {후보별칭}가 이 버전을 가리킵니다")
    if "MAE_분" in 지표:
        줄("오차(MAE)", f"{지표['MAE_분']:.3f}분", f"다음 달인 {견줄달} 데이터로 잼")
    print(f"모델을 만드는 데 {지표.get('학습_초', 0):.1f}초, 기록하고 올리는 것까지 {전체초:.1f}초 걸렸습니다.")
    print("다음 걸음: 지금 쓰는 모델과 견줍니다.  make 견주기")


if __name__ == "__main__":
    main()
