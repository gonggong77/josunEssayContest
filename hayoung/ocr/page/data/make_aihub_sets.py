"""AI Hub 문장 손글씨에서 시험셋 T1(한 줄 300개)·T2용 줄 묶음(쪽 50개)을 뽑는다.

- 원본 zip은 풀지 않고 필요한 png만 꺼낸다.
- 같은 사람(성별·나이·직업)이 이어 쓴 줄은 image_id가 연속 → T2 한 쪽 = 한 사람의 연속 줄 8~12개.
- T1과 T2는 줄이 겹치지 않는다. 사람(작성자)은 섞여도 됨(시험 전용, 학습 안 씀).

python make_aihub_sets.py <AI Hub 01.손글씨 폴더> <출력 폴더>
"""
import json, random, sys, zipfile
from collections import defaultdict
from pathlib import Path

SEED = 20261209
N_T1, N_T2, T2_MIN, T2_MAX = 300, 50, 8, 12


def main(root, out):
    root, out = Path(root), Path(out)
    rnd = random.Random(SEED)
    ann = {a["image_id"]: a for a in json.load(open(root / "handwriting_data_info_clean.json", encoding="utf-8"))["annotations"]}
    zname = "02_handwriting_sentence_images.zip"  # 38명. 01(6명)은 원고지 숫자 캐기에 썼으므로 뺌
    z = zipfile.ZipFile(root / zname)
    names = {n.split("/")[-1][:-4]: n for n in z.namelist() if n.endswith(".png")}

    # 작성자별 연속 id 목록
    by_w = defaultdict(list)
    for i in sorted(names, key=int):
        at = ann[i]["attributes"]
        by_w[(at["gender"], at["age"], at["job"])].append(i)
    writers = sorted(by_w)

    # T2: 작성자를 돌아가며 연속 구간을 뽑음
    used, t2 = set(), []
    k = 0
    while len(t2) < N_T2:
        w = writers[k % len(writers)]; k += 1
        ids = by_w[w]
        L = rnd.randint(T2_MIN, T2_MAX)
        for _ in range(20):
            s = rnd.randrange(0, max(1, len(ids) - L))
            seg = ids[s:s + L]
            # 진짜 연속(id 차이 1)이고 안 쓴 줄이어야 함
            if len(seg) == L and all(int(b) - int(a) == 1 for a, b in zip(seg, seg[1:])) and not used & set(seg):
                used |= set(seg); t2.append({"page": f"t2_{len(t2):03d}", "writer": "/".join(w), "lines": seg}); break

    # T1: 작성자마다 고르게, T2와 안 겹치게
    pool = {w: [i for i in by_w[w] if i not in used] for w in writers}
    for w in writers: rnd.shuffle(pool[w])
    t1 = []
    while len(t1) < N_T1:
        for w in writers:
            if pool[w] and len(t1) < N_T1:
                t1.append((w, pool[w].pop()))

    (out / "t1").mkdir(parents=True, exist_ok=True); (out / "t2_lines").mkdir(parents=True, exist_ok=True)
    with open(out / "t1.jsonl", "w", encoding="utf-8") as f:
        for w, i in t1:
            (out / "t1" / f"{i}.png").write_bytes(z.read(names[i]))
            f.write(json.dumps({"id": i, "image": f"t1/{i}.png", "text": ann[i]["text"], "writer": "/".join(w)}, ensure_ascii=False) + "\n")
    with open(out / "t2_lines.jsonl", "w", encoding="utf-8") as f:
        for p in t2:
            for i in p["lines"]:
                (out / "t2_lines" / f"{i}.png").write_bytes(z.read(names[i]))
            p["texts"] = [ann[i]["text"] for i in p["lines"]]
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"writers {len(writers)}, T1 {len(t1)} lines ({len({w for w, _ in t1})} writers), T2 {len(t2)} pages / {sum(len(p['lines']) for p in t2)} lines")


if __name__ == "__main__":
    main(*sys.argv[1:3])
