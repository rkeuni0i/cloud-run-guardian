---
id: check-5-5
title: 암호화 키 관리 방식을 정한다 (기본 암호화 / 필요 시 CMEK)
questions:
- CMEK가 뭐야?
- Google 기본 암호화만으로 충분해?
category: checklist
risk_area: compliance
tags:
- 체크리스트 5-5
- P1
sources:
- title: GCP 보안 체크리스트 5-5
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: GCP는 저장 데이터를 기본적으로 암호화하지만, 규제·계약·고객 요구에 따라 암호화 키를 직접 관리하고 폐기·접근을 통제해야 하는 데이터가 있는지 미리 정해 두어야 합니다. 모든 곳에 CMEK를 일괄 적용하기보다, 규정이나 높은 민감도 요구가 있는 대상만 선별해 CMEK를 쓰고 나머지는 기본 암호화로 관리하는 것이 현실적입니다.

**확인 방법**: 자원별 암호화 설정 (예: Cloud Run › 보안 › 암호화)

```bash
gcloud services list --enabled --project=<PROJECT_ID> --filter="name:cloudkms"
```

**조치**:
 1. 적용 대상 선별 및 CMEK·자동 순환 설정: 규제·계약·민감도 기준으로 CMEK가 필요한 자원을 정하고, Cloud KMS 키를 생성해 자동 키 순환(Rotation) 주기를 설정한 뒤 대상 리소스에 적용합니다. (그 외 일반 자원은 기본 암호화 유지)
 2. 키 접근 권한 및 리전 정합성 점검: CMEK를 사용하는 서비스 계정에만 필요한 KMS 암호화/복호화 권한을 부여하고, 키 위치와 대상 리소스 위치가 호환되는지 확인합니다.
 3. 키 폐기·권한 회수 영향 사전 확인: 키를 폐기하거나 암호화·복호화 권한을 회수하면 해당 키로 보호된 데이터에 접근하지 못할 수 있으므로, 백업·보관 요건과 서비스 영향을 먼저 확인한 뒤 변경합니다.

> 보안 체크리스트 5-5 · 우선순위 P1 · 위험 영역: 규정 준수
