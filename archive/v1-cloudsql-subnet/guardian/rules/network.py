"""네트워크 규칙 — SCC 실습의 'VPC flow logs settings not recommended' 를 규칙으로 옮긴 것."""
from __future__ import annotations

from ..models import Context, Finding, Severity, SubnetSnapshot
from . import rule

# Flow Logs 대상이 아닌 특수 서브넷 (프록시 전용, PSC 등)
NON_VM_PURPOSES = {"REGIONAL_MANAGED_PROXY", "GLOBAL_MANAGED_PROXY", "PRIVATE_SERVICE_CONNECT", "INTERNAL_HTTPS_LOAD_BALANCER"}


@rule("subnet", "OPS")
def net_05_flow_logs(s: SubnetSnapshot, ctx: Context) -> Finding:
    exempt = s.purpose in NON_VM_PURPOSES
    passed = s.flow_logs or exempt
    if exempt:
        evidence = f"purpose={s.purpose} (Flow Logs 대상 아님)"
    elif s.flow_logs:
        evidence = f"Flow Logs 켜짐 (샘플링 {s.flow_sampling})"
    else:
        evidence = "Flow Logs 꺼짐 — 침해 시 네트워크 흐름을 추적할 수 없음"
    return Finding(
        rule_id="NET-05",
        title="VPC Flow Logs 꺼짐",
        severity=Severity.LOW,
        passed=passed,
        resource=f"{s.network}/{s.name} ({s.region})",
        evidence=evidence,
        recommendation=(
            "" if passed else
            f"gcloud compute networks subnets update {s.name} --region={s.region} --enable-flow-logs "
            "--logging-aggregation-interval=interval-5-sec --logging-flow-sampling=0.5 --logging-metadata=include-all"
        ),
    )
