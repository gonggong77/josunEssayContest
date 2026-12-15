"""흐름 하나를 실행하고 기록을 정리합니다(킷이 써 둔 것, 고치지 않습니다). make 파이프라인 이 컨테이너 안에서 부릅니다.

  python 파이프라인/실행.py --이름 수요 --달 2018-08

하는 일: (1) 흐름 파일을 찾아 빈칸(____)이 남았는지 봅니다 (2) 흐름을 실행합니다
        (3) Prefect 서버에 남은 기록에서 단계별 시간을 표로 찍고, 대시보드에 단계마다 표시를 남깁니다
        (4) 실패했으면 어느 단계가 왜 실패했는지, 끝으로 저장소에 올라간 결과의 행 수를 찍습니다."""
import argparse
import importlib.util
import io
import pathlib
import sys
import time
import tokenize

여기 = pathlib.Path(__file__).resolve().parent
킷 = 여기.parent
sys.path[:0] = [str(여기), str(킷 / "src"), str(킷 / "도구")]


def 흐름파일(이름):
    for f in (여기 / f"{이름}.py", 여기 / f"{이름}_흐름.py"):
        if f.exists():
            return f
    sys.exit(f"흐름 파일이 없습니다: 파이프라인/{이름}.py 또는 파이프라인/{이름}_흐름.py")


def 빈칸확인(파일):
    글 = 파일.read_text(encoding="utf-8")
    줄 = sorted({t.start[0] for t in tokenize.generate_tokens(io.StringIO(글).readline) if t.type == tokenize.NAME and "____" in t.string})
    if 줄:
        print(f"{파일.name}에 빈칸(____)이 남아 있습니다. 채운 뒤 다시 실행합니다.")
        for n in 줄:
            print(f"  {n}번째 줄: {글.splitlines()[n - 1].strip()}")
        sys.exit(2)


def 기록읽기(flow_run_id, 기다림=8.0):
    """Prefect 서버에서 이 실행의 단계 기록을 읽는다. 서버가 기록을 다 적을 때까지 잠깐 기다린다."""
    from prefect.client.orchestration import get_client
    from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterId
    끝, 단계들 = time.time() + 기다림, []
    with get_client(sync_client=True) as c:
        while True:
            실행 = c.read_flow_run(flow_run_id)
            단계들 = c.read_task_runs(flow_run_filter=FlowRunFilter(id=FlowRunFilterId(any_=[flow_run_id])))
            다끝남 = 단계들 and all(t.state and t.state.is_final() and t.end_time for t in 단계들)
            if (다끝남 and 실행.state and 실행.state.is_final()) or time.time() > 끝:
                return 실행, sorted(단계들, key=lambda t: (t.start_time or t.expected_start_time, t.name))
            time.sleep(0.5)


def 초(구간):
    return 구간.total_seconds() if 구간 is not None else 0.0


def main():
    ap = argparse.ArgumentParser(description="흐름 하나를 실행하고 단계별 기록을 찍는다")
    ap.add_argument("--이름", required=True)
    ap.add_argument("--달", required=True)
    a = ap.parse_args()
    파일 = 흐름파일(a.이름)
    빈칸확인(파일)
    import 고장                                         # 파이프라인/고장.py: make 파이프라인 … 고장=… 으로 건 고장
    if 고장.건_것 and 고장.건_것 not in 고장.쓸수있는것:
        sys.exit(f"고장은 {', '.join(고장.쓸수있는것)} 가운데 하나입니다(받은 값: {고장.건_것})")
    spec = importlib.util.spec_from_file_location("흐름모듈", 파일)
    모듈 = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(모듈)
    except ValueError as e:                            # 설정 파일의 값이 틀렸을 때(공용.설정읽기)
        print(f"흐름을 시작하지 못했습니다. {e}")
        sys.exit(2)

    상태 = 모듈.흐름(a.달, return_state=True)          # 실패해도 여기서 멈추지 않고 상태를 받는다
    실행, 단계들 = 기록읽기(상태.state_details.flow_run_id)

    from 표시 import 보내기                             # 도구/표시.py: 대시보드에 구간 표시
    print()
    print(f"== 실행 기록 (Prefect 화면 http://localhost:4200 에도 남았습니다) ==")
    print(f"실행 이름: {실행.name}    흐름: {a.이름}    달: {a.달}    상태: {실행.state.name}")
    print("  시작      걸린 시간  시도  상태        단계")
    합 = 0.0
    for t in 단계들:
        걸림 = 초(t.total_run_time) or (초(t.end_time - t.start_time) if t.end_time and t.start_time else 0.0)
        합 += 걸림
        이름 = t.name.rsplit("-", 1)[0]
        시작 = t.start_time.astimezone().strftime("%H:%M:%S") if t.start_time else "--:--:--"
        print(f"  {시작}  {걸림:6.1f}초   {t.run_count:>2}   {t.state.name:<10}  {이름}")
        if t.start_time and t.end_time:
            시도 = f" · 시도 {t.run_count}번" if t.run_count > 1 else ""
            보내기({"time": int(t.start_time.timestamp() * 1000), "timeEnd": int(t.end_time.timestamp() * 1000), "tags": ["파이프라인"],
                 "text": f"{a.이름} 단계 {이름} · {걸림:.1f}초{시도} · {t.state.name}"})
    전체 = 초(실행.end_time - 실행.start_time) if 실행.end_time and 실행.start_time else 초(실행.total_run_time)
    print(f"단계 {len(단계들)}개의 시간을 더하면 {합:.1f}초, 흐름이 시작해서 끝날 때까지는 {전체:.1f}초입니다.")
    for t in 단계들:
        if t.state.is_failed():
            까닭 = (t.state.message or "").removeprefix("Task run encountered an exception ").strip()
            print(f"실패한 단계: {t.name.rsplit('-', 1)[0]}    까닭: {까닭}")
    import 공용                                         # 파이프라인/공용.py: 이번 실행이 저장소에 올린 표의 주소를 적어 두었다
    if 공용.올린_것:
        try:
            print(f"결과: {공용.올린_것[0]} 에 {len(공용.표받기(공용.올린_것[0])):,}행이 있습니다.")
        except Exception as e:  # noqa: BLE001
            print(f"결과: {공용.올린_것[0]} 을 다시 읽지 못했습니다({type(e).__name__}).")
    else:
        print("결과: 이번 실행은 저장소에 올리지 않았습니다(올리기 단계까지 가지 못했습니다).")
    sys.exit(0 if 상태.is_completed() else 1)


if __name__ == "__main__":
    main()
