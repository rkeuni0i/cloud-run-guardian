"""웹 챗봇 API 테스트 — 가짜 gcloud(runner)를 끼워 실제 클라우드 없이 검증한다."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from guardian.web.app import create_app

FIX = Path(__file__).parent / "fixtures"


def read(*parts):
    return json.loads(FIX.joinpath(*parts).read_text(encoding="utf-8"))


class FakeGcloud:
    """run services list / describe / get-iam-policy 만 흉내 낸다. 호출 기록을 남긴다."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail
        self.services = {n: read(n, "service.json") for n in ("cafe-core", "gemini-chat")}

    def __call__(self, args):
        self.calls.append(args)
        if self.fail:
            raise RuntimeError("Reauthentication failed")
        if args[:2] == ["projects", "list"]:
            return [{"projectId": "sample-project-01", "name": "sample-project-01"},
                    {"projectId": "other-project-01", "name": "Other"}]
        if args[:3] == ["run", "services", "list"]:
            return list(self.services.values())
        if args[:3] == ["run", "services", "describe"]:
            return self.services[args[3]]
        if args[:3] == ["run", "services", "get-iam-policy"]:
            return read(args[3], "iam-policy.json")
        raise AssertionError(f"예상치 못한 gcloud 호출: {args}")


def client(fake=None):
    fake = fake or FakeGcloud()
    return TestClient(create_app("sample-project-01", runner=fake)), fake


def chat(c, message, public=()):
    r = c.post("/api/chat", json={"message": message, "public": list(public)})
    assert r.status_code == 200
    return r.json()["messages"]


def types(msgs):
    return [m["type"] for m in msgs]


def test_index_and_security_headers():
    c, _ = client()
    r = c.get("/")
    assert r.status_code == 200 and "Cloud Run Guardian" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert c.get("/static/app.js").status_code == 200


def test_greeting_does_not_call_gcloud():
    c, fake = client()
    msgs = chat(c, "")
    assert types(msgs) == ["text", "suggestions"] and fake.calls == []


def test_rule_question_answers_without_gcloud():
    c, fake = client()
    msgs = chat(c, "IAM-02가 뭐야?")
    assert types(msgs) == ["rule"] and msgs[0]["rule_id"] == "IAM-02"
    assert "마스터키" in msgs[0]["analogy"] and fake.calls == []


def test_demo_before_shows_four_issues_with_fixes():
    c, fake = client()
    msgs = chat(c, "데모")
    report = next(m for m in msgs if m["type"] == "report")
    failed = [f for f in report["findings"] if not f["passed"]]
    assert report["mode"] == "demo" and len(failed) == 4
    assert failed[0]["rule_id"] == "DATA-01"                     # CRITICAL 이 맨 앞
    assert failed[0]["explain"]["commands"]                      # 제안 명령 포함
    assert fake.calls == []                                      # 데모는 gcloud 안 씀
    assert "AQ.A" not in json.dumps(msgs)                        # 비밀 값은 응답에 없음


def test_list_and_scan_live_service():
    c, fake = client()
    assert "services" in types(chat(c, "내 서비스 목록 보여줘"))
    msgs = chat(c, "cafe-core 점검해줘", public=["cafe-core"])
    report = next(m for m in msgs if m["type"] == "report")
    assert report["service"] == "cafe-core" and report["is_public_declared"] is True
    assert report["score"] == 100.0
    # 읽기 전용 호출만
    assert {a[2] for a in fake.calls} <= {"list", "describe", "get-iam-policy"}


def test_overview_scans_all_services():
    c, _ = client()
    msgs = chat(c, "전체 점검해줘")
    ov = next(m for m in msgs if m["type"] == "overview")
    assert sorted(i["name"] for i in ov["items"]) == ["cafe-core", "gemini-chat"]


def test_unknown_service_name_is_never_sent_to_gcloud():
    """목록에 없는 이름(명령 주입 시도 포함)은 gcloud 인자로 쓰이지 않는다."""
    c, fake = client()
    chat(c, "evil-svc; rm -rf / 점검해줘")
    assert all("evil-svc" not in " ".join(a) for a in fake.calls)
    assert not any(a[2] == "describe" for a in fake.calls)


def test_gcloud_failure_shows_friendly_error():
    c, _ = client(FakeGcloud(fail=True))
    msgs = chat(c, "내 서비스 목록 보여줘")
    assert msgs[0]["type"] == "error" and "gcloud auth login" in msgs[0]["text"]


def test_message_length_is_limited():
    c, _ = client()
    r = c.post("/api/chat", json={"message": "a" * 501})
    assert r.status_code == 422


# ------------------------------------------------------------ 그래프 + 업로드 + 포커스 챗봇

def nodes(tree):
    yield tree
    for c in tree.get("children", []):
        yield from nodes(c)


def test_projects_list_and_unknown_project_rejected():
    c, _ = client()
    ids = [p["id"] for p in c.get("/api/projects").json()["items"]]
    assert ids == ["sample-project-01", "other-project-01"]
    r = c.post("/api/analyze/project", json={"project": "not-my-project", "public": []})
    assert r.status_code == 400


def test_analyze_project_builds_category_tree():
    c, fake = client()
    g = c.post("/api/analyze/project", json={"project": "sample-project-01", "public": []}).json()["graph"]
    assert g["kind"] == "root" and [x["category"] for x in g["children"]] == ["IAM", "NETWORK", "DATA", "SUPPLY", "OPS"]
    # 프로젝트 → 영역 → 규칙 → 서비스
    iam01 = next(n for n in nodes(g) if n["id"] == "r-IAM-01")
    assert {x["service"] for x in iam01["children"] if x["kind"] == "finding"} == {"cafe-core", "gemini-chat"}
    leaf = iam01["children"][0]
    assert leaf["detail"]["risk"] and leaf["detail"]["steps"] and leaf["detail"]["commands"]
    assert {a[2] for a in fake.calls if a[0] == "run"} <= {"list", "get-iam-policy"}


def test_upload_fixture_folder():
    c, fake = client()
    files, paths = [], []
    for p in sorted(FIX.rglob("*.json")):
        files.append(("files", (p.name, p.read_bytes(), "application/json")))
        paths.append("myfolder/" + str(p.relative_to(FIX)).replace("\\", "/"))
    files.append(("files", ("notes.txt", b"hello", "text/plain")))
    paths.append("myfolder/notes.txt")
    r = c.post("/api/analyze/upload", files=files, data={"paths": paths, "public": ""})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stats"]["services"] == 4 and body["stats"]["iam_files"] == 4 and body["stats"]["skipped"] == 1
    assert body["source"]["label"] == "폴더 · myfolder"
    assert fake.calls == []                                   # 업로드는 클라우드에 접속하지 않음
    assert "AQ.A" not in json.dumps(body)                     # 비밀 값은 응답에 없음


def test_upload_without_iam_skips_iam01():
    c, _ = client()
    svc = (FIX / "cafe-core" / "service.json").read_bytes()
    body = c.post("/api/analyze/upload", files=[("files", ("svc.json", svc, "application/json"))],
                  data={"paths": ["x/svc.json"]}).json()
    assert not any(n.get("rule_id") == "IAM-01" for n in nodes(body["graph"]))
    assert any("IAM-01" in w for w in body["warnings"])


def test_rerun_with_public_changes_result_without_gcloud():
    c, fake = client()
    a = c.post("/api/analyze/demo", json={"analysis_id": "", "public": []}).json()
    before = a["graph"]["score"]
    n_calls = len(fake.calls)
    b = c.post("/api/analyze/rerun", json={"analysis_id": a["analysis_id"],
                                           "public": ["cafe-core", "gemini-chat", "syncspace-360"]}).json()
    assert b["graph"]["score"] > before and len(fake.calls) == n_calls


def test_focus_chat_answers_fix_and_risk():
    c, fake = client()
    a = c.post("/api/analyze/demo", json={"analysis_id": "", "public": []}).json()
    focus = {"analysis_id": a["analysis_id"], "rule_id": "DATA-01", "service": "gemini-chat"}
    msgs = c.post("/api/chat", json={"message": "어떻게 고쳐?", "focus": focus}).json()["messages"]
    assert "commands" in types(msgs)
    cmds = next(m for m in msgs if m["type"] == "commands")["items"]
    assert any("--set-secrets=GEMINI_API_KEY=GEMINI_API_KEY:1" in x for x in cmds)
    risk = c.post("/api/chat", json={"message": "왜 위험해?", "focus": focus}).json()["messages"]
    assert any("예상 위험" in m.get("text", "") for m in risk)
    assert fake.calls == []


def test_service_view_and_summaries():
    """서비스별 보기: 프로젝트 → 서비스 → 취약점. 서비스별 점수로 '어느 서비스에 무슨 문제'인지 바로 보인다."""
    c, _ = client()
    body = c.post("/api/analyze/demo", json={"analysis_id": "", "public": []}).json()
    names = [s["name"] for s in body["services"]]
    assert set(names) == {"cafe-core", "gemini-chat", "syncspace-360", "minutes-agent"}
    gem = next(s for s in body["services"] if s["name"] == "gemini-chat")
    assert gem["worst"] == "CRITICAL" and gem["failed"] == 4
    tree = body["graph_service"]
    svc_nodes = {n["label"]: n for n in tree["children"]}
    assert svc_nodes["gemini-chat"]["kind"] == "service"
    leaves = [x for x in svc_nodes["gemini-chat"]["children"] if x["kind"] == "finding"]
    assert leaves[0]["rule_id"] == "DATA-01" and leaves[0]["label_type"] == "rule"
    assert leaves[0]["detail"]["commands"]


def test_chat_declares_public_service():
    """'OO은 일부로(일부러) 공개한 서비스야' → 공개 지정 + 공개 기준으로 다시 판정."""
    c, _ = client()
    for msg in ["cafe-core은 일부로 공개한 서비스야.", "cafe-core는 일부러 공개한 거야", "cafe-core 공개 웹이야"]:
        msgs = chat(c, msg)
        assert msgs[0] == {"type": "set_public", "service": "cafe-core", "value": True}, msg
        report = next(m for m in msgs if m["type"] == "report")
        assert report["is_public_declared"] is True
        assert all(f["passed"] for f in report["findings"] if f["rule_id"] in ("IAM-01", "NET-01"))


def test_chat_removes_public_declaration():
    c, _ = client()
    msgs = chat(c, "cafe-core 공개 해제", public=["cafe-core"])
    assert msgs[0] == {"type": "set_public", "service": "cafe-core", "value": False}
    report = next(m for m in msgs if m["type"] == "report")
    assert report["is_public_declared"] is False
    assert not next(f for f in report["findings"] if f["rule_id"] == "IAM-01")["passed"]


def test_plain_scan_is_not_mistaken_for_public():
    c, _ = client()
    assert types(chat(c, "cafe-core 점검해줘"))[0] == "text"   # set_public 아님


def test_version_matches_pyproject():
    """패키지·API 명세 버전이 pyproject.toml 과 같아야 한다 (릴리즈 노트 버전과 함께 올린다)."""
    import re
    from pathlib import Path

    import guardian
    toml = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")   # 3.10 엔 tomllib 없음
    assert guardian.__version__ == re.search(r'^version = "([^"]+)"', toml, re.M).group(1)
    notes = (Path(__file__).resolve().parents[1] / "docs/04-test-release/RELEASE-NOTES.md").read_text(encoding="utf-8")
    major_minor = ".".join(guardian.__version__.split(".")[:2])
    assert f"## v{major_minor} " in notes

