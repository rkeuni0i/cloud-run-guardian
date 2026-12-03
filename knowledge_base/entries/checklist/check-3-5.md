---
id: check-3-5
title: API 키·비밀번호는 Secret Manager에 두고, 시크릿 단위로 접근 권한을 준다
questions:
- API 키를 환경변수에 그냥 넣으면 안 돼?
- 시크릿 단위로 접근 권한을 주려면?
category: checklist
risk_area: access
tags:
- 체크리스트 3-5
- P0
related:
  rules:
  - DATA-01
  entries:
  - concept-secret-manager
  - concept-version-pinning
sources:
- title: GCP 보안 체크리스트 3-5
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 평문 환경변수나 설정 파일·코드에 API 키나 비밀번호를 두면 서비스 구성을 조회할 수 있는 권한이나 로그·저장소를 통해 민감 정보가 노출될 수 있습니다. Secret Manager를 사용하면 지정된 계정만 값을 읽도록 제한하고, 버전 관리와 감사 로그 추적을 함께 활용할 수 있습니다.

**확인 방법**: guardian (DATA-01) - 시크릿 관리 상태 및 민감정보 취급 구성을 확인합니다.

```bash
gcloud secrets list --project=<PROJECT_ID>
gcloud secrets get-iam-policy <시크릿> --project=<PROJECT_ID>
```

**조치**: 
 1. 시크릿 단위 최소 권한 부여: Secret Manager에 시크릿을 등록한 뒤, 해당 앱 전용 서비스 계정에만 특정 시크릿 리소스 단위로 roles/secretmanager.secretAccessor 역할을 부여합니다. (프로젝트 전체가 아니라 시크릿 단위로 제한)
 2. 버전 고정 및 키 교체·정리: 배포 시 명시적 버전(예: :1 등) 참조 기준을 적용하고, 이전에 노출되었거나 평문으로 쓰였던 키는 새 값으로 교체한 뒤 더 이상 쓰지 않는 이전 버전은 비활성화·폐기합니다.
 3. 기존 참조 및 회전 영향 사전 확인: 새 버전으로 전환하거나 구버전을 비활성화·폐기하기 전에, 해당 버전을 참조 중인 서비스나 배포 파이프라인이 정상 동작하는지 먼저 확인합니다.

> 보안 체크리스트 3-5 · 우선순위 P0 · 위험 영역: 액세스 관리
