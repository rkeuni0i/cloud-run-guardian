---
id: check-2-2
title: Cloud Storage 버킷을 공개하지 않는다 (공개 액세스 방지 + 균일한 버킷 수준 액세스)
questions:
- Cloud Storage 버킷이 공개되지 않게 하려면?
- 균일한 버킷 수준 액세스가 뭐야?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-2
- P0
sources:
- title: GCP 보안 체크리스트 2-2
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 외부에 열린 Cloud Storage 버킷은 민감 데이터 유출의 흔한 원인입니다. 개별 객체마다 ACL(액세스 제어 목록)을 따로 두면 일부 파일만 공개되어도 파악하기 어렵습니다. **균일한 버킷 수준 액세스**로 IAM 권한 관리를 일원화하고, **공개 액세스 방지**를 적용하면 실수로 인한 외부 공개를 효과적으로 막을 수 있습니다.

**확인 방법**: 콘솔: Cloud Storage › 버킷 › 권한

```bash
gcloud storage buckets list --project=<PROJECT_ID> --format="table(name,public_access_prevention,uniform_bucket_level_access)"
```

**조치**: 
 1. 버킷 설정 적용: 대상 버킷에 균일한 버킷 수준 액세스를 활성화하고 공개 액세스 방지(enforced)를 설정합니다. (의도적으로 외부에 공개해야 하는 정적 웹·배포 버킷이라면 예외 대상과 사유를 별도로 관리합니다.)
 2. 기존 ACL·호환성 확인: 기존에 객체 단위 ACL이나 레거시 권한 방식에 의존하던 앱·스크립트가 있다면, IAM 중심으로 전환 시 접근 오류가 생기지 않는지 먼저 점검합니다.
 3. 조직 정책 반영: 조직·폴더 단위로 공개 액세스 방지 정책(storage.publicAccessPrevention)을 적용하도록 관리자에게 요청하거나 IaC 템플릿에 기본값으로 포함합니다.

> 보안 체크리스트 2-2 · 우선순위 P0 · 위험 영역: 잘못된 구성 (Misconfiguration) · 조직 관리자 권한이 필요할 수 있음
