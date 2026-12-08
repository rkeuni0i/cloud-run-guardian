# Cloud Run Guardian — 공개 데모 컨테이너
#   docker build -t guardian .
#   docker run --rm -p 8080:8080 guardian        → http://127.0.0.1:8080
#
# 이 이미지는 공개 데모(--demo-only)로만 켜진다: 데모 데이터 · LLM 없음 · 로그인 없음 · 실제 실행 없음.
# 클라우드 자격 증명·gcloud 를 넣지 않는다. 기록(SQLite)은 컨테이너 안 /tmp 에만 남고 재시작하면 사라진다.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 의존성 먼저 (코드만 바뀌면 이 층은 다시 받지 않음)
COPY requirements.txt .
RUN pip install -r requirements.txt

# 실행에 필요한 것만: 코드 · 지식베이스 · 데모 데이터(tests/fixtures)
COPY guardian/ guardian/
COPY knowledge_base/ knowledge_base/
COPY tests/fixtures/ tests/fixtures/

# root 가 아닌 사용자로 실행, 앱 파일은 읽기만 가능
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin guardian
USER 10001

ENV GUARDIAN_DB=/tmp/guardian.db \
    GUARDIAN_HOST=0.0.0.0 \
    PORT=8080
EXPOSE 8080

CMD ["python", "-m", "guardian", "web", "--demo-only"]
