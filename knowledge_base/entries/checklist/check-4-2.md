---
id: check-4-2
title: 배포될 때마다 보안 설정을 자동으로 점검한다
questions:
- 배포할 때마다 보안 점검을 자동으로 하려면?
- 새 리비전이 배포되면 자동으로 점검할 수 있어?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-2
- P1
sources:
- title: GCP 보안 체크리스트 4-2
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 서비스 리비전이나 인프라 자원이 수시로 바뀌면 사람이 한 번 수행한 보안 점검 결과는 금방 낡을 수 있습니다. 배포·변경 직후 보안 점검을 자동으로 실행하면 설정 누락이나 드리프트(Drift)를 조기에 발견해 위험 상태가 방치되는 것을 막을 수 있습니다.

**확인 방법**: guardian scan-live 종료 코드(위반 시 1)

```bash
python -m guardian scan-live --project <PROJECT_ID> --json
```

**조치**: 
 1. 배포 이벤트 트리거 및 guardian 연동: Cloud Run 배포 등 관련 감사 로그(Audit Log) 이벤트를 Eventarc로 수신해 guardian 점검 작업을 자동으로 실행하도록 구성합니다.
 2. Slack·메일 리포트 및 대응 기준 마련: 점검 결과나 위반 내역을 Slack 채널이나 이메일 리포트로 전송하고, 위반 항목의 심각도에 따라 담당자가 즉시 확인할 수 있도록 대응 기준을 정합니다.
 3. 이벤트 루프 및 권한 사전 확인: 점검 작업이나 리포트 발송 과정에서 추가 배포·로그 이벤트가 발생해 무한 트리거가 되지 않도록 필터 조건을 걸고, 실행 주체에 필요한 조회·알림 권한이 있는지 미리 확인합니다.

> 보안 체크리스트 4-2 · 우선순위 P1 · 위험 영역: 동적 워크로드
