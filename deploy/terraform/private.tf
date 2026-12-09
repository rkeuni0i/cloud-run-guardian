# Cloud Run Guardian 비공개 실제판 (B2) — enable_private = true 일 때만 만든다
#
# 공개 데모와 다른 점
#   - 접속 제한 (allUsers 없음) — private_access 로 고른다
#       "iap"     : 앞단 IAP. 허용한 Google 계정만 브라우저로 바로 접속. 서비스 단위 IAP 권한을 주려면 iap.admin 필요
#       "invoker" : Cloud Run IAM 인증. private_users 에게만 이 서비스 run.invoker →
#                   각자 PC 에서 `gcloud run services proxy --port <private_proxy_port>` 로 http://127.0.0.1:<포트> 접속 (iap.admin 없는 계정용)
#   - 앱 자체도 Google 로그인 모드: 점검(조회)은 로그인한 사람 본인의 권한·토큰으로, 읽기 전용 (ADR-0004)
#   - Gemini 사용: 실행 서비스 계정에 Vertex AI 사용자 역할 하나만 (private_llm = false 면 없음, 규칙 기반 챗봇)
#   - 실제 변경 실행 없음(--dry-run): 컨테이너에 gcloud·실행 계정 가장 권한을 넣지 않는다. 승인해도 명령만 만든다
#   - 기록(SQLite)은 컨테이너 /tmp — 인스턴스가 0개로 줄면 사라진다 (최대 1개, ADR-0014 '남은 한계')
#
# OAuth 클라이언트(JSON)는 Terraform 상태 파일에 남지 않게 Secret Manager '값'은 deploy/private-secret.sh 가 넣는다.

locals {
  private = var.enable_private ? 1 : 0
  iap     = var.enable_private && var.private_access == "iap" ? 1 : 0
  # Cloud Run 의 결정적 주소 (서비스 만들기 전에 OAuth 리디렉션 URI 를 등록할 수 있게)
  # invoker 방식은 gcloud run services proxy 로 들어오므로 앱이 아는 주소는 127.0.0.1:<포트> (OAuth 리디렉션도 여기로)
  private_url = (var.private_access == "iap"
    ? "https://${var.private_service_name}-${data.google_project.this.number}.${var.region}.run.app"
  : "http://127.0.0.1:${var.private_proxy_port}")
}

data "google_project" "this" {}

resource "google_service_account" "private_runtime" {
  count        = local.private
  account_id   = "guardian-private-run"
  display_name = "Guardian 비공개판 실행 계정"
  description  = "클라우드 조회는 로그인한 사용자 토큰으로 하므로 조회 권한 없음. Vertex AI 호출(선택)과 OAuth 클라이언트 비밀 읽기만."
}

# Gemini 호출용 — Vertex AI 는 자원 단위 권한이 없어 프로젝트 역할 하나 (private_llm = false 면 만들지 않음)
resource "google_project_iam_member" "private_vertex" {
  count   = var.enable_private && var.private_llm ? 1 : 0
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.private_runtime[0].email}"
}

# OAuth 클라이언트 JSON 을 담을 비밀 (값은 deploy/private-secret.sh 로)
resource "google_secret_manager_secret" "oauth_client" {
  count     = local.private
  secret_id = "guardian-oauth-client"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

# 이 비밀 하나만 읽을 수 있다 (프로젝트 전체 비밀 권한 아님)
resource "google_secret_manager_secret_iam_member" "private_reads_oauth" {
  count     = local.private
  secret_id = google_secret_manager_secret.oauth_client[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.private_runtime[0].email}"
}

resource "google_cloud_run_v2_service" "private" {
  count               = local.private
  provider            = google-beta # iap_enabled 는 아직 google-beta 에만 있음
  name                = var.private_service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # 주소는 열려 있지만 IAP 또는 Cloud Run IAM 인증을 통과해야만 앱에 닿는다
  iap_enabled         = var.private_access == "iap"
  deletion_protection = false

  template {
    service_account                  = google_service_account.private_runtime[0].email
    max_instance_request_concurrency = 40
    timeout                          = "300s" # 전체 점검·SSE 가 1분을 넘을 수 있음

    scaling {
      min_instance_count = 0
      max_instance_count = 1 # SQLite 를 한 인스턴스만 쓰도록
    }

    volumes {
      name = "oauth"
      secret {
        secret = google_secret_manager_secret.oauth_client[0].secret_id
        items {
          version = "latest"
          path    = "client.json"
        }
      }
    }

    containers {
      image = var.initial_image
      args = concat(
        ["python", "-m", "guardian", "web", "--project", var.project_id,
        "--oauth-client", "/secrets/oauth/client.json", "--dry-run", "--public-url", local.private_url],
        var.private_llm ? [] : ["--no-llm"]
      )
      env {
        name  = "GUARDIAN_ADMINS"
        value = join(",", var.private_admins)
      }
      ports {
        container_port = 8080
      }
      volume_mounts {
        name       = "oauth"
        mount_path = "/secrets/oauth"
      }
      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle = true
      }
      startup_probe {
        http_get {
          path = "/login" # 로그인 없이 열리는 화면 (/api/info 는 로그인 필요)
        }
        initial_delay_seconds = 2
        period_seconds        = 3
        failure_threshold     = 10
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version, scaling]
  }
  depends_on = [google_secret_manager_secret_iam_member.private_reads_oauth, google_project_service.apis]
}

# [iap] IAP 가 서비스를 호출할 수 있게 (IAP 서비스 에이전트 → run.invoker). 다른 누구에게도 invoker 없음.
resource "google_project_service_identity" "iap" {
  count    = local.iap
  provider = google-beta
  service  = "iap.googleapis.com"
}

resource "google_cloud_run_v2_service_iam_member" "private_iap_invoker" {
  count    = local.iap
  name     = google_cloud_run_v2_service.private[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_project_service_identity.iap[0].email}"
}

# [iap] IAP 를 통과할 수 있는 사람 (이 서비스에만, iap.admin 필요)
resource "google_iap_web_cloud_run_service_iam_member" "private_users" {
  for_each               = local.iap == 1 ? toset(var.private_users) : toset([])
  project                = var.project_id
  location               = var.region
  cloud_run_service_name = google_cloud_run_v2_service.private[0].name
  role                   = "roles/iap.httpsResourceAccessor"
  member                 = each.value
}

# [invoker] 이 서비스를 호출할 수 있는 사람 (이 서비스에만 — run.admin 으로 가능)
resource "google_cloud_run_v2_service_iam_member" "private_invokers" {
  for_each = var.enable_private && var.private_access == "invoker" ? toset(var.private_users) : toset([])
  name     = google_cloud_run_v2_service.private[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = each.value
}
