---
id: concept-load-balancer
title: 로드밸런서 (부하 분산기)
questions:
- 로드밸런서가 뭐야?
- Cloud Run 앞에 로드밸런서를 두는 이유는?
category: concept
risk_area: misconfig
tags:
- network
- load balancer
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

**로드밸런서(부하 분산기)**는 외부나 내부에서 들어오는 요청을 받아 대상 서비스나 백엔드로 분배하는 **네트워크 진입점(정문)**입니다.

Cloud Run 앞에 **외부 애플리케이션 부하 분산기**를 두고 **서버리스 NEG**로 연결하면 **Cloud Armor(WAF·속도 제한)**, 커스텀 도메인·SSL 인증서, **Cloud CDN** 등을 함께 적용할 수 있습니다. 이때 Cloud Run의 `ingress`를 `internal-and-cloud-load-balancing`으로 설정하면 `*.run.app` 주소로 직접 접근하는 우회 경로를 막을 수 있습니다.

### Cloud Run 앞단 부하 분산기 구성 포인트

| 구성 요소 | 역할 | 보안·운영 이점 |
|---|---|---|
| **서버리스 NEG** | 부하 분산기 백엔드와 Cloud Run 서비스 연결 | 관리형 백엔드로 Cloud Run 라우팅 연동 |
| **Cloud Armor** | 백엔드 서비스 앞단 WAF·IP/지역·속도 제한 | 웹 공격 패턴 및 과도한 트래픽 방어 |
| **`ingress` 제한** | `internal-and-cloud-load-balancing` 적용 | `*.run.app` 직접 호출 차단 및 진입 경로 통제 |

**관련 점검**: NET-01 (인터넷 어디서든 들어올 수 있는 입구)
