---
id: rule-net-01
title: 'NET-01: 인터넷 어디서든 들어올 수 있는 입구'
questions:
- NET-01가 뭐야?
- NET-01 위반은 어떻게 고쳐?
- Cloud Run ingress가 all이면 왜 경고가 떠?
category: rule
risk_area: misconfig
tags:
- NET-01
- guardian 규칙
related:
  checklist:
  - 2-4
  entries:
  - concept-ingress
  - concept-cloud-armor
  - concept-load-balancer
sources:
- title: guardian 규칙 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
- title: SCC·서비스 계정 교체 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

Cloud Run 서비스의 인그레스(`ingress`) 설정이 `all`로 되어 있어, 인터넷 어디서든 이 서비스 엔드포인트로 네트워크 요청이 들어올 수 있는 상태입니다.

**쉽게 말하면**
건물의 모든 출입문이 거리와 바로 이어진 상태입니다. 정문(로드밸런서와 보안 검색대)으로만 들어오게 하거나, 내부 통로만 열어 두면 훨씬 안전합니다.

**왜 위험한가**
* **보안 필터 우회 가능:** Cloud Armor 같은 웹 방화벽(WAF)이나 로드밸런서를 거치지 않고 서비스로 직접 도달할 수 있어, 자동화 스캐닝이나 대량 요청·공격 트래픽을 그대로 받게 됩니다.
* **불필요한 노출 면적 확대:** 외부에서 접근할 이유가 없는 내부 서비스나 백엔드까지 인터넷 경로에 열려 있으면 공격 표면이 넓어집니다.

**괜찮은 경우**
인터넷에 직접 공개해야 하는 웹 서비스이거나, Gemini Enterprise 등 외부 Google 서비스·연동 대상이 직접 호출해야 하는 구조라면 `all` 설정이 필요할 수 있습니다.

**고치는 순서**
1. **호출 경로 확인:** 이 서비스를 누가, 어디서 호출하는지 먼저 파악합니다 (일반 브라우저 사용자, 같은 프로젝트/VPC 내 다른 서비스, 외부 웹훅·연동 서비스 등).
2. **인그레스 정책 선택:**
   * 내부 서비스나 VPC/내부 경로에서만 호출하면 `internal`로 제한합니다.
   * 외부 사용자 트래픽을 받되 로드밸런서와 Cloud Armor를 거치게 하려면 `internal-and-cloud-load-balancing`으로 변경합니다.
3. **연결 구성 점검:** `internal-and-cloud-load-balancing`으로 바꾸는 경우, 앞단에 로드밸런서와 Cloud Armor 보안 정책이 정상 연결되어 있는지 먼저 확인합니다.

**주의**: 인그레스를 변경하는 즉시 허용되지 않은 경로의 요청은 차단됩니다. 외부 웹훅, 타 프로젝트 서비스, Gemini Enterprise 같은 연동 대상이 있다면 영향 여부를 먼저 확인하세요.

**명령 예시** (설명용 · 실행 전 영향 범위를 꼭 확인)
```bash
gcloud run services update <SERVICE> --region=<REGION> --ingress=internal
```
