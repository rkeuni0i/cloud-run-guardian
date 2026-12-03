---
id: check-1-6
title: 로그 보존 기간을 늘리고 중요 로그를 별도로 보관한다
questions:
- 로그 보존 기간은 얼마로 해야 해?
- 로그를 오래 보관하려면 어떻게 해?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-6
- P1
sources:
- title: GCP 보안 체크리스트 1-6
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 침해 사고나 이상 징후는 발생 직후가 아니라 몇 주~몇 달 뒤에 인지되는 경우가 많습니다. 기본 보존 기간만으로는 원인 분석이나 감사 대응 시점에 필요한 로그 증거가 이미 삭제되었을 수 있습니다.

**확인 방법**: 콘솔: 로깅 › 로그 스토리지

```bash
gcloud logging buckets list --project=<PROJECT_ID> --location=global --format="table(name.basename(),retentionDays,locked)"
gcloud logging sinks list --project=<PROJECT_ID>
```

**조치**: 
 1. 보존 기준 및 중요 로그 선별: 보안 정책·규제 요건과 비용을 고려해 보존 기간(예: 90~365일)을 정하고, 감사 로그·인증/권한 변경·네트워크/보안 로그 등 우선 보관 대상을 선별합니다.
 2. 보존 기간 연장 또는 싱크 분리: 필요에 따라 로그 버킷의 보존 기간을 늘리거나, 중요 로그를 필터링해 별도 로그 버킷·BigQuery·Cloud Storage 싱크로 내보내 장기 보관합니다.
 3. 비용·운영 영향 점검: 보관 기간이 길어질수록 저장 비용이 증가하므로, 불필요한 로그까지 과도하게 장기 보관하지 않도록 필터 조건과 보관 주기를 정기적으로 검토합니다.

> 보안 체크리스트 1-6 · 우선순위 P1 · 위험 영역: 가시성 부족
