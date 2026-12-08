"""Google Cloud 읽기 전용 REST 실행기 — gcloud 프로그램 대신 같은 Google API 를 HTTPS 로 직접 부른다.

왜: gcloud 는 조회 1번마다 파이썬 프로그램을 새로 띄워 약 3초(CPU)가 든다. 점검 1번에 40번 넘게 부르면
    PC 의 CPU 를 다 쓰고 수십 초가 걸린다. REST 는 한 프로세스 안에서 연결을 재사용해 요청만 보낸다.
바뀌지 않는 것: 부르는 API · 권한(같은 토큰) · 요금(API 호출 기준) · 결과 모양(gcloud --format=json 과 같게 맞춤).

안전장치
- 실행기 모양은 그대로: args(gcloud 인자 목록) → JSON. 그래서 read_only() 허용 목록이 앞단에서 그대로 걸러 준다.
- 여기서 다시: 아래 표에 있는 조회만 · *.googleapis.com 만 · GET 만 (예외: 이름만 POST 인 조회 getIamPolicy·getEffectiveOrgPolicy).
- 리전·서비스 같은 값은 형식 검사 후 URL 에 넣는다 (호스트 이름 조작 방지).
- 토큰은 메모리에서 헤더로만 쓴다 (파일·명령줄·로그에 남기지 않음).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable
from urllib.parse import quote, urlparse

from .tools.base import ReadOnlyViolation

TIMEOUT = 60
MAX_PAGES = 50
READ_POST_SUFFIXES = (":getIamPolicy", ":getEffectiveOrgPolicy")    # 이름은 POST 지만 읽기만 하는 조회
REGION_RE = re.compile(r"^[a-z]+(?:-[a-z]+)*\d+$")
NAME_RE = re.compile(r"^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$")
PROJECT_RE = re.compile(r"^[a-z][-a-z0-9]{4,28}[a-z0-9]$")
EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$", re.I)
SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")

Http = Callable[..., tuple[int, Any]]          # (method, url, params, json, headers) → (상태 코드, JSON 또는 텍스트)
Token = Callable[..., str]                     # token(refresh=False) → 접근 토큰

_client = None
_client_lock = threading.Lock()


def _httpx_send(method: str, url: str, params: dict | None, json: dict | None, headers: dict) -> tuple[int, Any]:
    global _client
    import httpx
    with _client_lock:
        if _client is None:      # 연결 재사용 (여러 스레드가 같이 쓴다 — httpx.Client 는 스레드 안전)
            _client = httpx.Client(timeout=TIMEOUT, limits=httpx.Limits(max_connections=32, max_keepalive_connections=16))
    try:
        r = _client.request(method, url, params=params, json=json, headers=headers)
    except httpx.TimeoutException:
        raise RuntimeError(f"Google API 응답이 {TIMEOUT}초 안에 오지 않았어요: {urlparse(url).hostname}") from None
    except httpx.HTTPError as e:
        raise RuntimeError(f"Google API 연결 실패: {type(e).__name__}") from None
    try:
        body = r.json() if r.content else {}
    except ValueError:
        body = r.text[:300]
    return r.status_code, body


def _error_text(status: int, body: Any) -> str:
    """Google API 오류 → 기존 분류(classify_error)가 알아보는 문장 (권한 없음·API 꺼짐·로그인·범위 부족)."""
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        return f"HTTP {status}: {str(body)[:200]}"
    reasons = [d.get("reason") for d in err.get("details") or [] if isinstance(d, dict) and d.get("reason")]
    if status == 401:
        return "UNAUTHENTICATED: 로그인 정보가 만료됐어요 (gcloud auth login 또는 다시 로그인)"
    head = " ".join(dict.fromkeys([str(err.get("status") or status), *reasons]))
    return f"{head}: {str(err.get('message') or '')[:240]}"


class RestRunner:
    """gcloud 인자 목록을 받아 같은 조회를 REST 로 하고, gcloud --format=json 과 같은 모양으로 돌려준다."""

    def __init__(self, project: str, token: Token, http: Http | None = None):
        if not PROJECT_RE.match(project or ""):
            raise ValueError(f"프로젝트 ID 형식이 아니에요: {project!r}")
        self.project = project
        self._token = token
        self._http = http or _httpx_send
        self._quota = False            # 필요할 때만 'x-goog-user-project' (사용량을 이 프로젝트로 계산)
        self.calls = 0

    # ------------------------------------------------------------ HTTP
    def _request(self, method: str, url: str, params: dict | None = None, body: dict | None = None) -> Any:
        host = urlparse(url).hostname or ""
        if urlparse(url).scheme != "https" or not host.endswith(".googleapis.com"):
            raise ReadOnlyViolation(f"Google API 가 아닌 주소: {host}")
        if method != "GET" and not (method == "POST" and urlparse(url).path.endswith(READ_POST_SUFFIXES)):
            raise ReadOnlyViolation(f"읽기 전용 실행기는 {method} {urlparse(url).path} 를 보내지 않아요")
        refreshed, forced, first_error = False, False, None
        while True:
            use_quota = self._quota or forced           # 이 요청에 붙였는지는 요청마다 따로 (동시에 여러 요청이 나감)
            headers = {"Authorization": f"Bearer {self._token(refresh=refreshed)}", "Accept": "application/json"}
            if use_quota:
                headers["x-goog-user-project"] = self.project
            self.calls += 1
            status, data = self._http(method, url, params, body, headers)
            if status < 400:
                if forced:
                    self._quota = True                  # 이 실행기의 다음 요청부터는 처음부터 붙인다
                return data
            text = _error_text(status, data)
            if status == 401 and not refreshed:            # 토큰이 막 만료됐으면 한 번만 새로 받아 다시
                refreshed = True
                continue
            if not use_quota and ("SERVICE_DISABLED" in text or "quota project" in text) and self.project not in text:
                # 사용자 토큰은 사용량이 토큰을 만든 앱 쪽 프로젝트로 잡혀 'API 꺼짐'처럼 보일 수 있다 → 이 프로젝트로 다시
                forced, first_error = True, text
                continue
            if forced and "serviceusage.services.use" in text:
                raise RuntimeError(first_error)            # 사용량 프로젝트를 붙일 권한이 없으면 처음 오류 그대로
            raise RuntimeError(text)

    def _get(self, url: str, params: dict | None = None) -> Any:
        return self._request("GET", url, params)

    def _list(self, url: str, key: str, params: dict | None = None, token_param: str = "pageToken",  # noqa: S107 — 쿼리 매개변수 이름
              limit: int | None = None) -> list:
        out: list = []
        params = dict(params or {})
        for _ in range(MAX_PAGES):
            data = self._get(url, params) or {}
            out += data.get(key) or []
            nxt = data.get("nextPageToken")
            if not nxt or (limit and len(out) >= limit):
                break
            params[token_param] = nxt
        return out[:limit] if limit else out

    # ------------------------------------------------------------ 값 검사 (URL 에 들어가는 것)
    def _proj(self, value: str | None = None) -> str:
        p = value or self.project
        if not PROJECT_RE.match(p):
            raise ValueError(f"프로젝트 ID 형식이 아니에요: {p!r}")
        return p

    @staticmethod
    def _region(value: str | None) -> str:
        if not value or not REGION_RE.match(value):
            raise RuntimeError(f"리전 형식이 아니에요: {value!r} (예: asia-northeast3)")
        return value

    @staticmethod
    def _name(value: str) -> str:
        if not NAME_RE.match(value or ""):
            raise RuntimeError(f"이름 형식이 아니에요: {value!r}")
        return value

    @staticmethod
    def _seg(value: str) -> str:
        if not SAFE_SEGMENT_RE.match(value or ""):
            raise RuntimeError(f"허용되지 않는 값: {value!r}")
        return quote(value, safe="")

    # ------------------------------------------------------------ 진입점
    def __call__(self, args: list[str]) -> Any:
        words = [a for a in args if not a.startswith("-")]
        flags: dict[str, str] = {}
        for a in args:
            if a.startswith("--"):
                k, _, v = a[2:].partition("=")
                flags[k] = v
        for key in sorted(HANDLERS, key=len, reverse=True):
            if tuple(words[:len(key)]) == key:
                return HANDLERS[key](self, words[len(key):], flags)
        raise ReadOnlyViolation(f"REST 실행기에 없는 조회: gcloud {' '.join(words[:4])}")

    # ------------------------------------------------------------ 조회별 (gcloud 명령 → API)
    def projects_describe(self, pos, f):
        return self._get(f"https://cloudresourcemanager.googleapis.com/v1/projects/{self._proj(pos[0] if pos else None)}")

    def projects_iam(self, pos, f):
        return self._request("POST", f"https://cloudresourcemanager.googleapis.com/v1/projects/"
                                     f"{self._proj(pos[0] if pos else None)}:getIamPolicy",
                             body={"options": {"requestedPolicyVersion": 3}})

    def projects_list(self, pos, f):
        return self._list("https://cloudresourcemanager.googleapis.com/v1/projects", "projects",
                          {"filter": "lifecycleState:ACTIVE", "pageSize": 500})

    def services_list(self, pos, f):
        params = {"pageSize": 200, **({"filter": "state:ENABLED"} if "enabled" in f else {})}
        return self._list(f"https://serviceusage.googleapis.com/v1/projects/{self._proj()}/services", "services", params)

    def run_services_list(self, pos, f):
        # 전역 주소는 목록 조회에 한해 모든 리전을 한 번에 돌려준다 (gcloud 가 리전 없이 목록을 볼 때와 같은 결과)
        region = f.get("region")
        host = f"https://{self._region(region)}-run.googleapis.com" if region else "https://run.googleapis.com"
        return (self._get(f"{host}/apis/serving.knative.dev/v1/namespaces/{self._proj()}/services") or {}).get("items") or []

    def run_services_describe(self, pos, f):
        return self._get(f"https://{self._region(f.get('region'))}-run.googleapis.com/apis/serving.knative.dev/v1/"
                         f"namespaces/{self._proj()}/services/{self._name(pos[0])}")

    def run_services_iam(self, pos, f):
        return self._get(f"https://run.googleapis.com/v1/projects/{self._proj()}/locations/{self._region(f.get('region'))}"
                         f"/services/{self._name(pos[0])}:getIamPolicy")

    def run_revisions_list(self, pos, f):
        region = f.get("region")
        host = f"https://{self._region(region)}-run.googleapis.com" if region else "https://run.googleapis.com"
        return (self._get(f"{host}/apis/serving.knative.dev/v1/namespaces/{self._proj()}/revisions") or {}).get("items") or []

    def buckets_list(self, pos, f):
        return self._list("https://storage.googleapis.com/storage/v1/b", "items", {"project": self._proj(), "projection": "noAcl"})

    def _compute(self, path: str) -> str:
        return f"https://compute.googleapis.com/compute/v1/projects/{self._proj()}{path}"

    def firewalls_list(self, pos, f):
        return self._list(self._compute("/global/firewalls"), "items")

    def networks_list(self, pos, f):
        return self._list(self._compute("/global/networks"), "items")

    def instances_list(self, pos, f):
        out, params = [], {}
        for _ in range(MAX_PAGES):          # 모든 영역(zone)을 한 번에 — 결과는 영역별 묶음이라 펼친다
            data = self._get(self._compute("/aggregated/instances"), params) or {}
            for scoped in (data.get("items") or {}).values():
                out += scoped.get("instances") or []
            if not data.get("nextPageToken"):
                break
            params["pageToken"] = data["nextPageToken"]
        return out

    def project_info(self, pos, f):
        return self._get(self._compute(""))

    def sa_list(self, pos, f):
        return self._list(f"https://iam.googleapis.com/v1/projects/{self._proj()}/serviceAccounts", "accounts", {"pageSize": 100})

    def sa_keys_list(self, pos, f):
        email = f.get("iam-account", "")
        if not EMAIL_RE.match(email):
            raise RuntimeError(f"서비스 계정 이메일 형식이 아니에요: {email!r}")
        params = {"keyTypes": "USER_MANAGED"} if f.get("managed-by") == "user" else {}
        data = self._get(f"https://iam.googleapis.com/v1/projects/{self._proj()}/serviceAccounts/{quote(email, safe='@')}/keys", params)
        return (data or {}).get("keys") or []

    def secrets_list(self, pos, f):
        return self._list(f"https://secretmanager.googleapis.com/v1/projects/{self._proj()}/secrets", "secrets", {"pageSize": 250})

    def log_metrics_list(self, pos, f):
        return self._list(f"https://logging.googleapis.com/v2/projects/{self._proj()}/metrics", "metrics")

    def alert_policies_list(self, pos, f):
        return self._list(f"https://monitoring.googleapis.com/v3/projects/{self._proj()}/alertPolicies", "alertPolicies")

    def org_policy(self, pos, f):
        constraint = pos[0] if pos else ""
        if not re.match(r"^constraints/[A-Za-z0-9._]+$", constraint):
            raise RuntimeError(f"조직 정책 이름 형식이 아니에요: {constraint!r}")
        return self._request("POST", f"https://cloudresourcemanager.googleapis.com/v1/projects/{self._proj()}:getEffectiveOrgPolicy",
                             body={"constraint": constraint})

    def asset_iam_search(self, pos, f):
        scope = f.get("scope") or f"projects/{self.project}"
        if scope != f"projects/{self.project}":
            raise RuntimeError("자산 검색 범위는 이 프로젝트만 쓸 수 있어요")
        return self._list(f"https://cloudasset.googleapis.com/v1/{scope}:searchAllIamPolicies", "results",
                          {"query": f.get("query", ""), "pageSize": 500})

    def builds_list(self, pos, f):
        limit = int(f.get("limit") or 50)
        return self._list(f"https://cloudbuild.googleapis.com/v1/projects/{self._proj()}/builds", "builds",
                          {"pageSize": min(limit, 50)}, limit=limit)

    def eventarc_list(self, pos, f):
        loc = f.get("location") or "-"
        loc = "-" if loc == "-" else self._region(loc)
        return self._list(f"https://eventarc.googleapis.com/v1/projects/{self._proj()}/locations/{loc}/triggers", "triggers")

    def binauthz_policy(self, pos, f):
        return self._get(f"https://binaryauthorization.googleapis.com/v1/projects/{self._proj()}/policy")

    def billing_describe(self, pos, f):
        return self._get(f"https://cloudbilling.googleapis.com/v1/projects/{self._proj(pos[0] if pos else None)}/billingInfo")

    def budgets_list(self, pos, f):
        return self._list(f"https://billingbudgets.googleapis.com/v1/billingAccounts/{self._seg(f.get('billing-account', ''))}/budgets",
                          "budgets")

    def scc_service(self, pos, f):
        return self._get(f"https://securitycentermanagement.googleapis.com/v1/projects/{self._proj()}/locations/global/"
                         f"securityCenterServices/{self._seg(pos[0] if pos else '')}")

    def scc_findings(self, pos, f):
        parent = pos[0] if pos else f"projects/{self.project}"
        if parent != f"projects/{self.project}":
            raise RuntimeError("발견 항목은 이 프로젝트만 조회할 수 있어요")
        loc = f.get("location") or "global"
        loc = "global" if loc == "global" else self._region(loc)
        return self._list(f"https://securitycenter.googleapis.com/v2/{parent}/sources/-/locations/{loc}/findings",
                          "listFindingsResults", {"filter": f.get("filter", ""), "pageSize": 1000})

    def recommendations(self, pos, f):
        loc = f.get("location") or "global"
        loc = "global" if loc == "global" else self._region(loc)
        return self._list(f"https://recommender.googleapis.com/v1/projects/{self._proj()}/locations/{loc}/recommenders/"
                          f"{self._seg(f.get('recommender', ''))}/recommendations", "recommendations")


HANDLERS: dict[tuple[str, ...], Callable[[RestRunner, list[str], dict], Any]] = {
    ("projects", "describe"): RestRunner.projects_describe,
    ("projects", "get-iam-policy"): RestRunner.projects_iam,
    ("projects", "list"): RestRunner.projects_list,
    ("services", "list"): RestRunner.services_list,
    ("run", "services", "list"): RestRunner.run_services_list,
    ("run", "services", "describe"): RestRunner.run_services_describe,
    ("run", "services", "get-iam-policy"): RestRunner.run_services_iam,
    ("run", "revisions", "list"): RestRunner.run_revisions_list,
    ("storage", "buckets", "list"): RestRunner.buckets_list,
    ("compute", "firewall-rules", "list"): RestRunner.firewalls_list,
    ("compute", "networks", "list"): RestRunner.networks_list,
    ("compute", "instances", "list"): RestRunner.instances_list,
    ("compute", "project-info", "describe"): RestRunner.project_info,
    ("iam", "service-accounts", "list"): RestRunner.sa_list,
    ("iam", "service-accounts", "keys", "list"): RestRunner.sa_keys_list,
    ("secrets", "list"): RestRunner.secrets_list,
    ("logging", "metrics", "list"): RestRunner.log_metrics_list,
    ("beta", "monitoring", "policies", "list"): RestRunner.alert_policies_list,
    ("resource-manager", "org-policies", "describe"): RestRunner.org_policy,
    ("asset", "search-all-iam-policies"): RestRunner.asset_iam_search,
    ("builds", "list"): RestRunner.builds_list,
    ("eventarc", "triggers", "list"): RestRunner.eventarc_list,
    ("container", "binauthz", "policy", "export"): RestRunner.binauthz_policy,
    ("billing", "projects", "describe"): RestRunner.billing_describe,
    ("billing", "budgets", "list"): RestRunner.budgets_list,
    ("scc", "manage", "services", "describe"): RestRunner.scc_service,
    ("scc", "findings", "list"): RestRunner.scc_findings,
    ("recommender", "recommendations", "list"): RestRunner.recommendations,
}


# ---------------------------------------------------------------- 토큰
class GcloudToken:
    """로컬 모드: 이 PC 의 gcloud 로그인 계정 토큰을 한 번 받아 잠시 다시 쓴다 (gcloud 는 토큰 받을 때만 1번 실행)."""

    def __init__(self, exe: str | None = None, ttl: int = 45 * 60, run: Callable[..., Any] = subprocess.run):
        self.exe = exe or shutil.which("gcloud") or "gcloud"
        self.ttl = ttl
        self._run = run
        self._value: tuple[float, str] | None = None
        self._lock = threading.Lock()

    def __call__(self, refresh: bool = False) -> str:
        with self._lock:
            if not refresh and self._value and time.time() - self._value[0] < self.ttl:
                return self._value[1]
            env = {**os.environ, "CLOUDSDK_CORE_DISABLE_PROMPTS": "1"}
            try:
                out = self._run([self.exe, "auth", "print-access-token"], capture_output=True, text=True, encoding="utf-8",
                                env=env, stdin=subprocess.DEVNULL, timeout=60)
            except subprocess.TimeoutExpired:
                raise RuntimeError("gcloud 토큰을 60초 안에 받지 못했어요 (gcloud auth login 확인)") from None
            token = (out.stdout or "").strip()
            if out.returncode != 0 or not token:
                err = (out.stderr or "").strip().splitlines()
                raise RuntimeError(err[-1] if err else "gcloud 토큰을 받지 못했어요 (gcloud auth login)")
            self._value = (time.time(), token)
            return token


_local_token: GcloudToken | None = None


def local_rest_runner(project: str) -> RestRunner:
    """로컬 모드 기본 실행기 (이 PC 의 gcloud 로그인 계정 권한)."""
    global _local_token
    if _local_token is None:
        _local_token = GcloudToken()
    return RestRunner(project, _local_token)


class TokenRest:
    """로그인 모드: 사용자 접근 토큰(읽기 전용 범위)으로만 조회한다. 서버 주인의 gcloud 로그인은 쓰지 않는다."""

    def runner_for(self, token: str) -> Callable[[str], RestRunner]:
        def for_project(project: str) -> RestRunner:
            return RestRunner(project, lambda refresh=False: token)
        return for_project
