---
id: guardian-public-service
title: "'일부러 공개한 서비스'로 지정하면 무엇이 달라지나요?"
questions:
- 공개 서비스로 지정하면 뭐가 달라져?
- 일부러 공개한 웹사이트인데 경고가 떠
category: guardian
risk_area: general
tags:
- guardian
- 공개
- public
related:
  rules:
  - IAM-01
  - NET-01
sources:
- title: guardian 코드·문서
  ref: guardian/README.md
status: active
version: 2
updated: '2026-12-02'
approved_by: seed
---

사용자님이 보는 웹사이트처럼 **일부러 공개한 서비스**라면 allUsers 호출 권한(IAM-01)과 ingress all(NET-01)이 정상입니다.

웹 화면 취약점 상세의 '일부러 공개한 서비스예요 → 공개 지정하고 다시 판정' 버튼을 누르거나, 챗봇에 "이건 일부러 공개한 웹사이트야"라고 말하거나, 명령줄에서 `--public <서비스이름>`을 주면 두 규칙이 '의도된 공개'로 통과 처리됩니다.

공개 지정은 **판정 기준만** 바꾸고 실제 클라우드 설정은 바꾸지 않습니다. 내부용 API를 공개로 지정하면 위험을 숨기게 되니 주의하세요.
