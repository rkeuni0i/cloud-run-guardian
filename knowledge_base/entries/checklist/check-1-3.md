---
id: check-1-3
title: 전체 자산과 '공개된 자원' 목록을 파악한다 (Cloud Asset Inventory)
questions:
- 공개된 자원을 한 번에 찾는 방법은?
- Cloud Asset Inventory는 왜 필요해?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-3
- P0
related:
  entries:
  - concept-allusers
sources:
- title: GCP 보안 체크리스트 1-3
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 파악되지 않은 자산은 보호하기 어렵습니다. 방치된 테스트 리소스나 의도치 않게 외부에 공개된 저장소·서비스는 침해 사고의 흔한 출발점이 될 수 있습니다.

**확인 방법**: 콘솔: IAM 및 관리자 › 애셋 인벤토리(asset inventory)

```bash
gcloud asset search-all-iam-policies --scope=projects/<PROJECT_ID> --query="policy:(allUsers OR allAuthenticatedUsers)"
```

**조치**: 
 1. 공개 대상 분류: allUsers 또는 allAuthenticatedUsers가 연결된 리소스를 추려, 실제 외부 공개가 필요한 정당한 서비스인지 실수로 개방된 자원인지 구분합니다.
 2. 권한 회수 및 미사용 자원 정리: 불필요하게 공개된 IAM 바인딩이나 방치된 테스트·임시 자원은 제거하거나 접근 범위를 제한합니다.
 3. 재조회로 검증: 설정 변경 후 동일한 검색을 다시 실행해 공개 정책이나 불필요한 자산이 남아 있지 않은지 확인합니다.

> 보안 체크리스트 1-3 · 우선순위 P0 · 위험 영역: 가시성 부족
