"""재생: 지난 한 달 치 요청을 하루씩 다시 흘려보내며, 들어온 데이터가 모델이 학습한 달과 얼마나 달라졌는지 날마다 점수를 매긴다(여섯째 날).

  make 재생 현재=2018-07                    7월 한 달을 하루씩 흘려보낸다
  make 재생 현재=2018-07 기준=1.0            경보를 울릴 기준(드리프트 점수)을 바꿔서 다시 흘려보낸다
  make 재생 현재=2018-07 날짜=2018-07-01     그날 하루가 무엇이 달랐는지 열마다 본다
  make 채점 달=2018-07                      실제 값이 나온 뒤 그 달의 평균 오차를 센다

하는 일
  1. 모델 레지스트리에서 별칭 champion이 가리키는 모델을 읽는다. 그 모델이 학습한 달이 견주는 달이다.
  2. 하루 치 요청마다 예측하고, 그날 예측값의 분포가 견주는 달의 예측값 분포와 얼마나 다른지 점수를 매긴다(드리프트 점수).
     0이면 같고 클수록 다르다.
  3. 점수가 기준 이상이면 경고다. 기준은 사람이 정한다(감시/임계값.yaml, 또는 명령 끝의 기준).
  4. 날마다 한 줄을 감시 데이터베이스(표 metrics)에 남긴다. 대시보드의 모델 건강 줄이 이 표를 그린다.
오차는 실제 값이 나온 뒤에야 셀 수 있다. 지난 달을 다시 보는 것이라 같은 줄에 함께 찍는다.
바탕 이미지(mlops-base)의 pandas와 numpy로 계산한다. 데이터의 이름과 달은 감시/재생_설정.yaml에 있다.
"""
import argparse
import datetime
import logging
import os
import pathlib
import re
import sys
import time
import unicodedata
import warnings

warnings.filterwarnings("ignore")
import numpy as np      # noqa: E402
import pandas as pd     # noqa: E402
import yaml             # noqa: E402

루트 = pathlib.Path(__file__).resolve().parent.parent
요일글 = "월화수목금토일"
표만들기 = ("CREATE TABLE IF NOT EXISTS metrics (id serial PRIMARY KEY, day timestamp NOT NULL, kind text NOT NULL, dataset text NOT NULL, "
         "drift_score double precision, drifted_columns int, share_missing double precision, mae double precision, "
         "n_rows int, model text, note text, inserted_at timestamp DEFAULT now())")


def 멈춤(글):
    """한 줄로 알리고 끝낸다(오류 추적을 찍지 않는다)."""
    print(글)
    sys.exit(2)


def 폭(글):
    """터미널에서 차지하는 칸 수(한글은 두 칸)."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(글))


def 칸(글, 너비, 왼쪽=False):
    빈 = " " * max(너비 - 폭(글), 0)
    return f"{글}{빈}" if 왼쪽 else f"{빈}{글}"


def 달맞춤(글, 기본):
    """2018-07, 2018-7, 07, 7 을 모두 2018-07 로 읽는다."""
    수 = re.findall(r"\d+", str(글))
    if len(수) == 1 and 1 <= int(수[0]) <= 12:
        return f"{기본[:4]}-{int(수[0]):02d}"
    if len(수) >= 2 and len(수[0]) == 4 and 1 <= int(수[1]) <= 12:
        return f"{수[0]}-{int(수[1]):02d}"
    멈춤(f"달은 2018-07 처럼 씁니다(받은 값: {글})")


def 날짜맞춤(글, 달):
    """2018-07-15, 07-15, 15 를 모두 2018-07-15 로 읽는다."""
    수 = [int(x) for x in re.findall(r"\d+", str(글))]
    try:
        if len(수) == 1:
            return datetime.date(int(달[:4]), int(달[5:]), 수[0])
        if len(수) == 2:
            return datetime.date(int(달[:4]), 수[0], 수[1])
        return datetime.date(수[0], 수[1], 수[2])
    except (ValueError, IndexError):
        멈춤(f"날짜는 {달}-15 처럼 씁니다(받은 값: {글})")


def 읽기(c, 달, 재생파일=True):
    """그 달의 요청. 재생용 파일이 있으면 그 파일을, 없으면 원본을 읽는다. (표, 읽은 파일)."""
    후보 = [c["재생"].format(달=달)] if 재생파일 and c.get("재생") else []
    후보.append(c["원본"].format(달=달))
    경로 = next((x for x in 후보 if (루트 / x).exists()), None)
    if 경로 is None:
        멈춤(f"{달}의 데이터 파일이 없습니다({후보[-1]}). 달을 확인합니다. 예: 현재={c['현재달']}")
    p = 루트 / 경로
    df = pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, encoding="utf-8-sig")
    때 = pd.to_datetime(df[c["날짜열"]])
    df = df[때.dt.strftime("%Y-%m") == 달].copy()
    if df.empty:
        멈춤(f"{경로} 에 {달}의 줄이 없습니다. 달을 확인합니다. 예: 현재={c['현재달']}")
    때 = pd.to_datetime(df[c["날짜열"]])
    df["시"], df["요일"], df["날"] = 때.dt.hour, 때.dt.dayofweek, 때.dt.floor("D")
    return df, 경로


def 거리(u, v):
    """두 분포 사이의 거리(1차원 Wasserstein 거리). scipy.stats.wasserstein_distance와 같은 값이다."""
    u = np.sort(np.asarray(u, dtype=float))
    v = np.sort(np.asarray(v, dtype=float))
    u, v = u[~np.isnan(u)], v[~np.isnan(v)]
    if not len(u) or not len(v):
        return float("nan")
    모두 = np.sort(np.concatenate([u, v]), kind="mergesort")
    사이 = np.diff(모두)
    return float(np.sum(np.abs(np.searchsorted(u, 모두[:-1], "right") / len(u) - np.searchsorted(v, 모두[:-1], "right") / len(v)) * 사이))


def 달라진정도(참조값, 하루값):
    """거리를 견주는 달의 표준편차로 나눈 값(열마다 단위가 달라도 견줄 수 있다)."""
    return 거리(참조값, 하루값) / max(float(np.nanstd(np.asarray(참조값, dtype=float))), 0.001)


def 모델읽기(c, 임시=False):
    """(예측 함수, 화면에 보일 이름, 그 모델이 학습한 달). 레지스트리에서 읽지 못하면 예측 함수가 None이다."""
    if not 임시:
        try:
            import mlflow
            import mlflow.sklearn
            logging.getLogger("mlflow").setLevel(logging.ERROR)
            mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000"))
            cl = mlflow.MlflowClient()
            v = cl.get_model_version_by_alias(c["모델"], "champion")
            모델 = mlflow.sklearn.load_model(f"models:/{c['모델']}/{v.version}")
            학습파일 = cl.get_run(v.run_id).data.params.get("학습파일", "") if v.run_id else ""
            달 = re.search(r"\d{4}-\d{2}", 학습파일)
            return 모델.predict, f"{c['모델']} 버전 {v.version} (실행 번호 {(v.run_id or '-')[:8]})", 달.group(0) if 달 else None
        except Exception as e:  # noqa: BLE001
            print(f"알림: 모델 레지스트리에서 {c['모델']}의 별칭 champion을 읽지 못했습니다({type(e).__name__}).")
            print("      견주는 달의 데이터로 방금 학습한 임시 모델로 계산합니다. 실험 기록 서버가 켜져 있는지 확인합니다: make 시작 스택=공용")
    return None, "임시 모델(견주는 달의 데이터로 방금 학습)", None


def 임시모델(c, 참조):
    from sklearn.ensemble import HistGradientBoostingRegressor
    학 = 참조[(참조[c["타깃"]] >= 1) & (참조[c["타깃"]] <= 60)] if c["타깃"] == "소요시간_분" else 참조   # 학습 때와 같은 규칙
    return HistGradientBoostingRegressor(learning_rate=0.1, max_depth=6, random_state=2018).fit(학[c["피처"]], 학[c["타깃"]]).predict


def 준비(c, 참조달, 현재달, 임시):
    """모델, 견주는 달의 표, 흘려보낼 달의 표. 두 표에 '예측' 열을 더한다."""
    예측, 모델글, 학습달 = 모델읽기(c, 임시)
    까닭 = "명령에서 정한 달" if 참조달 else ("이 모델이 학습한 달" if 학습달 or 예측 is None else "설정 파일의 달")
    참조달 = 참조달 or 학습달 or c["참조달"]
    참조, _ = 읽기(c, 참조달, 재생파일=False)
    현재, 파일 = 읽기(c, 현재달)
    if 예측 is None:
        예측 = 임시모델(c, 참조)
    참조["예측"], 현재["예측"] = 예측(참조[c["피처"]]), 예측(현재[c["피처"]])
    return 예측, 모델글, (참조달, 까닭), 참조, 현재, 파일


def 오차(표, c):
    return float(np.mean(np.abs(표["예측"].to_numpy(dtype=float) - 표[c["타깃"]].to_numpy(dtype=float))))


def 감시DB():
    """감시 데이터베이스의 연결. 닿지 않으면 None(화면의 계산은 그대로 한다)."""
    try:
        import psycopg2
        conn = psycopg2.connect(os.environ.get("MONITOR_DB", "postgresql://monitor:monitor@localhost:5433/monitor"), connect_timeout=3)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(표만들기)
        return conn
    except Exception:  # noqa: BLE001
        return None


def 재생(c, 종류, 참조달, 현재달, 주의, 경고, 쉼, 임시):
    _, 모델글, (참조달, 까닭), 참조, 현재, 파일 = 준비(c, 참조달, 현재달, 임시)
    바탕 = [달라진정도(참조["예측"], 하루["예측"]) for _, 하루 in 참조.groupby("날")]
    print(f"재생: {현재달} 한 달 치 요청 {len(현재):,}건을 하루씩 흘려보냅니다({파일}).")
    print(f"모델: {모델글}")
    print(f"견주는 달: {참조달} ({까닭}, {len(참조):,}건)")
    print(f"경보 기준: 드리프트 점수 {경고:g} 이상이면 경고" + (f", {주의:g} 이상이면 주의" if 주의 < 경고 else ""))
    print("드리프트 점수는 그날의 예측값이 견주는 달의 예측값과 얼마나 다른지를 잰 값입니다(0이면 같고 클수록 다릅니다).")
    print(f"견주는 달 {참조달}의 하루하루를 같은 식으로 재면 {min(바탕):.2f}에서 {max(바탕):.2f} 사이입니다.")
    print(f"오차는 실제 값이 나온 뒤에야 셀 수 있습니다. 이미 지난 달이라 같은 줄에 함께 보입니다.\n")
    conn = 감시DB()
    if conn:
        with conn.cursor() as cur:      # 대시보드의 모델 건강 줄에는 마지막으로 재생한 달만 남긴다
            cur.execute("DELETE FROM metrics WHERE kind='예측' AND dataset=%s", (종류,))
    오차머리 = f"오차({c['단위']})"
    print(f"{칸('날짜', 10, True)}  {칸('요일', 4)}  {칸('요청 수', 8)}  {칸('드리프트 점수', 13)}  {칸(오차머리, 9)}  판정")
    집계, 울린날 = {"정상": 0, "주의": 0, "경고": 0}, []
    for 날, 하루 in 현재.groupby("날"):
        점수, 틀림 = 달라진정도(참조["예측"], 하루["예측"]), 오차(하루, c)
        결과 = "경고" if 점수 >= 경고 else ("주의" if 점수 >= 주의 else "정상")
        집계[결과] += 1
        요일 = 요일글[날.dayofweek]
        if 결과 == "경고":
            울린날.append(f"{날:%m-%d} {요일}")
        print(f"{날:%Y-%m-%d}  {칸(요일, 4)}  {len(하루):>8,}  {점수:>13.3f}  {틀림:>9.2f}  {결과}", flush=True)
        if conn:
            열정도 = [달라진정도(참조[f], 하루[f]) for f in c["피처"]]
            with conn.cursor() as cur:
                cur.execute("INSERT INTO metrics (day, kind, dataset, drift_score, drifted_columns, share_missing, mae, n_rows, model, note) "
                            "VALUES (%s,'예측',%s,%s,%s,%s,%s,%s,%s,%s)",
                            (날.to_pydatetime(), 종류, 점수, sum(x >= 0.1 for x in 열정도), float(하루[c["피처"]].isna().mean().mean()), 틀림, len(하루), 모델글, 결과))
        if 쉼:
            time.sleep(쉼)
    print(f"\n재생 끝: {sum(집계.values())}일 가운데 정상 {집계['정상']}일, 주의 {집계['주의']}일, 경고 {집계['경고']}일")
    전체일 = sum(집계.values())
    어느날 = "" if not 울린날 else ("   날마다 울렸습니다" if len(울린날) == 전체일 else "   " + ", ".join(울린날[:12]) + (f" 외 {len(울린날) - 12}일" if len(울린날) > 12 else ""))
    print(f"경보가 울린 날(드리프트 점수 {경고:g} 이상): {len(울린날)}일{어느날}")
    if 울린날:
        print("다음 걸음은 사람이 정합니다.")
        print(f"  그날 무엇이 달랐는지 보기: 같은 명령 끝에 날짜={현재달}-{울린날[0][3:5]} 처럼 날짜를 붙입니다")
        print(f"  이 달의 데이터로 다시 학습하기: make 재학습 달={현재달}")
    if not conn:
        print("(감시 데이터베이스에 닿지 않아 대시보드의 모델 건강 줄에는 그려지지 않았습니다. make 시작 스택=감시)")


def 그날표(c, 참조달, 현재달, 날, 임시):
    _, 모델글, (참조달, _), 참조, 현재, _ = 준비(c, 참조달, 현재달, 임시)
    하루 = 현재[현재["날"] == pd.Timestamp(날)]
    if 하루.empty:
        멈춤(f"{날}의 요청이 없습니다. {현재달} 안의 날짜를 씁니다. 예: 날짜={현재달}-01")
    print(f"{날}({요일글[날.weekday()]}) 하루의 요청 {len(하루):,}건을 {참조달} 한 달({len(참조):,}건)과 열마다 견줍니다.")
    print(f"모델: {모델글}\n")
    줄들 = sorted(((f, float(참조[f].mean()), float(하루[f].mean()), 달라진정도(참조[f], 하루[f])) for f in c["피처"]), key=lambda x: -x[3])
    줄들.append((f"예측값({c['단위']})", float(참조["예측"].mean()), float(하루["예측"].mean()), 달라진정도(참조["예측"], 하루["예측"])))
    너비 = max(폭(x[0]) for x in 줄들)
    참조머리 = f"{참조달} 평균"
    print(f"{칸('열', 너비, True)}  {칸(참조머리, 14)}  {칸('그날 평균', 12)}  {칸('달라진 정도', 12)}")
    for i, (이름, 앞, 뒤, 정도) in enumerate(줄들):
        print(f"{칸(이름, 너비, True)}  {앞:>14,.1f}  {뒤:>12,.1f}  {정도:>12.2f}" + ("   이 값이 그날의 드리프트 점수입니다" if i == len(줄들) - 1 else ""))
    print(f"\n달라진 정도는 두 분포 사이의 거리를 {참조달}의 표준편차로 나눈 값입니다(0이면 같고 클수록 다릅니다). 많이 달라진 열부터 적었습니다.")


def 채점(c, 참조달, 달, 임시):
    예측, 모델글, _, _, 현재, _ = 준비(c, 참조달, 달, 임시)
    줄들 = []
    if c.get("견줄달") and c["견줄달"] != 달:
        견줄, _ = 읽기(c, c["견줄달"])
        견줄["예측"] = 예측(견줄[c["피처"]])
        줄들.append((c["견줄달"], len(견줄), 오차(견줄, c)))
    줄들.append((달, len(현재), 오차(현재, c)))
    print("채점: 실제 값이 나온 뒤, 예측이 얼마나 틀렸는지 셉니다.")
    print(f"모델: {모델글}\n")
    오차머리 = f"평균 오차({c['단위']})"
    print(f"{칸('달', 7, True)}  {칸('요청 수', 8)}  {칸(오차머리, 13)}")
    for 달이름, 건수, 틀림 in 줄들:
        print(f"{달이름}  {건수:>8,}  {틀림:>13.2f}")
    print(f"\n평균 오차는 요청마다 예측과 실제 값({c['타깃']})의 차이를 재어 평균을 낸 값입니다.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--데이터", default=None)
    ap.add_argument("--참조", default=None)
    ap.add_argument("--현재", default=None)
    ap.add_argument("--기준", default=None)
    ap.add_argument("--날짜", default=None)
    ap.add_argument("--채점", action="store_true")
    ap.add_argument("--임시모델", action="store_true")      # 강사용: 레지스트리를 읽지 않는다
    ap.add_argument("--쉼", type=float, default=None)
    ap.add_argument("--도움말", "-h", "--help", action="store_true")
    a = ap.parse_args()
    if a.도움말:
        print(__doc__)
        sys.exit(0)
    전체 = yaml.safe_load((루트 / "감시" / "재생_설정.yaml").read_text(encoding="utf-8"))
    종류 = (a.데이터 or 전체["기본데이터"]).strip()
    if not isinstance(전체.get(종류), dict):
        멈춤(f"데이터는 {', '.join(k for k, v in 전체.items() if isinstance(v, dict))} 가운데 하나입니다(받은 값: {종류})")
    c = 전체[종류]
    현재달 = 달맞춤(a.현재, c["현재달"]) if a.현재 else c["현재달"]
    참조달 = 달맞춤(a.참조, c["참조달"]) if a.참조 else None
    임계 = yaml.safe_load((루트 / "감시" / "임계값.yaml").read_text(encoding="utf-8"))[종류]
    주의, 경고 = float(임계["드리프트점수_주의"]), float(임계["드리프트점수_경고"])
    if a.기준 is not None:
        try:
            경고 = float(str(a.기준).replace(",", "."))
        except ValueError:
            멈춤(f"기준은 숫자로 씁니다. 예: 기준=0.55  (받은 값: {a.기준})")
        if not 0 < 경고 <= 100:
            멈춤(f"기준은 0보다 큰 수로 씁니다. 예: 기준=0.55  (받은 값: {a.기준})")
    if a.채점:
        채점(c, 참조달, 현재달, a.임시모델)
    elif a.날짜:
        날 = 날짜맞춤(a.날짜, 현재달)
        그날표(c, 참조달, 날.strftime("%Y-%m"), 날, a.임시모델)
    else:
        재생(c, 종류, 참조달, 현재달, 주의, 경고, 전체.get("하루_쉼_초", 0) if a.쉼 is None else a.쉼, a.임시모델)
