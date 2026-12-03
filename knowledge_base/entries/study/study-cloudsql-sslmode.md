---
id: study-cloudsql-sslmode
title: Cloud SQL sslMode 설정 고르기
questions:
- Cloud SQL sslMode는 뭘로 설정해야 해?
- ENCRYPTED_ONLY와 TRUSTED_CLIENT_CERTIFICATE_REQUIRED는 뭐가 달라?
category: study
risk_area: misconfig
tags:
- cloud sql
- tls
- ssl
related:
  entries:
  - study-tls
  checklist:
  - 2-3
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

Cloud SQL 인스턴스의 sslMode 값은 세 가지입니다.

- `ALLOW_UNENCRYPTED_AND_ENCRYPTED`: 암호화 안 된 연결도 허용 (SCC가 경고하는 상태)
- `ENCRYPTED_ONLY`: TLS 연결만 허용. 클라이언트 인증서는 요구하지 않음
- `TRUSTED_CLIENT_CERTIFICATE_REQUIRED`: TLS + 유효한 클라이언트 인증서까지 요구

Cloud SQL Auth Proxy나 Cloud SQL 커넥터(Cloud Run의 Cloud SQL 연결 포함)는 스스로 암호화된 연결을 만들기 때문에 `ENCRYPTED_ONLY`로 바꿔도 보통 영향이 없습니다. 반대로 공개 IP로 평문 접속하던 클라이언트는 바꾸는 즉시 접속이 끊기므로, 먼저 접속 경로를 확인합니다.

```bash
gcloud sql instances patch <INSTANCE> --ssl-mode=ENCRYPTED_ONLY
```
