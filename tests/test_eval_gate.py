"""평가 회귀 게이트 (python -m guardian kb eval --gate): 기준선보다 나빠지면 CI 실패."""
from __future__ import annotations

import json
import shutil

import pytest

from guardian.__main__ import main
from guardian.agents.qa import evaluate as ev
from guardian.kb import DEFAULT_ROOT


@pytest.fixture(scope="module")
def kb_copy(tmp_path_factory):
    """저장소 지식베이스 복사본 (기준선 파일을 바꿔 보려고)."""
    root = tmp_path_factory.mktemp("kb") / "knowledge_base"
    shutil.copytree(DEFAULT_ROOT, root)
    return root


def _metrics(**over):
    base = {"top1_correct": 50, "top3_correct": 60, "candidate_correct": 60, "kb_correct": 10,
            "kb_wrong_item": 0, "trap_answered": 2, "paraphrase": 64, "traps": 23}
    return base | over


def test_same_values_pass():
    cmp = ev.compare_baseline(_metrics(), {"metrics": _metrics()})
    assert cmp == {"passed": True, "regressions": [], "improvements": []}


@pytest.mark.parametrize("key, value", [
    ("top1_correct", 49), ("top3_correct", 59), ("candidate_correct", 59), ("kb_correct", 9),
    ("kb_wrong_item", 1), ("trap_answered", 3),
])
def test_each_metric_regression_fails(key, value):
    cmp = ev.compare_baseline(_metrics(**{key: value}), {"metrics": _metrics()})
    assert not cmp["passed"] and len(cmp["regressions"]) == 1
    assert ev.GATE_METRICS[key][1] in cmp["regressions"][0]


def test_improvement_passes_and_is_reported():
    cmp = ev.compare_baseline(_metrics(top1_correct=55, trap_answered=0), {"metrics": _metrics()})
    assert cmp["passed"] and len(cmp["improvements"]) == 2


def test_question_set_change_needs_baseline_update():
    """질문을 빼서 쉬운 세트로 바꾸면 개수가 안 줄어도 실패 — 기준선을 같이 갱신해야 한다."""
    cmp = ev.compare_baseline(_metrics(paraphrase=60), {"metrics": _metrics()})
    assert not cmp["passed"] and "평가 질문 수" in cmp["regressions"][0]


def test_repo_baseline_passes():
    """저장소에 커밋된 기준선으로 게이트 통과 (CI 와 같은 명령)."""
    assert ev.load_baseline(DEFAULT_ROOT) is not None
    assert main(["kb", "eval", "--gate"]) == 0


def test_cli_gate_fails_on_stricter_baseline(kb_copy, capsys):
    p = ev.baseline_path(kb_copy)
    data = json.loads(p.read_text(encoding="utf-8"))
    data["metrics"]["top1_correct"] += 1
    p.write_text(json.dumps(data), encoding="utf-8")
    assert main(["kb", "--root", str(kb_copy), "eval", "--gate"]) == 1
    assert "나빠진 지표" in capsys.readouterr().out

    assert main(["kb", "--root", str(kb_copy), "eval", "--update-baseline"]) == 0
    capsys.readouterr()
    assert main(["kb", "--root", str(kb_copy), "eval", "--gate", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["gate"]["passed"] and out["current"] == out["baseline"]


def test_cli_gate_without_baseline_fails(kb_copy):
    ev.baseline_path(kb_copy).unlink(missing_ok=True)
    assert main(["kb", "--root", str(kb_copy), "eval", "--gate"]) == 1


def test_gate_refuses_llm():
    with pytest.raises(SystemExit):
        main(["kb", "eval", "--gate", "--llm", "--project", "p"])
