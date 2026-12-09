"""정답 작성용 약식 표기. C 주장, E 근거, P 전제, K 반론, Z 결론. u=True는 판단이 갈리는 노드(uncertain)."""


def _n(role, i, s, t, u):
    d = {"id": i, "role": role, "sentences": list(s), "target": t}
    if u:
        d["uncertain"] = True
    return d


def C(i, s, u=False): return _n("claim", i, s, None, u)
def E(i, s, t, u=False): return _n("evidence", i, s, t, u)
def P(i, s, t, u=False): return _n("premise", i, s, t, u)
def K(i, s, t, u=False): return _n("counter", i, s, t, u)
def Z(i, s, u=False): return _n("conclusion", i, s, None, u)
