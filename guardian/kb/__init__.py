"""지식베이스 (Markdown 파일 원본) — 지식 답변 에이전트가 먼저 찾아보는 FAQ."""
from .base import DEFAULT_ROOT, Issue, KnowledgeBase, load, load_eval, stats, validate
from .entry import CATEGORIES, RISK_AREAS, EntryError, KBEntry, entry_path, parse_entry, render_entry

__all__ = [
    "CATEGORIES", "DEFAULT_ROOT", "EntryError", "Issue", "KBEntry", "KnowledgeBase", "RISK_AREAS",
    "entry_path", "load", "load_eval", "parse_entry", "render_entry", "stats", "validate",
]
