---
id: check-5-1
title: 개인정보·민감 데이터가 어디에 있는지 파악한다 (Sensitive Data Protection)
questions:
- 개인정보가 어디 있는지 찾는 방법은?
- Sensitive Data Protection은 뭐 하는 거야?
category: checklist
risk_area: compliance
tags:
- 체크리스트 5-1
- P0
sources:
- title: GCP 보안 체크리스트 5-1
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 개인정보나 민감 데이터가 어느 저장소·테이블에 들어 있는지 파악하지 못하면 적절한 접근 통제나 암호화·마스킹을 적용하기 어렵고, 침해 사고 발생 시 유출 대상과 신고·통지 범위를 정확히 산정할 수 없습니다. Sensitive Data Protection을 통해 데이터 위치를 식별하면 우선순위에 맞춰 보호 조치를 적용할 수 있습니다.

**확인 방법**: 콘솔: 보안 › 민감한 정보 보호 › 검색(Discovery)

```bash
gcloud services list --enabled --project=<PROJECT_ID> --filter="name:dlp"
```

**조치**: 
 1. 버킷·BigQuery 데이터 프로파일링 실행: Cloud Storage 버킷이나 BigQuery 대상에 데이터 프로파일링(또는 검사)을 수행해 개인정보·민감 데이터가 저장된 위치와 민감도 분포를 파악합니다.
 2. 접근 제한 및 마스킹·보호 조치 적용: 민감 데이터가 발견된 리소스에 대해 불필요한 접근 권한을 회수하고, 필요한 경우 마스킹·비식별화·접근 제어 등 보호 조치를 적용합니다.
 3. 스캔 비용 및 법령·규정 준수 사전 확인: 프로파일링·스캔은 처리한 데이터량에 따라 비용이 발생하므로 대상 범위와 실행 주기를 먼저 정해 진행하고, 개인정보 취급 및 외부 공유·보관 시 관련 법령과 사내 규정 기준을 충족하는지 함께 확인합니다.

> 보안 체크리스트 5-1 · 우선순위 P0 · 위험 영역: 규정 준수
