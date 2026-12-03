---
id: check-3-2
title: 기본 역할(소유자·편집자)을 최소화한다
questions:
- 편집자 역할을 주면 왜 위험해?
- 소유자·편집자 같은 기본 역할을 줄이려면?
category: checklist
risk_area: access
tags:
- 체크리스트 3-2
- P0
related:
  entries:
  - concept-least-privilege
sources:
- title: GCP 보안 체크리스트 3-2
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: `소유자(roles/owner)`와 `편집자(roles/editor)`는 프로젝트 전반의 리소스를 생성·수정·삭제할 수 있는 광범위한 기본 역할입니다. 이 권한을 가진 계정이나 서비스 계정이 탈취·오용되면 프로젝트 전체가 장악될 수 있으므로, 필요한 기능만 허용하는 최소 권한 원칙(Least Privilege)을 적용해야 합니다.

**확인 방법**: 콘솔: IAM (보안 통계 열의 '초과 권한')

```bash
gcloud projects get-iam-policy <PROJECT_ID> --flatten="bindings[].members" --filter="bindings.role:(roles/owner OR roles/editor)" --format="table(bindings.role,bindings.members)"
```

**조치**: 
 1. 사전 정의 역할로 먼저 전환: 각 사용자와 서비스 계정이 실제로 수행하는 작업에 맞는 사전 정의 역할(Predefined roles)을 먼저 부여하고 정상 동작을 확인한 뒤, 기존의 소유자·편집자 역할을 회수합니다.
 2. 기본 서비스 계정 분리 후 편집자 제거: Compute Engine 기본 서비스 계정 등에 자동으로 붙은 roles/editor는 Cloud Build 및 워크로드 전용 서비스 계정을 먼저 분리(체크리스트 4-4 참고)하고 의존성을 확인한 뒤 제거합니다.
 3. 비상 소유자 계정 최소화: 조직·프로젝트 운영상 꼭 필요한 비상 관리자 계정도 최소 인원으로 제한하고, 일상 작업용 계정에는 과도한 기본 역할을 부여하지 않습니다.
 
> 보안 체크리스트 3-2 · 우선순위 P0 · 위험 영역: 액세스 관리
