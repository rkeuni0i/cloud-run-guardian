# 지식베이스 (Knowledge Base)

지식 답변 에이전트가 **가장 먼저 찾아보는 FAQ**입니다. 여기에 맞는 답이 없을 때만 웹 검색을 하고,
검색으로 얻은 답은 '지식 후보'로 저장했다가 **관리자가 승인하면** 이 폴더에 Markdown 파일로 추가됩니다.

## 폴더 구조

```
knowledge_base/
├─ kb.yaml                  설정 (지식베이스에 넣으면 안 되는 내부 식별자 목록)
├─ entries/
│  ├─ concepts/             개념 (Secret Manager, Digest, Ingress …)
│  ├─ rules/                guardian 규칙 설명 (IAM-01 …)
│  ├─ checklist/            GCP 보안 체크리스트 항목별 이유·확인·조치
│  ├─ study/                실습에서 배운 것 (TLS, testIamPermissions …)
│  ├─ guardian/             guardian 사용법 (점수, 공개 지정 …)
│  └─ learned/              검색으로 얻어 관리자가 승인한 지식
└─ eval/questions.yaml      유사도 기준점 조정용 평가 질문
```

## 항목 파일 형식

파일 하나 = 항목 하나. 파일 이름은 `<id>.md`, 폴더는 category 에 맞춥니다.

```markdown
---
id: concept-secret-manager            # 영문 소문자·숫자·하이픈 (바꾸지 않음)
title: Secret Manager
questions:                            # 사용자가 물을 법한 표현 (유사도 검색에 쓰임)
- Secret Manager가 뭐야?
- API 키나 비밀번호는 어디에 보관해야 해?
category: concept                     # concept | rule | checklist | study | guardian | learned
risk_area: access                     # visibility | misconfig | access | workload | compliance | general
tags: [secret, 시크릿]
related:                              # 연결 (검증 시 실제로 있는지 확인)
  rules: [DATA-01]                    #   guardian 규칙 ID
  checklist: ['3-5']                  #   체크리스트 항목 번호
  entries: [concept-version-pinning]  #   다른 지식베이스 항목 ID
sources:                              # 출처 (learned 는 url 필수)
- title: guardian 개념 설명
  ref: guardian/guardian/knowledge.py
status: active                        # active | deprecated (지우지 말고 deprecated 로)
version: 1                            # 내용을 고치면 1 올림
updated: '2026-12-01'
approved_by: seed                     # 승인한 사람
---

본문 = 사용자에게 보여 줄 답변 (Markdown). **첫 문단은 한 줄 요약**으로 씁니다.
```

## 규칙

- **일반 지식만** 넣습니다. 프로젝트 ID·서비스 이름·이메일·비밀 값은 넣지 않고 `<PROJECT_ID>`, `<SERVICE>` 같은 자리표시자를 씁니다. (`kb.yaml` 의 목록으로 검사)
- 명령어는 **설명용**입니다. 실제 변경은 권한변경 에이전트의 승인 흐름을 거칩니다.
- `questions` 에는 같은 뜻의 다른 표현을 2~3개 넣습니다. 검색이 이 표현들을 기준으로 비슷한 질문을 찾습니다.
- 고친 뒤에는 꼭 검증합니다.

```bash
python -m guardian kb validate     # 형식·연결·내부 정보 검사 (오류가 있으면 종료 코드 1)
python -m guardian kb stats        # 분류별 항목 수
python -m guardian kb show <id>    # 항목 하나 보기
python -m guardian kb eval         # 평가 질문으로 검색 성능 측정 (질문 표현을 고친 뒤 돌려 보기)
```

`questions` 를 고치면 `kb eval` 의 "정답 후보 N/64 유지" 수가 떨어지지 않는지 확인하세요 (테스트도 90% 아래로 떨어지면 실패합니다).

## 평가 질문 (`eval/questions.yaml`)

지식베이스로 답해도 되는지 판단하는 **유사도 기준점**을 정할 때 씁니다.

| kind | 뜻 | expect |
|---|---|---|
| `paraphrase` | 항목의 질문을 다르게 표현한 것 → 그 항목으로 답해야 함 | 항목 ID |
| `near_miss` | 비슷한 항목이 있지만 그 항목으로는 답이 안 되는 질문 (함정) → 검색해야 함 | 비움 (`near` 에 비슷한 항목 ID) |
| `out_of_kb` | 지식베이스에 없는 주제 → 검색해야 함 | 비움 |

`paraphrase` 에는 `also: [다른 항목 ID]` 를 붙일 수 있습니다. 두 항목 모두 맞는 답일 때(예: 규칙 설명과 체크리스트 항목) 어느 쪽으로 답해도 정답으로 칩니다.
