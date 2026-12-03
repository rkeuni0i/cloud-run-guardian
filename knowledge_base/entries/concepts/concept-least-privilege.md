---
id: concept-least-privilege
title: 최소 권한 원칙
questions:
- 최소 권한 원칙이 뭐야?
- 권한은 어느 정도까지 줘야 해?
category: concept
risk_area: access
tags:
- iam
- least privilege
related:
  rules:
  - IAM-02
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**최소 권한 원칙**은 사람, 서비스 계정, 빌드·배포 파이프라인이 **할 일을 수행하는 데 꼭 필요한 권한만 부여**하는 보안 원칙입니다.

권한이 없는 상태에서 시작해 실제 필요한 작업에 맞는 권한만 단계적으로 더합니다. 넓은 기본 역할(`소유자`·`편집자`) 대신 세분화된 역할을 선택하고, 프로젝트 전체보다 특정 버킷·시크릿·서비스 등 **리소스 범위**를 좁혀 부여하면 계정이 탈취되거나 오작동하더라도 피해 범위를 줄일 수 있습니다.

### 적용 기준

- **역할 세분화**: `소유자(roles/owner)`·`편집자(roles/editor)` 같은 포괄적 역할 대신 조회·작성·실행 등 목적에 맞는 세분화된 역할을 지정합니다.
- **범위 축소**: 프로젝트 전체 바인딩보다 해당 리소스(예: 특정 버킷, 시크릿, 서비스)에만 권한을 한정합니다.
- **점진적 정리**: 신규 계정은 최소 권한으로 시작하고, 기존 과도한 권한은 로그·사용 이력·IAM Recommender 등을 참고해 실제 쓰이지 않는 권한부터 차례로 회수합니다.

**관련 점검**: IAM-02 (앱이 프로젝트 '마스터키'를 들고 실행 중)
