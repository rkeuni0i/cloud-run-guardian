---
id: check-2-3
title: 'Cloud SQL: 공개 IP 최소화, TLS 강제, 자동 백업·삭제 보호'
questions:
- Cloud SQL은 어떤 보안 설정을 해야 해?
- Cloud SQL 공개 IP와 자동 백업 설정은 어떻게 해?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-3
- P0
related:
  entries:
  - study-tls
  - study-cloudsql-sslmode
sources:
- title: GCP 보안 체크리스트 2-3
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 데이터베이스에 공개 IP와 넓은 승인 네트워크가 열려 있으면 주요 DB 포트(5432·3306 등)가 외부 공격 표적이 될 수 있습니다. 전송 구간 암호화(TLS)가 미흡하면 통신 노출 위험이 커지고, 자동 백업·시점 복구(PITR)와 삭제 보호가 없으면 사고나 실수로 인한 데이터 손실 시 복구가 어렵습니다.

**확인 방법**: 콘솔: SQL › 인스턴스 › 연결 / 백업

```bash
gcloud sql instances list --project=<PROJECT_ID> --format="table(name,settings.ipConfiguration.ipv4Enabled,settings.ipConfiguration.sslMode,settings.backupConfiguration.enabled,settings.deletionProtectionEnabled)"
```

**조치**:
 1. 비공개 IP 및 TLS 강제 적용: 신규 생성 시 비공개 IP(Private Services Access 등)와 SSL/TLS 암호화 연결(ENCRYPTED_ONLY 등 환경에 맞는 모드)을 적용하고, 공개 IP를 쓰는 경우에도 승인된 IP 범위를 최소한으로 제한합니다.
 2. 자동 백업·PITR 및 삭제 보호 활성화: 자동 백업과 시점 복구(PITR)를 켜서 사고 시점 이전 상태로 복구할 수 있게 하고, 실수 삭제를 막기 위해 삭제 보호(deletionProtectionEnabled)를 활성화합니다.
 3. 연결 호환성 사전 확인: 기존 인스턴스의 공개 IP 제거, 비공개 IP 전환, SSL 모드 강화 시에는 앱 서버의 네트워크 경로와 TLS 인증서 설정이 정상 동작하는지 먼저 확인한 뒤 적용합니다.

> 보안 체크리스트 2-3 · 우선순위 P0 · 위험 영역: 잘못된 구성 (Misconfiguration)
