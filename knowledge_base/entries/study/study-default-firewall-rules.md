---
id: study-default-firewall-rules
title: default-allow-ssh · default-allow-rdp 규칙
questions:
- default-allow-ssh 규칙은 지워도 돼?
- default-allow-rdp가 왜 HIGH 경고야?
category: study
risk_area: misconfig
tags:
- 방화벽
- ssh
- rdp
- scc
related:
  entries:
  - study-iap-tcp-forwarding
  checklist:
  - 2-1
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

default 네트워크를 만들면 `default-allow-ssh`(22번), `default-allow-rdp`(3389번) 규칙이 출발지 0.0.0.0/0(인터넷 전체)로 열린 채 생깁니다. 인터넷의 자동 스캐너가 계속 비밀번호 대입을 시도하므로 SCC가 HIGH로 표시합니다.

**조치**: 쓰지 않으면 삭제하고, 꼭 필요하면 출발지를 IAP 범위(35.235.240.0/20)로 좁혀 IAP로만 접속합니다.

**지우기 전 확인**: 이 규칙에 기대어 접속하는 VM이나 자동화가 있는지 확인합니다.

```bash
gcloud compute firewall-rules delete default-allow-rdp
gcloud compute firewall-rules update default-allow-ssh --source-ranges=35.235.240.0/20
```
