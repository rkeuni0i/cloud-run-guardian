"""데모 환경 — gcloud 없이 5대 위험 점검을 체험하는 가짜 조회 응답.

Cloud Run 은 서비스 계정 교체 실습 때 받아 둔 실제 설정(tests/fixtures)을 쓰고,
gemini-chat 은 '교체 전' 리비전(기본 Compute 계정 + 평문 키)으로 되돌려 보여 준다.
나머지 영역은 흔한 학생 프로젝트 모습(기본값 그대로, 조직 정책·결제·SCC 권한 없음)이다.
명령은 실제 gcloud 와 같은 형식으로 들어오고, 읽기 전용 허용 목록도 그대로 거친다.
"""
from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
DEMO_PROJECT = "demo-project"
DEMO_SERVICES = ("cafe-core", "gemini-chat", "minutes-agent", "syncspace-360")


DEMO_NUMBER = "123456789012"
_PROJECT_ID_RE = re.compile(r"(?<=@)([a-z][a-z0-9-]{4,28}[a-z0-9])(?=\.iam\.gserviceaccount\.com)")
_PROJECT_NUM_RE = re.compile(r"(\d{10,13})(?=-compute@)")


@lru_cache(maxsize=1)
def _real_ids() -> tuple[set[str], set[str]]:
    ids, nums = set(), set()
    for name in DEMO_SERVICES:
        for p in (FIXTURES / name).glob("*.json"):
            t = p.read_text(encoding="utf-8")
            ids |= set(_PROJECT_ID_RE.findall(t))
            nums |= set(_PROJECT_NUM_RE.findall(t))
    return ids, nums


def _read(*parts) -> Any:
    """실습 픽스처의 실제 프로젝트 ID·번호를 데모 값으로 바꿔 읽는다 (화면·LLM 에 실제 식별자가 나가지 않게)."""
    text = FIXTURES.joinpath(*parts).read_text(encoding="utf-8")
    ids, nums = _real_ids()
    for pid in ids:
        text = text.replace(pid, DEMO_PROJECT)
    for num in nums:
        text = text.replace(num, DEMO_NUMBER)
    return json.loads(text)


def _services() -> list[dict]:
    out = []
    for name in DEMO_SERVICES:
        svc = _read(name, "service.json")
        if name == "gemini-chat":       # 교체 전 리비전으로 되돌림
            rev = _read(name, "revision-gemini-chat-00001-8dj.json")
            svc["spec"]["template"]["spec"] = rev["spec"]
        out.append(svc)
    return out


def _denied(what: str) -> RuntimeError:
    return RuntimeError(f"ERROR: (gcloud) PERMISSION_DENIED: The caller does not have permission ({what})")


def _disabled(api: str) -> RuntimeError:
    return RuntimeError(f"ERROR: {api} API has not been used in project 123456789012 before or it is disabled.")


def _responses() -> dict[tuple, Any]:
    return {
        ("projects", "list"): [{"projectId": DEMO_PROJECT, "name": "데모 프로젝트"}],
        ("projects", "describe"): {"projectId": DEMO_PROJECT, "projectNumber": "123456789012"},
        ("projects", "get-iam-policy"): {"bindings": [
            {"role": "roles/owner", "members": ["user:student@example.com"]},
            {"role": "roles/editor", "members": ["serviceAccount:123456789012-compute@developer.gserviceaccount.com",
                                                 "user:teammate@example.com"]},
            {"role": "roles/run.admin", "members": ["user:student@example.com"]}], "etag": "BwDemo"},
        ("services", "list"): [{"config": {"name": n}} for n in (
            "run.googleapis.com", "compute.googleapis.com", "storage.googleapis.com", "iam.googleapis.com",
            "secretmanager.googleapis.com", "artifactregistry.googleapis.com", "cloudbuild.googleapis.com",
            "logging.googleapis.com")],
        ("run", "services", "list"): _services(),
        ("run", "services", "get-iam-policy"): lambda args: _read(args[3], "iam-policy.json"),
        ("run", "revisions", "list"): [
            {"metadata": {"name": f"cafe-core-0000{i}-r", "labels": {"serving.knative.dev/service": "cafe-core"}}}
            for i in range(1, 7)] + [
            {"metadata": {"name": "cafe-core-00007-xol", "labels": {"serving.knative.dev/service": "cafe-core"}}}],
        ("storage", "buckets", "list"): [
            {"name": f"{DEMO_PROJECT}_cloudbuild", "location": "US", "public_access_prevention": "inherited",
             "uniform_bucket_level_access": False},
            {"name": "demo-uploads", "location": "ASIA-NORTHEAST3", "public_access_prevention": "enforced",
             "uniform_bucket_level_access": True}],
        ("compute", "firewall-rules", "list"): [
            {"name": "default-allow-ssh", "direction": "INGRESS", "sourceRanges": ["0.0.0.0/0"],
             "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}], "logConfig": {"enable": False}},
            {"name": "default-allow-rdp", "direction": "INGRESS", "sourceRanges": ["0.0.0.0/0"],
             "allowed": [{"IPProtocol": "tcp", "ports": ["3389"]}], "logConfig": {"enable": False}},
            {"name": "default-allow-internal", "direction": "INGRESS", "sourceRanges": ["10.128.0.0/9"],
             "allowed": [{"IPProtocol": "all"}]}],
        ("compute", "networks", "list"): [{"name": "default", "autoCreateSubnetworks": True}],
        ("compute", "instances", "list"): [],
        ("compute", "project-info", "describe"): {"commonInstanceMetadata": {"items": []}},
        ("iam", "service-accounts", "list"): [
            {"email": "123456789012-compute@developer.gserviceaccount.com"},
            {"email": f"cafe-core-runtime@{DEMO_PROJECT}.iam.gserviceaccount.com"}],
        ("iam", "service-accounts", "keys", "list"): lambda args: (
            [{"name": "projects/-/serviceAccounts/x/keys/1a2b3c", "keyType": "USER_MANAGED"}]
            if "compute@" in " ".join(args) else []),
        ("secrets", "list"): [{"name": "projects/123456789012/secrets/GEMINI_API_KEY"}],
        ("logging", "metrics", "list"): [],
        ("beta", "monitoring", "policies", "list"): [],
        ("resource-manager", "org-policies", "describe"): _denied("organization policy"),
        ("asset",): _disabled("Cloud Asset"),
        ("builds", "list"): [{"id": "demo-build-1",
                              "serviceAccount": "projects/demo-project/serviceAccounts/123456789012-compute@developer.gserviceaccount.com"}],
        ("eventarc", "triggers", "list"): _disabled("Eventarc"),
        ("container", "binauthz"): _disabled("Binary Authorization"),
        ("billing",): _denied("billing account"),
        ("scc",): _denied("Security Command Center"),
        ("recommender",): _denied("recommender"),
    }


class DemoRunner:
    """gcloud 대신 정해진 응답을 돌려준다. 호출 기록을 남긴다."""

    def __init__(self):
        self.responses = _responses()
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> Any:
        self.calls.append(list(args))
        words = tuple(a for a in args if not a.startswith("-"))
        for key in sorted(self.responses, key=len, reverse=True):
            if words[:len(key)] == key:
                v = self.responses[key]
                if callable(v) and not isinstance(v, Exception):
                    v = v(args)
                if isinstance(v, Exception):
                    raise v
                return copy.deepcopy(v)
        raise RuntimeError(f"데모에 없는 조회: gcloud {' '.join(args[:4])}")
