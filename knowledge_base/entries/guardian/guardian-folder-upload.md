---
id: guardian-folder-upload
title: 폴더 업로드에는 어떤 파일을 넣나요?
questions:
- 폴더 업로드는 어떤 파일을 넣어야 해?
- 업로드한 폴더에서 IAM-01이 판정 안 되는 이유는?
category: guardian
risk_area: general
tags:
- guardian
- 업로드
related:
  rules:
  - IAM-01
sources:
- title: guardian 코드·문서
  ref: guardian/README.md
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

.json / .yaml / .yml 파일을 읽습니다.

- **Cloud Run 서비스 설정**: `gcloud run services describe <SERVICE> --region=<REGION> --format=export` (또는 yaml/json)
- **호출 권한(IAM)**: `gcloud run services get-iam-policy <SERVICE> --region=<REGION> --format=json`

IAM 파일은 파일 이름에 서비스 이름이 들어가 있거나(예: `<SERVICE>-iam.json`), 같은 폴더에 서비스 파일 하나와 IAM 파일 하나가 있으면 짝지어집니다. 짝이 없으면 호출 권한을 알 수 없어 IAM-01은 판정하지 않습니다(통과로 오해하지 않도록).

파일은 디스크에 저장하지 않고 메모리에서만 읽습니다. 한 번에 최대 300개까지 읽고, 1MB가 넘는 파일은 건너뜁니다. 리비전(`kind: Revision`) 문서나 Cloud Run 설정이 아닌 파일도 건너뜁니다.
