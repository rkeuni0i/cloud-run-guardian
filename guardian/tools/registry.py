"""에이전트별 툴 묶음 — 여기서 툴 격리를 정의한다 (기획안 4장·10장 '툴 격리').

  🧭 관리자(supervisor)     : collect_inventory (+ 체크리스트 조회)        — 점검·변경 툴 없음
  ①~⑤ 위험 담당            : 자기 영역의 check_* 만                       — 다른 영역·update 툴 없음
  🔐 권한변경               : (Phase 4·5 에서 preview_* / update_* 추가 — 지금은 비어 있음)
  📚 지식 답변              : kb_search · web_search · save_candidate      — 설정 변경 툴 없음

update_* 툴은 권한변경 에이전트의 executor 에만 둔다. 테스트가 이 표를 고정한다.
"""
from __future__ import annotations

from collections import Counter
from typing import Callable, Iterable

from . import checks  # noqa: F401 — 점검 툴 등록
from .base import AREA_AGENT, AREAS, TOOLS, CheckResult, ToolSpec
from .inventory import Inventory

RISK_AGENTS = tuple(AREA_AGENT.values())

AGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "supervisor": ("collect_inventory", "lookup_checklist"),
    **{agent: tuple(sorted((t.name for t in TOOLS.values() if t.area == area), key=lambda n: TOOLS[n].item_id))
       for area, agent in AREA_AGENT.items()},
    "permission_change_agent": (),
    "qa_agent": ("kb_search", "web_search", "save_candidate"),
}


def tools_for(agent: str) -> list[ToolSpec]:
    """에이전트가 쓸 수 있는 점검 툴 (위험 담당만 해당)."""
    if agent not in AGENT_TOOLS:
        raise KeyError(f"알 수 없는 에이전트: {agent}")
    return [TOOLS[n] for n in AGENT_TOOLS[agent] if n in TOOLS]


def tool_for_item(item_id: str) -> ToolSpec:
    for t in TOOLS.values():
        if t.item_id == item_id:
            return t
    raise KeyError(f"점검 툴이 없는 항목: {item_id}")


def sections_for(tools: Iterable[ToolSpec]) -> list[str]:
    """이 툴들이 필요로 하는 Inventory 영역 (부분 점검 때 이것만 수집)."""
    need: list[str] = []
    for t in tools:
        need += [s for s in t.needs if s not in need]
    return need


SERVICE_SECTIONS = ("run", "run_revisions")


def service_scoped(t: ToolSpec) -> bool:
    """Cloud Run 서비스 설정을 보는 항목 (서비스 하나만 점검할 때 돌릴 것). 나머지는 프로젝트 공통 항목."""
    return any(s in SERVICE_SECTIONS for s in t.needs)


def select_tools(area: str | None = None, items: Iterable[str] | None = None, *, service: bool = False) -> list[ToolSpec]:
    items = set(items or ())
    out = [t for t in TOOLS.values() if (not area or t.area == area) and (not items or t.item_id in items)
           and (not service or service_scoped(t))]
    return sorted(out, key=lambda t: tuple(int(x) for x in t.item_id.split("-")))


def run_checks(inv: Inventory, tools: Iterable[ToolSpec] | None = None, *, agent: str | None = None) -> list[CheckResult]:
    """점검 툴을 코드가 모두 실행한다 (기획안: 처음에는 '툴은 코드가 실행 → LLM 은 해석만').

    agent 를 주면 그 에이전트에게 허용된 툴만 실행할 수 있다 (다른 영역 툴이 섞이면 거부)."""
    tools = list(tools if tools is not None else (tools_for(agent) if agent else select_tools()))
    if agent:
        allowed = set(AGENT_TOOLS[agent])
        bad = [t.name for t in tools if t.name not in allowed]
        if bad:
            raise PermissionError(f"{agent} 에게 허용되지 않은 툴: {', '.join(bad)}")
    return [t.run(inv) for t in tools]


def summarize(results: list[CheckResult]) -> dict:
    by_area: dict[str, Counter] = {a: Counter() for a in AREAS}
    for r in results:
        by_area.setdefault(r.area, Counter())[r.status] += 1
    total = Counter(r.status for r in results)
    judged = total["pass"] + total["fail"]
    return {"total": dict(total), "by_area": {a: dict(c) for a, c in by_area.items() if c},
            "pass_rate": round(total["pass"] / judged, 3) if judged else None,
            "auto_tools": sum(1 for t in TOOLS.values() if t.auto), "manual_tools": sum(1 for t in TOOLS.values() if not t.auto)}


def langchain_tools(agent: str, inventory: Callable[[], Inventory]):
    """Phase 3 의 위험 담당 에이전트(LLM)가 bind_tools 로 쓸 LangChain 툴. 인자 없이 CheckResult(dict)를 돌려준다."""
    from langchain_core.tools import StructuredTool

    def make(spec: ToolSpec):
        def call() -> dict:
            return spec.run(inventory()).to_dict()
        return StructuredTool.from_function(func=call, name=spec.name,
                                            description=f"[체크리스트 {spec.item_id}] {spec.description}")
    return [make(t) for t in tools_for(agent)]
