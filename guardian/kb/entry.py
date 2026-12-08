"""지식베이스 항목 = Markdown 파일 하나.

    ---                      ← YAML 머리말 (항목 정보)
    id: concept-secret-manager
    title: Secret Manager란?
    questions: [Secret Manager가 뭐야?, API 키는 어디에 보관해야 해?]
    category: concept
    risk_area: access
    ...
    ---
    본문 = 사용자에게 보여 줄 답변 (Markdown). 첫 문단이 한 줄 요약.

사람이 편집기로 읽고 고칠 수 있게 Markdown 파일을 원본으로 둔다.
검색 인덱스·후보·승인 기록은 이 파일들에서 다시 만들 수 있는 파생물이다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

CATEGORIES: dict[str, str] = {
    "concept": "개념",
    "rule": "guardian 규칙",
    "checklist": "보안 체크리스트",
    "study": "실습에서 배운 것",
    "guardian": "guardian 사용법",
    "learned": "검색으로 추가된 지식 (관리자 승인)",
}
# 카테고리별 폴더 이름 (entries/<폴더>/<id>.md)
CATEGORY_DIRS: dict[str, str] = {
    "concept": "concepts", "rule": "rules", "checklist": "checklist",
    "study": "study", "guardian": "guardian", "learned": "learned",
}
RISK_AREAS: dict[str, str] = {
    "visibility": "가시성 부족",
    "misconfig": "잘못된 구성",
    "access": "액세스 관리",
    "workload": "동적 워크로드",
    "compliance": "규정 준수",
    "general": "일반",
}
STATUSES = ("active", "deprecated")
RELATED_KEYS = ("rules", "checklist", "entries")
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FRONT_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)
_FIELD_ORDER = ("id", "title", "questions", "category", "risk_area", "tags", "related",
                "sources", "status", "version", "updated", "approved_by")
# libyaml(C) 이 있으면 10배쯤 빠르다. 둘 다 '안전한' 로더 (임의 객체 생성 없음)
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class EntryError(ValueError):
    """Markdown 파일이 항목 형식에 맞지 않음."""


@dataclass
class KBEntry:
    id: str
    title: str
    questions: list[str]
    category: str
    risk_area: str
    answer: str
    tags: list[str] = field(default_factory=list)
    related: dict[str, list[str]] = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    status: str = "active"
    version: int = 1
    updated: str = ""
    approved_by: str = ""
    path: Path | None = None

    @property
    def summary(self) -> str:
        """본문 첫 문단 (Markdown 강조 기호 제거)."""
        first = self.answer.strip().split("\n\n", 1)[0]
        return re.sub(r"[*_`#>]", "", first).strip()

    def search_text(self) -> str:
        """유사도 검색에 쓸 글: 제목 + 질문들 + 태그."""
        return "\n".join([self.title, *self.questions, " ".join(self.tags)])

    def meta(self) -> dict:
        d = {
            "id": self.id, "title": self.title, "questions": list(self.questions),
            "category": self.category, "risk_area": self.risk_area, "tags": list(self.tags),
            "related": {k: list(v) for k, v in self.related.items() if v},
            "sources": [dict(s) for s in self.sources], "status": self.status,
            "version": self.version, "updated": self.updated, "approved_by": self.approved_by,
        }
        return {k: d[k] for k in _FIELD_ORDER if d[k] not in ("", [], {}) or k in ("questions",)}


def _str_list(meta: dict, key: str) -> list[str]:
    v = meta.get(key) or []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not all(isinstance(x, (str, int, float)) for x in v):
        raise EntryError(f"'{key}' 는 문자열 목록이어야 합니다")
    return [str(x).strip() for x in v]


def parse_entry(text: str, path: Path | None = None) -> KBEntry:
    m = _FRONT_RE.match(text.lstrip("﻿"))
    if not m:
        raise EntryError("맨 위에 --- 로 감싼 YAML 머리말이 없습니다")
    try:
        meta = yaml.load(m.group(1), Loader=_YAML_LOADER) or {}  # noqa: S506 — _YAML_LOADER 는 SafeLoader(CSafeLoader)
    except yaml.YAMLError as e:
        raise EntryError(f"YAML 머리말을 읽을 수 없습니다: {e}") from None
    if not isinstance(meta, dict):
        raise EntryError("YAML 머리말은 key: value 형식이어야 합니다")
    missing = [k for k in ("id", "title", "questions", "category", "risk_area") if not meta.get(k)]
    if missing:
        raise EntryError(f"필수 항목이 없습니다: {', '.join(missing)}")
    related = meta.get("related") or {}
    if not isinstance(related, dict):
        raise EntryError("'related' 는 rules / checklist / entries 목록을 가진 표여야 합니다")
    sources = meta.get("sources") or []
    if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
        raise EntryError("'sources' 는 {title, url 또는 ref} 목록이어야 합니다")
    try:
        version = int(meta.get("version", 1))
    except (TypeError, ValueError):
        raise EntryError("'version' 은 숫자여야 합니다") from None
    return KBEntry(
        id=str(meta["id"]).strip(),
        title=str(meta["title"]).strip(),
        questions=_str_list(meta, "questions"),
        category=str(meta["category"]).strip(),
        risk_area=str(meta["risk_area"]).strip(),
        answer=m.group(2).strip(),
        tags=_str_list(meta, "tags"),
        related={str(k): _str_list(related, k) for k in related},
        sources=sources,
        status=str(meta.get("status", "active")).strip(),
        version=version,
        updated=str(meta.get("updated", "") or ""),
        approved_by=str(meta.get("approved_by", "") or ""),
        path=path,
    )


def render_entry(e: KBEntry) -> str:
    head = yaml.safe_dump(e.meta(), allow_unicode=True, sort_keys=False, width=1000).strip()
    return f"---\n{head}\n---\n\n{e.answer.strip()}\n"


def entry_path(root: Path, e: KBEntry) -> Path:
    return Path(root) / "entries" / CATEGORY_DIRS[e.category] / f"{e.id}.md"
