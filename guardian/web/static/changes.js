// 변경 요청함 · 승인 화면 (기획안 12장 ①~④)
// app.js 의 el / rich / commandBlock / switchTab / toastError, kb.js 의 kbFetch / postCSRF / askKnowledge 를 쓴다.
"use strict";

const CR_GROUP_LABEL = { pending: "승인 대기", in_progress: "진행 중", done: "완료", closed: "거절·보류" };
const DIR_ICON = { improves: "↑", neutral: "–", degrades: "↓" };   // 보안 방향: 높임 · 그대로 · 낮춤
const cr = { group: "pending", open: null };

function riskTag(risk) { return risk ? el("span", { class: `risk-tag r-${risk}` }, risk) : null; }
const jsonText = (v) => (typeof v === "string" ? v : JSON.stringify(v, null, 1));

async function refreshCrCount() {
  try {
    const d = await kbFetch("/api/changes?group=pending");
    $("cr-count").hidden = !d.counts.pending; $("cr-count").textContent = String(d.counts.pending || 0);
  } catch { /* 무시 */ }
}

document.querySelectorAll("#cr-filter .seg-btn").forEach((b) => b.addEventListener("click", () => {
  cr.group = b.dataset.group;
  document.querySelectorAll("#cr-filter .seg-btn").forEach((x) => { const on = x === b; x.classList.toggle("active", on); x.setAttribute("aria-pressed", String(on)); });
  loadChanges();
}));

async function loadChanges(notice) {
  const list = $("cr-list");
  const detail = $("cr-detail");
  detail.textContent = "";
  if (notice) detail.append(notice);
  list.textContent = "불러오는 중…";
  try {
    const d = await kbFetch(`/api/changes?group=${cr.group}`);
    document.querySelectorAll("#cr-filter .seg-btn").forEach((x) => { x.textContent = `${CR_GROUP_LABEL[x.dataset.group]} ${d.counts[x.dataset.group] || 0}`; });
    $("cr-count").hidden = !d.counts.pending; $("cr-count").textContent = String(d.counts.pending || 0);
    list.textContent = "";
    if (!d.items.length) { list.append(el("p", { class: "muted" }, `${CR_GROUP_LABEL[cr.group]} 요청이 없어요.`)); return; }
    d.items.forEach((c) => list.append(el("button", { type: "button", class: "row-btn", onclick: () => openChange(c.id) },
      riskTag(c.risk),
      el("div", { class: "grow" },
        el("div", {}, c.label || "변경 요청", c.direction ? el("span", { class: "muted small" }, ` ${DIR_ICON[c.direction] || ""}`) : null),
        el("div", { class: "muted small" }, `${c.id} · ${c.source === "user" ? "사용자 요청" : `${c.recommended_by || "담당"} 추천`}`
          + `${c.from_item ? ` · 체크리스트 ${c.from_item}` : ""} · ${c.status_label}${c.demo ? " · 데모" : ""}`),
        c.target && Object.keys(c.target).length ? el("div", { class: "muted small mono" }, Object.values(c.target).join(", ")) : null))));
  } catch (e) { list.textContent = ""; list.append(el("p", { class: "bubble error" }, `요청함을 불러오지 못했어요: ${e.message}`)); }
}

function steps(title, items) {
  return el("div", {}, title ? el("h4", {}, title) : null, el("div", { class: "cmd-list" }, items.map((s) => el("div", {},
    el("div", { class: "muted small" }, s.title + (s.note ? ` — ${s.note}` : "")),
    s.command.startsWith("<") ? el("div", { class: "box okcase small" }, s.command.replace(/^<|>$/g, "")) : commandBlock(s.command)))));
}

// ---------------------------------------------------------------- 검토 내용 (한눈에 → 자세히)
// 읽는 순서: ① 한눈에 (무엇이 → 어떻게, 핵심 표시 4개) ② 왜 바꾸나요 ③ 영향 ④ (접힘) 되돌리기·명령·기술 정보
const KEY_KO = { logging: "로깅", enabled: "사용 설정", service_account: "실행 서비스 계정", image: "이미지", max_instances: "최대 인스턴스",
  public_access_prevention: "공개 방지", uniform_bucket_level_access: "균일 액세스", ingress: "ingress(입구)", invokers: "호출 허용 대상",
  env: "환경변수", secret: "시크릿", evaluation_mode: "평가 방식", enforcement_mode: "적용 방식", services: "서비스", role: "역할", members: "대상" };
function valKo(v) {
  if (v === true) return "켜짐";
  if (v === false) return "꺼짐";
  if (v === null || v === undefined || v === "") return "없음";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "없음";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
function diffRows(from, to) {
  const f = from && typeof from === "object" ? from : { 값: from }, t = to && typeof to === "object" ? to : { 값: to };
  const keys = [...new Set([...Object.keys(f), ...Object.keys(t)])];
  return el("div", { class: "kv-diff" }, keys.map((k) => {
    const changed = JSON.stringify(f[k]) !== JSON.stringify(t[k]);
    return el("div", { class: `kv-row${changed ? " changed" : ""}` },
      el("span", { class: "kv-key" }, KEY_KO[k] || k),
      el("span", { class: "kv-from" }, valKo(f[k])), el("span", { class: "kv-arrow", "aria-hidden": "true" }, "→"),
      el("span", { class: "kv-to" }, valKo(t[k])));
  }));
}
function fact(cls, label, value) {
  return el("div", { class: `cr-fact ${cls}` }, el("span", { class: "fact-label" }, label), el("span", { class: "fact-value" }, value));
}
function reviewSections(c, pv, rv) {
  const dir = rv.direction || "neutral";
  const target = Object.values(c.target || {}).map((v) => (Array.isArray(v) ? v.join(", ") : v)).join(" · ");
  const live = c.status === "pending_approval" ? !!c.will_execute : null;
  const hero = el("section", { class: `cr-hero dir-${dir}` },
    el("div", { class: "cr-hero-target mono" }, target || c.project),
    diffRows(pv.from, pv.to),
    el("div", { class: "cr-facts" },
      fact(`dir-${dir}`, "보안", `${DIR_ICON[dir] || ""} ${rv.direction_label || "-"}`),
      fact(`risk-${rv.code_risk || "na"}`, "위험도", rv.code_risk || "-"),
      fact(pv.reversible ? "ok" : "bad", "되돌리기", pv.reversible ? (pv.canary ? "가능 · 카나리" : "가능") : "어려움"),
      live === null ? null : fact(live ? "live" : "plan", "승인하면", live ? "실제로 바뀜" : "명령만 만듦")));
  const impacts = pv.impacts || [];
  const why = el("section", { class: "cr-sec" }, el("h4", {}, icon("info"), "왜 바꾸나요"),
    el("p", { class: "cr-lead" }, rv.explanation || "-"),
    rv.agent_risk && rv.agent_risk !== rv.code_risk
      ? el("p", { class: "muted small" }, `에이전트 의견: 위험도 ${rv.agent_risk} — ${rv.risk_reason}`) : null);
  const impact = el("section", { class: "cr-sec" }, el("h4", {}, icon("alert"), "영향"),
    el("ul", { class: "cr-list" }, impacts.slice(0, 3).map((t) => el("li", {}, t))),
    impacts.length > 3 ? el("details", {}, el("summary", {}, `영향 ${impacts.length - 3}개 더 보기`),
      el("ul", { class: "cr-list" }, impacts.slice(3).map((t) => el("li", {}, t)))) : null,
    el("p", { class: "cr-cost" }, el("b", {}, "비용 "), pv.cost || "-", pv.data_loss ? el("b", { class: "bad-text" }, " · 데이터 손실 가능") : null));
  const alts = (rv.alternatives || []).length ? el("details", { class: "cr-more", open: dir === "degrades" ? "" : null },
    el("summary", {}, icon("shield"), `더 안전한 대안 ${rv.alternatives.length}개`),
    el("ol", { class: "cr-list" }, rv.alternatives.map((a) => el("li", {}, el("b", {}, a.title), a.risk ? riskTag(a.risk) : null,
      el("div", { class: "small" }, a.why || ""), a.command ? el("div", { class: "muted small mono" }, a.command) : null)))) : null;
  const more = (title, ...body) => el("details", { class: "cr-more" }, el("summary", {}, title), ...body);
  return [hero, why, impact, alts,
    (pv.rollback || []).length ? more(`되돌리는 방법 ${pv.rollback.length}단계 · 실패하면 자동으로 실행`, steps("", pv.rollback)) : null,
    more(`계획된 명령 ${(pv.planned || []).length}단계${pv.canary ? " (카나리)" : ""} · 정해진 템플릿, AI 가 만들지 않음`, steps("", pv.planned || [])),
    more("기술 정보",
      (rv.context_notes || []).length ? el("ul", { class: "small" }, rv.context_notes.map((t) => el("li", {}, t))) : null,
      el("div", { class: "muted small" }, `판정: 규칙 엔진 · 설명: ${rv.by || "code"}`),
      el("div", { class: "muted small mono" }, `상태 지문 ${c.state_fingerprint || "-"} · ${c.spec_hash || ""}`))];
}

// [재검토] 결과를 5대 위험 트리에 반영: 고쳐진 자원 노드는 빼고, 다시 위반이면 되살린다 (다시 점검하지 않아도 화면이 맞게)
function applyRecheckToTree(d) {
  const tree = state.risk && state.risk.graph_risk;
  if (!tree || !d || !d.item || !d.target) return;
  for (const cat of tree.children || []) {
    const item = (cat.children || []).find((n) => n.id === `ri-${d.item}`);
    if (!item) continue;
    const had = (item.children || []).some((n) => n.label === d.target || (n.risk && n.risk.resource === d.target));
    const wasFailed = !!item.failed;
    if (d.status === "pass" && had) {
      item.children = item.children.filter((n) => !(n.label === d.target || (n.risk && n.risk.resource === d.target)));
    } else if (d.status === "fail" && !had) {
      const sev = item.severity === "PASS" ? "HIGH" : item.severity;
      item.children = [...(item.children || []), { id: `rr-${d.item}-re-${d.target}`, kind: "finding", category: item.category,
        rule_id: d.item, label: d.target, label_type: "service", severity: sev, badge: item.risk && item.risk.priority,
        risk: { type: "resource", area: item.risk && item.risk.area, resource: d.target, check: item.risk && item.risk.check }, children: [] }];
      item.severity = sev;
    }
    const failedNow = (item.children || []).length > 0;
    item.failed = failedNow ? 1 : 0; item.passed = failedNow ? 0 : 1;
    if (!failedNow) { item.severity = "PASS"; item.badge = "통과"; }
    else if (!wasFailed) item.badge = `${(item.risk && item.risk.priority) || "P2"} 위반`;
    if (wasFailed !== failedNow) cat.failed = Math.max(0, (cat.failed || 0) + (failedNow ? 1 : -1));
    if (state.view === "risk" && typeof redraw === "function") redraw();
    return;
  }
}

// ---------------------------------------------------------------- 실행이 끝난 요청: [재검토] = 지금 상태로 그 항목 다시 점검 (조회만)
const RECHECK_STATUSES = ["completed", "unverified", "failed", "rolled_back", "dry_run_done", "plan_only"];
function recheckBox(c) {
  const last = [...(c.audit || [])].reverse().find((e) => e.action === "recheck");
  const body = el("div", {});
  const show = (d, at) => {
    body.textContent = "";
    if (!d) { body.append(el("p", { class: "muted small" }, "아직 다시 확인하지 않았어요. 되돌린 뒤나 시간이 지난 뒤 지금 상태를 확인할 때 눌러 주세요.")); return; }
    const title = d.title || (d.status === "pass" ? "변경 유지 중" : "다시 위반");
    body.append(el("div", { class: `box ${d.status === "pass" ? "okcase" : "risk"}` },
      el("b", {}, d.now ? `${title} · ${d.target ? `${d.target} ` : ""}${d.now}` : title),
      el("p", { class: "small" }, d.note),
      el("div", { class: "muted small" }, `${new Date(at || Date.now()).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" })} 확인`
        + ` · 항목 전체: ${d.evidence || "-"}`)));
  };
  show(last && last.detail, last && last.at);
  const btn = el("button", { type: "button", class: "btn ghost small", title: "지금 클라우드 설정을 다시 읽어 이 항목을 점검해요 (조회만)",
    onclick: async () => {
      btn.disabled = true; btn.textContent = "확인하는 중…";
      try {
        const r = await postCSRF(`/api/changes/${encodeURIComponent(c.id)}/recheck`, {});
        show(r.recheck, new Date().toISOString());
        applyRecheckToTree(r.recheck);
      } catch (e) { body.append(el("div", { class: "bubble error" }, `다시 확인하지 못했어요: ${e.message}`)); }
      finally { btn.disabled = false; btn.textContent = "재검토"; }
    } }, "재검토");
  return el("section", { class: "cr-sec" }, el("h4", {}, icon("radar"), "지금 상태 다시 확인", el("span", { class: "grow" }), btn), body);
}

async function openChange(id) {
  cr.open = id;
  switchTab("changes");
  const box = $("cr-detail");
  box.textContent = "불러오는 중…";
  let c;
  try { c = await kbFetch(`/api/changes/${encodeURIComponent(id)}`); } catch (e) { box.textContent = `열지 못했어요: ${e.message}`; return; }
  box.textContent = "";
  const pv = c.preview || {}, rv = c.review || {}, req = c.requirements || {};
  const card = el("div", { class: "mini-card cr-card" },
    el("div", { class: "qa-head" }, riskTag(rv.code_risk || (req.execution === "admin_request" ? "조직" : null)),
      el("span", { class: "muted small mono" }, `${c.id} · ${c.status_label}${c.demo ? " · 데모" : ""}`)),
    el("h3", {}, c.label || "변경 요청"),
    el("div", { class: "muted small" }, `${c.source === "user" ? "사용자 요청" : `${c.recommended_by || "담당 에이전트"} 추천`}`
      + `${c.from_item ? ` · 체크리스트 ${c.from_item}` : ""} · ${c.project}`),
    c.request_text ? el("div", { class: "evidence" }, `요청 원문: ${c.request_text}`) : null,
    c.note ? el("div", { class: "box warn" }, c.note) : null);

  if (pv.admin_request) {
    const a = pv.admin_request;
    appendAll(card, el("div", { class: "box impact" }, el("h4", {}, icon("file"), "관리자 요청서 초안 (직접 바꿀 수 없는 조직 범위)"),
      el("p", {}, el("b", {}, a.subject)), el("pre", { class: "facts" }, a.text)));
  }
  if (pv.from !== undefined) appendAll(card, ...reviewSections(c, pv, rv));
  if (c.status === "pending_approval") appendAll(card, approvalForm(c, req));
  if (c.execution) {
    const ex = c.execution;
    const live = ex.mode === "live";
    const title = ex.mode === "plan_only" ? "계획·명령 (실행 안 함)" : live ? (ex.ok ? "실행 완료" : "실행 실패") : "승인된 명령 (실행 안 함)";
    appendAll(card, el("div", { class: `box ${live && !ex.ok ? "risk" : "okcase"}` }, el("h4", {}, icon(live ? (ex.ok ? "check" : "alert") : "file"), title),
      el("p", { class: "small" }, ex.note), el("div", { class: "muted small mono" }, `실행 계정(가장): ${ex.identity}`)));
    if (live) appendAll(card, resultList("실행한 명령", ex.results || []));
    else appendAll(card, steps("명령", ex.steps || []));
    if (c.verification) {
      const v = c.verification;
      const cls = v.status === "pass" ? "okcase" : v.status === "fail" ? "risk" : "impact";
      appendAll(card, el("div", { class: `box ${cls}` }, el("h4", {}, icon(v.status === "pass" ? "check" : v.status === "fail" ? "alert" : "info"),
        `재점검 (${v.check}) — ${{ pass: "통과", fail: "실패", skipped: "건너뜀", error: "확인 못 함" }[v.status] || v.status}`),
        el("p", { class: "small" }, v.note || "")));
    }
    if ((ex.rollback_results || []).length) appendAll(card, resultList("되돌리기", ex.rollback_results));
  }
  if (RECHECK_STATUSES.includes(c.status) && pv.from !== undefined) appendAll(card, recheckBox(c));
  if ((c.approvals || []).length) {
    appendAll(card, el("div", {}, el("h4", {}, "승인 기록"), el("ul", { class: "small" }, c.approvals.map((a) =>
      el("li", {}, `${a.at.replace("T", " ").slice(0, 16)} · ${a.by} · ${{ approve: "승인", reject: "거절", hold: "보류" }[a.decision] || a.decision}`
        + `${a.step > 1 ? ` (${a.step}차)` : ""}${a.reason ? ` · ${a.reason}` : ""}${a.impact_ack ? " · 영향 확인" : ""}`)))));
  }
  appendAll(card, el("details", {}, el("summary", {}, `진행·감사 기록 ${(c.audit || []).length}건 (해시 체인)`),
    el("ol", { class: "small audit" }, (c.audit || []).map((e) => el("li", {}, `${e.at.slice(11, 19)} ${e.actor} · ${e.action}`,
      el("span", { class: "muted mono" }, ` ${e.hash.slice(0, 10)}…`))))));
  appendAll(card, el("div", { class: "actions" },
    el("button", { type: "button", class: "btn ghost", onclick: () => askKnowledge("이 변경을 하면 뭐가 달라져?", null, c.id) }, icon("chat"), "이 변경에 대해 묻기")));
  box.append(card);
  box.scrollIntoView({ behavior: "smooth", block: "start" });
}

// 입력 칸 + 이름표 (승인 화면)
function field(label, input, hint) {
  return el("label", { class: "kb-field" }, el("span", { class: "small" }, label), input,
    hint ? el("span", { class: "muted small" }, hint) : null);
}

function resultList(title, results) {
  return el("div", {}, el("h4", {}, title), el("ol", { class: "small result-list" }, results.map((r) =>
    el("li", { class: r.ok ? "ok" : "fail" }, el("b", {}, `${r.ok ? "성공" : "실패"} · ${r.title}`),
      el("div", { class: "muted mono" }, r.command || ""), r.error ? el("div", { class: "err" }, r.error) : null))));
}

function approvalForm(c, req) {
  const ack = el("input", { type: "checkbox" });
  const reason = el("input", { maxlength: "500", placeholder: req.reason_required ? "사유 (필수)" : "사유 (선택)" });
  const by = el("input", { maxlength: "40", value: "admin" });
  const msg = el("div", {});
  const live = !!c.will_execute;
  async function send(decision) {
    msg.textContent = "";
    try {
      const r = await postCSRF(`/api/changes/${encodeURIComponent(c.id)}/decision`,
        { decision, by: by.value.trim(), reason: reason.value.trim(), spec_hash: c.spec_hash, impact_ack: ack.checked });
      const ran = r.execution && r.execution.mode === "live";
      if (ran && r.verification && r.verification.status === "pass") {       // 실행 + 재점검 통과 → 트리에서도 바로 빼기
        applyRecheckToTree({ item: r.verification.item || r.from_item, target: Object.values(r.target || {})[0], status: "pass" });
      }
      loadChanges(el("p", { class: "ok-msg" }, `${r.id} → ${r.status_label}${r.execution ? (ran ? " · 실제로 실행했어요" : " · 명령을 만들었어요 (실행 안 함)") : ""}`));
      refreshCrCount();
      openChange(r.id);
    } catch (e) {
      msg.append(el("div", { class: "bubble error" }, `처리하지 못했어요: ${e.message}`));
      if (e.code === "reauth") msg.append(el("a", { class: "btn small", href: "/auth/google?next=/" }, "다시 로그인"));
    } finally { buttons.forEach((b) => { b.disabled = false; }); }
  }
  const approveBtn = el("button", { type: "button", class: live ? "btn danger-btn" : "btn", onclick: () => {
    if (live && !ack.checked) { msg.textContent = ""; msg.append(el("div", { class: "bubble error" }, "실제로 실행되는 승인이에요. 영향 범위 확인에 먼저 체크해 주세요.")); return; }
    buttons.forEach((b) => { b.disabled = true; }); send("approve"); } },
    req.execution === "plan_only" ? "승인 (명령만 만들기)" : live ? "승인하고 실제로 실행" : "승인 (명령만 만들기)");
  const holdBtn = el("button", { type: "button", class: "btn ghost", onclick: () => send("hold") }, "보류");
  const rejectBtn = el("button", { type: "button", class: "btn ghost", onclick: () => send("reject") }, "거절");
  // [재검토]: 지금 클라우드 설정을 다시 읽어 보안 방향·영향·명령을 새로 만든다 (아무것도 바꾸지 않음, 다시 승인 필요)
  const rereviewBtn = el("button", { type: "button", class: "btn ghost", title: "지금 클라우드 설정으로 다시 검토해요 (조회만, 승인은 다시)",
    onclick: async () => {
      msg.textContent = ""; buttons.forEach((b) => { b.disabled = true; });
      rereviewBtn.textContent = "다시 검토하는 중…";
      try {
        const r = await postCSRF(`/api/changes/${encodeURIComponent(c.id)}/rereview`, {});
        loadChanges(el("p", { class: "ok-msg" }, `${r.id} 을(를) 지금 설정으로 다시 검토했어요. 바뀐 내용을 보고 다시 승인해 주세요.`));
        openChange(r.id);
      } catch (e) {
        msg.append(el("div", { class: "bubble error" }, `다시 검토하지 못했어요: ${e.message}`));
        buttons.forEach((b) => { b.disabled = false; }); rereviewBtn.textContent = "재검토";
      }
    } }, "재검토");
  const buttons = [approveBtn, holdBtn, rejectBtn, rereviewBtn];
  return el("div", { class: "kb-form approval" },
    el("h4", {}, `승인 — ${req.text || ""}${c.pending_step > 1 ? " · 2차 승인" : ""}`),
    el("label", { class: "check-line" }, ack, " 영향 범위와 비용을 확인했습니다"),
    // 로그인 모드: 승인자는 서버가 로그인한 본인(회원 번호)으로 기록한다 → 입력 칸 대신 누구로 기록되는지 보여 줌
    state.user && state.user.login
      ? el("div", { class: "kb-row" },
          el("div", { class: "kb-field" }, el("span", { class: "small" }, "승인자"),
            el("div", {}, state.user.email || "로그인한 본인")),
          field("사유", reason))
      : el("div", { class: "kb-row" }, field("승인자", by, "이메일 말고 이름·역할"), field("사유", reason)),
    el("div", { class: `box ${live ? "risk" : "impact"} small` }, el("b", {}, live ? "승인하면 실제로 바뀝니다. " : "승인해도 바뀌지 않습니다. "),
      c.execution_plan || ""),
    el("div", { class: "actions" }, approveBtn, holdBtn, rejectBtn, rereviewBtn),
    msg);
}

refreshCrCount();
