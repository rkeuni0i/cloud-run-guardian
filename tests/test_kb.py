"""지식베이스 (Markdown + YAML 머리말) 읽기·검증 테스트."""
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from guardian.__main__ import main
from guardian.kb import EntryError, KBEntry, load, parse_entry, render_entry, stats, validate

RULES = {"IAM-01", "DATA-01"}


def _entry_text(id="concept-a", category="concept", questions=("A가 뭐야?",), answer="A는 테스트용 개념입니다. 충분히 긴 답변.",
                related="", extra="") -> str:
    lines = ["---", f"id: {id}", f"title: 제목 {id}", "questions:", *(f"- {q}" for q in questions),
             f"category: {category}", "risk_area: access", "approved_by: tester"]
    lines += [x for x in (related, extra) if x]
    return "\n".join(lines + ["---", "", answer, ""])


def _write(root: Path, folder: str, name: str, text: str) -> None:
    p = root / "entries" / folder / f"{name}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _errors(root: Path) -> list[str]:
    return [i.message for i in validate(load(root), known_rules=RULES) if i.level == "error"]


# ------------------------------------------------------------------ 실제 지식베이스
def test_real_knowledge_base_is_valid():
    kb = load()
    issues = validate(kb)
    assert [str(i) for i in issues if i.level == "error"] == []
    st = stats(kb)
    assert st["entries"] >= 70
    assert {"concept", "rule", "checklist", "study", "guardian"} <= set(st["by_category"])
    assert st["eval"]["paraphrase"] >= 40 and st["eval"]["near_miss"] >= 5 and st["eval"]["out_of_kb"] >= 5


def test_real_kb_covers_every_rule_and_checklist_item():
    from guardian.knowledge import KNOWLEDGE
    kb = load()
    ids = {e.id for e in kb.entries}
    assert {f"rule-{r.lower()}" for r in KNOWLEDGE} <= ids
    assert sum(1 for e in kb.entries if e.category == "checklist") == 38


def test_cli_kb_validate_and_show(capsys):
    assert main(["kb", "validate"]) == 0
    assert main(["kb", "show", "concept-secret-manager"]) == 0
    assert "Secret Manager" in capsys.readouterr().out
    assert main(["kb", "show", "없는-항목"]) == 1


# ------------------------------------------------------------------ 파일 형식
def test_parse_and_render_roundtrip():
    e = parse_entry(_entry_text(related="related:\n  rules: [IAM-01]"))
    assert e.id == "concept-a" and e.questions == ["A가 뭐야?"] and e.related == {"rules": ["IAM-01"]}
    again = parse_entry(render_entry(e))
    assert (again.id, again.title, again.questions, again.answer, again.related) == \
           (e.id, e.title, e.questions, e.answer, e.related)


def test_summary_is_first_paragraph_without_markdown():
    e = KBEntry(id="x", title="t", questions=["q"], category="concept", risk_area="general",
                answer="**굵게** 첫 문단.\n\n둘째 문단")
    assert e.summary == "굵게 첫 문단."


@pytest.mark.parametrize("text, msg", [
    ("id: x\n본문", "머리말"),
    ("---\nid: [\n---\n본문", "YAML"),
    ("---\nid: x\ntitle: t\n---\n본문", "필수 항목"),
    ("---\nid: x\ntitle: t\nquestions: [q]\ncategory: concept\nrisk_area: general\nversion: 둘\n---\n본문", "version"),
])
def test_parse_rejects_broken_files(text, msg):
    with pytest.raises(EntryError, match=msg):
        parse_entry(text)


# ------------------------------------------------------------------ 검증
def test_valid_minimal_kb(tmp_path):
    _write(tmp_path, "concepts", "concept-a", _entry_text())
    assert _errors(tmp_path) == []


def test_duplicate_id_and_wrong_folder(tmp_path):
    _write(tmp_path, "concepts", "concept-a", _entry_text())
    _write(tmp_path, "study", "concept-a", _entry_text())
    errs = _errors(tmp_path)
    assert any("같은 id" in m for m in errs)
    assert any("파일 위치" in m for m in errs)


def test_broken_links_are_errors(tmp_path):
    _write(tmp_path, "concepts", "concept-a", _entry_text(
        related="related:\n  rules: [NOPE-9]\n  checklist: ['9-9']\n  entries: [missing-entry]"))
    errs = " ".join(_errors(tmp_path))
    assert "NOPE-9" in errs and "9-9" in errs and "missing-entry" in errs


def test_internal_identifiers_and_secrets_are_rejected(tmp_path):
    (tmp_path / "kb.yaml").write_text("forbidden_terms: [my-secret-project]\n", encoding="utf-8")
    key = "AIza" + "B" * 35
    _write(tmp_path, "concepts", "concept-a", _entry_text(
        answer=f"my-secret-project 에서 키 {key} 를 쓰고 담당은 kim@corp.io 입니다."))
    errs = " ".join(_errors(tmp_path))
    assert "my-secret-project" in errs and "Google API 키" in errs and "kim@corp.io" in errs


def test_local_forbidden_terms_are_added(tmp_path):
    # 공개 저장소에 적을 수 없는 실제 ID 는 kb.local.yaml(git 제외)에 두고, 검증에는 함께 쓰인다
    (tmp_path / "kb.yaml").write_text("forbidden_terms: [public-name]\n", encoding="utf-8")
    (tmp_path / "kb.local.yaml").write_text("forbidden_terms: [real-project-7, public-name]\n", encoding="utf-8")
    _write(tmp_path, "concepts", "concept-a", _entry_text(answer="real-project-7 과 public-name 에서 확인합니다."))
    errs = " ".join(_errors(tmp_path))
    assert "real-project-7" in errs and "public-name" in errs


def test_placeholder_emails_are_allowed(tmp_path):
    _write(tmp_path, "concepts", "concept-a", _entry_text(
        answer="실행 계정 <SA_NAME>@<PROJECT_ID>.iam.gserviceaccount.com 과 user@example.com 예시."))
    assert _errors(tmp_path) == []


def test_learned_entry_needs_url_source(tmp_path):
    _write(tmp_path, "learned", "learned-a", _entry_text(id="learned-a", category="learned",
                                                         extra="sources:\n- {title: 메모, ref: x}"))
    assert any("url" in m for m in _errors(tmp_path))


def test_eval_questions_are_checked(tmp_path):
    _write(tmp_path, "concepts", "concept-a", _entry_text())
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions.yaml").write_text(textwrap.dedent("""\
        questions:
          - {kind: paraphrase, q: "A 설명해 줘", expect: concept-a, also: [ghost]}
          - {kind: paraphrase, q: "B?", expect: concept-b}
          - {kind: near_miss, q: "A 요금은?", expect: concept-a, near: concept-a}
          - {kind: out_of_kb, q: "C?"}
          - {kind: weird, q: "D?"}
        """), encoding="utf-8")
    errs = " ".join(_errors(tmp_path))
    assert "ghost" in errs and "concept-b" in errs and "near_miss 는 expect" in errs and "kind" in errs
