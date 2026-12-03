"""gcloud 로 프로젝트의 Cloud Run 서비스를 실시간 조회해 스냅숏 목록을 만든다. (읽기 전용)

호출하는 명령은 list / get-iam-policy 뿐이며 클라우드 설정을 바꾸지 않는다.
테스트에서는 runner 를 가짜 함수로 바꿔 끼워 gcloud 없이 검증한다.
(Cloud SQL·서브넷 조회 버전은 archive/v1-cloudsql-subnet/ 에 보관)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable

from .models import Snapshot
from .snapshot import from_json

Runner = Callable[[list[str]], Any]  # gcloud 인자 목록 → 파싱된 JSON
GCLOUD_TIMEOUT = 90                  # 조회 1번의 상한 (넘으면 그 영역만 '조회 실패'로)


def cloud_runner(project: str) -> Runner:
    """기본 조회 실행기: Google API 를 REST 로 직접 (빠름). GUARDIAN_RUNNER=gcloud 이면 예전처럼 gcloud 프로그램으로."""
    if os.environ.get("GUARDIAN_RUNNER", "rest").lower() == "gcloud":
        return gcloud_runner(project)
    from .rest import local_rest_runner
    return local_rest_runner(project)


def gcloud_runner(project: str) -> Runner:
    exe = shutil.which("gcloud") or "gcloud"
    # 묻지 않기: 꺼진 API 에 조회하면 gcloud 가 "켤까요? (y/N)" 를 묻고 입력을 기다리며 멈춘다 (예: binauthz).
    env = {**os.environ, "CLOUDSDK_CORE_DISABLE_PROMPTS": "1"}

    def run(args: list[str]) -> Any:
        cmd = [exe, *args, f"--project={project}", "--format=json"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env,
                                 stdin=subprocess.DEVNULL, timeout=GCLOUD_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"gcloud {' '.join(args[:3])} 가 {GCLOUD_TIMEOUT}초 안에 끝나지 않았어요") from None
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip().splitlines()[-1] if out.stderr.strip() else f"exit {out.returncode}")
        return json.loads(out.stdout or "null")

    return run


@dataclass
class Collected:
    snapshots: list[Snapshot] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)   # 조회하지 못한 것 (API 꺼짐, 권한 없음 등)


def list_services(project: str, runner: Runner | None = None) -> list[dict]:
    """서비스 이름·리전 목록만 가져온다. [{"name":..., "region":...}]"""
    run = runner or cloud_runner(project)
    return [
        {"name": s["metadata"]["name"],
         "region": s["metadata"].get("labels", {}).get("cloud.googleapis.com/location", "")}
        for s in (run(["run", "services", "list"]) or [])
    ]


def collect_service(project: str, name: str, region: str, runner: Runner | None = None) -> Collected:
    """서비스 하나만 조회한다 (describe + get-iam-policy)."""
    run = runner or cloud_runner(project)
    result = Collected()
    svc = run(["run", "services", "describe", name, f"--region={region}"])
    try:
        iam = run(["run", "services", "get-iam-policy", name, f"--region={region}"]) or {}
    except RuntimeError as e:
        result.warnings.append(f"호출 권한(IAM) 조회 실패: {e}")
        iam = {}
    result.snapshots.append(from_json(svc, iam))
    return result


def collect(project: str, runner: Runner | None = None, *, only: str | None = None, workers: int = 8) -> Collected:
    """서비스 목록 1번 + 서비스별 호출 권한(IAM)을 동시에 조회한다 (gcloud 실행이 느려서 순서대로 하면 서비스 수만큼 늘어짐).
    only: 서비스 하나만 분석 (목록에서 그 서비스만 골라 IAM 1번)."""
    from concurrent.futures import ThreadPoolExecutor

    run = runner or cloud_runner(project)
    result = Collected()

    # Cloud Run — 서비스 목록(모든 리전) + 서비스별 호출 권한
    try:
        services = run(["run", "services", "list"]) or []
    except RuntimeError as e:
        result.warnings.append(f"Cloud Run 조회 실패: {e}")
        return result
    if only:
        services = [s for s in services if s["metadata"]["name"] == only]
        if not services:
            result.warnings.append(f"Cloud Run 서비스 {only} 를 찾지 못했어요")
            return result

    def iam_of(svc):
        name = svc["metadata"]["name"]
        region = svc["metadata"].get("labels", {}).get("cloud.googleapis.com/location", "")
        try:
            return svc, run(["run", "services", "get-iam-policy", name, f"--region={region}"]) or {}, None
        except RuntimeError as e:
            return svc, {}, f"Cloud Run {name} IAM 조회 실패: {e}"

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(services) or 1))) as pool:
        for svc, iam, warn in pool.map(iam_of, services):
            if warn:
                result.warnings.append(warn)
            result.snapshots.append(from_json(svc, iam))
    return result
