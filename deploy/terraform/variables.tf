variable "project_id" {
  description = "배포할 Google Cloud 프로젝트 ID"
  type        = string
}

variable "region" {
  description = "Cloud Run · Artifact Registry 리전"
  type        = string
  default     = "asia-northeast3"
}

variable "service_name" {
  description = "Cloud Run 서비스 이름"
  type        = string
  default     = "guardian-demo"
}

variable "max_instances" {
  description = "인스턴스 최대 개수 (비용·남용 상한)"
  type        = number
  default     = 2
}

variable "github_repository" {
  description = "배포를 허용할 GitHub 저장소 (owner/name)"
  type        = string
  default     = "rkeuni0i/cloud-run-guardian"
}

variable "enable_github_deploy" {
  description = "GitHub Actions 키 없는 배포(WIF 풀 + 배포 계정)를 만들지. WIF 풀 생성·서비스 계정 단위 권한이 없으면 false 로 두고 deploy/deploy.sh 로 배포"
  type        = bool
  default     = true
}

variable "initial_image" {
  description = "처음 만들 때 쓰는 자리표시 이미지 (이후는 GitHub Actions 가 digest 로 배포)"
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

# ------------------------------------------------------------------ 비공개 실제판 (private.tf)
variable "enable_private" {
  description = "IAP 뒤 비공개 실제판(로그인 · 본인 권한으로 조회 · 실행 없음)을 만들지"
  type        = bool
  default     = false
}

variable "private_service_name" {
  description = "비공개판 Cloud Run 서비스 이름"
  type        = string
  default     = "guardian-private"
}

variable "private_llm" {
  description = "비공개판에서 Gemini 사용 (실행 계정에 roles/aiplatform.user 부여). false 면 규칙 기반 챗봇"
  type        = bool
  default     = true
}

variable "private_users" {
  description = "접속할 수 있는 사람 (예: [\"user:me@example.com\"]). iap 방식이면 서비스 단위 IAP 권한, invoker 방식이면 서비스 run.invoker"
  type        = list(string)
  default     = []
}

variable "private_admins" {
  description = "앱 관리자 이메일 (지식 후보 승인·감사 기록·AI 사용량 화면)"
  type        = list(string)
  default     = []
}

variable "private_access" {
  description = "비공개판 접속 제한: \"iap\" (IAP, 서비스 단위 권한에 iap.admin 필요) 또는 \"invoker\" (Cloud Run IAM + gcloud run services proxy)"
  type        = string
  default     = "iap"
  validation {
    condition     = contains(["iap", "invoker"], var.private_access)
    error_message = "private_access 는 iap 또는 invoker"
  }
}

variable "private_proxy_port" {
  description = "invoker 방식에서 gcloud run services proxy 가 여는 로컬 포트 (OAuth 리디렉션 URI http://127.0.0.1:<포트>/auth/callback). 8080 을 다른 프로그램이 쓰면 바꾸기"
  type        = number
  default     = 8080
}
