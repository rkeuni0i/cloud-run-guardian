"""실행 계정 (기획안 10장): executor 는 guardian-executor 서비스 계정을 '가장(impersonation)'해서만 실행한다.

- 키 파일은 만들지 않는다. 서버를 띄운 운영자의 gcloud 로그인이 이 계정을 가장하고, 실제 변경은 이 계정 권한으로만 일어난다.
  (로그인한 사용자의 Google 토큰은 읽기 전용이라 변경에 쓰지 않는다 — 변경 권한은 처음부터 이 계정 하나에만 있다)
- 이 계정에는 허용된 변경에 필요한 권한만 준다 (프로젝트 IAM 정책 수정 권한은 주지 않음 → 스스로 권한을 키울 수 없음).
- 실행은 정해진 쓰기 명령(WRITE_COMMANDS)만, shell 없이 인자 목록으로.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Any, Callable

EXECUTOR_ID = "guardian-executor"

# 실제로 실행할 수 있는 쓰기 명령 (gcloud 다음 단어들). 이 밖의 명령은 승인돼도 실행하지 않는다.
WRITE_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("compute", "firewall-rules", "update"),        # 1-5 방화벽 로깅 켜기·끄기
    ("services", "enable"), ("services", "disable"),  # 1-3·4-1 보안 API 사용 설정 (되돌리기: 사용 중지)
    ("run", "services", "update"),                  # 2-7 digest 고정 · 4-3 max-instances
    ("run", "services", "update-traffic"),          # 되돌리기: 이전 리비전으로 트래픽
    ("storage", "buckets", "update"),               # 2-2 버킷 공개 방지·균일 액세스
)
# 실제 실행을 허용하는 변경 종류 (Phase 5: 위험도 낮음·중간 중 명령이 완결된 것만)
LIVE_KINDS = frozenset({"enable_firewall_logging", "enable_api", "pin_image_digest", "set_max_instances", "harden_bucket"})
FORBIDDEN_FLAGS = ("--account", "--access-token-file", "--flags-file", "--configuration", "--billing-project")


def executor_account(project: str) -> str:
    return f"{EXECUTOR_ID}@{project}.iam.gserviceaccount.com"


def with_identity(argv: list[str], project: str) -> list[str]:
    """gcloud 명령에 가장 플래그를 붙인다 (자리표시자 단계는 그대로)."""
    if not argv or argv[0] != "gcloud":
        return argv
    return [*argv, f"--impersonate-service-account={executor_account(project)}"]


class ExecutionRefused(Exception):
    """허용 목록 밖의 명령 · 잘못된 실행 계정 · 실행이 꺼진 프로젝트."""


def check_command(argv: list[str], project: str) -> None:
    """실행 전 마지막 검사: gcloud · 허용된 쓰기 명령 · 이 프로젝트 · 이 실행 계정만."""
    if not argv or argv[0] != "gcloud":
        raise ExecutionRefused("gcloud 명령이 아닙니다 (자리표시자 단계는 실행할 수 없음)")
    words = tuple(a for a in argv[1:] if not a.startswith("-"))
    if not any(words[:len(w)] == w for w in WRITE_COMMANDS):
        raise ExecutionRefused(f"허용 목록에 없는 명령입니다: gcloud {' '.join(words[:3])}")
    flags = [a for a in argv if a.startswith("--")]
    if any(f.split("=")[0] in FORBIDDEN_FLAGS for f in flags):
        raise ExecutionRefused("계정·설정을 바꾸는 플래그는 쓸 수 없습니다")
    if f"--project={project}" not in argv:
        raise ExecutionRefused("대상 프로젝트가 명령에 없습니다")
    imp = [f for f in flags if f.startswith("--impersonate-service-account=")]
    if imp != [f"--impersonate-service-account={executor_account(project)}"]:
        raise ExecutionRefused("실행 전용 계정(guardian-executor)으로만 실행할 수 있습니다")


READY_TTL_OK = 300        # 가장 확인 결과를 다시 쓰는 시간 (성공)
READY_TTL_FAIL = 30       # 실패는 짧게 (관리자가 권한을 주면 금방 반영되게)


class GcloudExecutor:
    """승인된 변경을 실제로 실행한다. 허용된 프로젝트에서만, 정해진 명령만, 실행 계정 가장으로만."""

    def __init__(self, projects: set[str] | frozenset[str], exe: str | None = None, run: Callable[..., Any] = subprocess.run,
                 timeout: int = 600, kinds: set[str] | frozenset[str] | None = None,
                 probe: Callable[[str], tuple[bool, str]] | None = None):
        self.projects = frozenset(projects)
        self.kinds = frozenset(kinds) & LIVE_KINDS if kinds else LIVE_KINDS    # 실행 계정에 권한을 준 변경 종류만
        self.exe = exe or shutil.which("gcloud") or "gcloud"
        self._run = run
        self.timeout = timeout
        # 실제 gcloud 로 실행할 때만 가장 가능 여부를 미리 확인한다 (테스트의 가짜 실행기는 항상 가능)
        self._probe = probe or (self._gcloud_probe if run is subprocess.run else (lambda project: (True, "")))
        self._ready: dict[str, tuple[float, bool, str]] = {}

    def enabled_for(self, project: str) -> bool:
        return project in self.projects

    @staticmethod
    def _env() -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLOUDSDK_AUTH_")}   # 사용자 토큰이 섞이지 않게
        env["CLOUDSDK_CORE_DISABLE_PROMPTS"] = "1"
        return env

    def _gcloud_probe(self, project: str) -> tuple[bool, str]:
        """운영자 gcloud 로그인이 실행 계정을 가장할 수 있는지 (토큰 발급만 시도, 설정 변경 없음, 토큰은 버림)."""
        try:
            out = subprocess.run([self.exe, "auth", "print-access-token",
                                  f"--impersonate-service-account={executor_account(project)}"],
                                 capture_output=True, text=True, encoding="utf-8", env=self._env(), timeout=60,
                                 stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"가장 확인 실패: {type(e).__name__}"
        if out.returncode == 0:
            return True, ""
        err = (out.stderr or "").strip().splitlines()
        return False, (err[-1] if err else f"exit {out.returncode}")[:200]

    def ready(self, project: str) -> tuple[bool, str]:
        """실행 계정 가장이 지금 되는지 (결과를 잠시 캐시). (가능 여부, 안 되는 이유)."""
        hit = self._ready.get(project)
        if hit and time.time() - hit[0] < (READY_TTL_OK if hit[1] else READY_TTL_FAIL):
            return hit[1], hit[2]
        ok, why = self._probe(project)
        self._ready[project] = (time.time(), ok, why)
        return ok, why

    def __call__(self, argv: list[str], project: str) -> dict:
        if not self.enabled_for(project):
            raise ExecutionRefused(f"{project} 는 실제 실행이 켜진 프로젝트가 아닙니다")
        check_command(argv, project)
        env = self._env()
        try:
            out = self._run([self.exe, *argv[1:], "--quiet"], capture_output=True, text=True, encoding="utf-8",
                            env=env, timeout=self.timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"ok": False, "code": None, "error": f"{self.timeout}초 안에 끝나지 않았어요"}
        err = (out.stderr or "").strip().splitlines()
        return {"ok": out.returncode == 0, "code": out.returncode,
                "error": None if out.returncode == 0 else (err[-1] if err else f"exit {out.returncode}")[:300]}
