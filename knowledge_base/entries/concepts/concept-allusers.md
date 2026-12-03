---
id: concept-allusers
title: allUsers와 allAuthenticatedUsers
questions:
- allUsers가 뭐야?
- allUsers와 allAuthenticatedUsers는 뭐가 달라?
category: concept
risk_area: misconfig
tags:
- iam
- 공개
- public
related:
  rules:
  - IAM-01
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---
**`allUsers`**는 로그인 여부와 무관하게 **인터넷에 연결된 누구나**를 나타내는 특별한 IAM 주체(Principal)입니다.

**`allAuthenticatedUsers`**는 우리 회사나 조직 구성원만을 뜻하지 않고, **Google 계정으로 인증(로그인)한 모든 사용자**를 의미합니다. 외부 개인 Google 계정(`@gmail.com` 등)도 포함되므로, 실무 보안 관점에서는 **두 주체 모두 사실상 외부 공개(Public)**로 보아야 합니다.

### 핵심 차이 및 보안상 주의점

| 구분 | 대상 범위 | 흔한 오해와 위험 |
|---|---|---|
| `allUsers` | 인증 여부와 무관한 인터넷 전체 | 비로그인 사용자까지 즉시 접근 가능 |
| `allAuthenticatedUsers` | Google 계정으로 로그인한 모든 주체 | "우리 조직(Workspace) 계정만"으로 오해하기 쉬움 |

- **노출 및 비용 위험**: 내부용 서비스·버킷·데이터에 해당 주체가 붙으면 데이터 유출이나 외부 요청 폭증으로 이어질 수 있습니다.
- **공개가 꼭 필요한 경우 구분**: 의도된 공개 웹사이트·공개 리소스가 아니라면 `allUsers`와 `allAuthenticatedUsers` 바인딩을 제거하고, 필요한 사용자 그룹·서비스 계정 또는 인증된 호출 경로로 제한합니다.

**관련 점검**: IAM-01 (누구나 호출할 수 있게 공개됨)
