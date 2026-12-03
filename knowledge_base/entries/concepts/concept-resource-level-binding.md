---
id: concept-resource-level-binding
title: 리소스 수준 권한 부여
questions:
- 리소스 수준 바인딩이 뭐야?
- 프로젝트 전체가 아니라 자원 하나에만 권한을 주려면?
category: concept
risk_area: access
tags:
- iam
- 최소 권한
related:
  rules:
  - DATA-01
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**리소스 수준 권한 부여(리소스 수준 바인딩)**는 IAM 역할을 프로젝트 전체가 아니라 **특정 개별 자원(시크릿, 스토리지 버킷, 서비스 계정 등) 하나에만 지정**하는 방식입니다.

프로젝트 단위로 `roles/secretmanager.secretAccessor` 같은 역할을 주면 프로젝트 안의 모든 시크릿을 읽을 수 있게 됩니다. 반면 필요한 시크릿 1개에만 권한을 부여하면, 해당 서비스 계정이나 서비스가 침해되더라도 **다른 시크릿과 자원은 안전하게 격리**할 수 있습니다.

### 프로젝트 수준 vs. 리소스 수준 부여 비교

| 구분 | 프로젝트 수준 부여 | 리소스 수준 부여 |
|---|---|---|
| **적용 범위** | 프로젝트 내 모든 동종 자원 전체 | 지정한 특정 자원 1개 |
| **침해 시 영향** | 다른 서비스의 시크릿·데이터까지 노출 위험 | 해당 자원으로 피해 범위(Blast Radius) 제한 |
| **적합한 상황** | 전사·프로젝트 공통 관리 도구 등 예외적 경우 | 개별 서비스 계정·워크로드의 일반 권한 부여 |

**관련 점검**: DATA-01 (API 키·비밀번호가 평문으로 노출됨)
