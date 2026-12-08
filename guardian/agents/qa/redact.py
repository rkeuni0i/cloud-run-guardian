"""redact_for_search — 웹 검색으로 나가기 전에 내부 정보를 일반 표현으로 바꾼다 (기획안 7장·13장).

바꾸는 것: 프로젝트 ID · 서비스 이름 · 도메인(kb.yaml forbidden_terms + 화면에서 아는 이름),
          이메일 · 서비스 계정 주소 · IP 주소 · projects/<id> 경로 · 비밀 값 형태.
지식 후보에도 이렇게 바꾼 질문을 저장하므로, 승인돼 지식베이스에 들어가도 일반 지식으로 남는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from ...secrets import SECRET_VALUE_PATTERNS

# \b 는 한글도 단어 글자로 봐서 "…@example.edu로" 를 놓친다 → ASCII 기준 경계(lookaround)를 쓴다
_L, _R = r"(?<![A-Za-z0-9._%+-])", r"(?![A-Za-z0-9])"
_SA_RE = re.compile(_L + r"[a-z0-9-]+@[a-z0-9-]+\.iam\.gserviceaccount\.com" + _R, re.I)
_COMPUTE_SA_RE = re.compile(_L + r"\d+-compute@developer\.gserviceaccount\.com" + _R, re.I)
_EMAIL_RE = re.compile(_L + r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}" + _R)
_IPV4_RE = re.compile(r"(?<![0-9.])(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?(?![0-9])")
_PROJECT_PATH_RE = re.compile(r"(?<![A-Za-z0-9])projects/[a-z][a-z0-9-]{4,28}[a-z0-9]" + _R)
_PROJECT_FLAG_RE = re.compile(r"(--project[= ])[a-z][a-z0-9-]{4,28}[a-z0-9]" + _R)
_DOMAIN_LIKE_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", re.I)


@dataclass
class Redacted:
    text: str
    replaced: list[str] = field(default_factory=list)   # 바꾼 종류 (값은 남기지 않음)


class Redactor:
    def __init__(self, terms: Iterable[str] = (), projects: Iterable[str] = ()):
        self.projects = {p.lower() for p in projects if p}
        # 긴 이름부터 바꿔야 'cafe-core-api' 가 'cafe-core' 보다 먼저 처리된다
        self.terms = sorted({t.lower() for t in terms if t and len(t) >= 3} | self.projects, key=len, reverse=True)

    def with_terms(self, terms: Iterable[str] = (), projects: Iterable[str] = ()) -> "Redactor":
        return Redactor([*self.terms, *terms], [*self.projects, *projects])

    def _label(self, term: str) -> str:
        if term in self.projects:
            return "<PROJECT_ID>"
        if _DOMAIN_LIKE_RE.match(term):
            return "<DOMAIN>"
        return "<SERVICE>"

    def redact(self, text: str) -> Redacted:
        out, kinds = text, []

        def sub(pattern: re.Pattern, repl, kind: str) -> None:
            nonlocal out
            new = pattern.sub(repl, out)
            if new != out:
                kinds.append(kind)
                out = new

        for label, pat in SECRET_VALUE_PATTERNS.items():
            raw = pat.pattern.lstrip("^").rstrip("$")
            sub(re.compile(raw, pat.flags), "<SECRET>", f"비밀 값({label})")
        sub(_COMPUTE_SA_RE, "<PROJECT_NUMBER>-compute@developer.gserviceaccount.com", "기본 Compute 계정")
        sub(_SA_RE, "<SA_NAME>@<PROJECT_ID>.iam.gserviceaccount.com", "서비스 계정")
        sub(_EMAIL_RE, "<EMAIL>", "이메일")
        sub(_IPV4_RE, "<IP>", "IP 주소")
        sub(_PROJECT_PATH_RE, "projects/<PROJECT_ID>", "프로젝트 경로")
        sub(_PROJECT_FLAG_RE, r"\1<PROJECT_ID>", "프로젝트 ID")
        for term in self.terms:
            pat = re.compile(rf"(?<![a-z0-9-]){re.escape(term)}(?![a-z0-9])", re.I)
            sub(pat, self._label(term), "내부 이름")
        return Redacted(re.sub(r"\s+", " ", out).strip(), sorted(set(kinds)))
