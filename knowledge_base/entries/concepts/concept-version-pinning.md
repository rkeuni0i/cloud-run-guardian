---
id: concept-version-pinning
title: 시크릿 버전 고정
questions:
- Secret Manager 버전 고정이 뭐야?
- 시크릿을 latest로 참조하면 안 돼?
category: concept
risk_area: access
tags:
- secret
- 버전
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

**시크릿 버전 고정**은 Secret Manager 시크릿을 `latest`가 아닌 **특정 버전 번호(예: `1`, `2`)로 지정**해, 예고 없이 비밀 값이 바뀌는 것을 막는 방식입니다.

`latest`를 참조하면 새 시크릿 버전이 등록되는 순간 새로 뜨는 인스턴스부터 바뀐 값을 쓰게 됩니다. 배포 이력과 별개로 값이 달라질 수 있어 원인 추적이 어렵고, 일부 인스턴스만 새 값을 쓰는 혼재 상태가 생길 수 있습니다. 반면 버전을 고정하면 시크릿 변경도 **명시적인 배포·리비전 전환으로 관리**되어 변경 이력 추적과 롤백이 쉬워집니다.

### `latest` 참조 vs. 버전 고정 비교

| 구분 | `latest` 참조 | 특정 버전 고정(예: `versions/3`) |
|---|---|---|
| **값 반영 시점** | 새 버전 추가 후 신규/재시작 인스턴스부터 반영 | 명시적 설정·배포 반영 시점에 맞춰 전환 |
| **추적 및 롤백** | 언제 값이 바뀌었는지 배포 이력만으로 파악하기 어려움 | 어떤 버전을 쓰는지 명확하며 이전 버전으로 되돌리기 쉬움 |
| **운영 고려사항** | 의도치 않은 설정·키 변경 위험 | 키 교체 시 버전 갱신 및 배포 절차 연동 필요 |

**관련 점검**: DATA-01 (API 키·비밀번호가 평문으로 노출됨)
