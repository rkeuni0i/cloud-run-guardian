"""지식베이스 유사도 검색 (kb_retrieve 노드가 쓰는 코드).

기본: scikit-learn 글자 n-gram TF-IDF — 설치·비용 없음, '뭐야/뭔가요' 같은 한국어 어미 차이에 강하다.
항목 하나를 '제목 · 질문 표현 하나하나 · 태그' 여러 문서로 나눠 색인하고, 항목 점수는 그중 최고 점수로 한다.
(질문 표현을 늘리면 그 표현과 비슷한 질문이 바로 잡힌다.)

색인은 Markdown 파일에서 언제든 다시 만드는 파생물이다. 항목 76개 기준 수십 ms 라서 저장하지 않고 메모리에 만든다.
평가 점수가 모자라면 같은 search() 인터페이스로 Vertex AI 임베딩 구현을 끼우면 된다.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from ...kb import KBEntry, KnowledgeBase

_PUNCT_RE = re.compile(r"[?？!！.,·~\"'`()\[\]{}:;]+")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _PUNCT_RE.sub(" ", text.lower())).strip()


@dataclass
class KBHit:
    id: str
    title: str
    score: float
    version: int
    category: str
    matched: str            # 가장 비슷했던 문장 (제목 또는 질문 표현)

    def to_dict(self) -> dict:
        return asdict(self) | {"score": round(self.score, 3)}


class KBIndex:
    def __init__(self, entries: list[KBEntry]):
        self.entries = [e for e in entries if e.status == "active"]
        self._doc_entry: list[int] = []
        self._doc_text: list[str] = []
        for i, e in enumerate(self.entries):
            for text in (e.title, *e.questions, " ".join(e.tags)):
                if text.strip():
                    self._doc_entry.append(i)
                    self._doc_text.append(text)
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), sublinear_tf=True,
                                          preprocessor=normalize)
        self._matrix = self.vectorizer.fit_transform(self._doc_text) if self._doc_text else None

    @classmethod
    def from_kb(cls, kb: KnowledgeBase) -> "KBIndex":
        return cls(kb.entries)

    def get(self, entry_id: str) -> KBEntry | None:
        return next((e for e in self.entries if e.id == entry_id), None)

    def search(self, question: str, k: int = 3) -> list[KBHit]:
        if self._matrix is None or not normalize(question):
            return []
        sims = linear_kernel(self.vectorizer.transform([question]), self._matrix)[0]
        best: dict[int, tuple[float, int]] = {}
        for doc, s in enumerate(sims):
            i = self._doc_entry[doc]
            if s > best.get(i, (-1.0, -1))[0]:
                best[i] = (float(s), doc)
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:k]
        return [KBHit(id=self.entries[i].id, title=self.entries[i].title, score=s,
                      version=self.entries[i].version, category=self.entries[i].category,
                      matched=self._doc_text[doc]) for i, (s, doc) in ranked]
