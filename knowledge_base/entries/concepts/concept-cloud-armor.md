---
id: concept-cloud-armor
title: Cloud Armor (웹 방화벽)
questions:
- Cloud Armor가 뭐야?
- Google Cloud의 웹 방화벽(WAF)은 뭐야?
category: concept
risk_area: misconfig
tags:
- waf
- network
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

**Cloud Armor**는 Google Cloud의 **웹 방화벽(WAF) 및 엣지 보안 정책 서비스**로, 웹 공격 패턴 차단과 비정상적인 대량 요청(트래픽 폭주·남용) 방어를 돕습니다.

**외부 애플리케이션 부하 분산기(External Application Load Balancer)** 앞단에서 동작하며, Cloud Run 서비스에 직접 붙지는 않습니다. Cloud Run에 적용하려면 외부 애플리케이션 부하 분산기를 앞에 두고 해당 백엔드 서비스에 Cloud Armor 보안 정책을 연결해야 합니다.

### 주요 통제 기능 및 점검 연계

| 통제 항목 | 역할 | 실무 활용 예시 |
|---|---|---|
| **IP / 지역(Geo) 제한** | 특정 IP 대역이나 국가·지역 기준 허용/차단 | 비허용 지역 트래픽 차단, 관리자·파트너 IP 제한 |
| **WAF 시그니처 규칙** | SQL 인젝션, XSS 등 알려진 웹 공격 패턴 탐지·차단 | OWASP 계열 웹 취약점 공격 1차 방어 |
| **속도 제한(Rate Limiting)** | 일정 시간당 요청 수 제한 | 로그인 시도 폭주, 스크래핑·과도한 호출 억제 |

**관련 점검**: NET-01 (인터넷 어디서든 들어올 수 있는 입구)
