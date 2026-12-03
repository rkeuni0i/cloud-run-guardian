"""gcloud JSON(서비스, 리비전, IAM 정책)을 ServiceSnapshot 으로 바꾼다.

리비전 JSON을 함께 주면 그 리비전의 설정으로 평가한다.
(이전 리비전 = '수정 전' 상태를 재현할 때 사용)
"""
from __future__ import annotations

import json
from pathlib import Path

from .models import EnvVar, ServiceSnapshot

INVOKER_ROLE = "roles/run.invoker"


def _env_from_container(container: dict) -> tuple[EnvVar, ...]:
    result = []
    for e in container.get("env", []):
        ref = e.get("valueFrom", {}).get("secretKeyRef")
        if ref:
            result.append(EnvVar(name=e["name"], secret_ref=f"{ref['name']}:{ref.get('key', 'latest')}"))
        else:
            result.append(EnvVar(name=e["name"], value=e.get("value", "")))
    return tuple(result)


def from_json(service: dict, iam_policy: dict, revision: dict | None = None) -> ServiceSnapshot:
    meta = service["metadata"]
    if revision is not None:
        pod_spec = revision["spec"]
        revision_name = revision["metadata"]["name"]
    else:
        pod_spec = service["spec"]["template"]["spec"]
        revision_name = service.get("status", {}).get("latestReadyRevisionName", "")

    container = pod_spec["containers"][0]
    # 리비전의 이미지는 배포 시점에 digest 로 고정돼 저장된다.
    # 태그(:latest) 위험은 '다음 배포'에 쓰이는 서비스 템플릿에 있으므로 SUP-02 는 템플릿 값을 본다.
    declared_image = service["spec"]["template"]["spec"]["containers"][0]["image"]
    invokers = tuple(
        m
        for b in iam_policy.get("bindings", [])
        if b.get("role") == INVOKER_ROLE
        for m in b.get("members", [])
    )
    return ServiceSnapshot(
        name=meta["name"],
        region=meta.get("labels", {}).get("cloud.googleapis.com/location", ""),
        revision=revision_name,
        ingress=meta.get("annotations", {}).get("run.googleapis.com/ingress", "all"),
        invoker_members=invokers,
        service_account=pod_spec.get("serviceAccountName") or None,
        image=declared_image,
        env=_env_from_container(container),
        running_image=container["image"],
    )


def load_fixture(directory: str | Path, revision: str | None = None) -> ServiceSnapshot:
    """fetch_fixtures.py 가 저장한 폴더에서 스냅숏을 만든다."""
    d = Path(directory)
    read = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    rev = read(d / f"revision-{revision}.json") if revision else None
    return from_json(read(d / "service.json"), read(d / "iam-policy.json"), rev)
