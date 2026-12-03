---
id: guardian-read-only
title: guardian이 설정을 직접 바꾸나요?
questions:
- guardian이 설정을 직접 바꿔?
- guardian이 보여 준 명령은 바로 실행해도 돼?
category: guardian
risk_area: general
tags:
- guardian
- 안전
related:
  entries:
  - concept-canary-deploy
sources:
- title: guardian 코드·문서
  ref: guardian/README.md
status: active
version: 2
updated: '2026-12-02'
approved_by: seed
---

**사람이 승인한 변경만** 바꿉니다. 점검과 분석은 모두 **읽기 전용**이고, 로그인할 때도 Google 계정의 '보기' 권한만 받습니다.

설정을 바꾸는 것은 **권한변경 에이전트** 하나뿐이고, 순서는 이렇습니다.

1. 위반 항목에서 [개선 요청 만들기]를 누르거나 챗봇에 "1-5 고쳐 줘"처럼 요청합니다.
2. 에이전트가 무엇이 바뀌는지, 보안이 좋아지는지, 영향과 비용, 되돌리는 방법을 정리해 [변경 요청] 탭에 올립니다.
3. 사람이 내용을 보고 '영향 범위와 비용을 확인했습니다'에 체크한 뒤 승인합니다.
4. 승인하면 **실행 전용 계정**(사용자 계정이 아님)으로 바꾸고, 같은 점검으로 다시 확인합니다. 확인에 실패하면 승인 때 보여 준 방법으로 자동으로 되돌립니다.

지금 실제로 바꾸는 것은 **방화벽 규칙 로깅 켜기**와 **보안 API 사용 설정(Cloud Asset·Container Scanning)** 두 종류입니다. 그 밖의 변경(Cloud Run 배포, ingress·공개 설정, IAM 역할, 감사 로그 등)은 위험도가 높거나 실행 계정 권한 밖이라, 승인해도 **실행할 명령만** 만들어 줍니다. 명령을 직접 실행하기 전에는 영향 범위를 꼭 확인하세요. 예를 들어 allUsers를 지우면 로그인 없이 접속하던 사용자가 바로 403을 받고, ingress를 바꾸면 외부 연동이 끊길 수 있습니다.
