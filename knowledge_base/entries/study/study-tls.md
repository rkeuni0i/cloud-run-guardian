---
id: study-tls
title: TLS란? (전송 구간 암호화)
questions:
- TLS가 뭐야?
- SSL과 TLS는 뭐가 달라?
- DB 연결은 왜 암호화해야 해?
category: study
risk_area: misconfig
tags:
- 암호화
- https
- ssl
related:
  entries:
  - study-cloudsql-sslmode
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

TLS(Transport Layer Security)는 네트워크로 오가는 데이터를 암호화하고, 접속한 상대가 진짜인지 인증서로 확인하는 규약입니다. HTTPS의 'S'가 TLS입니다. SSL은 TLS의 옛 이름(이전 버전)이고, 지금 쓰는 것은 대부분 TLS 1.2·1.3입니다.

**쉽게 말하면**: 엽서(평문) 대신 봉인된 등기 봉투로 보내는 것입니다. 중간에서 누가 가로채도 내용을 읽거나 바꿀 수 없습니다.

**왜 중요한가**: DB 접속처럼 비밀번호와 데이터가 오가는 연결에 TLS가 없으면, 경로 중간의 공격자가 엿보거나 바꿔치기(중간자 공격)할 수 있습니다.

**GCP에서**: Cloud SQL은 sslMode로 암호화되지 않은 연결을 거부하게 할 수 있습니다. Cloud Run의 기본 주소(run.app)는 항상 HTTPS입니다.
