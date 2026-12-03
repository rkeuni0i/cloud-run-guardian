---
id: check-4-4
title: 빌드 파이프라인(Cloud Build)에 전용 최소 권한 계정을 쓴다
questions:
- Cloud Build에 전용 서비스 계정을 써야 하는 이유는?
- 빌드 계정 권한은 어떻게 줄여?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-4
- P1
sources:
- title: GCP 보안 체크리스트 4-4
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 빌드 파이프라인이 침해되거나 악성 코드·의존성이 유입되면, 공격자가 빌드 계정의 권한을 악용해 이미지나 운영 서비스에 악성 코드를 배포하는 공급망 공격으로 이어질 수 있습니다. 빌드 전용 서비스 계정에 꼭 필요한 최소 권한만 두면 파이프라인이 뚫리더라도 피해 범위를 제한할 수 있습니다.

**확인 방법**: 콘솔: Cloud Build › 설정 › 서비스 계정

```bash
gcloud builds list --project=<PROJECT_ID> --limit=5 --format="table(id,serviceAccount)"
```

**조치**: 
 1. 전용 서비스 계정 생성 및 최소 권한 부여: Cloud Build 전용 서비스 계정을 만들고, 이미지 업로드(roles/artifactregistry.writer), 배포(roles/run.developer) 등 빌드·배포에 필요한 최소 역할만 부여합니다. (빌드 로그 기록 등 필수 접근 권한도 함께 확인)
 2. 빌드 검증 후 기본 계정 편집자 제거: 전용 계정을 빌드 구성·트리거에 적용해 테스트 빌드가 정상 완료되는지 먼저 확인한 뒤, 기본 Compute 서비스 계정 등에 부여된 편집자(roles/editor) 역할을 제거합니다. (체크리스트 3-2 참고)
 3. 트리거·시크릿·로깅 권한 사전 확인: 기존 빌드가 참조하던 Secret Manager 시크릿, Storage 버킷, 로그 기록 경로 등에 전용 계정의 접근 권한이 누락되지 않았는지 사전에 점검해 빌드 실패를 막습니다.

> 보안 체크리스트 4-4 · 우선순위 P1 · 위험 영역: 동적 워크로드
