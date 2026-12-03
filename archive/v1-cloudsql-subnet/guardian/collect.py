"""gcloud 로 프로젝트의 리소스를 실시간 조회해 스냅숏 목록을 만든다. (읽기 전용)

호출하는 명령은 list / get-iam-policy 뿐이며 클라우드 설정을 바꾸지 않는다.
테스트에서는 runner 를 가짜 함수로 바꿔 끼워 gcloud 없이 검증한다.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable

from .models import Snapshot
from .snapshot import from_json, sql_from_json, subnet_from_json

Runner = Callable[[list[str]], Any]  # gcloud 인자 목록 → 파싱된 JSON


def gcloud_runner(project: str) -> Runner:
    exe = shutil.which("gcloud") or "gcloud"

    def run(args: list[str]) -> Any:
        cmd = [exe, *args, f"--project={project}", "--format=json"]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip().splitlines()[-1] if out.stderr.strip() else f"exit {out.returncode}")
        return json.loads(out.stdout or "null")

    return run


@dataclass
class Collected:
    snapshots: list[Snapshot] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)   # 조회하지 못한 영역 (API 꺼짐, 권한 없음 등)


def collect(project: str, runner: Runner | None = None) -> Collected:
    run = runner or gcloud_runner(project)
    result = Collected()

    # 1) Cloud Run — 서비스 목록(모든 리전) + 서비스별 호출 권한
    try:
        for svc in run(["run", "services", "list"]) or []:
            name = svc["metadata"]["name"]
            region = svc["metadata"].get("labels", {}).get("cloud.googleapis.com/location", "")
            try:
                iam = run(["run", "services", "get-iam-policy", name, f"--region={region}"]) or {}
            except RuntimeError as e:
                result.warnings.append(f"Cloud Run {name} IAM 조회 실패: {e}")
                iam = {}
            result.snapshots.append(from_json(svc, iam))
    except RuntimeError as e:
        result.warnings.append(f"Cloud Run 조회 실패: {e}")

    # 2) Cloud SQL
    try:
        for inst in run(["sql", "instances", "list"]) or []:
            result.snapshots.append(sql_from_json(inst))
    except RuntimeError as e:
        result.warnings.append(f"Cloud SQL 조회 실패: {e}")

    # 3) VPC 서브넷
    try:
        for sub in run(["compute", "networks", "subnets", "list"]) or []:
            result.snapshots.append(subnet_from_json(sub))
    except RuntimeError as e:
        result.warnings.append(f"서브넷 조회 실패: {e}")

    return result
