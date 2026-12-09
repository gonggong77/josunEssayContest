"""레지스트리에 올리는 훈장님 '판'(MLflow pyfunc). 판 = 설정(params.yaml) + 프롬프트 + (있으면) LoRA 어댑터 이름.

모델 가중치는 넣지 않는다(A.X 4.0 Light는 Ollama/vLLM이 가진다). 이 판을 불러 predict 하면 평가 JSON → 수업 계획(진단)을 돌려준다.
서버는 판을 내려받아(register.py --내려받기) 그 설정·프롬프트로 뜬다.
"""
import mlflow.pyfunc


class HunjangPan(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        import yaml
        self.params = yaml.safe_load(open(context.artifacts["params"], encoding="utf-8"))

    def predict(self, context, model_input, params=None):
        from hunjang import rubric
        rows = model_input.to_dict("records") if hasattr(model_input, "to_dict") else list(model_input)
        out = []
        for r in rows:
            ev = r["eval_json"] if isinstance(r, dict) else r
            if isinstance(ev, str):
                import json
                ev = json.loads(ev)
            out.append(rubric.diagnose(ev, self.params))
        return out
