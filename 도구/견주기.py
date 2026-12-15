"""견주기(주제 23): 후보 실행(새 판의 골든게이트)과 지금 champion 판의 실행을 나란히 놓고, 기준을 넘는지 판정한다.  make 견주기 후보=… [기준=0]

  판정 = 후보가 초록불이고, 자동체크 통과율이 champion보다 '기준'(비율, 기본 0)만큼 이상 낮지 않으며, 말투가 통과 기준 이상
  판정은 후보 실행의 태그(견주기_판정·견주기_상대·견주기_기준)로 남는다 → make 승인 이 이것을 본다.
주의: 두 실행의 골든셋 판이 다르면(예: v1 대 v2) 표에 적는다. 그때 통과율 차이는 같은 시험지의 차이가 아니다.
"""
import argparse
import os
import sys
import unicodedata

from mlflow import MlflowClient


def 멈춤(말):
    print(f"멈춤: {말}")
    sys.exit(2)


def 폭(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def 칸(s, n, 왼=False):
    빈 = " " * max(n - 폭(s), 0)
    return f"{s}{빈}" if 왼 else f"{빈}{s}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--후보", required=True, help="후보 실행 id 앞 8자")
    ap.add_argument("--기준", type=float, default=0.0, help="champion보다 통과율이 이만큼(비율)까지 낮아도 통과")
    a = ap.parse_args()
    os.environ.setdefault("MLFLOW_TRACKING_URI", "http://localhost:5000")
    c = MlflowClient()
    exp = c.get_experiment_by_name("hunjang-훈장님")
    후보들 = [r for r in c.search_runs([exp.experiment_id], "tags.종류 = '골든게이트'", max_results=500) if r.info.run_id.startswith(a.후보)]
    if len(후보들) != 1:
        멈춤(f"후보 실행 {a.후보}를 하나로 찾지 못했습니다({len(후보들)}개). 일부만 돌린 실행(골든게이트(일부))은 후보가 될 수 없습니다. make 실험목록 으로 보세요.")
    후보 = 후보들[0]
    mv = c.get_model_version_by_alias("hunjang", "champion")
    지금 = c.get_run(mv.run_id)
    줄 = [("자동체크 통과율", "자동체크_통과율", "{:.0%}"), ("말투 평균", "말투_평균", "{:.2f}"), ("턴 p95(ms)", "턴_지연_p95_ms", "{:.0f}"),
         ("다시뽑기 수", "다시뽑기_수", "{:.0f}"), ("도구오류 수", "도구오류_수", "{:.0f}")]
    print(f"{칸('', 16, True)}  {칸('champion (버전 ' + mv.version + ')', 22)}  {칸('후보', 22)}")
    print(f"{칸('실행', 16, True)}  {칸(지금.info.run_id[:8], 22)}  {칸(후보.info.run_id[:8], 22)}")
    print(f"{칸('이름표', 16, True)}  {칸(지금.info.run_name[:20], 22)}  {칸(후보.info.run_name[:20], 22)}")
    gs = (지금.data.params.get("golden"), 후보.data.params.get("golden"))
    print(f"{칸('골든셋', 16, True)}  {칸(gs[0], 22)}  {칸(gs[1], 22)}")
    for 이름, k, f in 줄:
        x, y = 지금.data.metrics.get(k), 후보.data.metrics.get(k)
        print(f"{칸(이름, 16, True)}  {칸(f.format(x) if x is not None else '-', 22)}  {칸(f.format(y) if y is not None else '-', 22)}")
    통과율차 = 후보.data.metrics.get("자동체크_통과율", 0) - 지금.data.metrics.get("자동체크_통과율", 0)
    초록 = 후보.data.tags.get("초록불") == "True"
    통과 = 초록 and 통과율차 >= -a.기준
    print(f"\n판정 기준: 후보가 초록불이고, 통과율이 champion보다 {a.기준:.0%}p 넘게 낮지 않을 것")
    print(f"통과율 차이 {통과율차:+.0%}p, 후보 {'초록불' if 초록 else '빨간불'} → 판정: {'통과' if 통과 else '미달'}")
    if gs[0] != gs[1]:
        print(f"(두 실행의 골든셋이 다릅니다: {gs[0]} 대 {gs[1]}. 통과율 차이는 같은 시험지의 차이가 아닙니다.)")
    c.set_tag(후보.info.run_id, "견주기_판정", "통과" if 통과 else "미달")
    c.set_tag(후보.info.run_id, "견주기_상대", f"hunjang@champion={mv.version} ({지금.info.run_id[:8]})")
    c.set_tag(후보.info.run_id, "견주기_기준", f"{a.기준:g}")
    print("판정을 후보 실행에 남겼습니다." + (" 다음: make 등록 실행=" + 후보.info.run_id[:8] + " → make 승인 이름=… 버전=…" if 통과 else ""))
    sys.exit(0 if 통과 else 1)
