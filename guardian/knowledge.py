"""규칙별 '쉬운 설명' 지식 — SCC·서비스 계정 교체 실습 리포트에서 정리한 내용.

챗봇은 LLM 이 아니라 이 고정된 설명과 규칙 엔진 결과를 조합해 답한다 (지어내는 답 없음).
수정 명령은 '제안'일 뿐이며, 실행 전 영향 범위 확인을 항상 안내한다.
"""
from __future__ import annotations

from .models import Finding, ServiceSnapshot

KNOWLEDGE: dict[str, dict] = {
    "IAM-01": {
        "plain_title": "누구나 호출할 수 있게 공개됨",
        "what": "서비스 호출 권한(roles/run.invoker)에 allUsers가 들어 있어, 인터넷의 누구나 로그인 없이 이 서비스를 호출할 수 있습니다.",
        "analogy": "가게 문을 24시간 활짝 열어 둔 상태입니다. 손님을 받는 매장(공개 웹)이라면 정상이지만, 직원 전용 창고(내부 API)라면 위험합니다.",
        "risk": "내부용 API가 공개돼 있으면 자동화 해킹 봇이 바로 찾아내 공격합니다. 인증 없이 데이터 조회·변경이 가능해질 수 있습니다.",
        "when_ok": "일부러 공개한 웹사이트라면 정상입니다. 이 경우 '공개 서비스로 지정'하면 통과로 바뀝니다.",
        "steps": [
            "이 서비스가 일부러 공개한 웹인지, 내부에서만 쓰는 API인지 먼저 확인합니다.",
            "내부용이라면 최근 7일 요청 로그에서 로그인 없이 호출하는 정상 사용자·웹훅이 있는지 확인합니다.",
            "호출해야 하는 계정에만 roles/run.invoker를 준 뒤, allUsers를 제거합니다.",
        ],
        "impact": "allUsers를 지우는 순간, 로그인 없이 접속하던 사용자와 웹훅은 바로 403 오류를 받습니다.",
        "concepts": ["roles/run.invoker", "allUsers", "피해 반경"],
    },
    "IAM-02": {
        "plain_title": "앱이 프로젝트 '마스터키'를 들고 실행 중",
        "what": "서비스가 기본 Compute 서비스 계정으로 실행됩니다. 이 계정에는 보통 프로젝트 편집자(Editor) 권한이 붙어 있습니다.",
        "analogy": "아르바이트생에게 건물 마스터키를 준 상태입니다. 열쇠를 잃어버리는 순간 건물 전체가 위험해집니다.",
        "risk": "앱에 SSRF·RCE 같은 취약점이 하나만 있어도, 공격자가 메타데이터 서버에서 토큰을 얻어 프로젝트 전체를 바꿀 수 있습니다.",
        "when_ok": "",
        "steps": [
            "앱이 실제로 쓰는 Google Cloud API를 확인합니다 (소스 코드, 환경변수 이름, IAM '초과 권한' 분석).",
            "권한이 0개인 전용 서비스 계정을 만들고, 필요한 권한만 그 계정에 줍니다.",
            "같은 이미지(digest)로, 계정만 바꾼 새 리비전을 트래픽 0% + 테스트 태그로 배포합니다.",
            "테스트 URL과 운영 URL의 응답을 비교해 정상인지 확인합니다.",
            "트래픽을 새 리비전으로 전환하고, 이전 리비전은 롤백용으로 남겨 둡니다.",
        ],
        "impact": "권한이 모자라면 앱이 바로 오류를 냅니다. 그래서 반드시 트래픽 0% 테스트를 먼저 합니다.",
        "concepts": ["서비스 계정", "최소 권한 원칙", "카나리 배포"],
    },
    "DATA-01": {
        "plain_title": "API 키·비밀번호가 평문으로 노출됨",
        "what": "환경변수에 비밀 값(API 키, 비밀번호, 토큰)이 그대로 들어 있습니다.",
        "analogy": "모니터에 붙여 둔 포스트잇 비밀번호와 같습니다. 서비스 설정을 볼 수 있는 사람이면 누구나 읽을 수 있습니다. Secret Manager는 허락된 사람만 여는 금고입니다.",
        "risk": "서비스 설정 조회 권한만 있어도 키를 볼 수 있고, 설정 내보내기·로그·화면 캡처로 쉽게 새어 나갑니다.",
        "when_ok": "",
        "steps": [
            "Secret Manager에 같은 값의 시크릿이 이미 있는지 확인합니다 (없으면 새로 만듭니다).",
            "앱 전용 서비스 계정에 그 시크릿 하나에만 읽기 권한(secretAccessor)을 줍니다.",
            "환경변수를 평문 대신 시크릿 참조로 바꾸고, 버전을 고정합니다 (latest 대신 1, 2 …).",
            "트래픽 0%로 테스트한 뒤 전환합니다.",
            "이전 리비전에는 평문이 남아 있으니, 롤백이 필요 없어지면 지우고 키 자체도 교체합니다.",
        ],
        "impact": "키 값이 같으면 앱 동작은 그대로입니다. 단, 계정에 시크릿 읽기 권한이 없으면 배포가 실패합니다.",
        "concepts": ["Secret Manager", "리소스 수준 바인딩", "버전 고정"],
    },
    "SUP-02": {
        "plain_title": "이미지를 '바뀔 수 있는 이름표(태그)'로 지정",
        "what": "서비스 설정이 이미지를 태그(:latest, :날짜 등)로 가리키고 있습니다.",
        "analogy": "태그는 상품 진열대의 이름표라서 다른 상품으로 옮겨 붙일 수 있고, digest는 상품마다 고유한 바코드입니다.",
        "risk": "누군가 콘솔에서 '다시 배포'를 누르면 그 순간 태그가 가리키는 다른 이미지가 예고 없이 배포될 수 있습니다.",
        "when_ok": "",
        "steps": [
            "지금 실행 중인 리비전의 이미지 digest(@sha256:…)를 확인합니다.",
            "그 digest로 다시 배포해 서비스 설정을 고정합니다 (코드는 그대로입니다).",
        ],
        "impact": "같은 이미지를 digest로 다시 지정하는 것이라 동작 변화는 없습니다. 새 리비전이 하나 생깁니다.",
        "concepts": ["Digest", "태그", "공급망 보안"],
    },
    "NET-01": {
        "plain_title": "인터넷 어디서든 들어올 수 있는 입구",
        "what": "인그레스가 all이라 인터넷 어디서든 이 서비스로 요청이 들어올 수 있습니다.",
        "analogy": "건물의 모든 출입문이 거리와 바로 이어진 상태입니다. 정문(로드밸런서와 보안 검색대)으로만 들어오게 하면 더 안전합니다.",
        "risk": "WAF(Cloud Armor)를 거치지 않는 직접 접근이 가능해, 스캐닝과 대량 공격을 그대로 받습니다.",
        "when_ok": "공개 웹이거나, Gemini Enterprise처럼 외부 Google 서비스가 호출하는 구조라면 all이 필요할 수 있습니다.",
        "steps": [
            "누가 이 서비스를 호출하는지 확인합니다 (브라우저 사용자, 다른 서비스, 외부 연동).",
            "내부에서만 쓰면 internal, 로드밸런서와 Cloud Armor 뒤에 두면 internal-and-cloud-load-balancing으로 바꿉니다.",
        ],
        "impact": "바꾸는 즉시 외부에서 직접 들어오던 요청이 막힙니다. 외부 연동이 있으면 먼저 확인하세요.",
        "concepts": ["Ingress", "Cloud Armor", "로드밸런서"],
    },
}

CONCEPTS: dict[str, str] = {
    "roles/run.invoker": "Cloud Run 서비스를 '호출할 수 있는' 권한입니다.",
    "allUsers": "인터넷의 모든 사람(로그인 안 한 사람 포함)을 뜻하는 특별한 주체입니다.",
    "피해 반경": "하나가 뚫렸을 때 피해가 어디까지 퍼지는지를 말합니다.",
    "서비스 계정": "사람이 아닌 앱이 쓰는 Google Cloud 계정입니다. 앱의 신분증입니다.",
    "최소 권한 원칙": "일에 꼭 필요한 권한만 주는 원칙입니다.",
    "카나리 배포": "새 버전을 0%나 일부에만 먼저 노출해 확인한 뒤 전체로 넓히는 배포 방식입니다.",
    "Secret Manager": "API 키와 비밀번호를 암호화해 보관하는 Google Cloud 금고 서비스입니다.",
    "리소스 수준 바인딩": "권한을 프로젝트 전체가 아니라 특정 자원 하나에만 주는 것입니다.",
    "버전 고정": "시크릿을 latest가 아닌 특정 버전으로 참조해 예고 없이 바뀌지 않게 하는 것입니다.",
    "Digest": "이미지 내용으로 만든 고유 지문(sha256)입니다. 절대 바뀌지 않습니다.",
    "태그": "이미지에 붙인 이름표(:latest 등)입니다. 다른 이미지로 옮겨 붙일 수 있습니다.",
    "공급망 보안": "코드가 빌드·배포되는 과정에서 바꿔치기나 오염을 막는 보안입니다.",
    "Ingress": "서비스로 들어오는 트래픽을 어디서부터 허용할지 정하는 설정입니다.",
    "Cloud Armor": "Google Cloud의 웹 방화벽(WAF)입니다. 공격 패턴과 대량 요청을 막습니다.",
    "로드밸런서": "요청을 받아 서비스로 나눠 주는 정문입니다. 앞에 Cloud Armor를 붙일 수 있습니다.",
}


def fix_commands(f: Finding, snap: ServiceSnapshot, project: str) -> list[str]:
    """위반 하나에 대해 '바로 복사해 볼 수 있는' gcloud 명령을 만든다. (제안일 뿐, 실행하지 않음)"""
    name, region = snap.name, snap.region
    digest_image = snap.running_image if "@sha256:" in snap.running_image else "<이미지>@sha256:<digest>"
    sa = f"{name}-runtime@{project}.iam.gserviceaccount.com"
    if f.rule_id == "IAM-01":
        return [f'gcloud run services remove-iam-policy-binding {name} --region={region} --member="allUsers" --role="roles/run.invoker"']
    if f.rule_id == "IAM-02":
        return [
            f"gcloud iam service-accounts create {name}-runtime --project={project}",
            f"gcloud run deploy {name} --region={region} --image={digest_image} --service-account={sa} --no-traffic --tag=sa-test",
            f"gcloud run services update-traffic {name} --region={region} --to-latest",
        ]
    if f.rule_id == "DATA-01":
        names = [e.name for e in snap.env if e.value]
        env = names[0] if names else "<이름>"
        return [
            f'gcloud secrets add-iam-policy-binding {env} --member="serviceAccount:{sa}" --role="roles/secretmanager.secretAccessor"',
            f"gcloud run deploy {name} --region={region} --image={digest_image} --remove-env-vars={env} --set-secrets={env}={env}:1 --no-traffic --tag=sa-test",
        ]
    if f.rule_id == "SUP-02":
        return [f"gcloud run deploy {name} --region={region} --image={digest_image}"]
    if f.rule_id == "NET-01":
        return [f"gcloud run services update {name} --region={region} --ingress=internal"]
    return []


def explain(f: Finding, snap: ServiceSnapshot | None = None, project: str = "") -> dict:
    k = KNOWLEDGE.get(f.rule_id, {})
    return {
        **k,
        "concepts": [{"name": c, "desc": CONCEPTS.get(c, "")} for c in k.get("concepts", [])],
        "commands": fix_commands(f, snap, project) if (snap and not f.passed) else [],
    }
