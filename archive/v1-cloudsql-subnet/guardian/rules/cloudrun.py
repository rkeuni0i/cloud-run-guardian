"""Cloud Run 규칙 5개 (기획안 2.1절 점검 항목 기준). 괄호 안은 점수 영역.

모든 규칙은 '사실 판단'만 한다: 같은 입력이면 항상 같은 결과.
설명을 다듬거나 우선순위를 정하는 일은 나중에 LLM 계층이 맡는다.
"""
from __future__ import annotations

from ..models import Context, Finding, ServiceSnapshot, Severity
from ..secrets import SENSITIVE_NAME, match_value
from . import rule

PUBLIC_MEMBERS = {"allUsers", "allAuthenticatedUsers"}
DEFAULT_SA_SUFFIX = "-compute@developer.gserviceaccount.com"


def _res(s: ServiceSnapshot) -> str:
    return f"{s.name} ({s.revision})" if s.revision else s.name


@rule("cloudrun", "IAM")
def iam_01_public_invoker(s: ServiceSnapshot, ctx: Context) -> Finding:
    public = sorted(PUBLIC_MEMBERS.intersection(s.invoker_members))
    declared = s.name in ctx.public_services
    passed = not public or declared
    if not public:
        evidence = "roles/run.invoker 에 공개 주체 없음"
    elif declared:
        evidence = f"{', '.join(public)} 공개 — 공개 서비스로 지정됨(의도된 공개)"
    else:
        evidence = f"roles/run.invoker 에 {', '.join(public)} 포함 — 인터넷 누구나 호출 가능"
    return Finding(
        rule_id="IAM-01",
        title="비인증 공개 호출 허용",
        severity=Severity.HIGH,
        passed=passed,
        resource=_res(s),
        evidence=evidence,
        recommendation=(
            "" if passed else
            "의도된 공개 웹이면 공개 서비스로 지정하세요. 아니라면:\n"
            f"gcloud run services remove-iam-policy-binding {s.name} --region={s.region} "
            '--member="allUsers" --role="roles/run.invoker"'
        ),
    )


@rule("cloudrun", "IAM")
def iam_02_default_service_account(s: ServiceSnapshot, ctx: Context) -> Finding:
    sa = s.service_account
    is_default = sa is None or sa.endswith(DEFAULT_SA_SUFFIX)
    shown = sa or "(지정 안 함 → 기본 Compute 계정)"
    return Finding(
        rule_id="IAM-02",
        title="기본 Compute 서비스 계정 사용",
        severity=Severity.HIGH,
        passed=not is_default,
        resource=_res(s),
        evidence=f"실행 계정: {shown}",
        recommendation=(
            "" if not is_default else
            f"gcloud iam service-accounts create {s.name}-runtime\n"
            f"gcloud run deploy {s.name} --region={s.region} --image=<현재 digest> "
            f"--service-account={s.name}-runtime@<PROJECT>.iam.gserviceaccount.com --no-traffic --tag=sa-test"
        ),
    )


@rule("cloudrun", "DATA")
def data_01_plaintext_secret(s: ServiceSnapshot, ctx: Context) -> Finding:
    hits = []
    for e in s.env:
        if e.value is None or not e.value:
            continue
        kind = match_value(e.value)
        if kind:
            hits.append(f"{e.name}(값 형태: {kind})")
        elif SENSITIVE_NAME.search(e.name):
            hits.append(f"{e.name}(이름이 비밀 패턴)")
    return Finding(
        rule_id="DATA-01",
        title="환경변수에 평문 비밀",
        severity=Severity.CRITICAL,
        passed=not hits,
        resource=_res(s),
        evidence="평문 비밀 없음" if not hits else "의심 항목: " + ", ".join(hits),
        recommendation=(
            "" if not hits else
            "Secret Manager 에 저장한 뒤 버전을 고정해 참조하세요:\n"
            f"gcloud run deploy {s.name} --region={s.region} "
            "--remove-env-vars=<이름> --set-secrets=<이름>=<시크릿>:<버전>"
        ),
    )


@rule("cloudrun", "SUPPLY")
def sup_02_mutable_image_tag(s: ServiceSnapshot, ctx: Context) -> Finding:
    # 서비스 템플릿(다음 배포에 쓰일 값)을 본다. 리비전은 항상 digest 로 저장되므로 판단 근거가 못 된다.
    pinned = "@sha256:" in s.image
    return Finding(
        rule_id="SUP-02",
        title="이미지를 태그로 참조(불변 digest 아님)",
        severity=Severity.MEDIUM,
        passed=pinned,
        resource=s.name,
        evidence=f"서비스 템플릿 이미지: {s.image}",
        recommendation=(
            "" if pinned else
            "태그는 다른 이미지로 옮겨 붙을 수 있어 '다시 배포' 때 예고 없이 코드가 바뀔 수 있습니다.\n"
            f"gcloud run deploy {s.name} --region={s.region} --image=<이미지>@sha256:<digest>"
        ),
    )


@rule("cloudrun", "NETWORK")
def net_01_ingress_all(s: ServiceSnapshot, ctx: Context) -> Finding:
    declared = s.name in ctx.public_services
    passed = s.ingress != "all" or declared
    note = " (공개 서비스로 지정됨)" if s.ingress == "all" and declared else ""
    return Finding(
        rule_id="NET-01",
        title="인그레스가 인터넷 전체(all)",
        severity=Severity.MEDIUM,
        passed=passed,
        resource=_res(s),
        evidence=f"ingress: {s.ingress}{note}",
        recommendation=(
            "" if passed else
            "내부 전용이면 internal, 로드밸런서(Cloud Armor) 뒤라면 internal-and-cloud-load-balancing 으로:\n"
            f"gcloud run services update {s.name} --region={s.region} --ingress=internal"
        ),
    )
