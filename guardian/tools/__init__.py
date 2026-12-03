"""툴 계층 (기획안 5장·14장) — 결정론적 코드.

  base.py       CheckResult · 읽기 전용 실행기(허용 목록) · 점검 툴 등록
  inventory.py  collect_inventory (관리자 전용, 공통 자원 1회 수집)
  checks/       점검 툴 31개 (5대 위험 영역별)
  registry.py   에이전트별 툴 묶음 (툴 격리)

미리보기(preview_*)·업데이트(update_*) 툴은 권한변경 에이전트 단계(Phase 4·5)에서 추가한다.
"""
from .base import AREAS, STATUS_LABEL, CheckResult, ToolSpec, read_only
from .inventory import Inventory, collect_inventory
from .registry import AGENT_TOOLS, run_checks, sections_for, select_tools, summarize, tools_for

__all__ = ["AGENT_TOOLS", "AREAS", "STATUS_LABEL", "CheckResult", "Inventory", "ToolSpec", "collect_inventory",
           "read_only", "run_checks", "sections_for", "select_tools", "summarize", "tools_for"]
