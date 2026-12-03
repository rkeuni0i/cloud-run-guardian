"""업로드한 폴더에서 Cloud Run 설정 파일을 찾아 스냅숏으로 만든다. (클라우드 접속 없음)

받는 파일: .json / .yaml / .yml
  - Cloud Run 서비스:  kind: Service 이고 spec.template.spec.containers 가 있는 문서
                       (gcloud run services describe ... --format=export|yaml|json, services list --format=json)
  - 호출 권한(IAM):     bindings / etag 를 가진 문서 (gcloud run services get-iam-policy ... --format=json|yaml)
그 밖의 파일과 리비전(kind: Revision) 문서는 건너뛴다.

서비스와 IAM 파일 짝짓기:
  1) IAM 파일 이름에 서비스 이름이 들어 있으면 그 서비스의 것  (예: cafe-core-iam.json)
  2) 같은 폴더에 서비스가 하나, IAM 파일이 하나면 서로 짝  (예: cafe-core/service.json + cafe-core/iam-policy.json)
  짝이 없으면 '호출 권한을 알 수 없음' → IAM-01 은 판정하지 않는다 (통과로 오해하지 않게).

보안: 파일은 디스크에 저장하지 않고 메모리에서만 읽는다. 크기·개수를 제한한다.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import yaml

from .models import ServiceSnapshot
from .snapshot import from_json

ALLOWED_SUFFIXES = {".json", ".yaml", ".yml"}
MAX_FILES = 300
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 10_000_000


@dataclass
class UploadResult:
    snapshots: list[ServiceSnapshot] = field(default_factory=list)
    iam_unknown: set[str] = field(default_factory=set)      # 호출 권한 파일이 없는 서비스
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=lambda: {"files": 0, "read": 0, "services": 0, "iam_files": 0, "skipped": 0})


def _docs(path: str, data: bytes) -> list:
    text = data.decode("utf-8-sig")
    if path.lower().endswith(".json"):
        doc = json.loads(text)
        return doc if isinstance(doc, list) else [doc]
    out = []
    for doc in yaml.safe_load_all(text):
        out.extend(doc if isinstance(doc, list) else [doc])
    return out


def _is_service(doc) -> bool:
    try:
        return doc.get("kind") == "Service" and bool(doc["spec"]["template"]["spec"]["containers"])
    except (AttributeError, KeyError, TypeError):
        return False


def _is_policy(doc) -> bool:
    return isinstance(doc, dict) and "kind" not in doc and ("bindings" in doc or "etag" in doc) \
        and isinstance(doc.get("bindings", []), list)


def parse_files(files: list[tuple[str, bytes]]) -> UploadResult:
    """files: [(폴더 안 상대 경로, 내용 bytes)]"""
    result = UploadResult()
    result.stats["files"] = len(files)
    if len(files) > MAX_FILES:
        result.warnings.append(f"파일이 너무 많아 앞의 {MAX_FILES}개만 읽었어요.")
        files = files[:MAX_FILES]

    services: list[tuple[PurePosixPath, dict]] = []
    policies: list[tuple[PurePosixPath, dict]] = []
    total = 0
    for raw_path, data in files:
        path = PurePosixPath(raw_path.replace("\\", "/"))
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            result.stats["skipped"] += 1
            continue
        if len(data) > MAX_FILE_BYTES:
            result.warnings.append(f"{path.name}: 1MB가 넘어 건너뛰었어요.")
            continue
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            result.warnings.append("전체 크기가 10MB를 넘어 나머지 파일은 읽지 않았어요.")
            break
        try:
            docs = _docs(str(path), data)
        except (ValueError, yaml.YAMLError, UnicodeDecodeError):
            result.warnings.append(f"{path.name}: JSON/YAML로 읽을 수 없어 건너뛰었어요.")
            continue
        result.stats["read"] += 1
        for doc in docs:
            if _is_service(doc):
                services.append((path, doc))
            elif _is_policy(doc):
                policies.append((path, doc))

    result.stats["iam_files"] = len(policies)
    per_dir_services = defaultdict(list)
    for p, d in services:
        per_dir_services[p.parent].append(d)
    per_dir_policies = defaultdict(list)
    for p, d in policies:
        per_dir_policies[p.parent].append(d)

    seen: set[str] = set()
    for path, doc in services:
        name = doc.get("metadata", {}).get("name", "")
        if not name:
            continue
        if name in seen:
            result.warnings.append(f"{name}: 같은 서비스 파일이 여러 개라 처음 것만 사용했어요.")
            continue
        seen.add(name)
        policy = next((d for p, d in policies if name in p.stem), None)
        if policy is None and len(per_dir_services[path.parent]) == 1 and len(per_dir_policies[path.parent]) == 1:
            policy = per_dir_policies[path.parent][0]
        if policy is None:
            result.iam_unknown.add(name)
        result.snapshots.append(from_json(doc, policy or {}))

    result.stats["services"] = len(result.snapshots)
    if result.iam_unknown:
        result.warnings.append(
            "호출 권한(IAM) 파일이 없는 서비스는 '누구나 호출 가능(IAM-01)'을 판정하지 않았어요: "
            + ", ".join(sorted(result.iam_unknown)))
    if not result.snapshots:
        result.warnings.append("Cloud Run 서비스 설정 파일을 찾지 못했어요. 아래 '내보내기 방법'을 참고해 주세요.")
    return result
