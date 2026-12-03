// 관리자 에이전트 · 5대 위험 (기획안 12장: 에이전트 진행 상황 · '5대 위험' 보기 · 담당 에이전트 검토 의견)
// app.js 의 el / rich / ring / sevBadge / addChat / switchTab / graph / showDetail / crumb / redraw / setView 와
// kb.js 의 qaCard / md 를 쓴다. 모든 텍스트는 textContent 로 넣는다.
"use strict";

const AGENT_LABEL = {
  supervisor: "관리자", collect_inventory: "자원 수집", visibility_agent: "① 가시성", misconfig_agent: "② 구성",
  access_agent: "③ 액세스", workload_agent: "④ 워크로드", compliance_agent: "⑤ 규정 준수",
  qa_agent: "지식 답변", permission_change_agent: "권한변경",
};
const STATUS_KO = { pass: "통과", fail: "위반", manual: "수동 확인", na: "해당 없음", error: "오류" };
const RISK_KO = { low: "낮음", medium: "중간", high: "높음", critical: "매우 높음" };
const PRIO_SEV = { P0: "CRITICAL", P1: "HIGH", P2: "MEDIUM" };

// ---------------------------------------------------------------- 어떤 채팅을 관리자 에이전트에게 보낼까
function wantsAgent(msg) {
  if (/5대\s*위험|체크리스트|담당\s*에이전트/.test(msg)) return true;
  if (/(가시성|구성|액세스|권한|워크로드|규정|로그|감사|알림|리전|암호화|증적).*(점검|봐|괜찮|어때|확인|상태)/.test(msg)) return true;
  if (state.risk && (/(?<![\d.-])[1-5]-\d{1,2}(?!\d)/.test(msg) || /고쳐|개선\s*요청|조치해/.test(msg))) return true;
  // 직접 변경 요청 → 관리자 → 권한변경 에이전트 ("어떻게 고쳐?" 같은 질문은 기존 챗봇이 답한다)
  if (/(고쳐|고정해|열어|막아|바꿔|교체해|옮겨|켜|꺼|제한해)\s*줘|개선\s*요청/.test(msg)) return true;
  return false;
}

const AREA_AGENTS = ["visibility_agent", "misconfig_agent", "access_agent", "workload_agent", "compliance_agent"];

// ---------------------------------------------------------------- 실행 (SSE)
async function runAgent(request, { demo, service } = {}) {
  if (state.busy) return;
  demo = demo ?? (/데모/.test(request) || (!!state.risk && state.risk.demo && !/실제|프로젝트/.test(request)));
  const req = /^5대\s*위험\s*데모$/.test(request.trim()) ? "5대 위험 전체 점검해 줘" : request;
  // service: "" = 전체 서비스, 이름 = 그 서비스만, undefined = 같은 대화의 이전 범위 그대로 (후속 요청)
  if (demo) service = "";
  const scope = service === undefined ? (state.risk && state.risk.service) || "" : service;
  switchTab("chat");
  addChat("user", el("div", { class: "bubble" }, scope && service !== undefined ? `${request} (서비스: ${scope})` : request));
  const steps = el("ul", { class: "agent-steps" });
  // 진행 막대: 자원 수집 0~45% · 담당 에이전트 45~90% · 통합·답변 90~100%
  const fill = el("i");
  const pct = el("span", { class: "pct" }, "0%");
  const timer = el("span", { class: "muted small" }, "0초");
  const phase = el("div", { class: "small" }, "요청을 해석하는 중…");
  const bar = el("div", { class: "agent-bar" }, el("div", { class: "track" }, fill), pct);
  const box = addChat("bot", el("div", { class: "bubble agent-progress" },
    el("div", { class: "row-between" }, el("span", { class: "muted small" }, demo ? "관리자 에이전트 · 데모 데이터"
      : `관리자 에이전트 · ${state.project || $("project-select").value}${scope ? ` · 서비스 ${scope}` : ""}`), timer),
    bar, phase,
    el("details", { class: "agent-log" }, el("summary", {}, "자세한 진행 기록"), steps)));
  const started = Date.now();
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    timer.textContent = `${s}초 · ${demo ? "데모는 몇 초" : scope ? "서비스 하나는 보통 5~10초" : "처음 점검은 보통 10~20초, 3분 안에 다시 하면 몇 초"}`;
  }, 500);
  let total = 5, doneAgents = 0, percent = 0;
  const setPct = (v) => { percent = Math.max(percent, Math.min(100, v)); fill.style.width = `${percent}%`; pct.textContent = `${Math.round(percent)}%`; };
  const lines = new Map();
  const progress = (ev) => {
    if (ev.node === "collect_inventory") {
      setPct(5 + (ev.progress ?? 0) * 40);
      phase.textContent = `공통 자원 수집 · ${ev.text}`;
    } else if (ev.node === "supervisor" && /배분/.test(ev.text)) {
      const m = /(\d+)개 담당/.exec(ev.text); if (m) total = Number(m[1]);
      setPct(45); phase.textContent = ev.text;
    } else if (/_agent$/.test(ev.node) && AREA_AGENTS.includes(ev.node)) {
      if (ev.done) { doneAgents += 1; setPct(45 + (doneAgents / Math.max(1, total)) * 45); }
      phase.textContent = `${AGENT_LABEL[ev.node] || ev.node} · ${ev.text}`;
    } else if (ev.node === "supervisor") {
      if (doneAgents) setPct(92);
      phase.textContent = ev.text;
    } else {
      phase.textContent = `${AGENT_LABEL[ev.node] || ev.node} · ${ev.text}`;
    }
    const key = ev.node === "supervisor" ? `${ev.node}-${lines.size}` : ev.node;
    let li = lines.get(key);
    if (!li) { li = el("li"); lines.set(key, li); steps.append(li); }
    li.textContent = `${AGENT_LABEL[ev.node] || ev.node} · ${ev.text}`;
    li.classList.toggle("done", !!ev.done);
    scrollChat();
  };
  const ctrl = new AbortController();
  state.busy = true; setChatBusy(true, ctrl); $("agent-btn").disabled = true;
  let result = null;
  try {
    const sameScope = state.risk && !!state.risk.demo === !!demo && (state.risk.service || "") === scope;
    const body = { request: req, project: state.project || $("project-select").value || null, public: [...publicSet],
      thread_id: sameScope ? state.risk.thread_id : null, demo, service: service === undefined ? null : service };
    const token = await csrf();
    const res = await fetch("/api/agent/run", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": token }, body: JSON.stringify(body), signal: ctrl.signal });
    if (!res.ok) {
      let d = null; try { d = await res.json(); } catch { /* 본문 없음 */ }
      const err = new Error((d && d.detail) || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        const line = chunk.split("\n").find((l) => l.startsWith("data: "));
        if (!line) continue;
        const ev = JSON.parse(line.slice(6));
        if (ev.type === "progress") progress(ev);
        else if (ev.type === "error") throw new Error(ev.text);
        else if (ev.type === "result") result = ev;
      }
    }
    if (!result) throw new Error("결과를 받지 못했어요");
    setPct(100); phase.textContent = `완료 · ${Math.round((Date.now() - started) / 1000)}초`;
    renderAgentResult(result);
  } catch (e) {
    phase.textContent = e.name === "AbortError" ? "멈췄어요" : "중단됨";
    if (e.name === "AbortError") { /* 사용자가 멈춤 */ } else
    if (e.status === 401) {
      // 세션이 끝난 경우: 30분 동안 사용이 없었거나, Google 로그인 후 약 1시간이 지나 접근 토큰이 만료됐거나, 다른 탭에서 로그아웃함
      addChat("bot", el("div", { class: "bubble error" },
        "로그인이 끝나서 요청을 보내지 못했어요. 30분 동안 사용이 없거나 Google 로그인 후 약 1시간이 지나면 보안을 위해 자동으로 끝나요. ",
        el("a", { href: "/login" }, "다시 로그인")));
    } else {
      addChat("bot", el("div", { class: "bubble error" }, rich(`관리자 에이전트 실행에 실패했어요: ${e.message}`)));
    }
  } finally {
    clearInterval(tick);
    state.busy = false; setChatBusy(false); $("agent-btn").disabled = false;
    box.querySelector(".agent-progress").classList.add("finished");
  }
}

// ---------------------------------------------------------------- 결과
function renderAgentResult(r) {
  const wrap = el("div", { class: "stack" });
  if (r.report) {
    state.risk = r;
    appendAll(wrap, reportCard(r));
    if (r.report.answered_by && r.report.answered_by !== "code") appendAll(wrap, aiTag("요약은 AI 생성 · 판정은 점검 툴"), el("div", { class: "bubble" }, rich(r.answer)));
    setView("risk");
  } else if (r.qa) {
    appendAll(wrap, qaCard(r.qa));
  } else if (r.change_results && r.change_results.length) {
    appendAll(wrap, changeCard(r.change_results[r.change_results.length - 1]));
  } else {
    appendAll(wrap, el("div", { class: "bubble" }, rich(r.answer || "")));
  }
  if (r.report && r.change_results && r.change_results.length) appendAll(wrap, changeCard(r.change_results[r.change_results.length - 1]));
  if (r.thread_id && state.risk && state.risk.thread_id !== r.thread_id && !r.report) state.risk.thread_id = r.thread_id;
  addChat("bot", wrap);
}

function areaRows(report, onPick) {
  return el("div", { class: "list" }, Object.entries(report.by_area).map(([area, a]) => el("button", {
    type: "button", class: "row-btn", onclick: () => onPick(area),
  }, el("span", { class: `pill ${scoreCls(a.score)}` }, a.score == null ? "-" : a.score.toFixed(0)),
  el("div", { class: "grow" }, el("div", {}, `${(AGENT_LABEL[a.agent] || "").split(" ")[0]} ${a.label}`),
    el("div", { class: "muted small" }, `위반 ${a.counts.fail} · 수동 ${a.counts.manual} · 통과 ${a.counts.pass} · 위험도 ${RISK_KO[a.risk] || a.risk}`)))));
}

function priorityRows(report, limit) {
  return el("ol", { class: "prio" }, report.priorities.slice(0, limit).map((p) => el("li", {},
    el("button", { type: "button", class: "linkish", onclick: () => { setView("risk"); graph.select(`ri-${p.item_id}`); } },
      `${p.item_id} ${p.title}`),
    el("span", { class: `sev ${PRIO_SEV[p.priority]}` }, p.priority),
    p.adjust_reason ? el("span", { class: "muted small" }, ` (${p.base_priority}→${p.priority}: ${p.adjust_reason})`) : null,
    el("div", { class: "muted small" }, p.evidence))));
}

function reportCard(r) {
  const rep = r.report;
  return el("div", { class: "mini-card agent-report" },
    el("div", { class: "d-head" }, ring(rep.score), el("div", {},
      el("div", { class: "muted small" }, r.demo ? "5대 위험 점검 · 데모" : r.service ? "5대 위험 점검 · 서비스 하나" : "5대 위험 점검"),
      el("h3", { class: "mono" }, r.service ? `${r.project} · ${r.service}` : r.project),
      el("div", { class: "muted small" }, `위반 ${rep.counts.fail} · 수동 확인 ${rep.counts.manual} · 통과 ${rep.counts.pass} · 해당 없음 ${rep.counts.na}`
        + (r.service ? " · 서비스 관련 항목만 (프로젝트 공통 항목은 '전체 서비스'로)" : "")))),
    areaRows(rep, (area) => { setView("risk"); graph.select(`ra-${area}`); }),
    rep.priorities.length ? el("div", {}, el("h4", {}, "가장 먼저 볼 것"), priorityRows(rep, 3)) : el("p", { class: "ok-msg" }, "위반 항목이 없어요."),
    rep.correlations.length ? el("div", { class: "box warn" }, el("h4", {}, icon("radar"), "영역 간 연관 위험"),
      el("ul", {}, rep.correlations.map((c) => el("li", {}, el("b", {}, `${c.kind} (${c.items.join(" + ")}) `), c.text)))) : null,
    el("div", { class: "actions" },
      el("button", { type: "button", class: "btn small", onclick: () => setView("risk") }, "그래프에서 5대 위험 보기"),
      rep.priorities.length ? el("button", { type: "button", class: "btn small ghost",
        onclick: () => runAgent(`${rep.priorities[0].item_id} 고쳐 줘`) }, icon("key"), `${rep.priorities[0].item_id} 개선 요청 만들기`) : null),
    el("div", { class: "muted small" }, `해석: 담당 에이전트 ${[...new Set(Object.values(rep.by_area).map((a) => a.interpreted_by))].join(", ")} · `
      + "판정은 점검 툴(코드)이 하고 아무것도 바꾸지 않았어요."));
}

function draftRow(d) {
  const target = Object.entries(d.target || {}).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join(" · ");
  return el("li", {}, el("b", {}, d.label || d.change_type || "변경 요청"),
    d.risk ? el("span", { class: `risk-tag r-${d.risk}` }, d.risk) : null,
    d.allowlisted ? null : el("span", { class: "muted small" }, " (1차 허용 목록 밖 — 계획·요청서만)"),
    target ? el("div", { class: "muted small mono" }, target) : null,
    d.reason ? el("div", { class: "muted small" }, d.reason) : null);
}

function changeCard(res) {
  const reqs = res.requests || [];
  if (typeof refreshCrCount === "function") refreshCrCount();
  return el("div", { class: "mini-card" },
    el("div", { class: "qa-head" }, el("span", { class: "src none" }, "권한변경 에이전트")),
    el("div", {}, rich(res.message)),
    reqs.length ? el("div", { class: "list" }, reqs.map((r) => el("button", { type: "button", class: "row-btn", onclick: () => openChange(r.id) },
      riskTag(r.review_risk || (r.status === "admin_request" ? "조직" : null)),
      el("div", { class: "grow" }, el("div", {}, `${r.label || "변경 요청"} ${r.direction ? DIR_ICON[r.direction] : ""}`),
        el("div", { class: "muted small" }, `${r.id} · ${r.status_label}${r.duplicate ? " · 이미 있던 요청 (새로 만들지 않음)" : ""}${r.note ? ` · ${r.note}` : ""}`)),
      el("span", { class: "muted small" }, "열기 ›"))))
      : el("ul", { class: "drafts" }, (res.drafts || []).slice(0, 12).map(draftRow)));
}

// ---------------------------------------------------------------- 상세 패널 (5대 위험 보기)
function showRiskOverview() {
  const r = state.risk;
  if (!r) return;
  const rep = r.report;
  setFocus(null);
  showDetail(
    el("div", { class: "d-head" }, ring(rep.score), el("div", {},
      el("div", { class: "muted small" }, `관리자 에이전트 통합 결과${r.demo ? " · 데모" : ""}${r.service ? " · 서비스 관련 항목만" : ""}`),
      el("h2", { class: "mono" }, r.service ? `${r.project} · ${r.service}` : r.project),
      el("div", { class: "muted small" }, "점수 = 체크리스트 우선순위로 가중한 통과율 (P0 3 · P1 2 · P2 1, 수동·해당 없음 제외)"))),
    el("h3", {}, "5대 위험 담당 에이전트"),
    areaRows(rep, (area) => graph.select(`ra-${area}`)),
    rep.priorities.length ? el("div", {}, el("h3", {}, `위반 ${rep.priorities.length}개 (우선순위 순)`), priorityRows(rep, 10)) : null,
    rep.correlations.length ? el("div", { class: "box warn" }, el("h4", {}, icon("radar"), "영역 간 연관 위험 (관리자 통합 규칙)"),
      el("ul", {}, rep.correlations.map((c) => el("li", {}, el("b", {}, `${c.kind} `), c.text)))) : null,
    rep.manual.length ? el("div", {}, el("h3", {}, `사람이 확인할 항목 ${rep.manual.length}개`),
      el("ul", { class: "small" }, rep.manual.map((m) => el("li", {}, el("button", { type: "button", class: "linkish", onclick: () => graph.select(`ri-${m.item_id}`) },
        `${m.item_id} ${m.title}`), ` — ${m.evidence}`)))) : null,
    el("p", { class: "muted small" }, `변경 추천 초안 ${rep.recommendations.length}개 · 아무것도 실행하지 않았어요.`));
}

function showRiskNode(node, path) {
  const info = node.risk;
  if (info.type === "root") return showRiskOverview();
  setFocus(null);
  if (info.type === "area") {
    const rv = info.review;
    return showDetail(crumb(path),
      el("div", { class: "muted small" }, `${AGENT_LABEL[rv.agent] || rv.agent} 담당 에이전트 · 해석 ${rv.interpreted_by}`),
      el("h2", {}, node.label),
      el("div", { class: "sev-row" }, el("span", { class: `risk-tag r-${rv.risk}` }, `위험도 ${RISK_KO[rv.risk] || rv.risk}`),
        ...Object.entries(info.counts).filter(([, n]) => n).map(([s, n]) => el("span", { class: "chip-static" }, `${STATUS_KO[s]} ${n}`))),
      el("div", { class: "box analogy" }, el("h4", {}, "담당 에이전트 검토 의견"), el("p", {}, rv.summary)),
      rv.priority_notes && rv.priority_notes.length ? el("ul", { class: "small" }, rv.priority_notes.map((t) => el("li", {}, t))) : null,
      el("div", { class: "list" }, node.children.map((c) => el("button", { type: "button", class: "row-btn", onclick: () => graph.select(c.id) },
        el("span", { class: `sev ${c.manual ? "MANUAL" : c.failed ? c.severity : "PASS"}` }, c.badge),
        el("span", { class: "grow" }, c.label)))));
  }
  const c = info.check;
  if (info.type === "resource") {
    return showDetail(crumb(path), el("div", { class: "muted small" }, `${c.item_id} ${c.title} · 관련 자원`),
      el("h2", { class: "mono" }, info.resource), el("div", { class: "evidence" }, c.evidence),
      el("div", { class: "actions" }, el("button", { type: "button", class: "btn ghost", onclick: () => graph.select(`ri-${c.item_id}`) }, "항목으로 돌아가기")));
  }
  const facts = JSON.stringify(c.facts || {}, null, 2);
  showDetail(crumb(path),
    el("div", { class: "d-title" }, el("span", { class: `sev ${node.manual ? "MANUAL" : node.failed ? node.severity : "PASS"}` }, node.badge),
      el("span", { class: "muted mono" }, `체크리스트 ${c.item_id} · ${c.tool}`)),
    el("h2", {}, c.title),
    el("div", {}, el("h4", {}, "근거 (점검 툴이 확인한 사실)"), el("div", { class: "evidence" }, c.evidence)),
    (c.facts && c.facts.unavailable && c.facts.unavailable.reason) ? el("div", { class: "box impact" },
      el("h4", {}, icon("info"), "확인하지 못한 이유와 해결 방법"),
      el("p", {}, c.facts.unavailable.reason), el("p", {}, el("b", {}, "해결: "), c.facts.unavailable.fix)) : null,
    info.note ? el("div", { class: "box okcase" }, el("h4", {}, "담당 에이전트의 우선순위 조정"),
      el("p", {}, `${info.base_priority} → ${info.note.priority}: ${info.note.reason}`)) : null,
    info.why ? el("div", { class: "box risk" }, el("h4", {}, icon("alert"), "왜 필요한가"), el("p", {}, info.why)) : null,
    (c.resources || []).length ? el("div", {}, el("h4", {}, `관련 자원 ${c.resources.length}개`),
      el("ul", { class: "small mono" }, c.resources.slice(0, 20).map((x) => el("li", {}, x)))) : null,
    info.recommendations.length ? el("div", { class: "box fix" }, el("h4", {}, icon("tool"), `변경 추천 초안 ${info.recommendations.length}개 (실행 아님)`),
      el("ul", { class: "drafts" }, info.recommendations.map(draftRow))) : null,
    el("details", {}, el("summary", {}, "툴이 모은 데이터(facts) 보기"), el("pre", { class: "facts" }, facts)),
    el("div", { class: "actions" },
      el("button", { type: "button", class: "btn ghost", onclick: () => runAgent(`${c.item_id}는 왜 필요해?`) }, icon("book"), "이 항목은 왜 필요해?"),
      node.failed ? el("button", { type: "button", class: "btn", onclick: () => runAgent(`${c.item_id} 고쳐 줘`) }, icon("key"), "개선 요청 만들기") : null),
    el("div", { class: "muted small" }, `점검 시각 ${c.checked_at.replace("T", " ").slice(0, 16)} · 조회만 했어요.`));
}

// ---------------------------------------------------------------- 버튼
$("agent-btn").addEventListener("click", () => {
  const service = $("service-select").value || "";        // 위 '서비스' 선택: 전체 또는 서비스 하나
  runAgent(service ? `${service} 5대 위험 점검해 줘` : "5대 위험 전체 점검해 줘", { demo: false, service });
});
if ($("agent-demo-link")) $("agent-demo-link").addEventListener("click", () => runAgent("5대 위험 데모", { demo: true }));
