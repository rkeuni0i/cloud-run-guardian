---
id: concept-blast-radius
title: 피해 반경 (Blast Radius)
questions:
- 피해 반경(blast radius)이 뭐야?
- 한 곳이 뚫리면 피해가 어디까지 퍼져?
- 블래스트 레디우스가 무슨 뜻이야?
- 보안에서 말하는 blast radius 는 뭐야?
category: concept
risk_area: general
tags:
- 최소 권한
- 격리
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

피해 반경(Blast Radius)은 계정이나 서비스 하나가 공격당했을 때, 피해가 퍼질 수 있는 최대 범위를 뜻합니다.

피해 반경을 줄이려면 평소부터 격리해 두는 것이 중요합니다.

 - **권한 나누기**: 서비스마다 전용 서비스 계정을 만들고, 꼭 필요한 권한만 부여합니다.
 - **환경·네트워크 나누기**: 개발/운영 환경과 네트워크를 분리해 한쪽의 문제가 다른 쪽으로 번지지 않게 합니다.

이렇게 나누어 두면 만약 한 곳이 뚫리더라도 피해를 그 안에서 멈출 수 있습니다.

**관련 점검**: IAM-01 (누구나 호출할 수 있게 공개됨)
