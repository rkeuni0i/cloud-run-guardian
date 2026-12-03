---
id: study-cloudrun-revisions
title: Cloud Run 리비전 · 트래픽 · 태그
questions:
- Cloud Run 리비전이 뭐야?
- 트래픽을 이전 리비전으로 되돌리려면?
- --no-traffic --tag 옵션은 뭐야?
category: study
risk_area: workload
tags:
- cloud-run
- 배포
- 롤백
related:
  entries:
  - concept-canary-deploy
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

- **리비전**: 배포할 때마다 생기는, 바꿀 수 없는 스냅숏(이미지 + 설정)입니다.
- **트래픽**: 어느 리비전에 요청을 몇 %씩 보낼지 정한 값입니다.
- **태그**: 특정 리비전에 붙이는 별도 주소입니다. `https://<태그>---<서비스 주소>`로 그 리비전만 호출할 수 있습니다.

`--no-traffic --tag=test`로 배포하면 운영 트래픽은 그대로 두고 태그 주소로만 새 리비전을 시험할 수 있습니다(카나리). 문제가 있으면 트래픽을 이전 리비전으로 돌립니다.

```bash
gcloud run deploy <SERVICE> --region=<REGION> --image=<IMAGE>@sha256:<DIGEST> --no-traffic --tag=test
gcloud run services update-traffic <SERVICE> --region=<REGION> --to-latest
gcloud run services update-traffic <SERVICE> --region=<REGION> --to-revisions=<이전 리비전>=100
```
