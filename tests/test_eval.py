"""Day039~043: 골든셋 25문항 구성·전체 통과, Ragas 품질 게이트, 유출 0건, 평가자 보정, 평가 데이터 유출 없음"""
from eval.run_eval import cohen_kappa, run


def test_golden_gate_and_leakage():
    rep = run(write=False)
    s = rep["summary"]
    assert s["golden_problems"] == [] and s["passed"] == s["golden_size"] == 25
    assert s["quality_gate"]["all_pass"] and s["refusal_accuracy"] == 1.0
    assert s["leak_count"] == 0 and s["pii_in_index"] == 0
    assert rep["calibration"]["judge_kappa"] >= 0.6 and rep["eval_leakage"] == []


def test_kappa():
    assert cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert cohen_kappa([1, 0, 1, 0], [0, 1, 0, 1]) == -1.0
