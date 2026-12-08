"""변경 요청 · 승인 · 감사 기록 저장소 (SQLite, 기획안 11장).

  change_requests  변경 요청 (명세 · 검토 · 영향 · 상태 · thread_id)
  approvals        승인·거절·보류 기록 (spec_hash 포함)
  audit_log        모든 결정·실행을 append-only 로. 각 행에 이전 행의 해시를 넣어 위·변조를 확인 (해시 체인)

비밀 값은 저장하지 않는다: 명세에는 환경변수 '이름'만, 명령에는 자리표시자만 들어간다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from ..qa.candidates import DEFAULT_DB

GENESIS = "0" * 64
STATUSES = {
    "draft": "초안", "reviewing": "검토 중", "pending_approval": "승인 대기", "approved": "승인됨",
    "executing": "실행 중", "verifying": "검증 중", "completed": "완료", "dry_run_done": "명령만 생성 (실행 안 함)", "duplicate": "중복 요청으로 닫음", "unverified": "실행함 · 재점검 못 함",
    "plan_only": "계획·명령만 (실행 안 함)", "admin_request": "관리자 요청서", "rejected": "거절", "held": "보류",
    "expired": "만료", "failed": "실패", "rolled_back": "롤백됨", "unsupported": "지원 안 함",
}
OPEN = ("draft", "reviewing", "pending_approval", "approved", "executing", "verifying")

SCHEMA = """
CREATE TABLE IF NOT EXISTS change_requests (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    project TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL, requester TEXT NOT NULL, recommended_by TEXT, from_item TEXT,
    change_type TEXT, label TEXT, request_text TEXT, reason TEXT,
    target TEXT NOT NULL DEFAULT '{}', spec TEXT NOT NULL DEFAULT '{}',
    direction TEXT, preview TEXT, review TEXT, requirements TEXT,
    state_fingerprint TEXT, spec_hash TEXT, status TEXT NOT NULL, thread_id TEXT NOT NULL,
    execution TEXT, verification TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, cr_id TEXT NOT NULL, at TEXT NOT NULL, by TEXT NOT NULL,
    decision TEXT NOT NULL, reason TEXT, spec_hash TEXT NOT NULL, impact_ack INTEGER NOT NULL DEFAULT 0, step INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    cr_id TEXT, detail TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL
);
"""
JSON_FIELDS = ("target", "spec", "preview", "review", "requirements", "execution", "verification")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _row_hash(prev: str, at: str, actor: str, action: str, cr_id: str | None, detail: str) -> str:
    """예전(v1) 행의 해시: 내용을 직접 넣는다."""
    return hashlib.sha256("\x1f".join([prev, at, actor, action, cr_id or "", detail]).encode("utf-8")).hexdigest()


def _content_hash(at: str, actor: str, action: str, cr_id: str | None, detail: str) -> str:
    return hashlib.sha256("\x1f".join([at, actor, action, cr_id or "", detail]).encode("utf-8")).hexdigest()


def _chain_hash(prev: str, content_hash: str) -> str:
    """v2 행의 해시: 내용 대신 '내용 해시'를 잇는다 → 탈퇴 시 내용만 지워도 체인은 그대로 검증된다."""
    return hashlib.sha256(f"{prev}\x1f{content_hash}".encode("utf-8")).hexdigest()


ERASED = "(파기됨)"


def secure_connect(db_path: str) -> sqlite3.Connection:
    """지운 행이 DB 파일의 빈 페이지에 남지 않게 secure_delete 를 켠 연결."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("PRAGMA secure_delete = ON")
    return conn


class ChangeStore:
    def __init__(self, db_path: Path | str | None = None, clock: Callable[[], str] = now_iso):
        self.db_path = str(db_path or os.environ.get("GUARDIAN_DB") or DEFAULT_DB)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = secure_connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(audit_log)")}
        for col, ddl in (("content_hash", "TEXT"), ("erased_at", "TEXT")):
            if col not in cols:     # 예전 DB 이어서 쓰기 (v1 행은 content_hash 가 비어 있음)
                self._conn.execute(f"ALTER TABLE audit_log ADD COLUMN {col} {ddl}")
        self._conn.commit()
        self.clock = clock

    # ------------------------------------------------------------ 변경 요청
    def new_id(self) -> str:
        prefix = f"CR-{datetime.now():%Y%m%d}-"
        with self._lock:
            rows = self._conn.execute("SELECT id FROM change_requests WHERE id LIKE ?", (prefix + "%",)).fetchall()
        nums = [int(r[0].rsplit("-", 1)[1]) for r in rows if r[0].rsplit("-", 1)[1].isdigit()]
        return f"{prefix}{(max(nums, default=0) + 1):04d}"

    def create(self, cr: dict) -> dict:
        for attempt in range(3):
            now = self.clock()
            row = {"created_at": now, "updated_at": now, "status": "draft", **cr}
            if attempt > 0:
                row["id"] = self.new_id()
                row["thread_id"] = row["id"]
            for k in JSON_FIELDS:
                if k in row and not isinstance(row[k], str):
                    row[k] = json.dumps(row[k], ensure_ascii=False)
            cols = ", ".join(row)
            try:
                with self._lock:
                    self._conn.execute(f"INSERT INTO change_requests ({cols}) VALUES ({', '.join('?' * len(row))})",  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
                                       tuple(row.values()))
                    self._conn.commit()
                return self.get(row["id"])
            except sqlite3.IntegrityError:
                if attempt == 2:
                    raise
        raise RuntimeError("unreachable")

    def update(self, cr_id: str, **fields) -> dict:
        fields["updated_at"] = self.clock()
        for k in JSON_FIELDS:
            if k in fields and not isinstance(fields[k], str):
                fields[k] = json.dumps(fields[k], ensure_ascii=False)
        with self._lock:
            self._conn.execute(f"UPDATE change_requests SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
                               (*fields.values(), cr_id))
            self._conn.commit()
        return self.get(cr_id)

    def _decode(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        d = dict(row)
        for k in JSON_FIELDS:
            d[k] = json.loads(d[k]) if d.get(k) else None
        d["demo"] = bool(d["demo"])
        d["status_label"] = STATUSES.get(d["status"], d["status"])
        return d

    def get(self, cr_id: str) -> dict | None:
        with self._lock:
            return self._decode(self._conn.execute("SELECT * FROM change_requests WHERE id = ?", (cr_id,)).fetchone())

    def list(self, status: str | None = None, group: str | None = None, requester: str | None = None) -> list[dict]:
        where, args = [], []
        if status:
            where.append("status = ?"); args.append(status)        # noqa: E702
        if requester:
            where.append("requester = ?"); args.append(requester)  # noqa: E702
        sql = "SELECT * FROM change_requests" + (f" WHERE {' AND '.join(where)}" if where else "")  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
        with self._lock:
            rows = [self._decode(r) for r in self._conn.execute(sql + " ORDER BY created_at DESC, id DESC", tuple(args))]
        if group:
            rows = [r for r in rows if status_group(r["status"]) == group]
        return rows

    def counts(self, requester: str | None = None) -> dict[str, int]:
        out = {"pending": 0, "in_progress": 0, "done": 0, "closed": 0}
        for r in self.list(requester=requester):
            out[status_group(r["status"])] += 1
        return out

    # ------------------------------------------------------------ 탈퇴: 그 사용자의 기록 파기
    def erase_actor(self, user_id: str) -> dict:
        """사용자가 만든 변경 요청·승인 기록은 DELETE, 감사 기록은 내용만 파기(해시 체인 유지)."""
        with self._lock:
            cr_ids = [r[0] for r in self._conn.execute("SELECT id FROM change_requests WHERE requester = ?", (user_id,))]
            marks = ",".join("?" * len(cr_ids))
            n_appr = self._conn.execute(
                f"DELETE FROM approvals WHERE by = ?{f' OR cr_id IN ({marks})' if cr_ids else ''}", (user_id, *cr_ids)).rowcount  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
            n_cr = self._conn.execute("DELETE FROM change_requests WHERE requester = ?", (user_id,)).rowcount
            rows = self._conn.execute(
                f"SELECT seq FROM audit_log WHERE erased_at IS NULL AND (actor = ? OR detail LIKE ?"  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
                f"{f' OR cr_id IN ({marks})' if cr_ids else ''})", (user_id, f"%{user_id}%", *cr_ids)).fetchall()
            seqs = [r[0] for r in rows]
            at = self.clock()
            for seq in seqs:
                self._conn.execute("UPDATE audit_log SET actor = ?, detail = NULL, cr_id = NULL, erased_at = ? WHERE seq = ?",
                                   (ERASED, at, seq))
            self._conn.commit()
        if seqs:    # 무엇을 파기했는지는 행 번호만 남긴다 (나중에 '지운 척 위조'와 구분하기 위해)
            self.audit("system", "erased", None, {"seqs": seqs, "reason": "account_deleted"})
        return {"change_requests": n_cr, "approvals": n_appr, "audit_rows_erased": len(seqs), "cr_ids": cr_ids}

    # ------------------------------------------------------------ 승인 기록
    def add_approval(self, cr_id: str, by: str, decision: str, reason: str, spec_hash: str, impact_ack: bool,
                     step: int) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO approvals (cr_id, at, by, decision, reason, spec_hash, impact_ack, step) "
                               "VALUES (?,?,?,?,?,?,?,?)",
                               (cr_id, self.clock(), by, decision, reason or None, spec_hash, int(impact_ack), step))
            self._conn.commit()

    def approvals(self, cr_id: str) -> list[dict]:
        with self._lock:
            return [dict(r) | {"impact_ack": bool(r["impact_ack"])} for r in
                    self._conn.execute("SELECT * FROM approvals WHERE cr_id = ? ORDER BY seq", (cr_id,))]

    # ------------------------------------------------------------ 감사 기록 (append-only · 해시 체인)
    def audit(self, actor: str, action: str, cr_id: str | None = None, detail: dict | None = None) -> dict:
        d = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
        with self._lock:
            last = self._conn.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
            prev = last[0] if last else GENESIS
            at = self.clock()
            ch = _content_hash(at, actor, action, cr_id, d)
            h = _chain_hash(prev, ch)
            self._conn.execute("INSERT INTO audit_log (at, actor, action, cr_id, detail, prev_hash, hash, content_hash) "
                               "VALUES (?,?,?,?,?,?,?,?)", (at, actor, action, cr_id, d, prev, h, ch))
            self._conn.commit()
        return {"at": at, "actor": actor, "action": action, "cr_id": cr_id, "hash": h}

    def audit_log(self, cr_id: str | None = None, limit: int = 500) -> list[dict]:
        sql, args = "SELECT * FROM audit_log", ()
        if cr_id:
            sql, args = sql + " WHERE cr_id = ?", (cr_id,)
        with self._lock:
            rows = self._conn.execute(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit)).fetchall()
        return [dict(r) | {"detail": json.loads(r["detail"] or "{}")} for r in reversed(rows)]

    def verify_chain(self) -> dict:
        """처음부터 해시를 다시 계산해 위·변조된 행을 찾는다.
        파기된 행(탈퇴)은 내용이 없으므로 저장된 '내용 해시'로 연결만 확인한다. 어떤 행을 파기했는지는
        별도 'erased' 기록에 남아 있어, 그 목록에 없는 행이 비어 있으면 위·변조로 본다."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM audit_log ORDER BY seq").fetchall()
        declared: set[int] = set()
        for r in rows:
            if r["action"] == "erased" and r["erased_at"] is None and r["detail"]:
                declared.update(json.loads(r["detail"]).get("seqs", []))
        prev, erased = GENESIS, 0
        for r in rows:
            if r["prev_hash"] != prev:
                return {"ok": False, "rows": len(rows), "broken_at": r["seq"], "erased": erased}
            if r["erased_at"]:
                erased += 1
                ok = r["seq"] in declared and (r["content_hash"] is None or r["hash"] == _chain_hash(prev, r["content_hash"]))
            elif r["content_hash"]:
                ch = _content_hash(r["at"], r["actor"], r["action"], r["cr_id"], r["detail"] or "")
                ok = ch == r["content_hash"] and r["hash"] == _chain_hash(prev, ch)
            else:   # v1 행
                ok = r["hash"] == _row_hash(prev, r["at"], r["actor"], r["action"], r["cr_id"], r["detail"] or "")
            if not ok:
                return {"ok": False, "rows": len(rows), "broken_at": r["seq"], "erased": erased}
            prev = r["hash"]
        return {"ok": True, "rows": len(rows), "broken_at": None, "erased": erased}


def status_group(status: str) -> str:
    if status == "pending_approval":
        return "pending"
    if status in OPEN:
        return "in_progress"
    if status in ("completed", "unverified", "dry_run_done", "plan_only", "admin_request"):
        return "done"
    return "closed"
