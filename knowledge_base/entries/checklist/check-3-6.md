---
id: check-3-6
title: IAM Recommender로 안 쓰는 권한을 걷어낸다
questions:
- IAM Recommender는 어떻게 써?
- 안 쓰는 권한을 찾아서 줄이는 방법은?
category: checklist
risk_area: access
tags:
- 체크리스트 3-6
- P1
sources:
- title: GCP 보안 체크리스트 3-6
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 실제 업무에서 쓰지 않는 초과 권한은 공격자가 계정을 탈취했을 때 피해 범위를 넓히는 통로가 됩니다. IAM Recommender는 최근 권한 사용 이력을 분석해 불필요한 권한을 찾아주므로, 최소 권한 상태를 지속적으로 유지하는 데 효과적입니다.

**확인 방법**: 콘솔: IAM › 보안 통계 열

```bash
gcloud recommender recommendations list --project=<PROJECT_ID> --location=global --recommender=google.iam.policy.Recommender
```

**조치**: 
 1. 추천 권한 검토 및 축소: IAM Recommender가 제안한 대체 역할(더 좁은 사전 정의 역할 등)이나 불필요한 권한 제거 항목을 검토해 단계적으로 역할을 축소합니다.
 2. 장기 미사용 계정 비활성화: 90일 이상 사용 이력이 없는 서비스 계정이나 불필요한 외부·임시 계정은 먼저 비활성화(disable)해 영향 여부를 확인한 뒤 정리합니다.
 3. 비상·주기적 작업 예외 확인: 분기별 배치 작업, 장애 대응(Break-glass)용 비상 권한, 아직 트래픽이 붙지 않은 신규 기능처럼 관측 기간에 호출되지 않았지만 실제로 필요한 권한이 없는지 담당자와 먼저 확인한 뒤 회수합니다.

> 보안 체크리스트 3-6 · 우선순위 P1 · 위험 영역: 액세스 관리
