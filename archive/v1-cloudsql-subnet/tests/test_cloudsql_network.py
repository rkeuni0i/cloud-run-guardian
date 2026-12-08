"""SCC 실습에서 고친 Cloud SQL / 서브넷 항목을 규칙으로 검증한다.

- Cloud SQL: 인스턴스가 삭제되어 원본을 다시 받을 수 없으므로, 실습 중 기록한 값으로 재구성한
  fixture(tumbler-db-*.json, 파일 안 _reconstructed 에 출처) 와, 이해를 돕는 [가상] 사례를 쓴다.
- 서브넷: 실제 gcloud JSON (Flow Logs 켠 '수정 후'). '수정 전' 은 같은 JSON 에서 로그 설정만 되돌려 재구성.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from guardian.engine import evaluate
from guardian.snapshot import sql_from_json, subnet_from_json

FIX = Path(__file__).parent / "fixtures"


def read(*parts: str) -> dict:
    return json.loads(FIX.joinpath(*parts).read_text(encoding="utf-8"))


def judge(snapshot) -> dict:
    return {f.rule_id: f for f in evaluate(snapshot)}


# ------------------------------------------------------------ Cloud SQL

def test_sql_before_all_three_fail():
    """[재구성] SSL 변경 전 tumbler-db: SCC 가 지적한 3건이 모두 위반으로 나와야 한다."""
    r = judge(sql_from_json(read("cloudsql", "tumbler-db-before.json")))
    assert [r[k].passed for k in ("SQL-01", "SQL-02", "SQL-03")] == [False, False, False]
    assert r["SQL-02"].severity.value == "MEDIUM"          # 승인된 네트워크가 비어 있어 '열림'은 아님
    assert "자동 백업 꺼짐" in r["SQL-03"].evidence and "삭제 보호 꺼짐" in r["SQL-03"].evidence


def test_sql_after_ssl_fix_only_sql01_passes():
    """[재구성] SSL 만 고친 직후: SQL-01 통과, 공개 IP·백업은 여전히 위반 (실습에서 삭제로 해소)."""
    r = judge(sql_from_json(read("cloudsql", "tumbler-db-after-ssl.json")))
    assert r["SQL-01"].passed is True
    assert r["SQL-02"].passed is False and r["SQL-03"].passed is False


def test_sql_open_to_world_is_critical():
    """[가상] 누군가 승인된 네트워크에 0.0.0.0/0 을 넣으면 SQL-02 가 CRITICAL 로 올라간다."""
    inst = read("cloudsql", "tumbler-db-after-ssl.json")
    inst["settings"]["ipConfiguration"]["authorizedNetworks"] = [{"value": "0.0.0.0/0"}]
    r = judge(sql_from_json(inst))
    assert r["SQL-02"].passed is False and r["SQL-02"].severity.value == "CRITICAL"


def test_sql_hardened_instance_passes_all():
    """[가상] 비공개 IP + TLS 강제 + 백업 + 삭제 보호 → 모두 통과 (리포트 5장의 '정석 해결' 상태)."""
    inst = read("cloudsql", "tumbler-db-after-ssl.json")
    ip = inst["settings"]["ipConfiguration"]
    ip.update(ipv4Enabled=False, privateNetwork="projects/sample-project-01/global/networks/default")
    inst["settings"]["backupConfiguration"].update(enabled=True, pointInTimeRecoveryEnabled=True)
    inst["settings"]["deletionProtectionEnabled"] = True
    r = judge(sql_from_json(inst))
    assert all(f.passed for f in r.values())


def test_sql_legacy_require_ssl_flag():
    """sslMode 필드가 없는 예전 인스턴스는 requireSsl 플래그로 판단한다."""
    inst = read("cloudsql", "tumbler-db-before.json")
    del inst["settings"]["ipConfiguration"]["sslMode"]
    assert judge(sql_from_json(inst))["SQL-01"].passed is False
    inst["settings"]["ipConfiguration"]["requireSsl"] = True
    assert judge(sql_from_json(inst))["SQL-01"].passed is True


# ------------------------------------------------------------ 서브넷 Flow Logs

def test_subnet_after_real_passes():
    """실제: Flow Logs 를 켠 뒤의 us-south1 서브넷 (SCC 가 지적했던 6곳 중 하나)."""
    snap = subnet_from_json(read("subnets", "default-us-south1.json"))
    assert snap.region == "us-south1" and snap.network == "default"
    assert judge(snap)["NET-05"].passed is True


def test_subnet_before_reconstructed_fails():
    """[재구성] 켜기 전: 같은 JSON 에서 로그 설정만 제거 → 위반."""
    sub = copy.deepcopy(read("subnets", "default-us-south1.json"))
    sub.pop("logConfig", None)
    sub.pop("enableFlowLogs", None)
    assert judge(subnet_from_json(sub))["NET-05"].passed is False
    sub["enableFlowLogs"] = False
    assert judge(subnet_from_json(sub))["NET-05"].passed is False


def test_proxy_only_subnet_is_exempt():
    """[가상] 프록시 전용 서브넷은 VM 트래픽이 없어 Flow Logs 대상이 아니다 (오탐 방지)."""
    sub = copy.deepcopy(read("subnets", "default-us-south1.json"))
    sub.pop("logConfig", None)
    sub["enableFlowLogs"] = False
    sub["purpose"] = "REGIONAL_MANAGED_PROXY"
    assert judge(subnet_from_json(sub))["NET-05"].passed is True
