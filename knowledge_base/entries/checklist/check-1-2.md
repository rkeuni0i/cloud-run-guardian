---
id: check-1-2
title: Data Access 감사 로그를 중요 서비스에 켠다 (IAM·Secret Manager·Cloud SQL·Storage)
questions:
- Data Access 감사 로그는 왜 켜야 해?
- 누가 시크릿을 읽었는지 기록하려면 어떻게 해?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-2
- P0
related:
  entries:
  - study-audit-log-types
sources:
- title: GCP 보안 체크리스트 1-2
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 기본으로 남는 관리 활동 로그는 '설정·구조 변경' 위주로 기록하므로, 침해 조사나 이상 징후 분석에서 핵심인 '누가 민감한 데이터·시크릿·자원에 접근해 읽었는가'를 파악하려면 Data Access 로그가 필요합니다.

**확인 방법**: 콘솔: IAM 및 관리자 › 감사 로그 (서비스별 '데이터 읽기/쓰기' 체크 여부)

```bash
gcloud projects get-iam-policy <PROJECT_ID> --format="json(auditConfigs)"
```

**조치**: 
 1. 핵심 서비스 우선 활성화: Secret Manager, Cloud SQL, Cloud Storage, IAM 순으로 중요 자원에 대한 데이터 읽기 로그를 우선 활성화합니다. (누가 시크릿 값을 조회했는지 등 읽기 행위 추적에 핵심적)
 2. 비용·로그량 확인 후 확장: Data Access 로그는 호출 횟수에 비례해 로그 양과 관련 비용이 늘어날 수 있으므로, 모든 서비스에 일괄 적용하기보다 중요도를 기준으로 선별해 켭니다. 특히 조회 요청이 매우 많은 버킷·DB는 로그 증가량과 저장·라우팅 영향을 확인하며 단계적으로 적용합니다.
 3. 설정 후 검증: 정책 반영 후 실제 조회 이벤트가 Cloud Logging에 수집되는지 확인하고, 필요 시 데이터 쓰기 포함 여부나 로그 보관·필터 정책을 함께 점검합니다.

> 보안 체크리스트 1-2 · 우선순위 P0 · 위험 영역: 가시성 부족
