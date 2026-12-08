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

variable "initial_image" {
  description = "처음 만들 때 쓰는 자리표시 이미지 (이후는 GitHub Actions 가 digest 로 배포)"
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}
