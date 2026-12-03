---
id: study-scc-active-vs-overview
title: SCC 개요 숫자와 발견 항목 숫자가 다른 이유
questions:
- SCC 개요 화면 숫자와 발견 항목 숫자가 왜 달라?
- 고쳤는데 SCC에 아직 경고가 보여
category: study
risk_area: visibility
tags:
- scc
- security command center
related:
  checklist:
  - 1-1
  - 5-4
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

SCC 개요 화면은 일정 기간(예: 최근 30일) 동안 발견된 항목을 모아 보여 주는 경우가 있어, 이미 고친 항목이 한동안 남아 보일 수 있습니다.

**지금 남아 있는 문제**는 발견 항목 화면에서 `state="ACTIVE"` 필터로 봅니다. 고친 항목은 다음 스캔 때 INACTIVE로 바뀝니다. 스캔 주기는 탐지기마다 다르므로, 고친 직후 바로 사라지지 않을 수 있습니다.

```bash
gcloud scc findings list projects/<PROJECT_ID> --location=global --filter='state="ACTIVE"'
```
