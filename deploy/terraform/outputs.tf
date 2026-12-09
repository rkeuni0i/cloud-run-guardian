output "demo_url" {
  description = "공개 데모 주소"
  value       = google_cloud_run_v2_service.demo.uri
}

output "image_repository" {
  description = "이미지 저장소 경로 (GitHub 변수 GCP_IMAGE_REPO)"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.guardian.repository_id}"
}

output "wif_provider" {
  description = "GitHub 변수 GCP_WIF_PROVIDER (enable_github_deploy = false 면 null)"
  value       = one(google_iam_workload_identity_pool_provider.github[*].name)
}

output "deployer_service_account" {
  description = "GitHub 변수 GCP_DEPLOY_SA (enable_github_deploy = false 면 null)"
  value       = one(google_service_account.deployer[*].email)
}
