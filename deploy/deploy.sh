#!/usr/bin/env bash
# 공개 데모를 Cloud Build 로 빌드해 이미지 digest 로 Cloud Run 에 배포한다.
# 로컬 Docker 도, GitHub 키 없는 배포(WIF)도 필요 없다 — WIF 풀을 만들 권한이 없는 프로젝트용.
# 먼저 deploy/terraform 으로 인프라(이미지 저장소 · 실행 계정 · 서비스)를 만들어 둔다.
#
# 사용: bash deploy/deploy.sh <PROJECT_ID> [REGION] [SERVICE]
#   SERVICE 가 guardian-demo 가 아니면(예: guardian-private) 비공개판으로 보고 IAP 가 막는지 확인한다.
set -euo pipefail

PROJECT="${1:?프로젝트 ID 를 주세요: bash deploy/deploy.sh <PROJECT_ID>}"
REGION="${2:-asia-northeast3}"
SERVICE="${3:-guardian-demo}"
cd "$(dirname "$0")/.."

# 이미지가 어느 커밋인지 분명하도록, 커밋 안 된 변경이 있으면 멈춘다
if [ -n "$(git status --porcelain)" ]; then
  echo "커밋하지 않은 변경이 있어요. 커밋한 뒤 다시 실행하세요." >&2
  exit 1
fi
TAG="$(git rev-parse --short=12 HEAD)"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/guardian/${SERVICE}:${TAG}"

echo "== 1/3 Cloud Build 로 이미지 만들기: ${IMAGE}"
# 올라가는 파일은 .gcloudignore 로 제한 (data/ · 비밀 · kb.local.yaml 제외)
gcloud builds submit --project "$PROJECT" --tag "$IMAGE" --quiet .

echo "== 2/3 digest 로 배포 (태그는 바뀔 수 있으므로 — Guardian 규칙 SUP-02)"
DIGEST="$(gcloud artifacts docker images describe "$IMAGE" --project "$PROJECT" --format='value(image_summary.digest)')"
REF="${IMAGE%:*}@${DIGEST}"
gcloud run deploy "$SERVICE" --image "$REF" --region "$REGION" --project "$PROJECT" --quiet

URL="$(gcloud run services describe "$SERVICE" --region "$REGION" --project "$PROJECT" --format='value(status.url)')"
if [ "$SERVICE" != "guardian-demo" ]; then
  # 비공개판(B2): 인증 없는 요청은 앱까지 오면 안 된다
  #   IAP 방식 → Google 로그인으로 302 · Cloud Run IAM 인증(invoker) 방식 → 403
  echo "== 3/3 인증 없는 요청을 막고 있는지 확인"
  CODE="$(curl -s -o /dev/null -w '%{http_code}' "$URL/")"
  LOC="$(curl -s -o /dev/null -w '%{redirect_url}' "$URL/")"
  case "$CODE $LOC" in
    "302 https://accounts.google.com/"*) echo "ok · 인증 없는 요청은 IAP 가 막음 (302 → Google 로그인)";;
    "401 "*|"403 "*) echo "ok · 인증 없는 요청은 막힘 ($CODE)";;
    *) echo "인증 없는 요청이 막히지 않아요: HTTP $CODE $LOC" >&2; exit 1;;
  esac
  echo "배포 완료: $URL  (이미지 $REF)"
  echo "  IAP 방식: 브라우저로 위 주소 · invoker 방식: gcloud run services proxy $SERVICE --region $REGION --project $PROJECT --port <private_proxy_port> → http://127.0.0.1:<포트>"
  exit 0
fi

echo "== 3/3 공개 데모 모드로 떴는지 확인"
PY="$(command -v python || command -v python3)"
curl -fsS "$URL/api/info" | "$PY" -c "import sys, json; d = json.load(sys.stdin); assert d['demo_only'] is True and not d['llm']['enabled'], d; print('ok · 지식베이스', d['kb']['entries'], '개')"
test "$(curl -s -o /dev/null -w '%{http_code}' "$URL/admin")" = "404"
echo "배포 완료: $URL  (이미지 $REF)"
