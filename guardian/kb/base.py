"""지식베이스 폴더 읽기 · 형식 검증 · 통계.

    knowledge_base/
    ├─ kb.yaml                 설정 (지식베이스에 들어가면 안 되는 내부 식별자 등)
    ├─ entries/<카테고리>/*.md 항목 (Markdown + YAML 머리말)
    └─ eval/questions.yaml     유사도 기준점 조정용 평가 질문

검증은 '사람이 손으로 고친 파일'이 깨지지 않았는지, 그리고 지식베이스가 특정 프로젝트의
내부 정보·비밀 값 없이 일반 지식으로만 이루어졌는지를 확인한다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..secrets import SECRET_VALUE_PATTERNS
from .entry import (CATEGORIES, CATEGORY_DIRS, ID_RE, RELATED_KEYS, RISK_AREAS, STATUSES,
                    EntryError, KBEntry, parse_entry)

DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "knowledge_base"
EVAL_KINDS = ("paraphrase", "near_miss", "out_of_kb")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# 예시용 이메일·서비스 계정 주소는 허용 (자리표시자)
_EMAIL_OK_RE = re.compile(r"(<[^>]+>|example\.com|\.gserviceaccount\.com|google\.com)", re.I)


@dataclass
class Issue:
    level: str          # "error" | "warn"
    where: str          # 파일 경로 또는 항목 ID
    message: str

    def __str__(self) -> str:
        return f"[{self.level.upper()}] {self.where}: {self.message}"


@dataclass
class KnowledgeBase:
    root: Path
    entries: list[KBEntry] = field(default_factory=list)
    load_errors: list[Issue] = field(default_factory=list)
    config: dict = field(default_factory=dict)

    def get(self, entry_id: str) -> KBEntry | None:
        return next((e for e in self.entries if e.id == entry_id), None)

    @property
    def active(self) -> list[KBEntry]:
        return [e for e in self.entries if e.status == "active"]


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def load(root: Path | str = DEFAULT_ROOT) -> KnowledgeBase:
    root = Path(root)
    kb = KnowledgeBase(root=root)
    cfg = root / "kb.yaml"
    if cfg.exists():
        kb.config = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    # kb.local.yaml (git 에 올리지 않음): 실제 프로젝트 ID 처럼 공개 저장소에 적을 수 없는 내부 식별자
    local = root / "kb.local.yaml"
    if local.exists():
        extra = (yaml.safe_load(local.read_text(encoding="utf-8")) or {}).get("forbidden_terms") or []
        terms = list(kb.config.get("forbidden_terms") or [])
        kb.config["forbidden_terms"] = terms + [t for t in extra if t not in terms]
    for p in sorted((root / "entries").glob("**/*.md")):
        if p.name.lower() == "readme.md":
            continue
        try:
            kb.entries.append(parse_entry(p.read_text(encoding="utf-8"), p))
        except EntryError as e:
            kb.load_errors.append(Issue("error", _rel(root, p), str(e)))
        except UnicodeDecodeError:
            kb.load_errors.append(Issue("error", _rel(root, p), "UTF-8 로 저장된 파일이 아닙니다"))
    return kb


def load_eval(root: Path | str = DEFAULT_ROOT) -> list[dict]:
    p = Path(root) / "eval" / "questions.yaml"
    if not p.exists():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return list(data.get("questions") or [])


def _forbidden_hits(text: str, terms: list[str]) -> list[str]:
    hits = [t for t in terms if t and t.lower() in text.lower()]
    for token in re.split(r"\s+", text):
        token = token.strip("`'\"()[]{}<>,.;")
        for label, pat in SECRET_VALUE_PATTERNS.items():
            if pat.search(token):
                hits.append(f"비밀 값 형태({label})")
    for m in _EMAIL_RE.finditer(text):
        around = text[max(0, m.start() - 1): m.end() + 1]
        if not _EMAIL_OK_RE.search(around):
            hits.append(f"이메일 주소 {m.group(0)}")
    return hits


def validate(kb: KnowledgeBase, known_rules: set[str] | None = None) -> list[Issue]:
    """형식·연결·내부 정보 검사. error 가 하나라도 있으면 지식베이스로 쓰면 안 된다."""
    if known_rules is None:
        from ..knowledge import KNOWLEDGE
        known_rules = set(KNOWLEDGE)
    issues = list(kb.load_errors)
    root = kb.root
    forbidden = [str(t) for t in kb.config.get("forbidden_terms", [])]

    ids = Counter(e.id for e in kb.entries)
    for dup, n in ids.items():
        if n > 1:
            issues.append(Issue("error", dup, f"같은 id 를 가진 항목이 {n}개 있습니다"))
    id_set = set(ids)
    checklist_ids = {e.id.removeprefix("check-") for e in kb.entries if e.category == "checklist"}

    seen_q: dict[str, str] = {}
    for e in kb.entries:
        where = _rel(root, e.path) if e.path else e.id
        err = lambda msg: issues.append(Issue("error", where, msg))  # noqa: E731, B023 — 이번 반복 안에서만 호출
        warn = lambda msg: issues.append(Issue("warn", where, msg))  # noqa: E731, B023 — 이번 반복 안에서만 호출
        if not ID_RE.match(e.id):
            err(f"id '{e.id}' 는 영문 소문자·숫자·하이픈만 쓸 수 있습니다")
        if e.category not in CATEGORIES:
            err(f"category '{e.category}' 는 {', '.join(CATEGORIES)} 중 하나여야 합니다")
        elif e.path is not None:
            expected = f"entries/{CATEGORY_DIRS[e.category]}/{e.id}.md"
            if _rel(root, e.path) != expected:
                err(f"파일 위치가 '{expected}' 이어야 합니다 (id·category 와 일치)")
        if e.risk_area not in RISK_AREAS:
            err(f"risk_area '{e.risk_area}' 는 {', '.join(RISK_AREAS)} 중 하나여야 합니다")
        if e.status not in STATUSES:
            err(f"status '{e.status}' 는 {', '.join(STATUSES)} 중 하나여야 합니다")
        if e.version < 1:
            err("version 은 1 이상이어야 합니다")
        if not e.questions or not all(e.questions):
            err("questions 에 질문이 하나 이상 있어야 합니다 (빈 줄 없이)")
        if len(e.answer) < 20:
            err("답변 본문이 너무 짧습니다 (20자 이상)")
        for k, vals in e.related.items():
            if k not in RELATED_KEYS:
                err(f"related 에 알 수 없는 종류 '{k}' (허용: {', '.join(RELATED_KEYS)})")
                continue
            for v in vals:
                ok = (v in known_rules) if k == "rules" else (v in checklist_ids) if k == "checklist" else (v in id_set)
                if not ok:
                    err(f"related.{k} 의 '{v}' 를 찾을 수 없습니다")
        for s in e.sources:
            if not (s.get("title") and (s.get("url") or s.get("ref"))):
                err("sources 의 각 항목에는 title 과 url 또는 ref 가 있어야 합니다")
        if e.category == "learned" and not any(s.get("url") for s in e.sources):
            err("검색으로 추가된 지식(learned)은 출처 url 이 있어야 합니다")
        if not e.approved_by:
            warn("approved_by(승인자)가 비어 있습니다")
        text = "\n".join([e.title, *e.questions, e.answer, *e.tags])
        for hit in _forbidden_hits(text, forbidden):
            err(f"지식베이스에 들어가면 안 되는 내용: {hit}")
        for q in e.questions:
            key = re.sub(r"\s+", " ", q.strip().lower())
            if key in seen_q and seen_q[key] != e.id:
                warn(f"질문 '{q}' 가 '{seen_q[key]}' 항목에도 있습니다")
            seen_q.setdefault(key, e.id)

    for i, item in enumerate(load_eval(root), 1):
        where = f"eval/questions.yaml #{i}"
        q, kind, expect = item.get("q"), item.get("kind"), item.get("expect")
        if not q:
            issues.append(Issue("error", where, "q(질문)가 없습니다"))
        if kind not in EVAL_KINDS:
            issues.append(Issue("error", where, f"kind 는 {', '.join(EVAL_KINDS)} 중 하나여야 합니다"))
        if kind == "paraphrase" and expect not in id_set:
            issues.append(Issue("error", where, f"paraphrase 의 expect '{expect}' 항목이 없습니다"))
        if kind in ("near_miss", "out_of_kb") and expect is not None:
            issues.append(Issue("error", where, f"{kind} 는 expect 가 비어 있어야 합니다 (KB로 답하면 안 되는 질문)"))
        if kind == "near_miss" and item.get("near") not in id_set:
            issues.append(Issue("error", where, f"near_miss 의 near '{item.get('near')}' 항목이 없습니다"))
        for extra in item.get("also") or []:
            if extra not in id_set:
                issues.append(Issue("error", where, f"also 의 '{extra}' 항목이 없습니다"))
        if q and any(q.strip() == x.strip() for e in kb.entries for x in e.questions):
            issues.append(Issue("warn", where, "평가 질문이 항목의 질문과 똑같습니다 (다른 표현으로 써야 평가가 의미 있음)"))
    return issues


def stats(kb: KnowledgeBase) -> dict:
    ev = load_eval(kb.root)
    return {
        "entries": len(kb.entries),
        "active": len(kb.active),
        "questions": sum(len(e.questions) for e in kb.entries),
        "by_category": dict(Counter(e.category for e in kb.entries)),
        "by_risk_area": dict(Counter(e.risk_area for e in kb.entries)),
        "eval": dict(Counter(x.get("kind") for x in ev)),
    }
