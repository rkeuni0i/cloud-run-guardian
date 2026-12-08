"""점수 계산과 실시간 수집(collect)을 검증한다. collect 는 가짜 gcloud(runner)로 테스트한다."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guardian.collect import collect
from guardian.engine import evaluate_all
from guardian.models import Context, Finding, Severity
from guardian.rules import REGISTRY
from guardian.scoring import score

FIX = Path(__file__).parent / "fixtures"


def read(*parts: str):
    return json.loads(FIX.joinpath(*parts).read_text(encoding="utf-8"))


def F(category: str, severity: Severity, passed: bool) -> Finding:
    return Finding("X", "t", severity, passed, "r", "e", category=category)


# ------------------------------------------------------------ 점수

def test_all_pass_is_100():
    total, _ = score([F("IAM", Severity.HIGH, True), F("DATA", Severity.CRITICAL, True)])
    assert total == 100.0


def test_weighted_by_severity_and_rescaled():
    # IAM(30점): HIGH 통과(3) + HIGH 위반(3) → 30 × 3/6 = 15
    # DATA(20점): CRITICAL 위반(4) + LOW 통과(1) → 20 × 1/5 = 4
    # 나머지 영역은 점검 대상 없음 → (15 + 4) / (30 + 20) × 100 = 38.0
    total, cats = score([
        F("IAM", Severity.HIGH, True), F("IAM", Severity.HIGH, False),
        F("DATA", Severity.CRITICAL, False), F("DATA", Severity.LOW, True),
    ])
    by = {c.key: c for c in cats}
    assert by["IAM"].score == 15.0 and by["DATA"].score == 4.0
    assert by["NETWORK"].score is None
    assert total == 38.0


def test_no_findings_no_score():
    assert score([])[0] is None


# ------------------------------------------------------------ 등록소

def test_registry_has_rules_per_kind():
    assert len(REGISTRY["cloudrun"]) == 5
    assert len(REGISTRY["cloudsql"]) == 3
    assert len(REGISTRY["subnet"]) == 1


# ------------------------------------------------------------ 실시간 수집 (가짜 gcloud)

def fake_runner(fail: set[str] = frozenset()):
    services = [read("cafe-core", "service.json"), read("gemini-chat", "service.json")]
    policies = {"cafe-core": read("cafe-core", "iam-policy.json"),
                "gemini-chat": read("gemini-chat", "iam-policy.json")}
    calls = []

    def run(args):
        calls.append(args)
        key = " ".join(args[:3])
        if any(key.startswith(f) for f in fail):
            raise RuntimeError("API not enabled")
        if args[:3] == ["run", "services", "list"]:
            return services
        if args[:3] == ["run", "services", "get-iam-policy"]:
            return policies[args[3]]
        if args[:3] == ["sql", "instances", "list"]:
            return [read("cloudsql", "tumbler-db-before.json")]
        if args[:4] == ["compute", "networks", "subnets", "list"]:
            return [read("subnets", "default-us-south1.json")]
        raise AssertionError(f"예상치 못한 호출: {args}")

    run.calls = calls
    return run


def test_collect_builds_all_kinds_and_only_reads():
    runner = fake_runner()
    got = collect("sample-project-01", runner)
    assert sorted(s.KIND for s in got.snapshots) == ["cloudrun", "cloudrun", "cloudsql", "subnet"]
    assert got.warnings == []
    # 읽기 전용: list / get-iam-policy 만 호출해야 한다
    assert all(a[2] in ("list", "get-iam-policy") or a[3] == "list" for a in runner.calls)

    findings = evaluate_all(got.snapshots, Context(public_services={"cafe-core", "gemini-chat"}))
    assert len(findings) == 5 * 2 + 3 + 1
    total, _ = score(findings)
    assert total is not None and 0 < total < 100   # SQL 위반이 있으니 만점은 아님


def test_collect_continues_when_one_area_fails():
    got = collect("p", fake_runner(fail={"sql instances"}))
    assert "Cloud SQL 조회 실패" in got.warnings[0]
    assert {s.KIND for s in got.snapshots} == {"cloudrun", "subnet"}
