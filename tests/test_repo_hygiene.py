"""공개 저장소 위생: 실제 프로젝트 식별자가 git 에 다시 들어가지 않게 막는다.

- 실제 값은 저장소에 적을 수 없으므로 git 에 올리지 않는 knowledge_base/kb.local.yaml 의
  `public_repo_forbidden` 목록을 읽는다. 그 파일이 없는 곳(CI 등)에서는 검사를 건너뛴다.
- 테스트 데이터를 다시 받는 스크립트는 저장 전에 실제 값을 가짜 값으로 바꿔야 한다.
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "knowledge_base" / "kb.local.yaml"
BINARY = (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".ico", ".db")


def _forbidden() -> list[str]:
    if not LOCAL.exists():
        return []
    data = yaml.safe_load(LOCAL.read_text(encoding="utf-8")) or {}
    return [str(t) for t in data.get("public_repo_forbidden") or [] if str(t).strip()]


def test_tracked_files_have_no_real_identifiers():
    terms = _forbidden()
    if not terms:
        pytest.skip("kb.local.yaml 의 public_repo_forbidden 이 없음 (CI 등)")
    git = shutil.which("git")
    if not git or not (ROOT / ".git").exists():
        pytest.skip("git 저장소가 아님")
    files = subprocess.run([git, "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
    hits = []
    for f in files:
        if f.lower().endswith(BINARY):
            continue
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        hits += [f"{f}: {t}" for t in terms if t in text]
    assert not hits, "공개 저장소에 실제 식별자가 있습니다:\n" + "\n".join(hits)


def test_fixture_script_anonymizes_before_saving():
    spec = importlib.util.spec_from_file_location("fetch_fixtures", ROOT / "scripts" / "fetch_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    raw = ('{"url": "https://cafe-core-q9w8e7r6t5-du.a.run.app", '
           '"sa": "app@real-proj-9.iam.gserviceaccount.com", "n": "111122223333-compute@developer.gserviceaccount.com"}')
    out = mod.anonymize(raw, "real-proj-9", "111122223333")
    assert "real-proj-9" not in out and "111122223333" not in out and "q9w8e7r6t5" not in out
    assert "sample-project-01" in out and "987654321098" in out and "cafe-core-abcd1234ef-du.a.run.app" in out
