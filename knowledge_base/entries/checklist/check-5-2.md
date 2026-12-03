---
id: check-5-2
title: 데이터 저장 리전을 정하고 그 밖에는 못 만들게 한다
questions:
- 데이터 저장 리전을 제한하려면?
- 리소스 위치 제한 조직 정책이 뭐야?
category: checklist
risk_area: compliance
tags:
- 체크리스트 5-2
- P0
related:
  entries:
  - study-org-policy
sources:
- title: GCP 보안 체크리스트 5-2
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 리소스 생성 위치를 제한하지 않으면 수동 작업이나 배포 과정에서 의도치 않게 해외 리전·멀티 리전에 저장소나 워크로드가 생성될 수 있습니다. 개인정보나 주요 데이터가 허용되지 않은 지역에 저장되면 국외 이전 고지·동의 등 법적·계약적 요건을 위반할 수 있으므로, **리소스 위치 제한(`constraints/gcp.resourceLocations`)** 정책으로 승인된 리전만 사용하도록 강제해야 합니다.

**확인 방법**: 콘솔: IAM 및 관리자 › 조직 정책 › 리소스 위치 제한

```bash
gcloud resource-manager org-policies describe constraints/gcp.resourceLocations --project=<PROJECT_ID> --effective
```

**조치**: 
 1. 허용 리전 확정 및 조직 정책 요청: 법령·내부 규정에 맞는 허용 리전(예: 서울 리전 기준 in:asia-northeast3-locations)을 정하고, 조직 관리자에게 constraints/gcp.resourceLocations 정책 적용을 요청합니다.
 2. 기존 타 리전 자원 파악 및 이전 계획 수립: 정책 적용 전 이미 다른 리전이나 멀티 리전에 생성된 버킷·DB·서비스 목록을 점검하고, 규정상 국내·특정 리전 보관이 필요한 자산은 단계적 이전(마이그레이션) 계획을 세웁니다.
 3. 서비스 지원 리전 및 배포 영향 사전 확인: 리소스 위치 제한을 걸면 허용 리전 외 신규 생성과 일부 배포가 차단되므로, 사용 중인 GCP 서비스·외부 연동·백업 경로가 해당 리전에서 정상 지원되는지 먼저 확인합니다.

> 보안 체크리스트 5-2 · 우선순위 P0 · 위험 영역: 규정 준수 · 조직 관리자 권한이 필요할 수 있음
