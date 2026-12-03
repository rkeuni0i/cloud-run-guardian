"""Cloud SQL 규칙 3개 — SCC 실습(2026-11-30)에서 손으로 고친 항목을 규칙으로 옮긴 것.

SCC 대응: SQL-01 = SSL not enforced, SQL-02 = SQL public IP, SQL-03 = Auto backup disabled
"""
from __future__ import annotations

from ..models import Context, Finding, Severity, SqlInstanceSnapshot
from . import rule

WEAK_SSL_MODE = "ALLOW_UNENCRYPTED_AND_ENCRYPTED"
OPEN_CIDRS = {"0.0.0.0/0", "::/0"}


@rule("cloudsql", "DATA")
def sql_01_ssl_not_enforced(s: SqlInstanceSnapshot, ctx: Context) -> Finding:
    # sslMode 가 있으면 그것을 따르고, 없으면(예전 인스턴스) requireSsl 플래그를 본다
    if s.ssl_mode:
        enforced = s.ssl_mode != WEAK_SSL_MODE
        evidence = f"sslMode: {s.ssl_mode}"
    else:
        enforced = s.require_ssl
        evidence = f"sslMode 없음, requireSsl: {s.require_ssl}"
    return Finding(
        rule_id="SQL-01",
        title="DB 연결 암호화(TLS) 미강제",
        severity=Severity.HIGH,
        passed=enforced,
        resource=s.name,
        evidence=evidence,
        recommendation=(
            "" if enforced else
            f"gcloud sql instances patch {s.name} --ssl-mode=ENCRYPTED_ONLY"
        ),
    )


@rule("cloudsql", "NETWORK")
def sql_02_public_ip(s: SqlInstanceSnapshot, ctx: Context) -> Finding:
    open_nets = sorted(OPEN_CIDRS.intersection(s.authorized_networks))
    if not s.ipv4_enabled:
        passed, severity = True, Severity.MEDIUM
        evidence = "공개 IP 없음" + (f" (비공개 IP: {s.private_network})" if s.private_network else "")
    elif open_nets:
        passed, severity = False, Severity.CRITICAL
        evidence = f"공개 IP + 승인된 네트워크에 {', '.join(open_nets)} — DB 포트가 전 세계에 열림"
    else:
        passed, severity = False, Severity.MEDIUM
        nets = ", ".join(s.authorized_networks) or "없음"
        evidence = f"공개 IP 할당됨 (승인된 네트워크: {nets})"
    return Finding(
        rule_id="SQL-02",
        title="DB에 공개 IP 할당",
        severity=severity,
        passed=passed,
        resource=s.name,
        evidence=evidence,
        recommendation=(
            "" if passed else
            "Private Services Access 로 비공개 IP 를 붙이고, 앱 연결을 검증한 뒤 공개 IP 를 제거하세요:\n"
            f"gcloud sql instances patch {s.name} --network=<VPC>\n"
            f"gcloud sql instances patch {s.name} --no-assign-ip"
        ),
    )


@rule("cloudsql", "OPS")
def sql_03_backup_protection(s: SqlInstanceSnapshot, ctx: Context) -> Finding:
    missing = []
    if not s.backup_enabled:
        missing.append("자동 백업 꺼짐")
    if not s.deletion_protection:
        missing.append("삭제 보호 꺼짐")
    note = "" if s.pitr_enabled else " (참고: PITR 꺼짐)"
    return Finding(
        rule_id="SQL-03",
        title="백업·삭제 보호 미설정",
        severity=Severity.MEDIUM,
        passed=not missing,
        resource=s.name,
        evidence=("자동 백업과 삭제 보호 켜짐" if not missing else ", ".join(missing)) + note,
        recommendation=(
            "" if not missing else
            f"gcloud sql instances patch {s.name} --backup-start-time=05:00 "
            "--enable-point-in-time-recovery --deletion-protection --retain-backups-on-delete"
        ),
    )
