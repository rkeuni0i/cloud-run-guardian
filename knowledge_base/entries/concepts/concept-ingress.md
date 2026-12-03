---
id: concept-ingress
title: Cloud Run Ingress 설정
questions:
- Cloud Run ingress 설정이 뭐야?
- ingress internal과 all은 뭐가 달라?
category: concept
risk_area: misconfig
tags:
- network
- cloud-run
related:
  rules:
  - NET-01
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**Cloud Run Ingress 설정**은 외부나 내부에서 Cloud Run 서비스로 들어오는 **네트워크 트래픽을 어느 경로까지 허용할지 정하는 진입 제어 설정**입니다.

### Ingress 옵션 비교

| 설정 값 | 허용 트래픽 범위 | 활용 및 보안 특징 |
|---|---|---|
| `all` | 인터넷 어디서든 직접 접근 가능 | 진입 제한이 가장 넓어 노출면이 큼(`NET-01` 주의 대상) |
| `internal` | 같은 VPC 네트워크 등 내부 경로에서만 접근 | 외부 인터넷 직접 접근 차단, 내부 서비스·내부 호출용 |
| `internal-and-cloud-load-balancing` | 내부 경로 + 외부 애플리케이션 부하 분산기 경유 요청 | 부하 분산기·Cloud Armor 등 앞단 통제 계층을 거치게 할 때 적합 |

**관련 점검**: NET-01 (인터넷 어디서든 들어올 수 있는 입구)
