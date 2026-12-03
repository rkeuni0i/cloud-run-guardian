"""권한변경 에이전트 실행 창구.

    svc = PermissionChangeService(runner_for=gcloud_runner)
    cr = svc.submit(draft, project)                 # 검토까지 진행 → 🙋 승인 대기에서 멈춤 (thread 저장)
    cr = svc.decide(cr["id"], {"decision": "approve", "by": "admin", "spec_hash": cr["spec_hash"], "impact_ack": True})

- 변경 요청 하나 = LangGraph thread 하나. SQLite 체크포인터(data/guardian.db)에 저장돼 서버를 재시작해도 이어진다.
- 승인은 사람만: decide() 는 웹 승인 API·CLI 에서만 부른다. 어떤 에이전트도 이 함수를 부르지 않는다.
- 승인 요청은 그래프를 재개하기 전에 정책(spec_hash·사유·영향 확인·2인 승인)을 먼저 검사한다.
"""
from __future__ import annotations

import json
import threading
from typing import Callable

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from ... import context as ctx
from ...collect import Runner
from ...tools.demo import DemoRunner
from ..llm import TextLLM
from .graph import ChangeDeps, build_change_graph, current_approvals
from .policy import check_decision
from .store import ChangeStore, secure_connect

MAX_PER_REQUEST = 5


def live_kinds_text(execute) -> str:
    """화면 안내용: 지금 승인하면 실제로 실행되는 변경 종류 (실행 계정에 권한을 준 것만)."""
    from .catalog import KINDS
    from .identity import LIVE_KINDS
    kinds = sorted(set(getattr(execute, "kinds", LIVE_KINDS)) & LIVE_KINDS, key=lambda k: KINDS[k].label if k in KINDS else k)
    return "지금 자동 실행되는 종류: " + (", ".join(KINDS[k].label if k in KINDS else k for k in kinds) or "없음")


class ChangeError(ValueError):
    pass


class PermissionChangeService:
    def __init__(self, runner_for: Callable[[str], Runner], *, demo_runner_for: Callable[[str], Runner] | None = None,
                 llm: TextLLM | None = None, db_path: str | None = None, single_user: bool = True, store: ChangeStore | None = None,
                 execute=None):
        """execute: GcloudExecutor — 주면 허용된 프로젝트·변경 종류는 승인 후 실제로 실행한다 (없으면 드라이런)."""
        self.store = store or ChangeStore(db_path)
        if self.store.db_path == ":memory:":
            self.saver = InMemorySaver()
        else:
            from langgraph.checkpoint.sqlite import SqliteSaver
            self.saver = SqliteSaver(secure_connect(self.store.db_path))   # 지운 체크포인트가 빈 페이지에 남지 않게
            self.saver.setup()
        demo_for = demo_runner_for or (lambda p: DemoRunner())
        self.execute = execute
        self.deps = ChangeDeps(store=self.store, llm=llm, single_user=single_user, execute=execute, dry_run=execute is None,
                               runner_for=lambda p, demo: demo_for(p) if demo else runner_for(p))
        self.graph = build_change_graph(self.deps, self.saver)
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self.close_duplicates()                  # 예전에 겹쳐 쌓인 승인 대기 요청 정리 (서버 시작 때 한 번)

    @staticmethod
    def _cfg(cr_id: str) -> dict:
        return {"configurable": {"thread_id": cr_id}, "recursion_limit": 60}

    def _lock(self, cr_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(cr_id, threading.Lock())

    # ------------------------------------------------------------ 변경 요청 만들기 (관리자 에이전트가 부름)
    def open_duplicate(self, draft: dict, project: str, demo: bool, requester: str) -> dict | None:
        """같은 사람·프로젝트·변경 종류·대상으로 이미 승인 대기·진행 중인 요청 (있으면 새로 만들지 않는다)."""
        from .store import status_group
        if not draft.get("change_type"):
            return None                          # 자연어 요청은 대상이 정해지기 전이라 비교하지 않음
        for c in self.store.list(requester=requester):
            if (c["project"] == project and bool(c.get("demo")) == bool(demo) and c.get("change_type") == draft["change_type"]
                    and (c.get("target") or {}) == (draft.get("target") or {})
                    and status_group(c["status"]) in ("pending", "in_progress")):
                return c
        return None

    def close_duplicates(self) -> list[str]:
        """이미 겹쳐 쌓인 승인 대기 요청 정리: 같은 사람·프로젝트·종류·대상이면 가장 먼저 만든 것만 남기고 나머지는 닫는다.
        지우지 않고 상태만 바꿔 감사 기록(해시 체인)에 남긴다. 닫힌 요청은 승인할 수 없다."""
        seen: dict[tuple, str] = {}
        closed = []
        for c in sorted(self.store.list(status="pending_approval"), key=lambda c: (c["created_at"], c["id"])):
            if not c.get("change_type"):
                continue
            key = (c["requester"], c["project"], bool(c.get("demo")), c["change_type"],
                   json.dumps(c.get("target") or {}, sort_keys=True))
            if key not in seen:
                seen[key] = c["id"]
                continue
            self.store.update(c["id"], status="duplicate", note=f"{seen[key]} 와 같은 요청이라 닫았어요 (중복)")
            self.store.audit("system", "closed_duplicate", c["id"], {"kept": seen[key]})
            closed.append(c["id"])
        return closed

    def submit(self, draft: dict, project: str, *, demo: bool = False, requester: str | None = None) -> dict:
        requester = requester or ctx.actor()      # 로그인했으면 가명 ID, 아니면 'user'
        dup = self.open_duplicate(draft, project, demo, requester)
        if dup:
            return self.get(dup["id"]) | {"duplicate": True}
        cr_id = self.store.new_id()
        source = draft.get("source") or "agent"
        created = self.store.create(
            {"id": cr_id, "project": project, "demo": int(demo), "source": source, "requester": requester,
             "recommended_by": draft.get("recommended_by") or None, "from_item": draft.get("from_item") or None,
             "change_type": draft.get("change_type"), "label": draft.get("label") or None,
             "request_text": draft.get("reason") if source == "user" else None, "reason": draft.get("reason"),
             "target": draft.get("target") or {}, "thread_id": cr_id})
        cr_id = created["id"]
        self.store.audit(requester if source == "user" else (draft.get("recommended_by") or "supervisor"), "submitted", cr_id,
                         {"source": source, "change_type": draft.get("change_type"), "from_item": draft.get("from_item")})
        with self._lock(cr_id):
            self.graph.invoke({"cr_id": cr_id, "project": project, "demo": demo, "source": source, "requester": requester,
                               "draft": draft, "approvals": [], "status": "draft"}, self._cfg(cr_id))
        return self.get(cr_id)

    def submit_many(self, drafts: list[dict], project: str, **kw) -> list[dict]:
        """여러 변경 요청을 동시에 검토한다 (예: 방화벽 규칙 4개 → 4건을 차례로 하지 않고 함께).
        로그인한 사용자 정보(contextvar)를 작업마다 복사해 넘긴다 — 그래야 각자 본인 권한으로 조회한다."""
        import contextvars
        from concurrent.futures import ThreadPoolExecutor
        todo = drafts[:MAX_PER_REQUEST]
        if len(todo) <= 1:
            return [self.submit(d, project, **kw) for d in todo]
        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            futures = [pool.submit(contextvars.copy_context().run, self.submit, d, project, **kw) for d in todo]
            return [f.result() for f in futures]

    # ------------------------------------------------------------ 🙋 사람의 결정 (승인 API 에서만)
    def pending_step(self, cr_id: str) -> int | None:
        snap = self.graph.get_state(self._cfg(cr_id))
        for task in snap.tasks:
            for it in task.interrupts:
                return int((it.value or {}).get("step", 1))
        return None

    def decide(self, cr_id: str, decision: dict) -> dict:
        with self._lock(cr_id):
            cr = self.store.get(cr_id)
            if not cr:
                raise ChangeError("변경 요청이 없어요")
            step = self.pending_step(cr_id)
            if cr["status"] != "pending_approval" or step is None:
                raise ChangeError(f"승인 대기 상태가 아니에요 ({cr['status_label']})")
            snap = self.graph.get_state(self._cfg(cr_id))
            decision = {k: decision.get(k) for k in ("decision", "by", "reason", "spec_hash", "impact_ack")}
            decision["by"] = str(decision.get("by") or "").strip()[:40]
            err = check_decision(cr["requirements"], decision, cr["spec_hash"],
                                 current_approvals(snap.values.get("approvals") or []), cr["requester"])
            if err:
                self.store.audit(decision["by"] or "?", "decision_refused", cr_id, {"error": err})
                raise ChangeError(err)
            decision["at"] = self.store.clock()
            self.store.add_approval(cr_id, decision["by"], decision["decision"], decision.get("reason") or "",
                                    decision["spec_hash"], bool(decision.get("impact_ack")), step)
            self.graph.invoke(Command(resume=decision), self._cfg(cr_id))
            return self.get(cr_id)

    def rereview(self, cr_id: str, by: str) -> dict:
        """[재검토]: 승인 대기 요청을 지금 설정으로 다시 검토한다 (보안 방향·영향·위험도·명령 새로). 이전 승인은 무효."""
        with self._lock(cr_id):
            cr = self.store.get(cr_id)
            if not cr:
                raise ChangeError("변경 요청이 없어요")
            if cr["status"] != "pending_approval" or self.pending_step(cr_id) is None:
                raise ChangeError(f"승인 대기 상태일 때만 다시 검토할 수 있어요 ({cr['status_label']})")
            self.graph.invoke(Command(resume={"decision": "rereview", "by": str(by or "")[:40]}), self._cfg(cr_id))
            return self.get(cr_id)

    RECHECK_STATUSES = ("completed", "unverified", "failed", "rolled_back", "dry_run_done", "plan_only")

    def recheck(self, cr_id: str, by: str) -> dict:
        """[재검토] (실행이 끝난 요청): 지금 클라우드 설정을 다시 읽어 그 항목을 같은 점검 툴로 다시 확인한다.
        아무것도 바꾸지 않는다. 결과는 감사 기록(recheck)에 남기고 화면에 보여 준다 — 되돌린 뒤 '다시 위반'인지 확인용."""
        from ...tools.inventory import collect_inventory
        from ...tools.registry import sections_for, tool_for_item
        from .changes import HANDLERS, InvalidTarget, check_item, fingerprint, target_still_failing
        cr = self.store.get(cr_id)
        if not cr:
            raise ChangeError("변경 요청이 없어요")
        if cr["status"] not in self.RECHECK_STATUSES or cr.get("change_type") not in HANDLERS:
            raise ChangeError(f"실행이 끝난 요청만 다시 확인할 수 있어요 ({cr['status_label']})")
        h = HANDLERS[cr["change_type"]]
        item = check_item(cr["change_type"], cr.get("target") or {}, cr.get("from_item"))
        tool = tool_for_item(item)
        sections = list(dict.fromkeys([*sections_for([tool_for_item(i) for i in h.related]), "run", "iam_policy"]))
        inv = collect_inventory(cr["project"], self.deps.runner_for(cr["project"], bool(cr.get("demo"))), sections=sections)
        try:
            now_fp = fingerprint(inv, h, cr.get("target") or {})
        except InvalidTarget as e:
            now_fp = f"gone:{e}"
        result = tool.run(inv)
        target_name = next((str(v) for k, v in (cr.get("target") or {}).items() if k in ("rule", "service", "bucket", "api")), "")
        failing = target_still_failing(result, target_name)
        back_to_before = bool(cr.get("state_fingerprint")) and now_fp == cr.get("state_fingerprint")
        try:                                       # 지금 실제 값 (미리보기의 '바뀌기 전' 칸 = 현재 설정)
            from .graph import KEY_KO, _plain_value
            now = h.preview(inv, cr.get("target") or {}, {}, cr["project"]).get("from") or {}
            now_text = ", ".join(f"{KEY_KO.get(k, k)} {_plain_value(v)}" for k, v in now.items()) if isinstance(now, dict) else ""
        except Exception:  # noqa: BLE001 — 값 설명은 보조 정보
            now_text = ""
        who = target_name or "대상"
        if not failing:
            title = "변경 유지 중"
            note = f"{who}은(는) 지금 {now_text or '바꾼 값 그대로'}예요. 체크리스트 {item} 기준을 계속 만족해요."
        elif back_to_before:
            title = "변경 전으로 돌아감"
            note = (f"{who}은(는) 지금 {now_text or '바꾸기 전 값'}이라 체크리스트 {item} 위반이에요. "
                    "되돌리기가 끝난 상태라 같은 개선 요청을 다시 만들 수 있어요.")
        else:
            title = "다시 위반"
            note = f"{who}은(는) 지금 {now_text or '기준에 맞지 않는 값'}이라 체크리스트 {item} 위반이에요."
        out = {"check": tool.name, "item": item, "status": "fail" if failing else "pass", "check_status": result.status,
               "back_to_before": back_to_before, "title": title, "now": now_text, "target": target_name,
               "evidence": str(result.evidence)[:300], "note": note}
        self.store.audit(by or "?", "recheck", cr_id, out)
        return self.get(cr_id) | {"recheck": out}

    # ------------------------------------------------------------ 조회
    def get(self, cr_id: str) -> dict | None:
        cr = self.store.get(cr_id)
        if not cr:
            return None
        live, why = self.will_execute(cr)
        return cr | {"approvals": self.store.approvals(cr_id), "audit": self.store.audit_log(cr_id),
                     "pending_step": self.pending_step(cr_id) if cr["status"] == "pending_approval" else None,
                     "will_execute": live, "execution_plan": why}

    def will_execute(self, cr: dict) -> tuple[bool, str]:
        """승인하면 실제로 실행될지 (화면의 버튼 문구·승인자 권한 확인용). 최종 판단은 executor 노드가 다시 한다."""
        from .identity import LIVE_KINDS
        if self.execute is None:
            return False, "서버가 실제 실행 없이(--dry-run) 켜져 있음 (명령만 생성)"
        if cr.get("demo"):
            return False, "데모 데이터"
        if not self.execute.enabled_for(cr.get("project", "")):
            return False, "실제 실행이 켜진 프로젝트가 아님"
        if cr.get("change_type") not in LIVE_KINDS or cr.get("change_type") not in getattr(self.execute, "kinds", LIVE_KINDS):
            return False, f"자동 실행 대상이 아닌 변경 종류라 명령만 만들어요. {live_kinds_text(self.execute)}"
        if ((cr.get("requirements") or {}).get("execution")) == "plan_only":
            return False, "위험도가 '높음'인 변경이라 명령만 만들어요"
        sa = (cr.get("preview") or {}).get("runtime_account") or ""
        if str(sa).endswith("-compute@developer.gserviceaccount.com"):
            return False, "기본 Compute 계정으로 실행 중인 서비스 (명령만 제공)"
        if cr.get("status") == "pending_approval" and hasattr(self.execute, "ready"):
            ok, why = self.execute.ready(cr.get("project", ""))
            if not ok:
                return False, f"실행 계정 가장 권한이 지금 없음 — 관리자에게 '서비스 계정 토큰 생성자' 재요청 필요 ({why[:120]})"
        return True, "승인하면 실행 전용 계정으로 실행 → 재점검 → 실패 시 자동 되돌리기"

    def list(self, group: str | None = None, requester: str | None = None) -> list[dict]:
        return self.store.list(group=group, requester=requester)

    # ------------------------------------------------------------ 탈퇴
    def erase_actor(self, user_id: str) -> dict:
        """그 사용자의 변경 요청·승인 기록 DELETE + LangGraph 체크포인트(thread) 삭제 + 감사 기록 내용 파기."""
        out = self.store.erase_actor(user_id)
        for cr_id in out.pop("cr_ids"):
            self.saver.delete_thread(cr_id)
            self._locks.pop(cr_id, None)
            out["checkpoint_threads"] = out.get("checkpoint_threads", 0) + 1
        return out
