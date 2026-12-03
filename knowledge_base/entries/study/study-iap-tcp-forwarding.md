---
id: study-iap-tcp-forwarding
title: IAP TCP 전달로 VM 접속하기
questions:
- IAP TCP 전달이 뭐야?
- 35.235.240.0/20 범위는 뭐야?
category: study
risk_area: misconfig
tags:
- iap
- ssh
- 방화벽
related:
  entries:
  - study-default-firewall-rules
  checklist:
  - 2-1
  - 2-6
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

IAP TCP 전달은 VM에 외부 IP나 인터넷에 열린 포트 없이도, Google 계정 인증과 IAM 권한(`roles/iap.tunnelResourceAccessor`)을 통과한 사람만 SSH·RDP로 접속하게 해 주는 터널입니다.

IAP가 VM으로 들어올 때 쓰는 출발지 IP 범위가 **35.235.240.0/20**이라서, 방화벽은 이 범위만 22번(또는 3389번) 포트로 열어 두면 됩니다.

```bash
gcloud compute ssh <VM> --zone=<ZONE> --tunnel-through-iap
```
