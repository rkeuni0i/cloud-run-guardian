---
id: check-2-4
title: 'Cloud Run: 내부용 서비스를 allUsers로 공개하지 않고 ingress를 목적에 맞게 제한한다'
questions:
- 내부용 Cloud Run 서비스를 공개하면 왜 위험해?
- Cloud Run 공개 범위와 ingress는 어떻게 정해?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-4
- P0
related:
  rules:
  - IAM-01
  - NET-01
  entries:
  - concept-ingress
  - concept-run-invoker
sources:
- title: GCP 보안 체크리스트 2-4
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 내부용 서비스나 API에 `allUsers` 권한이 열려 있으면 인증 없이 민감 데이터를 조회·변경하거나 기능을 실행할 수 있습니다. 또한 인그레스(`ingress`)가 `all`로 열려 있으면 로드밸런서나 Cloud Armor 같은 보호 계층을 우회한 직접 접근 경로까지 허용될 수 있습니다.

**확인 방법**: guardian 웹 화면 › 프로젝트 분석 (IAM-01, NET-01)

```bash
python -m guardian scan-live --project <PROJECT_ID> --public <공개 웹 서비스1>,<공개 웹 서비스2>
```

**조치**: 
 1. 내부용 서비스 권한·인그레스 제한: 내부용 서비스는 allUsers 바인딩을 제거하고 호출이 필요한 서비스 계정·사용자에게만 roles/run.invoker를 부여하며, 내부 호출 목적에 맞춰 인그레스를 제한합니다.
 2. 공개 웹 서비스 경로 보호: 외부에 제공해야 하는 웹 서비스는 로드밸런서와 Cloud Armor 뒤에 두고 인그레스를 internal-and-cloud-load-balancing 등으로 제한해 직접 접근을 막습니다.
 3. 호출 경로 사전 점검: 기존에 allUsers로 임시 운영하던 서비스는 정당한 호출자(서비스 계정·인증 헤더·내부/로드밸런서 경로)가 정상 동작하는지 확인한 뒤 allUsers를 제거합니다.

> 보안 체크리스트 2-4 · 우선순위 P0 · 위험 영역: 잘못된 구성 (Misconfiguration)
