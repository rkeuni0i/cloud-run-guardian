#!/usr/bin/env bash
# 비공개판(B2) 로그인용 OAuth 클라이언트 JSON 을 Secret Manager 비밀 'guardian-oauth-client' 에 새 버전으로 넣는다.
# 비밀 값이 Terraform 상태 파일·저장소에 남지 않게 Terraform 밖에서 넣는다.
#
# 먼저: Google Cloud 콘솔 > API 및 서비스 > 사용자 인증 정보 > 해당 OAuth 클라이언트(웹 애플리케이션) 에
#       '승인된 리디렉션 URI' 추가 — IAP 방식 https://<서비스>-<프로젝트 번호>.<리전>.run.app/auth/callback ·
#       invoker 방식(gcloud run services proxy) http://127.0.0.1:<포트>/auth/callback
#       이 스크립트는 그 주소를 계산해 보여 주고, JSON 의 redirect_uris 에도 넣어서 올린다.
#
# 사용: bash deploy/private-secret.sh <PROJECT_ID> <OAuth 클라이언트 JSON 경로> [REGION] [SERVICE] [iap|invoker] [프록시 포트(invoker, 기본 8080)]
set -euo pipefail

PROJECT="${1:?프로젝트 ID 를 주세요}"
CLIENT="${2:?OAuth 클라이언트 JSON 경로를 주세요}"
REGION="${3:-asia-northeast3}"
SERVICE="${4:-guardian-private}"
ACCESS="${5:-iap}"
PORT="${6:-8080}"   # Terraform private_proxy_port 와 같게
SECRET="guardian-oauth-client"

NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
if [ "$ACCESS" = "invoker" ]; then
  CALLBACK="http://127.0.0.1:${PORT}/auth/callback"   # gcloud run services proxy --port $PORT
else
  CALLBACK="https://${SERVICE}-${NUMBER}.${REGION}.run.app/auth/callback"
fi
echo "리디렉션 URI (OAuth 클라이언트에 등록돼 있어야 로그인됨): $CALLBACK"

PY="$(command -v python || command -v python3)"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
# 웹 애플리케이션 유형인지 확인하고, 앱의 사전 검사(리디렉션 URI 가 파일에 있는지)를 통과하도록 주소를 더한다
"$PY" - "$CLIENT" "$CALLBACK" "$TMP" <<'PY'
import json, sys
src, callback, out = sys.argv[1:]
data = json.load(open(src, encoding="utf-8"))
web = data.get("web")
if not web or not web.get("client_id") or not web.get("client_secret"):
    sys.exit("웹 애플리케이션 유형 OAuth 클라이언트 JSON 이 아니에요")
uris = web.setdefault("redirect_uris", [])
if callback not in uris:
    uris.append(callback)
json.dump(data, open(out, "w", encoding="utf-8"))
PY

gcloud secrets versions add "$SECRET" --project "$PROJECT" --data-file "$TMP" --quiet
echo "비밀 $SECRET 에 새 버전을 넣었어요. 서비스는 'latest' 를 읽으므로 새 리비전부터 반영됩니다."
