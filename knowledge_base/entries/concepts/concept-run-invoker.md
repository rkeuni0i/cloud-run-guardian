---
id: concept-run-invoker
title: roles/run.invoker (Cloud Run 호출 권한)
questions:
- roles/run.invoker 권한이 뭐야?
- Cloud Run 서비스를 호출하려면 어떤 권한이 필요해?
category: concept
risk_area: misconfig
tags:
- iam
- cloud-run
- 호출 권한
related:
  rules:
  - IAM-01
  entries:
  - concept-ingress
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**`roles/run.invoker`**는 Cloud Run 서비스에 요청을 보내 **호출할 수 있게 허용하는 IAM 역할**입니다.

인증이 필요한 Cloud Run 서비스는 호출하는 사용자나 서비스 계정에 `roles/run.invoker` 역할이 있어야 요청이 통과합니다. 만약 이 역할을 `allUsers`에 부여하면 인증 절차 없이 인터넷의 누구나 서비스를 호출할 수 있게 되므로, 내부용·비공개 서비스에 붙어 있지 않은지 주의해야 합니다.

### 호출 주체별 적용 기준 및 주의점

- **특정 서비스 계정·사용자 지정**: 다른 Cloud Run 서비스, Cloud Scheduler, 백엔드 작업이나 지정된 사용자에게만 호출을 허용할 때는 해당 주체(또는 그룹)에만 `roles/run.invoker`를 부여합니다.
- **`allUsers` 공개 시 위험**: `allUsers`에 `roles/run.invoker`가 있으면 무인증 외부 호출이 열려 의도치 않은 데이터 노출, 남용, 요청 폭증에 따른 비용 증가로 이어질 수 있습니다.
- **네트워크 진입(`ingress`)과의 관계**: `roles/run.invoker`는 **누가 호출할 수 있는지(인증/권한)**를 정하고, `ingress` 설정(Cloud Run Ingress 설정 참고)은 **어느 네트워크 경로로 들어올 수 있는지**를 정하므로 두 설정을 함께 확인해야 합니다.

**관련 점검**: IAM-01 (누구나 호출할 수 있게 공개됨)
