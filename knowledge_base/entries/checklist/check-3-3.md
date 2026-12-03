---
id: check-3-3
title: 워크로드마다 전용 서비스 계정을 쓴다 (기본 Compute 계정 금지)
questions:
- 기본 Compute 서비스 계정을 쓰면 안 되는 이유는?
- 서비스마다 전용 서비스 계정을 만들어야 해?
category: checklist
risk_area: access
tags:
- 체크리스트 3-3
- P0
related:
  rules:
  - IAM-02
  entries:
  - concept-service-account
sources:
- title: GCP 보안 체크리스트 3-3
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 워크로드가 침해되면 공격자는 해당 워크로드에 연결된 서비스 계정의 권한을 그대로 얻게 됩니다. 기본 Compute 서비스 계정 등을 여러 워크로드가 함께 쓰면 권한이 과도해지고 한 곳의 침해가 다른 서비스나 프로젝트 전체로 확산될 수 있으므로, 워크로드별로 전용 서비스 계정을 분리해 피해 범위를 줄여야 합니다.

**확인 방법**: guardian (IAM-02) - 기본 서비스 계정 사용 여부와 서비스 계정 권한 구성을 확인합니다. 

```bash
gcloud run services list --project=<PROJECT_ID> --format="table(metadata.name,spec.template.spec.serviceAccountName)"
```

**조치**: 
 1. 무권한 전용 계정 생성 및 최소 권한 부여: 워크로드 전용 서비스 계정을 새로 만든 뒤, 해당 서비스가 실제 접근해야 하는 리소스·역할만 최소 단위로 부여합니다.
 2. 트래픽 0% 검증 후 전환: 새 서비스 계정을 지정해 트래픽 0% 리비전으로 먼저 배포·테스트해 권한 부족이나 인증 오류가 없는지 확인한 뒤, 실제 트래픽을 전환합니다.
 3. 기존 기본 계정 정리 주의: 기본 Compute 서비스 계정 등 기존 계정의 권한을 줄이거나 정리를 검토할 때는, 다른 작업이나 자동화가 해당 계정에 의존하고 있지 않은지 먼저 확인합니다.

> 보안 체크리스트 3-3 · 우선순위 P0 · 위험 영역: 액세스 관리
