---
id: check-1-7
title: 위험한 변경에 알림을 건다 (IAM 정책·방화벽·서비스 계정 키·감사 설정 변경)
questions:
- IAM 정책이 바뀌면 알림을 받으려면?
- 위험한 설정 변경 알림은 어떻게 만들어?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-7
- P1
sources:
- title: GCP 보안 체크리스트 1-7
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 침해가 발생하면 공격자는 권한 확대(`SetIamPolicy`), 외부 접근 허용(방화벽 변경), 지속 접근 확보(서비스 계정 키 생성), 흔적 은폐·감시 우회(감사 로그 설정 변경)를 시도하는 경우가 많습니다. 중요 변경을 빠르게 인지해야 초기 피해를 줄일 수 있습니다.

**확인 방법**: 콘솔: 로깅 › 로그 기반 측정항목 / Monitoring › 알림

```bash
gcloud logging metrics list --project=<PROJECT_ID>
```

**조치**: 
 1. 위험 변경 필터 및 지표 생성: IAM 정책 변경(SetIamPolicy), 방화벽 규칙 생성·수정·삭제, 서비스 계정 키 생성, 감사 로그 설정 변경 등 핵심 이벤트에 맞춰 로그 기반 측정항목(Log-based Metric)을 만듭니다.
 2. 알림 정책 및 채널 연결: 생성한 지표나 로그 조건을 기준으로 Cloud Monitoring 알림 정책을 만들고, 이메일 등 담당자가 즉시 확인할 수 있는 알림 채널을 연결합니다.
 3. 오탐·알림 피로 조정: 정상 CI/CD 배포나 운영 작업으로 알림이 과도하게 울린다면 필터 조건을 다듬고, 알림 수신 후 실제 비인가 변경인지 확인하는 대응 절차를 함께 정해 둡니다.

> 보안 체크리스트 1-7 · 우선순위 P1 · 위험 영역: 가시성 부족
