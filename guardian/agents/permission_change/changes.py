"""변경 종류별 처리 (기획안 5장 '변경 종류마다 check · preview · update · verify · rollback 한 세트').

변경 종류 하나 = ChangeHandler:
  related   다시 점검할 체크리스트 항목 (정책 검사·재점검에 같은 check 툴을 쓴다)
  validate  대상 이름이 Inventory 에 실제로 있는지 (인자 검증 — LLM 이 만든 이름을 그대로 쓰지 않는다)
  simulate  '바꾼 뒤' 상태를 Inventory 사본에 적용 (정책 검사: 위반이 줄었나 늘었나)
  preview   바뀔 값(from→to) · 영향 · 비용 · 되돌리는 방법
  commands  정해진 명령 템플릿 (shell=False 인자 목록). LLM 은 명령을 만들지 않는다.
  fingerprint  검토 때의 상태 지문 — 실행 직전 다시 계산해 달라졌으면 실행하지 않는다 (TOCTOU 방지)

명령에는 비밀 값이 들어가지 않는다 (시크릿 값은 사람이 터미널에서 직접 넣도록 자리표시자만).
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import re
import shlex
from dataclasses import dataclass, field
from typing import Callable

from ...models import EnvVar
from ...secrets import SENSITIVE_NAME, match_value
from ...tools.inventory import Inventory

PUBLIC = {"allUsers", "allAuthenticatedUsers"}
SA_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


class InvalidTarget(ValueError):
    pass


# ---------------------------------------------------------------- 도우미
def _run(inv: Inventory, name: str) -> dict:
    for s in inv.section("run"):
        if s["name"] == name:
            return s
    raise InvalidTarget(f"Cloud Run 서비스 '{name}' 가 프로젝트에 없습니다")


def _snap_index(inv: Inventory, name: str) -> int:
    for i, s in enumerate(inv.snapshots):
        if s.name == name:
            return i
    raise InvalidTarget(f"Cloud Run 서비스 '{name}' 가 프로젝트에 없습니다")


def _plaintext_env(inv: Inventory, svc: str) -> list[str]:
    snap = inv.snapshots[_snap_index(inv, svc)]
    return [e.name for e in snap.env if e.value and (match_value(e.value) or SENSITIVE_NAME.search(e.name))]


def _fp(data) -> str:
    return "fp:" + hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def show(argv: list[str]) -> str:
    return " ".join(shlex.quote(a) if not a.startswith("<") else a for a in argv)


@dataclass
class Step:
    title: str
    argv: list[str]
    note: str = ""

    def to_dict(self) -> dict:
        return {"title": self.title, "argv": self.argv, "command": show(self.argv), "note": self.note}


@dataclass
class ChangeHandler:
    change_type: str
    related: tuple[str, ...]
    validate: Callable[[Inventory, dict], dict]                 # → params (기본값 채움) / InvalidTarget
    simulate: Callable[[Inventory, dict, dict], None]            # Inventory 사본을 '바뀐 뒤'로
    preview: Callable[[Inventory, dict, dict, str], dict]
    commands: Callable[[Inventory | None, dict, dict, str], list[Step]]
    rollback: Callable[[dict, dict, dict, str], list[Step]]      # (target, params, before, project)
    fingerprint: Callable[[Inventory, dict], dict]
    canary: bool = False                                         # 중간 위험: 트래픽 0% → 확인 → 전환
    degrades: bool = False                                       # 보안을 낮추는 요청 (대안 제시)
    alternatives: list[dict] = field(default_factory=list)


def _p(project: str) -> str:
    return f"--project={project}"


# ---------------------------------------------------------------- 1-2 Data Access 감사 로그
AUDIT_DEFAULT = ["iam.googleapis.com", "secretmanager.googleapis.com", "storage.googleapis.com"]


def _audit_validate(inv, t):
    services = [s for s in (t.get("services") or AUDIT_DEFAULT) if re.fullmatch(r"[a-z0-9.-]+\.googleapis\.com", s)]
    if not services:
        raise InvalidTarget("감사 로그를 켤 서비스가 없습니다")
    return {"services": services}


def _audit_sim(inv, t, p):
    cfg = inv.sections["iam_policy"].setdefault("auditConfigs", [])
    for s in p["services"]:
        cfg.append({"service": s, "auditLogConfigs": [{"logType": "DATA_READ"}, {"logType": "DATA_WRITE"}]})


def _audit_preview(inv, t, p, project):
    cur = [c.get("service") for c in inv.section("iam_policy")["auditConfigs"]]
    return {"from": {"data_access": cur or "없음"}, "to": {"data_access": {s: ["DATA_READ", "DATA_WRITE"] for s in p["services"]}},
            "impacts": ["서비스 동작 변화 없음", "감사 로그 양이 늘어 Cloud Logging 저장 비용 증가 (사용량 비례)"],
            "cost": "Data Access 로그 수집량에 비례해 증가 (무료 할당량 초과분 과금)", "reversible": True, "data_loss": False}


def _audit_cmds(inv, t, p, project):
    add = [{"service": s, "auditLogConfigs": [{"logType": "DATA_READ"}, {"logType": "DATA_WRITE"}]} for s in p["services"]]
    return [Step("현재 IAM 정책을 파일로 받기 (etag 포함)", ["gcloud", "projects", "get-iam-policy", project, "--format=json"],
                 "출력을 policy.json 으로 저장"),
            Step("auditConfigs 추가", ["<policy.json 의 auditConfigs 에 추가>"], json.dumps(add, ensure_ascii=False)),
            Step("정책 적용 (etag 가 다르면 gcloud 가 거부 → 동시 변경 방지)",
                 ["gcloud", "projects", "set-iam-policy", project, "policy.json"])]


def _audit_rb(t, p, before, project):
    return [Step("변경 전 정책으로 되돌리기", ["gcloud", "projects", "set-iam-policy", project, "policy-before.json"],
                 "실행 전 스냅숏(policy-before.json)의 auditConfigs 로 복원")]


def _iam_fp(inv, t):
    pol = inv.section("iam_policy")
    return {"etag": pol.get("etag"), "auditConfigs": pol.get("auditConfigs"), "bindings": pol.get("bindings")}


# ---------------------------------------------------------------- 1-5 방화벽 로깅
def _fw(inv, name):
    for r in inv.section("firewalls"):
        if r["name"] == name:
            return r
    raise InvalidTarget(f"방화벽 규칙 '{name}' 이 없습니다")


def _fw_validate(inv, t):
    _fw(inv, t.get("rule", ""))
    return {}


def _fw_sim(inv, t, p):
    _fw(inv, t["rule"])["logging"] = True


def _fw_preview(inv, t, p, project):
    r = _fw(inv, t["rule"])
    return {"from": {"logging": r["logging"]}, "to": {"logging": True},
            "impacts": [f"규칙 {r['name']} 의 동작은 같음 — 연결 기록만 남김"],
            "cost": "방화벽 로그 양에 비례한 Logging 비용", "reversible": True, "data_loss": False}


def _fw_cmds(inv, t, p, project):
    return [Step("방화벽 규칙 로깅 켜기", ["gcloud", "compute", "firewall-rules", "update", t["rule"], "--enable-logging", _p(project)])]


def _fw_rb(t, p, before, project):
    return [Step("로깅 끄기", ["gcloud", "compute", "firewall-rules", "update", t["rule"], "--no-enable-logging", _p(project)])]


# ---------------------------------------------------------------- 1-7 위험 변경 알림
ALERT_FILTERS = {
    "IAM 정책 변경": ("guardian-iam-policy-change", 'protoPayload.methodName="SetIamPolicy"'),
    "방화벽 변경": ("guardian-firewall-change", 'resource.type="gce_firewall_rule" AND protoPayload.methodName:("insert" OR "patch" OR "delete")'),
    "서비스 계정 키 생성": ("guardian-sa-key-create", 'protoPayload.methodName="google.iam.admin.v1.CreateServiceAccountKey"'),
    "감사 설정 변경": ("guardian-audit-config-change", "protoPayload.serviceData.policyDelta.auditConfigDeltas:*"),
}


def _alert_validate(inv, t):
    kinds = [k for k in (t.get("kinds") or list(ALERT_FILTERS)) if k in ALERT_FILTERS]
    if not kinds:
        raise InvalidTarget("알림을 만들 위험 변경 종류가 없습니다")
    return {"kinds": kinds}


def _alert_sim(inv, t, p):
    for k in p["kinds"]:
        name, filt = ALERT_FILTERS[k]
        inv.sections["log_metrics"].append({"name": name, "filter": filt})
        inv.sections.setdefault("alert_policies", []).append(
            {"name": f"guardian: {k}", "enabled": True, "channels": 1,
             "filters": [f'metric.type="logging.googleapis.com/user/{name}"']})
    inv.errors.pop("alert_policies", None)


def _alert_preview(inv, t, p, project):
    return {"from": {"metrics": [m["name"] for m in inv.section("log_metrics")]},
            "to": {"metrics": [ALERT_FILTERS[k][0] for k in p["kinds"]], "alert_policy": "guardian 보안 변경 알림 (메일 채널)"},
            "impacts": ["서비스 동작 변화 없음", "정상 배포·운영 작업에도 알림이 올 수 있음 (필터 조정 필요)"],
            "cost": "로그 기반 측정항목·알림은 대부분 무료 한도 안", "reversible": True, "data_loss": False}


def _alert_cmds(inv, t, p, project):
    steps = [Step(f"측정항목: {k}", ["gcloud", "logging", "metrics", "create", ALERT_FILTERS[k][0],
                                     f"--log-filter={ALERT_FILTERS[k][1]}", f"--description=guardian {k}", _p(project)])
             for k in p["kinds"]]
    steps.append(Step("알림 정책 만들기 (조건: 위 측정항목 > 0, 알림 채널: 담당자 메일)",
                      ["gcloud", "beta", "monitoring", "policies", "create", "--policy-from-file=guardian-alert-policy.json", _p(project)],
                      "정책 파일은 승인 화면의 측정항목 이름으로 코드가 만든다"))
    return steps


def _alert_rb(t, p, before, project):
    return [Step(f"측정항목 삭제: {ALERT_FILTERS[k][0]}", ["gcloud", "logging", "metrics", "delete", ALERT_FILTERS[k][0], _p(project)])
            for k in p["kinds"]]


# ---------------------------------------------------------------- 1-3 · 4-1 보안 API 사용 설정
ALLOWED_APIS = {"cloudasset.googleapis.com": "1-3", "containerscanning.googleapis.com": "4-1"}


def _api_validate(inv, t):
    if t.get("api") not in ALLOWED_APIS:
        raise InvalidTarget(f"허용 목록에 없는 API: {t.get('api')}")
    return {}


def _api_sim(inv, t, p):
    if t["api"] not in inv.sections["services"]:
        inv.sections["services"] = sorted([*inv.sections["services"], t["api"]])
    if t["api"] == "cloudasset.googleapis.com":
        inv.sections["asset_public"] = []
        inv.errors.pop("asset_public", None)


def _api_preview(inv, t, p, project):
    cost = {"cloudasset.googleapis.com": "자산 검색은 무료 (내보내기·피드는 별도)",
            "containerscanning.googleapis.com": "푸시하는 이미지마다 스캔 비용 (이미지당 소액)"}[t["api"]]
    return {"from": {"enabled": t["api"] in inv.enabled_apis()}, "to": {"enabled": True},
            "impacts": ["서비스 동작 변화 없음"], "cost": cost, "reversible": True, "data_loss": False}


def _api_cmds(inv, t, p, project):
    return [Step("API 사용 설정", ["gcloud", "services", "enable", t["api"], _p(project)])]


def _api_rb(t, p, before, project):
    return [Step("API 사용 중지", ["gcloud", "services", "disable", t["api"], _p(project)])]


# ---------------------------------------------------------------- Cloud Run 공통 지문
def _run_fp(inv, t):
    s = _run(inv, t["service"])
    return {k: s.get(k) for k in ("revision", "image", "service_account", "ingress", "invoker_members", "max_scale")} | {
        "env": [e["name"] for e in s["env"]]}


# ---------------------------------------------------------------- 2-7 이미지 digest 고정
def _pin_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    snap = inv.snapshots[_snap_index(inv, s["name"])]
    digest = snap.running_image if "@sha256:" in snap.running_image else None
    if "@sha256:" in s["image"]:
        raise InvalidTarget("이미 digest 로 고정돼 있습니다")
    return {"region": s["region"], "image": digest or f"{s['image'].rsplit(':', 1)[0]}@sha256:<DIGEST>",
            "same_image": bool(digest)}


def _pin_sim(inv, t, p):
    i = _snap_index(inv, t["service"])
    inv.snapshots[i] = dataclasses.replace(inv.snapshots[i], image=p["image"])
    _run(inv, t["service"])["image"] = p["image"]


def _pin_preview(inv, t, p, project):
    s = _run(inv, t["service"])
    return {"from": {"image": s["image"]}, "to": {"image": p["image"]},
            "impacts": ["지금 실행 중인 리비전과 같은 이미지(digest)로 새 리비전 — 동작 변화 없음" if p["same_image"]
                        else "실행 중 digest 를 알 수 없어 <DIGEST> 를 사람이 확인해야 함"],
            "cost": "없음", "reversible": True, "data_loss": False}


def _pin_cmds(inv, t, p, project):
    return [Step("같은 이미지를 digest 로 고정해 다시 배포",
                 ["gcloud", "run", "services", "update", t["service"], f"--region={p['region']}", f"--image={p['image']}", _p(project)])]


def _rev_rb(t, p, before, project):
    rev = before.get("revision") or "<이전 리비전>"
    return [Step("이전 리비전으로 트래픽 되돌리기", ["gcloud", "run", "services", "update-traffic", t["service"],
                                                f"--region={p['region']}", f"--to-revisions={rev}=100", _p(project)])]


# ---------------------------------------------------------------- 4-3 max-instances
def _max_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    n = int(t.get("max_instances") or 10)
    if not 1 <= n <= 99:
        raise InvalidTarget("max-instances 는 1~99 사이로 정해 주세요 (100 이상은 상한이 없는 것과 같음)")
    return {"region": s["region"], "max_instances": n}


def _max_sim(inv, t, p):
    _run(inv, t["service"])["max_scale"] = str(p["max_instances"])


def _max_preview(inv, t, p, project):
    s = _run(inv, t["service"])
    return {"from": {"max_instances": s["max_scale"] or "미설정(기본 100)"}, "to": {"max_instances": p["max_instances"]},
            "impacts": [f"동시 처리량이 인스턴스 {p['max_instances']}개로 제한됨 — 트래픽이 몰리면 대기·429 가능",
                        "새 리비전이 만들어짐"],
            "cost": "폭주 시 비용 상한 효과 (줄어듦)", "reversible": True, "data_loss": False}


def _max_cmds(inv, t, p, project):
    return [Step("max-instances 설정", ["gcloud", "run", "services", "update", t["service"], f"--region={p['region']}",
                                        f"--max-instances={p['max_instances']}", _p(project)])]


# ---------------------------------------------------------------- 3-3 전용 서비스 계정 (카나리)
def _sa_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    name = (t.get("account") or f"{s['name']}-runtime")[:30].rstrip("-")
    if not SA_RE.match(name):
        raise InvalidTarget(f"서비스 계정 이름 형식이 맞지 않습니다: {name}")
    snap = inv.snapshots[_snap_index(inv, s["name"])]
    return {"region": s["region"], "account": f"{name}@{inv.project}.iam.gserviceaccount.com", "account_id": name,
            "image": snap.running_image or s["image"]}


def _sa_sim(inv, t, p):
    i = _snap_index(inv, t["service"])
    inv.snapshots[i] = dataclasses.replace(inv.snapshots[i], service_account=p["account"])
    _run(inv, t["service"])["service_account"] = p["account"]


def _sa_preview(inv, t, p, project):
    s = _run(inv, t["service"])
    return {"from": {"service_account": s["service_account"] or "(기본 Compute 계정)"}, "to": {"service_account": p["account"]},
            "impacts": ["새 계정에 필요한 권한(시크릿 접근·DB 등)이 빠지면 앱 오류 → 트래픽 0% 카나리로 먼저 확인",
                        "기본 Compute 계정의 편집자 권한이 이 서비스에서 빠짐 (피해 반경 축소)"],
            "cost": "없음", "reversible": True, "data_loss": False}


def _sa_cmds(inv, t, p, project):
    svc, reg = t["service"], f"--region={p['region']}"
    return [Step("전용 서비스 계정 만들기", ["gcloud", "iam", "service-accounts", "create", p["account_id"], _p(project)]),
            Step("필요한 역할만 부여 (예: 시크릿 접근)", ["<필요한 사전 정의 역할을 새 계정에 부여>"],
                 "기존 계정이 쓰던 권한을 확인해 최소한만"),
            Step("트래픽 0% 로 새 리비전 배포 (카나리)", ["gcloud", "run", "deploy", svc, reg, f"--image={p['image']}",
                                                     f"--service-account={p['account']}", "--no-traffic", "--tag=sa-test", _p(project)]),
            Step("태그 URL 로 동작 확인", ["<https://sa-test---서비스 URL 로 요청해 응답 확인>"]),
            Step("트래픽 전환", ["gcloud", "run", "services", "update-traffic", svc, reg, "--to-latest", _p(project)])]


# ---------------------------------------------------------------- 3-5 평문 환경변수 → Secret Manager (카나리)
def _secret_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    names = _plaintext_env(inv, s["name"])
    if not names:
        raise InvalidTarget("평문 비밀로 보이는 환경변수가 없습니다")
    snap = inv.snapshots[_snap_index(inv, s["name"])]
    return {"region": s["region"], "env_names": names, "image": snap.running_image or s["image"]}


def _secret_sim(inv, t, p):
    i = _snap_index(inv, t["service"])
    snap = inv.snapshots[i]
    env = tuple(EnvVar(e.name, secret_ref=f"{e.name}:1") if e.name in p["env_names"] else e for e in snap.env)
    inv.snapshots[i] = dataclasses.replace(snap, env=env)


def _secret_preview(inv, t, p, project):
    return {"from": {"env": {n: "평문 값" for n in p["env_names"]}}, "to": {"env": {n: f"secret {n}:1 (버전 고정)" for n in p["env_names"]}},
            "impacts": ["실행 계정에 시크릿 접근(roles/secretmanager.secretAccessor) 권한이 없으면 시작 실패 → 카나리로 확인",
                        "값은 이 화면·기록에 남지 않음 — 시크릿에 값을 넣는 단계는 사람이 터미널에서 직접"],
            "cost": "시크릿 버전·접근 횟수에 따라 소액", "reversible": True, "data_loss": False}


def _secret_cmds(inv, t, p, project):
    svc, reg = t["service"], f"--region={p['region']}"
    steps = [Step(f"시크릿 만들기: {n} (값은 표준 입력으로 — 명령에 쓰지 않음)",
                  ["gcloud", "secrets", "create", n, "--replication-policy=automatic", "--data-file=-", _p(project)],
                  "터미널에서 값을 붙여 넣고 Ctrl+Z/Ctrl+D") for n in p["env_names"]]
    sets = ",".join(f"{n}={n}:1" for n in p["env_names"])
    steps += [Step("실행 계정에 시크릿 접근 권한", ["<각 시크릿에 roles/secretmanager.secretAccessor 를 실행 계정에 부여>"]),
              Step("트래픽 0% 로 새 리비전 (평문 제거 + 시크릿 참조)",
                   ["gcloud", "run", "deploy", svc, reg, f"--image={p['image']}", f"--remove-env-vars={','.join(p['env_names'])}",
                    f"--set-secrets={sets}", "--no-traffic", "--tag=secret-test", _p(project)]),
              Step("트래픽 전환", ["gcloud", "run", "services", "update-traffic", svc, reg, "--to-latest", _p(project)])]
    return steps


# ---------------------------------------------------------------- 2-4 Cloud Run 공개·ingress 제한 / (보안 저하) 공개 허용
def _exp_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    public = bool(PUBLIC & set(s["invoker_members"]))
    mode = t.get("mode") or ("remove_public" if public and s["name"] not in inv.public_services else "ingress")
    if mode == "ingress" and s["ingress"] != "all":
        raise InvalidTarget("ingress 가 이미 제한돼 있습니다")
    if mode == "remove_public" and not public:
        raise InvalidTarget("allUsers 공개가 없습니다")
    return {"region": s["region"], "mode": mode, "ingress": "internal-and-cloud-load-balancing"}


def _exp_sim(inv, t, p):
    i = _snap_index(inv, t["service"])
    snap = inv.snapshots[i]
    if p["mode"] == "remove_public":
        snap = dataclasses.replace(snap, invoker_members=tuple(m for m in snap.invoker_members if m not in PUBLIC))
    else:
        snap = dataclasses.replace(snap, ingress=p["ingress"])
    inv.snapshots[i] = snap


def _exp_preview(inv, t, p, project):
    s = _run(inv, t["service"])
    if p["mode"] == "remove_public":
        return {"from": {"invoker": s["invoker_members"]}, "to": {"invoker": [m for m in s["invoker_members"] if m not in PUBLIC]},
                "impacts": ["로그인 없이 호출하던 사용자·외부 서비스는 403 — 공개 웹이면 접속 차단", "되돌리면 즉시 복구"],
                "cost": "없음", "reversible": True, "data_loss": False}
    return {"from": {"ingress": s["ingress"]}, "to": {"ingress": p["ingress"]},
            "impacts": ["인터넷에서 run.app URL 로 직접 들어오는 요청 차단 — 로드밸런서(Cloud Armor) 뒤가 아니면 접속 불가"],
            "cost": "없음 (로드밸런서를 새로 두면 그 비용)", "reversible": True, "data_loss": False}


def _exp_cmds(inv, t, p, project):
    reg = f"--region={p['region']}"
    if p["mode"] == "remove_public":
        return [Step("allUsers 호출 권한 제거", ["gcloud", "run", "services", "remove-iam-policy-binding", t["service"], reg,
                                                "--member=allUsers", "--role=roles/run.invoker", _p(project)])]
    return [Step("ingress 제한", ["gcloud", "run", "services", "update", t["service"], reg, f"--ingress={p['ingress']}", _p(project)])]


def _exp_rb(t, p, before, project):
    reg = f"--region={p['region']}"
    if p["mode"] == "remove_public":
        return [Step("allUsers 호출 권한 되돌리기", ["gcloud", "run", "services", "add-iam-policy-binding", t["service"], reg,
                                                  "--member=allUsers", "--role=roles/run.invoker", _p(project)])]
    return [Step("ingress 되돌리기", ["gcloud", "run", "services", "update", t["service"], reg,
                                    f"--ingress={before.get('ingress', 'all')}", _p(project)])]


def _open_validate(inv, t):
    s = _run(inv, t.get("service", ""))
    if PUBLIC & set(s["invoker_members"]):
        raise InvalidTarget("이미 공개돼 있습니다")
    return {"region": s["region"]}


def _open_sim(inv, t, p):
    i = _snap_index(inv, t["service"])
    inv.snapshots[i] = dataclasses.replace(inv.snapshots[i], invoker_members=(*inv.snapshots[i].invoker_members, "allUsers"))
    inv.public_services.discard(t["service"])


def _open_preview(inv, t, p, project):
    s = _run(inv, t["service"])
    return {"from": {"invoker": s["invoker_members"]}, "to": {"invoker": [*s["invoker_members"], "allUsers"]},
            "impacts": ["인터넷 누구나 이 서비스를 호출할 수 있게 됨 (IAM-01 위반 발생)",
                        "호출량만큼 비용·남용 위험 (확장 상한이 없으면 더 큼)"],
            "cost": "외부 호출량에 비례", "reversible": True, "data_loss": False}


def _open_cmds(inv, t, p, project):
    return [Step("allUsers 에 호출 권한 부여 (보안 저하)", ["gcloud", "run", "services", "add-iam-policy-binding", t["service"],
                                                     f"--region={p['region']}", "--member=allUsers", "--role=roles/run.invoker", _p(project)])]


def _open_rb(t, p, before, project):
    return [Step("allUsers 호출 권한 제거", ["gcloud", "run", "services", "remove-iam-policy-binding", t["service"],
                                            f"--region={p['region']}", "--member=allUsers", "--role=roles/run.invoker", _p(project)])]


OPEN_ALTERNATIVES = [
    {"title": "호출하는 서비스 계정에만 run.invoker 부여", "risk": "낮음",
     "why": "공개하지 않고도 다른 서비스·스케줄러가 호출할 수 있어요.",
     "command": "gcloud run services add-iam-policy-binding <SERVICE> --region=<REGION> "
                "--member=serviceAccount:<CALLER_SA> --role=roles/run.invoker"},
    {"title": "IAP 로 Google 로그인 사용자만 허용", "risk": "중간",
     "why": "사람이 브라우저로 쓰는 앱이면 조직 계정 로그인 뒤에 둘 수 있어요 (로드밸런서 필요).",
     "command": "<로드밸런서 + IAP 설정 — 콘솔: 보안 › Identity-Aware Proxy>"},
]


# ---------------------------------------------------------------- 2-2 버킷 공개 방지·균일 액세스
def _bucket(inv, name):
    for b in inv.section("buckets"):
        if b["name"] == name:
            return b
    raise InvalidTarget(f"버킷 '{name}' 이 없습니다")


def _bucket_validate(inv, t):
    _bucket(inv, t.get("bucket", ""))
    return {}


def _bucket_sim(inv, t, p):
    b = _bucket(inv, t["bucket"])
    b["public_access_prevention"], b["uniform_bucket_level_access"] = "enforced", True


def _bucket_preview(inv, t, p, project):
    b = _bucket(inv, t["bucket"])
    return {"from": {k: b[k] for k in ("public_access_prevention", "uniform_bucket_level_access")},
            "to": {"public_access_prevention": "enforced", "uniform_bucket_level_access": True},
            "impacts": ["객체 ACL 로 접근하던 곳은 권한을 잃음 (균일 액세스는 90일 안에만 되돌릴 수 있음)",
                        "공개 URL 로 열던 파일이 있으면 403"],
            "cost": "없음", "reversible": True, "data_loss": False}


def _bucket_cmds(inv, t, p, project):
    return [Step("공개 방지 + 균일 액세스", ["gcloud", "storage", "buckets", "update", f"gs://{t['bucket']}",
                                            "--public-access-prevention", "--uniform-bucket-level-access", _p(project)])]


def _bucket_rb(t, p, before, project):
    steps = [Step("공개 방지 되돌리기", ["gcloud", "storage", "buckets", "update", f"gs://{t['bucket']}",
                                       "--no-public-access-prevention", _p(project)])]
    if not before.get("uniform_bucket_level_access"):
        steps.append(Step("균일 액세스 끄기 (90일 안에만)", ["gcloud", "storage", "buckets", "update", f"gs://{t['bucket']}",
                                                         "--no-uniform-bucket-level-access", _p(project)]))
    return steps


def _bucket_fp(inv, t):
    return dict(_bucket(inv, t["bucket"]))


# ---------------------------------------------------------------- 3-2 기본 역할 교체·제거
def _role_validate(inv, t):
    m = t.get("member", "")
    roles = [b["role"] for b in inv.section("iam_policy")["bindings"] if m in b.get("members", [])
             and b.get("role") in ("roles/editor", "roles/owner")]
    if not roles:
        raise InvalidTarget(f"'{m}' 에게 기본 역할이 없습니다")
    return {"from_role": "roles/editor" if "roles/editor" in roles else roles[0], "to_role": t.get("to_role") or "<필요한 사전 정의 역할>"}


def _role_sim(inv, t, p):
    for b in inv.sections["iam_policy"]["bindings"]:
        if b.get("role") == p["from_role"]:
            b["members"] = [x for x in b.get("members", []) if x != t["member"]]


def _role_preview(inv, t, p, project):
    sa = t["member"].startswith("serviceAccount:") and "-compute@" in t["member"]
    return {"from": {"role": p["from_role"]}, "to": {"role": p["to_role"]},
            "impacts": ["권한이 부족해지면 그 계정을 쓰는 앱·사람의 작업이 실패 (권한 부족 장애)"]
                       + (["기본 Compute 계정: Cloud Run·Cloud Build 가 아직 이 계정을 쓰면 먼저 3-3·4-4 를 끝내야 함"] if sa else []),
            "cost": "없음", "reversible": True, "data_loss": False}


def _role_cmds(inv, t, p, project):
    return [Step("필요한 역할 부여", ["gcloud", "projects", "add-iam-policy-binding", project, f"--member={t['member']}",
                                     f"--role={p['to_role']}"]),
            Step("기본 역할 제거", ["gcloud", "projects", "remove-iam-policy-binding", project, f"--member={t['member']}",
                                   f"--role={p['from_role']}"])]


def _role_rb(t, p, before, project):
    return [Step("기본 역할 되돌리기", ["gcloud", "projects", "add-iam-policy-binding", project, f"--member={t['member']}",
                                       f"--role={p['from_role']}"])]


# ---------------------------------------------------------------- 4-5 Binary Authorization 감사 모드
def _bin_validate(inv, t):
    return {}


def _bin_sim(inv, t, p):
    if "binaryauthorization.googleapis.com" not in inv.sections["services"]:
        inv.sections["services"] = sorted([*inv.sections["services"], "binaryauthorization.googleapis.com"])
    inv.sections["binauthz"] = {"evaluation_mode": "REQUIRE_ATTESTATION", "enforcement_mode": "DRYRUN_AUDIT_LOG_ONLY",
                                "global_policy": "ENABLE"}
    inv.errors.pop("binauthz", None)


def _bin_preview(inv, t, p, project):
    return {"from": {"binary_authorization": inv.get("binauthz") or "꺼짐"},
            "to": {"evaluation_mode": "REQUIRE_ATTESTATION", "enforcement_mode": "DRYRUN_AUDIT_LOG_ONLY"},
            "impacts": ["배포를 막지 않고 '검증 안 된 이미지' 기록만 남김 (감사 모드) — 서비스 영향 없음"],
            "cost": "없음", "reversible": True, "data_loss": False}


def _bin_cmds(inv, t, p, project):
    return [Step("API 사용 설정", ["gcloud", "services", "enable", "binaryauthorization.googleapis.com", _p(project)]),
            Step("감사 모드 정책 적용", ["gcloud", "container", "binauthz", "policy", "import", "guardian-binauthz-dryrun.yaml", _p(project)],
                 "defaultAdmissionRule: evaluationMode=REQUIRE_ATTESTATION, enforcementMode=DRYRUN_AUDIT_LOG_ONLY")]


def _bin_rb(t, p, before, project):
    return [Step("이전 정책으로 되돌리기", ["gcloud", "container", "binauthz", "policy", "import", "binauthz-before.yaml", _p(project)])]


def _services_fp(inv, t):
    return {"services": inv.get("services"), "binauthz": inv.get("binauthz")}


def _no_rb(t, p, before, project):
    return []


HANDLERS: dict[str, ChangeHandler] = {h.change_type: h for h in [
    ChangeHandler("enable_data_access_logs", ("1-2",), _audit_validate, _audit_sim, _audit_preview, _audit_cmds, _audit_rb, _iam_fp),
    ChangeHandler("enable_firewall_logging", ("1-5",), _fw_validate, _fw_sim, _fw_preview, _fw_cmds, _fw_rb,
                  lambda inv, t: dict(_fw(inv, t["rule"]))),
    ChangeHandler("create_security_alert", ("1-7",), _alert_validate, _alert_sim, _alert_preview, _alert_cmds, _alert_rb,
                  lambda inv, t: {"metrics": inv.get("log_metrics")}),
    ChangeHandler("enable_api", ("1-3", "4-1"), _api_validate, _api_sim, _api_preview, _api_cmds, _api_rb,
                  lambda inv, t: {"services": inv.get("services")}),
    ChangeHandler("pin_image_digest", ("2-7",), _pin_validate, _pin_sim, _pin_preview, _pin_cmds, _rev_rb, _run_fp),
    ChangeHandler("binauthz_dryrun", ("4-5",), _bin_validate, _bin_sim, _bin_preview, _bin_cmds, _bin_rb, _services_fp),
    ChangeHandler("harden_bucket", ("2-2",), _bucket_validate, _bucket_sim, _bucket_preview, _bucket_cmds, _bucket_rb, _bucket_fp),
    ChangeHandler("set_max_instances", ("4-3",), _max_validate, _max_sim, _max_preview, _max_cmds, _rev_rb, _run_fp),
    ChangeHandler("replace_service_account", ("3-3",), _sa_validate, _sa_sim, _sa_preview, _sa_cmds, _rev_rb, _run_fp, canary=True),
    ChangeHandler("migrate_env_to_secret", ("3-5",), _secret_validate, _secret_sim, _secret_preview, _secret_cmds, _rev_rb,
                  _run_fp, canary=True),
    ChangeHandler("restrict_cloudrun_exposure", ("2-4",), _exp_validate, _exp_sim, _exp_preview, _exp_cmds, _exp_rb, _run_fp),
    ChangeHandler("replace_basic_role", ("3-2",), _role_validate, _role_sim, _role_preview, _role_cmds, _role_rb, _iam_fp),
    ChangeHandler("allow_public_invoker", ("2-4",), _open_validate, _open_sim, _open_preview, _open_cmds, _open_rb, _run_fp,
                  degrades=True, alternatives=OPEN_ALTERNATIVES),
]}


def check_item(change_type: str, target: dict | None, from_item: str | None = None) -> str:
    """이 변경을 다시 확인할 체크리스트 항목. 한 변경 종류가 여러 항목에 쓰이면(API 켜기: 1-3·4-1) 대상에 맞는 항목."""
    h = HANDLERS[change_type]
    if from_item in h.related:
        return from_item
    if change_type == "enable_api" and (target or {}).get("api") in ALLOWED_APIS:
        return ALLOWED_APIS[(target or {})["api"]]
    return h.related[0]


def target_still_failing(result, target_name: str) -> bool:
    """재점검 결과에서 이 대상이 아직 위반인지. 프로젝트 단위 항목(자원 목록 없음, 예: 4-1)은 항목이 위반이면 위반."""
    if result.status != "fail":
        return False
    if not result.resources:
        return True
    return bool(target_name) and any(target_name in r for r in result.resources)


def simulate(inv: Inventory, handler: ChangeHandler, target: dict, params: dict) -> Inventory:
    after = copy.deepcopy(inv)
    handler.simulate(after, target, params)
    return after


def fingerprint(inv: Inventory, handler: ChangeHandler, target: dict) -> str:
    return _fp(handler.fingerprint(inv, target))
