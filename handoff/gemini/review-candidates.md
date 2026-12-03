# 읽기 전용 1차 점검 보고서 (보안·품질 후보 목록)

작성: Gemini 4 Hydrogen · 2026-12-02
읽은 파일:
- `guardian/web/app.py`, `guardian/web/kb_api.py`, `guardian/web/changes_api.py`, `guardian/web/auth_api.py`, `guardian/web/analysis.py`, `guardian/web/chat.py`, `guardian/web/llm.py`
- `guardian/agents/graph.py`, `guardian/agents/service.py`
- `guardian/agents/permission_change/graph.py`, `guardian/agents/permission_change/service.py`, `guardian/agents/permission_change/store.py`, `guardian/agents/permission_change/changes.py`, `guardian/agents/permission_change/identity.py`
- `guardian/agents/qa/search.py`
- `guardian/tools/base.py`, `guardian/tools/checks/*.py`
- `guardian/upload.py`
- `guardian/web/static/app.js`, `guardian/web/static/kb.js`, `guardian/web/static/agent.js`, `guardian/web/static/changes.js`, `guardian/web/static/admin.js`
- 제외 파일: `guardian/collect.py`, `guardian/tools/inventory.py`, `guardian/tools/rest*.py`, `guardian/web/auth.py`

> 참고: 아래 항목은 1차 후보 목록이며, 최종 마무리 작업(v3)에서 일부를 수정·확인했습니다. 확신도가 높은 항목부터 적었습니다.

## 처리 결과 요약

| 번호 | 처리 | 파일 | 비고 |
|---|---|---|---|
| #1 | 이미 수정됨 (Claude) | `agents/permission_change/graph.py`, `store.py` | 재점검 오류 시 `unverified`("실행함 · 재점검 못 함") 상태 |
| #2 | 이미 수정됨 (Claude) | `web/kb_api.py` | `/api/qa/ask`에서 본인 변경 요청만 맥락으로 사용 |
| #3 | 이미 수정됨 (Claude) | `web/llm.py` | `gcloud_token_provider` `DEVNULL`, `DISABLE_PROMPTS`, 60초 상한 |
| #4 | 수정 완료 | `agents/permission_change/store.py`, `service.py` | `MAX` 번호 + 1 채번 및 `IntegrityError` 시 최대 3회 재시도, 테스트 추가 |
| #5 | 수정 완료 | `web/app.py` | `erase_user()`에서 `services_cache` 삭제 및 보고 추가, 테스트 추가 |
| #6~#9, #12 | 보류 (문서 반영) | `docs/next-steps-checklist.md` | 1인 사용 환경이라 보류, 다중 사용자 단계 전 처리 항목에 추가 |
| #10 | 맞음 · 수정 완료 | `web/app.py`, `web/kb_api.py`, `web/static/agent.js`, `kb.js` | DB 상태를 바꾸는 `/api/agent/run`, `/api/qa/ask`에 `check_csrf` 및 헤더 전송·테스트 추가 |
| #11 | 맞음 (보류) | `web/app.py:223-225`, `web/static/app.js:650` | 초기화 시 `/api/projects`를 부르지만, 그 전 직접 호출 시 기본 프로젝트 1개만 마스킹됨 |
| #13 | 확인: 오탐 | `web/static/app.js:52-57` | 숫자 계산값만 들어가므로 XSS 위험 없음 (수정 안 함) |
| #14 | 맞음 (미사용) | `web/changes_api.py:153-162` | 단발성 SSE 종료는 맞으나 현재 프론트엔드 JS에서 호출하지 않음 |
| #15 | 맞음 (의도된 동작) | `web/app.py:385-394`, `upload.py:81-83` | `MAX_FILE_BYTES`(1MB) 초과 시 HTTP 오류 대신 경고 메시지로 건너뛰는 구조 |

---

### 1. 재점검(verifier) 예외 발생 시 '완료'로 처리됨
- **위치**: `guardian/agents/permission_change/graph.py:375-378` (`after_verify`는 `389-390`)
- **분류**: 오류 처리
- **문제**: `verifier()`에서 `inventory_for(..., fresh=True)` 또는 `fingerprint()` 실행 중 예외가 발생하면 `verification.status`를 `"error"`로 기록하면서도 반환 상태 `status`를 `"completed"`로 설정합니다. `after_verify()`는 `verification.status == "fail"`일 때만 `rollback`으로 분기하므로, 재점검 중 오류가 나면 롤백 없이 완료(`completed`)로 닫힙니다.
- **재현 조건 및 결과**: 실제 실행(`live`) 직후 네트워크 일시 오류나 API 권한 문제로 재점검 조회가 실패하면, 변경 결과가 정상인지 확인되지 않았는데도 변경 요청 상태가 `완료`로 표시됩니다.
- **확신도**: 높음

### 2. `/api/qa/ask`의 `change_id` 조회 시 요청자 소유권 미확인
- **위치**: `guardian/web/kb_api.py:111-125`, `guardian/web/kb_api.py:144-145`
- **분류**: 보안
- **문제**: `changes_api.py`는 `owned(cr_id)`로 로그인 사용자 본인의 변경 요청만 열람하게 제한하지만, `POST /api/qa/ask`가 호출하는 `change_context()`는 `changes.get(change_id)`를 소유자 확인 없이 직접 호출합니다.
- **재현 조건 및 결과**: 로그인 모드에서 다른 사용자가 `CR-YYYYMMDD-NNNN` 형식의 ID를 추측해 `/api/qa/ask`의 `change_id`에 넣어 보내면, 타인의 변경 요청 `label`, `from`/`to` 값, `impacts`, `cost`가 QA 프롬프트 맥락에 포함되어 답변으로 노출될 수 있습니다.
- **확신도**: 높음

### 3. `gcloud_token_provider`의 `subprocess.run`에 타임아웃 및 stdin 차단 누락
- **위치**: `guardian/web/llm.py:43`
- **분류**: 성능
- **문제**: `subprocess.run([exe, "auth", "print-access-token"], capture_output=True, text=True, encoding="utf-8")`에 `timeout`과 `stdin=subprocess.DEVNULL`이 지정되어 있지 않습니다. (`identity.py:96`은 `timeout=60`, `stdin=subprocess.DEVNULL`을 사용)
- **재현 조건 및 결과**: 로컬 모드에서 `gcloud`가 인증 프롬프트나 네트워크 지연으로 멈추면 해당 요청 스레드가 무한 대기 상태에 빠집니다.
- **확신도**: 높음

### 4. `PermissionChangeService.submit` 및 `ChangeStore.new_id` ID 채번 경쟁 상태
- **위치**: `guardian/agents/permission_change/service.py:103-120`, `guardian/agents/permission_change/store.py:99-103`
- **분류**: 동시성
- **문제**: `submit()`에서 `open_duplicate()` 검사(105행), `store.new_id()`(108행, `SELECT COUNT(*)`), `store.create()`(110행)가 하나의 락이나 트랜잭션으로 묶여 있지 않습니다. `self._lock(cr_id)`는 `create()` 이후(117행)에야 잡힙니다. 또한 `erase_actor()`가 `change_requests` 행을 삭제하면 `COUNT(*)`가 줄어들어 기존 큰 번호의 ID와 겹칠 수 있습니다.
- **재현 조건 및 결과**: 동일 요청이 동시에 2건 들어오거나 탈퇴로 행이 삭제된 뒤 새 요청을 만들면, 같은 `CR-YYYYMMDD-NNNN` ID가 생성되어 `sqlite3.IntegrityError`가 발생하거나 중복 요청이 생성될 수 있습니다.
- **확신도**: 높음

### 5. `erase_user()` 호출 시 `services_cache` 미삭제
- **위치**: `guardian/web/app.py:199-210`, `guardian/web/app.py:264-268`
- **분류**: 보안
- **문제**: 회원 탈퇴(`erase_user`) 시 `engines`와 `projects_caches`는 메모리에서 삭제하지만, `(ctx.scope_key(), project)`를 키로 갖는 `services_cache`(199행)는 정리하지 않습니다. 또한 `projects_caches`와 `services_cache` 모두 `threading.Lock` 없이 접근합니다.
- **재현 조건 및 결과**: 사용자가 탈퇴한 뒤에도 최대 2분간 해당 사용자의 Cloud Run 서비스 목록 캐시가 서버 메모리에 남아 있으며, 동시 요청 시 딕셔너리 경쟁 상태가 발생할 수 있습니다.
- **확신도**: 높음

### 6. `InventoryStore.get()` 락 누락
- **위치**: `guardian/agents/graph.py:77-81`
- **분류**: 동시성
- **문제**: `InventoryStore.put()`(70-75행)은 `self._lock`을 사용하지만 `get()`은 락 없이 `self._items.get(ref)`를 읽습니다.
- **재현 조건 및 결과**: 여러 사용자의 5대 위험 점검이 동시에 실행되어 `put()`이 `OrderedDict.popitem(last=False)`를 수행하는 순간 다른 스레드가 `get()`을 호출하면 경쟁 상태가 발생할 수 있습니다.
- **확신도**: 높음

### 7. `build_guardian_graph` 내 `inv_cache` 락·상한·탈퇴 삭제 부재
- **위치**: `guardian/agents/graph.py:126`, `guardian/agents/graph.py:180-193`
- **분류**: 동시성
- **문제**: `inv_cache`가 락 없이 읽고 쓰이며, 최대 보관 개수 제한이나 만료 항목 정리 로직이 없습니다. `AgentService.forget()`도 `_threads`만 지우고 그래프 내부의 `inv_cache`는 지우지 않습니다.
- **재현 조건 및 결과**: 서버가 장시간 운영되면 모든 사용자·프로젝트·서비스 조합의 `Inventory` 객체가 메모리에 계속 누적되며, 탈퇴 후에도 최대 3분간 캐시가 잔류합니다.
- **확신도**: 높음

### 8. `AnalysisStore` 및 `ScopedAnalysisStore` 락 부재
- **위치**: `guardian/web/analysis.py:75-97`, `guardian/web/app.py:90-104`
- **분류**: 동시성
- **문제**: `AnalysisStore._items`(`OrderedDict`)와 `ScopedAnalysisStore._stores`(`dict`)가 `threading.Lock` 없이 동기 FastAPI 스레드풀 워커에서 동시에 읽히고 수정됩니다.
- **재현 조건 및 결과**: 같은 사용자가 동시에 분석 요청과 `service_names()` 조회를 실행하면 `OrderedDict mutated during iteration` 오류가 날 수 있습니다.
- **확신도**: 중간

### 9. `gcloud_token_provider()` 캐시 갱신 락 부재
- **위치**: `guardian/web/llm.py:39-47`
- **분류**: 동시성
- **문제**: `cache = {"token": "", "at": 0.0}`에 `threading.Lock`이 없습니다.
- **재현 조건 및 결과**: 45분 TTL 만료 시점에 여러 LLM 요청이 동시에 들어오면 `gcloud auth print-access-token` 프로세스를 동시에 여러 번 실행하고 `cache`를 경합 갱신합니다.
- **확신도**: 중간

### 10. 일부 상태 변경 POST API의 `check_csrf` 미호출 (확인 필요)
- **위치**: `guardian/web/app.py:316` (`/api/agent/run`), `guardian/web/app.py:367, 385, 402, 408, 417`, `guardian/web/kb_api.py:142` (`/api/qa/ask`)
- **분류**: 보안
- **문제**: `changes_api.py`, `auth_api.py`, `kb_api.py`(후보 API)와 달리 `/api/agent/run` 등에는 `check_csrf(request)`가 호출되지 않습니다. 특히 `/api/agent/run`은 `"1-5 고쳐 줘"` 같은 요청으로 변경 요청(CR)을 생성할 수 있습니다.
- **재현 조건 및 결과**: 세션 쿠키의 `SameSite` 정책이 `Lax` 이상이면 일반적인 크로스 사이트 POST는 브라우저가 차단하지만, 동일 사이트 내 다른 출처나 예외 경로에서는 CSRF 방어가 약해질 수 있습니다. (`auth.py` 제외 규칙에 따라 세션 쿠키의 정확한 `SameSite` 설정은 확인 필요)
- **확신도**: 중간

### 11. `/api/projects` 미호출 시 검색 마스킹 프로젝트 목록 축소 (확인 필요)
- **위치**: `guardian/web/app.py:223-225`, `guardian/web/kb_api.py:259-266`
- **분류**: 보안
- **문제**: `known_projects` 람다가 `projects_cache()["items"]`를 읽는데, 로그인 후 사용자가 `/api/projects`를 호출하기 전에는 `items`가 `None`이므로 서버 기본 `project` 1개만 마스킹 대상에 포함됩니다.
- **재현 조건 및 결과**: 사용자가 프로젝트 목록을 불러오기 전에 챗봇에서 다른 프로젝트 ID를 포함해 질문해 웹 검색(`redact_for_search`)으로 넘어가면 해당 프로젝트 ID가 마스킹되지 않을 수 있습니다. (실제 웹 UI가 진입 시 항상 `/api/projects`를 먼저 부르는지 확인 필요)
- **확신도**: 중간

### 12. `ChatEngine._services_cached` 락 부재
- **위치**: `guardian/web/chat.py:140-144`
- **분류**: 동시성
- **문제**: `self._services`와 `self._services_at`을 락 없이 읽고 갱신합니다.
- **재현 조건 및 결과**: 같은 사용자가 동시에 두 개의 채팅 요청을 보내면 `list_services`가 중복 호출될 수 있습니다.
- **확신도**: 낮음

### 13. `ring(score)`의 `innerHTML` 사용
- **위치**: `guardian/web/static/app.js:52-57`
- **분류**: 화면
- **문제**: 파일 상단 주석("모든 텍스트는 textContent 로 넣어 HTML 주입을 막는다")과 달리 `ring()`에서 `wrap.innerHTML`로 SVG 문자열을 삽입합니다. 현재는 숫자 계산값(`r`, `c`, `v`)만 들어가므로 실제 XSS 위험은 없으나 일관성을 위해 `createElementNS`로 대체할 수 있습니다.
- **재현 조건 및 결과**: `score`가 숫자가 아닌 예상치 못한 값이어도 `Math.max(0, Math.min(100, score))`에서 `NaN`이 되어 SVG 속성 깨짐 정도로 그칩니다.
- **확신도**: 낮음

### 14. `/api/changes/{cr_id}/events` 단발성 SSE 종료 (확인 필요)
- **위치**: `guardian/web/changes_api.py:153-162`
- **분류**: 화면
- **문제**: `text/event-stream` 응답이지만 현재 `audit_log`를 한 번 전송한 뒤 즉시 제너레이터가 종료됩니다.
- **재현 조건 및 결과**: 브라우저의 `EventSource`가 연결할 경우 서버가 즉시 스트림을 닫아 주기적 재연결이 반복될 수 있습니다. (현재 프론트엔드에서 이 엔드포인트를 사용하는지 확인 필요)
- **확신도**: 낮음

### 15. 폴더 업로드 시 개별 파일 크기 초과 처리 방식 (확인 필요)
- **위치**: `guardian/web/app.py:385-394`, `guardian/upload.py`
- **분류**: 오류 처리
- **문제**: `analyze_upload()`는 파일 개수가 `MAX_FILES * 3`을 넘을 때만 `413`을 반환하고, 각 파일은 `MAX_FILE_BYTES + 1`까지 읽어 `parse_files()`에 넘깁니다.
- **재현 조건 및 결과**: 1MB를 초과하는 파일이 여러 개 올라올 때 서버 메모리에 `MAX_FILES * 3 * 1MB` 수준까지 적재된 뒤 처리되며, 사용자에게 HTTP 오류 대신 경고 메시지로만 보일 수 있습니다. (의도한 UX인지 확인 필요)
- **확신도**: 낮음
