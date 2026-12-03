---
id: check-1-1
title: SCC 활성 발견 항목을 정기적으로 검토한다
questions:
- SCC 발견 항목은 얼마나 자주 봐야 해?
- Security Command Center 경고는 어떻게 관리해?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-1
- P0
related:
  entries:
  - study-scc-active-vs-overview
sources:
- title: GCP 보안 체크리스트 1-1
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 탐지된 위험을 검토하지 않으면 공개 포트·공개 DB·과도한 권한 같은 설정 오류가 장기간 방치될 수 있습니다. 정기 검토와 알림 연계를 통해 위험을 조기에 발견하고 조치 현황을 추적해야 합니다.

**확인 방법**: 콘솔: 보안 › Security Command Center › 발견 항목 (state="ACTIVE" 필터)

```bash
gcloud scc findings list projects/<PROJECT_ID> --location=global --filter='state="ACTIVE" AND NOT mute="MUTED"'
```

**조치**: 
 1. 주 1회 이상 Critical → High 순으로 우선 검토하고, 보안 설정을 수정한 뒤 경고가 해제(INACTIVE)되었는지 확인합니다.
 2. 당장 수정이 어렵거나 의도된 설정인 경우에만 사유와 재검토 일정을 기록한 뒤 Mute(위험 수용) 처리합니다. (Mute는 경고를 숨길 뿐 실제 위험을 제거하지 않으므로 주기적으로 다시 확인)

> 보안 체크리스트 1-1 · 우선순위 P0 · 위험 영역: 가시성 부족
