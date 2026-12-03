"""지식 후보 — 검색으로 얻은 답을 관리자 승인 전까지 보관한다 (기획안 7장 '지식 후보와 관리자 승인').

    🔎 검색 답변 → 후보 저장 (비슷하면 합치기 · 질문 횟수 +1) → 🙋 관리자 검토
    → [승인] [수정 후 승인] [보류] [거절] → 승인 시 entries/learned/*.md 생성 + 검증 + 인덱스 갱신

지키는 규칙:
  ① 후보는 승인 전까지 지식베이스에 들어가지 않는다 (이 모듈 밖에서 Markdown 을 쓰는 길이 없음).
  ④ 승인되는 파일도 kb validate (내부 식별자·비밀 값·형식) 를 통과해야 저장된다.
  ⑤ learned 항목은 출처 URL 이 필수 (validate 가 검사).
결정 기록은 지우지 않고 쌓는다 (kb_candidate_events).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from ... import context as ctx
from ...kb import KBEntry, entry_path, load, render_entry, validate
from ...kb.entry import ID_RE
from .retrieve import normalize

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "guardian.db"   # 환경변수 GUARDIAN_DB 로 바꿀 수 있음
MERGE_THRESHOLD = 0.55          # 이 이상 비슷한 대기 후보가 있으면 새로 만들지 않고 합친다
MAX_QUESTIONS = 8
STATUSES = ("pending", "held", "approved", "rejected")
OPEN_STATUSES = ("pending", "held")
DECISIONS = {"approve": "approved", "approve_edited": "approved", "hold": "held", "reject": "rejected"}
EDITABLE = ("id", "title", "questions", "answer", "risk_area", "tags", "sources")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_candidates (
    id            TEXT PRIMARY KEY,
    question      TEXT NOT NULL,           -- 대표 질문 (내부 정보를 지운 것)
    questions     TEXT NOT NULL,           -- JSON: 합쳐진 질문들
    answer        TEXT NOT NULL DEFAULT '',-- 답변 초안 (검색 근거)
    sources       TEXT NOT NULL DEFAULT '[]', -- JSON: [{title, url}]
    nearest_id    TEXT,                    -- 가장 가까운 기존 항목
    nearest_score REAL,
    ask_count     INTEGER NOT NULL DEFAULT 1,
    status        TEXT NOT NULL DEFAULT 'pending',
    entry_id      TEXT,                    -- 승인돼 만들어진 지식베이스 항목 ID
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    decided_by    TEXT,
    decided_at    TEXT,
    reason        TEXT
);
CREATE TABLE IF NOT EXISTS kb_usage (
    entry_id      TEXT PRIMARY KEY,        -- 지식베이스로 답할 때 인용한 항목 (개인정보 없음: 항목 ID · 횟수 · 마지막 시각)
    hits          INTEGER NOT NULL DEFAULT 0,
    last_at       TEXT
);
CREATE TABLE IF NOT EXISTS kb_candidate_events (
    seq           INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id  TEXT NOT NULL,
    at            TEXT NOT NULL,
    action        TEXT NOT NULL,           -- created | merged | approve | approve_edited | hold | reject
    actor         TEXT NOT NULL,
    reason        TEXT,
    detail        TEXT                     -- JSON
);
"""


class CandidateError(ValueError):
    """결정할 수 없는 후보·잘못된 결정·검증 실패."""

    def __init__(self, message: str, issues: list[str] | None = None):
        super().__init__(message)
        self.issues = issues or []


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class Candidate:
    id: str
    question: str
    questions: list[str]
    answer: str
    sources: list[dict]
    nearest_id: str | None
    nearest_score: float | None
    ask_count: int
    status: str
    entry_id: str | None
    created_at: str
    updated_at: str
    decided_by: str | None
    decided_at: str | None
    reason: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Candidate":
        d = dict(row)
        d["questions"] = json.loads(d["questions"] or "[]")
        d["sources"] = json.loads(d["sources"] or "[]")
        return cls(**d)

    def to_dict(self) -> dict:
        return dict(vars(self))


class CandidateStore:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = str(db_path or os.environ.get("GUARDIAN_DB") or DEFAULT_DB)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()     # 웹 서버의 여러 스레드가 연결 하나를 같이 쓴다
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.execute("PRAGMA secure_delete = ON")   # 지운 행이 빈 페이지에 남지 않게
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)

    @contextmanager
    def _tx(self):
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------ 조회
    def _read(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    def get(self, cid: str) -> Candidate | None:
        rows = self._read("SELECT * FROM kb_candidates WHERE id = ?", (cid,))
        return Candidate.from_row(rows[0]) if rows else None

    def list(self, status: str | None = None) -> list[Candidate]:
        sql, args = "SELECT * FROM kb_candidates", ()
        if status:
            sql, args = sql + " WHERE status = ?", (status,)
        return [Candidate.from_row(r) for r in self._read(sql + " ORDER BY ask_count DESC, updated_at DESC", args)]

    def counts(self) -> dict[str, int]:
        rows = self._read("SELECT status, COUNT(*) FROM kb_candidates GROUP BY status")
        return {s: 0 for s in STATUSES} | {r[0]: r[1] for r in rows}

    def events(self, cid: str) -> list[dict]:
        rows = self._read("SELECT * FROM kb_candidate_events WHERE candidate_id = ? ORDER BY seq", (cid,))
        return [dict(r) | {"detail": json.loads(r["detail"] or "null")} for r in rows]

    # ------------------------------------------------------------ 저장 (save_candidate 노드)
    def _similar_open(self, question: str) -> Candidate | None:
        open_ = [c for c in self.list() if c.status in OPEN_STATUSES]
        if not open_:
            return None
        key = normalize(question)
        docs, owner = [], []
        for i, c in enumerate(open_):
            for q in c.questions:
                if normalize(q) == key:
                    return c
                docs.append(q)
                owner.append(i)
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), sublinear_tf=True, preprocessor=normalize)
        try:
            m = vec.fit_transform([*docs, question])
        except ValueError:      # 글자가 없는 질문
            return None
        sims = linear_kernel(m[-1], m[:-1])[0]
        best = int(sims.argmax())
        return open_[owner[best]] if sims[best] >= MERGE_THRESHOLD else None

    def add_or_merge(self, question: str, answer: str = "", sources: list[dict] | None = None,
                     nearest_id: str | None = None, nearest_score: float | None = None,
                     actor: str | None = None) -> tuple[Candidate, bool]:
        """(후보, 합쳐졌는지). 비슷한 대기·보류 후보가 있으면 질문을 합치고 질문 횟수 +1.
        actor: 질문한 사람. 로그인했으면 가명 ID (탈퇴 시 그 사람의 질문만 골라 지우기 위해)."""
        actor = ctx.actor(actor or "qa_agent")
        question = question.strip()[:500]
        sources = [s for s in (sources or []) if isinstance(s, dict) and s.get("url")]
        now = _now()
        with self._lock:            # 찾기 → 합치기/만들기를 한 번에 (같은 질문이 동시에 와도 후보 하나)
            return self._add_or_merge_locked(question, answer, sources, nearest_id, nearest_score, actor, now)

    def _add_or_merge_locked(self, question, answer, sources, nearest_id, nearest_score, actor, now):
        existing = self._similar_open(question)
        with self._tx() as db:
            if existing:
                qs = existing.questions
                if normalize(question) not in {normalize(q) for q in qs} and len(qs) < MAX_QUESTIONS:
                    qs = [*qs, question]
                urls = {s["url"] for s in existing.sources}
                merged_sources = existing.sources + [s for s in sources if s["url"] not in urls]
                db.execute("""UPDATE kb_candidates SET questions = ?, ask_count = ask_count + 1, answer = ?,
                              sources = ?, updated_at = ? WHERE id = ?""",
                           (json.dumps(qs, ensure_ascii=False), existing.answer or answer,
                            json.dumps(merged_sources, ensure_ascii=False), now, existing.id))
                self._event(db, existing.id, "merged", actor, None, {"question": question})
                cid, merged = existing.id, True
            else:
                cid = self._next_id(db)
                db.execute("""INSERT INTO kb_candidates (id, question, questions, answer, sources, nearest_id,
                              nearest_score, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                           (cid, question, json.dumps([question], ensure_ascii=False), answer,
                            json.dumps(sources, ensure_ascii=False), nearest_id,
                            None if nearest_score is None else round(float(nearest_score), 3), now, now))
                self._event(db, cid, "created", actor, None, {"nearest_id": nearest_id, "question": question})
                merged = False
        return self.get(cid), merged

    # ------------------------------------------------------------ 탈퇴: 그 사용자의 질문 파기
    def erase_actor(self, user_id: str) -> dict:
        """그 사용자가 남긴 질문을 지운다. 혼자 만든 후보는 통째로 DELETE, 다른 사람 질문과 합쳐진 후보는
        그 사람 질문만 빼고 질문 횟수를 줄인다. 승인돼 만들어진 지식베이스 항목은 관리자가 검토한
        서비스 내용이라 남는다 (질문 원문·질문자 연결은 남지 않음)."""
        deleted = stripped = 0
        with self._tx() as db:
            rows = db.execute("SELECT candidate_id, detail FROM kb_candidate_events WHERE actor = ? "
                              "AND action IN ('created','merged')", (user_id,)).fetchall()
            mine: dict[str, list[str]] = {}
            for r in rows:
                q = (json.loads(r["detail"] or "{}") or {}).get("question")
                mine.setdefault(r["candidate_id"], []).append(q or "")
            for cid, qs in mine.items():
                others = db.execute("SELECT COUNT(*) FROM kb_candidate_events WHERE candidate_id = ? AND actor != ? "
                                    "AND action IN ('created','merged')", (cid, user_id)).fetchone()[0]
                if not others:
                    db.execute("DELETE FROM kb_candidate_events WHERE candidate_id = ?", (cid,))
                    db.execute("DELETE FROM kb_candidates WHERE id = ?", (cid,))
                    deleted += 1
                    continue
                row = db.execute("SELECT question, questions, ask_count FROM kb_candidates WHERE id = ?", (cid,)).fetchone()
                if row:
                    drop = {normalize(q) for q in qs if q}
                    left = [q for q in json.loads(row["questions"]) if normalize(q) not in drop] or ["(파기된 질문)"]
                    db.execute("UPDATE kb_candidates SET question = ?, questions = ?, ask_count = MAX(1, ask_count - ?) "
                               "WHERE id = ?", (left[0], json.dumps(left, ensure_ascii=False), len(qs), cid))
                db.execute("DELETE FROM kb_candidate_events WHERE candidate_id = ? AND actor = ?", (cid, user_id))
                stripped += 1
        return {"candidates_deleted": deleted, "candidates_stripped": stripped}

    def _next_id(self, db: sqlite3.Connection) -> str:
        prefix = f"KC-{datetime.now():%Y%m%d}-"
        n = db.execute("SELECT COUNT(*) FROM kb_candidates WHERE id LIKE ?", (prefix + "%",)).fetchone()[0]
        return f"{prefix}{n + 1:04d}"

    def _event(self, db, cid: str, action: str, actor: str, reason: str | None, detail) -> None:
        db.execute("INSERT INTO kb_candidate_events (candidate_id, at, action, actor, reason, detail) VALUES (?,?,?,?,?,?)",
                   (cid, _now(), action, actor, reason, json.dumps(detail, ensure_ascii=False)))

    # ------------------------------------------------------------ 관리자 결정
    def decide(self, cid: str, decision: str, actor: str, kb_root: Path | str,
               reason: str = "", edits: dict | None = None) -> Candidate:
        """승인이면 Markdown 파일을 만들고(검증 통과 시에만), 상태를 바꾸고, 결정을 기록한다."""
        if decision not in DECISIONS:
            raise CandidateError(f"결정은 {', '.join(DECISIONS)} 중 하나여야 합니다")
        with self._lock:            # 같은 후보를 두 번 승인해 파일이 두 개 생기지 않게
            return self._decide_locked(cid, decision, actor, kb_root, reason, edits)

    def _decide_locked(self, cid, decision, actor, kb_root, reason, edits) -> Candidate:
        c = self.get(cid)
        if not c:
            raise CandidateError(f"후보 '{cid}' 가 없습니다")
        if c.status not in OPEN_STATUSES:
            raise CandidateError(f"이미 결정된 후보입니다 ({c.status})")
        actor = (actor or "").strip()[:40]
        if not actor:
            raise CandidateError("결정한 사람(actor)이 필요합니다")
        if decision in ("hold", "reject") and not reason.strip():
            raise CandidateError("보류·거절에는 사유를 남겨 주세요 (같은 질문이 반복될 때 참고합니다)")
        entry_id = None
        detail: dict = {}
        if DECISIONS[decision] == "approved":
            edits = {k: v for k, v in (edits or {}).items() if k in EDITABLE} if decision == "approve_edited" else {}
            entry = self._build_entry(c, actor, kb_root, edits)
            self._write_validated(entry, kb_root)
            entry_id = entry.id
            detail = {"entry_id": entry.id, "edited": sorted(edits)}
        with self._tx() as db:
            db.execute("""UPDATE kb_candidates SET status = ?, decided_by = ?, decided_at = ?, reason = ?,
                          entry_id = ?, updated_at = ? WHERE id = ?""",
                       (DECISIONS[decision], actor, _now(), reason.strip()[:500] or None, entry_id, _now(), cid))
            self._event(db, cid, decision, actor, reason.strip()[:500] or None, detail)
        return self.get(cid)

    def _build_entry(self, c: Candidate, actor: str, kb_root: Path | str, edits: dict) -> KBEntry:
        def as_list(v) -> list:
            if isinstance(v, str):
                return [x.strip() for x in v.splitlines() if x.strip()]
            return [x for x in (v or []) if x]

        entry_id = str(edits.get("id") or "").strip() or self._new_entry_id(kb_root)
        questions = as_list(edits.get("questions")) or c.questions
        sources = edits.get("sources") if edits.get("sources") is not None else c.sources
        sources = [{"title": str(s.get("title") or s.get("url")).strip()[:200], "url": str(s.get("url")).strip()}
                   for s in sources if isinstance(s, dict) and s.get("url")]
        return KBEntry(
            id=entry_id,
            title=str(edits.get("title") or c.question).strip()[:120],
            questions=[str(q).strip()[:300] for q in questions][:MAX_QUESTIONS],
            category="learned",
            risk_area=str(edits.get("risk_area") or "general"),
            answer=str(edits.get("answer") or c.answer).strip(),
            tags=[str(t).strip() for t in as_list(edits.get("tags"))][:10],
            sources=sources,
            status="active",
            version=1,
            updated=datetime.now().strftime("%Y-%m-%d"),
            approved_by=actor,
        )

    @staticmethod
    def _new_entry_id(kb_root: Path | str) -> str:
        existing = {e.id for e in load(kb_root).entries}
        base = f"learned-{datetime.now():%Y%m%d}"
        n = 1
        while f"{base}-{n:03d}" in existing:
            n += 1
        return f"{base}-{n:03d}"

    @staticmethod
    def _check(entry: KBEntry, kb_root: Path | str) -> tuple[Path, list[str], list[str]]:
        """(파일 경로, 오류, 경고). 파일은 쓰지 않는다 — 승인·미리보기가 같은 검사를 쓴다."""
        root = Path(kb_root)
        if not ID_RE.match(entry.id):
            return root, [f"id '{entry.id}' 는 영문 소문자·숫자·하이픈만 쓸 수 있습니다"], []
        path = entry_path(root, entry)
        if path.exists():
            return path, [f"'{entry.id}' 항목 파일이 이미 있습니다"], []
        kb = load(root)
        entry.path = path
        kb.entries.append(entry)
        mine = {path.relative_to(root).as_posix(), entry.id}
        issues = [i for i in validate(kb) if i.where in mine]
        return path, [i.message for i in issues if i.level == "error"], [i.message for i in issues if i.level != "error"]

    @classmethod
    def _write_validated(cls, entry: KBEntry, kb_root: Path | str) -> None:
        path, errors, _ = cls._check(entry, kb_root)
        if errors and (path == Path(kb_root) or path.exists()):     # id 형식 오류 · 이미 있는 파일은 그 이유를 그대로
            raise CandidateError(errors[0])
        if errors:
            raise CandidateError("지식베이스 검증을 통과하지 못했습니다", errors)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_entry(entry), encoding="utf-8")

    def preview(self, cid: str, kb_root: Path | str, edits: dict | None = None, actor: str = "관리자") -> dict:
        """승인하면 만들어질 항목과 검증 결과 (저장하지 않음)."""
        c = self.get(cid)
        if not c:
            raise CandidateError(f"후보 '{cid}' 가 없습니다")
        edits = {k: v for k, v in (edits or {}).items() if k in EDITABLE}
        entry = self._build_entry(c, actor, kb_root, edits)
        path, errors, warnings = self._check(entry, kb_root)
        root = Path(kb_root)
        file = path.relative_to(root).as_posix() if path != root and path.is_relative_to(root) else None
        return {"entry": entry.meta() | {"answer": entry.answer}, "file": file,
                "markdown": render_entry(entry), "errors": errors, "warnings": warnings, "ok": not errors}

    # ------------------------------------------------------------ 지식베이스 사용 횟수
    def record_hit(self, entry_id: str) -> None:
        with self._tx() as db:
            db.execute("INSERT INTO kb_usage (entry_id, hits, last_at) VALUES (?, 1, ?) "
                       "ON CONFLICT(entry_id) DO UPDATE SET hits = hits + 1, last_at = excluded.last_at", (entry_id, _now()))

    def usage(self) -> dict[str, dict]:
        return {r["entry_id"]: {"hits": r["hits"], "last_at": r["last_at"]} for r in self._read("SELECT * FROM kb_usage")}

    def close(self) -> None:
        self._conn.close()
