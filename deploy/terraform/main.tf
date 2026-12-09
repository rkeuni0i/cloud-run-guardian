# Cloud Run Guardian 공개 데모 인프라
#
# 만드는 것
#   - Artifact Registry 저장소 (컨테이너 이미지, 최근 10개만 보관)
#   - 실행 서비스 계정: 역할 없음 (데모는 클라우드를 읽지도 바꾸지도 않는다)
#   - Cloud Run 서비스 guardian-demo: 누구나 호출(의도된 공개), 인스턴스 최대 2개, 0개까지 줄어듦
#   - (enable_github_deploy = true 일 때) GitHub Actions 배포용 Workload Identity Federation:
#     키 파일 없이, 이 저장소의 main 브랜치만 + 배포 서비스 계정(이 서비스·저장소·실행 계정 사용에만 권한)
#
# 이미지는 GitHub Actions(.github/workflows/deploy.yml) 또는 deploy/deploy.sh(Cloud Build)가 digest 로 배포한다.
# WIF 풀 생성·서비스 계정 단위 권한이 없는 프로젝트(예: 교육 계정)는 enable_github_deploy = false 로 두고 deploy.sh 를 쓴다.
# Terraform 은 처음 만들 때 자리표시 이미지를 쓰고, 이후 이미지 변경은 무시한다 (lifecycle).

terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" { # 비공개판(private.tf)의 Cloud Run IAP 설정만
  project = var.project_id
  region  = var.region
}

locals {
  apis = concat(
    [
      "run.googleapis.com",
      "artifactregistry.googleapis.com",
      "iam.googleapis.com",
    ],
    var.enable_github_deploy ? [
      "iamcredentials.googleapis.com", # WIF → 서비스 계정 토큰
      "sts.googleapis.com",            # WIF 토큰 교환
    ] : []
  )
  github = var.enable_github_deploy ? 1 : 0
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false # 지울 때 API 를 끄지 않는다 (같은 프로젝트의 다른 서비스 보호)
}

# ------------------------------------------------------------------ 이미지 저장소
resource "google_artifact_registry_repository" "guardian" {
  repository_id = "guardian"
  location      = var.region
  format        = "DOCKER"
  description   = "Cloud Run Guardian 컨테이너 이미지"

  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "keep-recent-10"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
  cleanup_policies {
    id     = "delete-older"
    action = "DELETE"
    condition {
      older_than = "2592000s" # 30일 (위의 최근 10개는 남음)
    }
  }
  depends_on = [google_project_service.apis]
}

# ------------------------------------------------------------------ 실행 서비스 계정 (역할 없음)
resource "google_service_account" "demo_runtime" {
  account_id   = "guardian-demo-run"
  display_name = "Guardian 공개 데모 실행 계정 (역할 없음)"
  description  = "공개 데모는 데모 데이터만 쓰므로 어떤 Google Cloud 권한도 주지 않는다. 기본 Compute 계정 대신 쓰는 전용 계정."
}

# ------------------------------------------------------------------ Cloud Run 공개 데모
resource "google_cloud_run_v2_service" "demo" {
  name                = var.service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account                  = google_service_account.demo_runtime.email
    max_instance_request_concurrency = 40
    timeout                          = "60s"

    scaling {
      min_instance_count = 0
      max_instance_count = var.max_instances # 비용·남용 상한
    }

    containers {
      image = var.initial_image
      ports {
        container_port = 8080
      }
      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle = true # 요청이 없을 때 CPU 요금 없음
      }
      startup_probe {
        http_get {
          path = "/api/info"
        }
        initial_delay_seconds = 2
        period_seconds        = 3
        failure_threshold     = 10
      }
    }
  }

  lifecycle {
    # 이미지는 GitHub Actions 또는 deploy/deploy.sh 가 digest 로 배포한다
    # scaling: gcloud run deploy 가 서비스 수준 빈 scaling 블록을 남긴다 (기능 차이 없음)
    ignore_changes = [template[0].containers[0].image, client, client_version, scaling]
  }
  depends_on = [google_project_service.apis]
}

# 의도된 공개: 누구나 데모를 열 수 있다. (Guardian 점검 시 --public guardian-demo 로 알려 IAM-01·NET-01 을 '의도'로 처리)
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.demo.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ------------------------------------------------------------------ GitHub Actions 배포 (키 파일 없음, enable_github_deploy 일 때만)
resource "google_iam_workload_identity_pool" "github" {
  count                     = local.github
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  count                              = local.github
  workload_identity_pool_id          = google_iam_workload_identity_pool.github[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  display_name                       = "GitHub OIDC"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  # 이 저장소의 main 브랜치에서 실행된 워크플로만 토큰을 받는다 (포크·다른 브랜치·PR 은 거절)
  attribute_condition = "assertion.repository == \"${var.github_repository}\" && assertion.ref == \"refs/heads/main\""
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deployer" {
  count        = local.github
  account_id   = "guardian-deployer"
  display_name = "Guardian 배포 (GitHub Actions)"
  description  = "이미지 올리기 + guardian-demo 서비스 새 리비전 배포만"
}

resource "google_service_account_iam_member" "deployer_wif" {
  count              = local.github
  service_account_id = google_service_account.deployer[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github[0].name}/attribute.repository/${var.github_repository}"
}

# 권한은 모두 '이 자원에만' 준다 (프로젝트 전체 역할 없음)
resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  count      = local.github
  location   = google_artifact_registry_repository.guardian.location
  repository = google_artifact_registry_repository.guardian.repository_id
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deployer[0].email}"
}

resource "google_cloud_run_v2_service_iam_member" "deployer_run" {
  count    = local.github
  name     = google_cloud_run_v2_service.demo.name
  location = var.region
  role     = "roles/run.developer"
  member   = "serviceAccount:${google_service_account.deployer[0].email}"
}

resource "google_service_account_iam_member" "deployer_acts_as_runtime" {
  count              = local.github
  service_account_id = google_service_account.demo_runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer[0].email}"
}
