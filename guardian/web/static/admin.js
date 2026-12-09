"use strict";
/* 관리자 화면: 개요 · 지식 후보 · 지식베이스 · 가입 확인 · 감사 기록 · 회원 요청
   주소의 #탭/항목 으로 새로 고침해도 같은 화면을 연다. */
(function () {
  const msg = $("msg");
  const TABS = ["overview", "candidates", "kb", "guardians", "audit", "users"];
  const panels = Object.fromEntries(TABS.map((t) => [t, $(`panel-${t}`)]));
  const STATUS = { pending: "검토 대기", held: "보류", approved: "승인", rejected: "거절" };
  let CATEGORY = {};
  let RISK_AREAS = {};
  let candStatus = "pending";
  let kbCategory = "";
  let kbSort = "default";
  let kbItems = [];

  function $(id) { return document.getElementById(id); }
  /* replaceChildren 대신: 조건부로 빠진 자리(null·false)가 "null" 글자로 찍히지 않게 */
  function put(el, ...kids) { el.replaceChildren(...kids.flat(2).filter((k) => k !== null && k !== undefined && k !== false && k !== "")); }
  function flash(kind, text) { put(msg, notice(kind, text)); window.scrollTo({ top: 0, behavior: "smooth" }); }

  /* 중요한 관리자 작업에서 '다시 로그인' 이 필요하면 버튼과 함께 안내 */
  function errorBox(e) {
    const box = h("div", { class: "notice error", role: "alert" }, icon("alert"), h("div", {},
      h("strong", {}, e.message),
      e.issues && e.issues.length ? h("ul", { class: "small issues" }, e.issues.map((t) => h("li", {}, t))) : null,
      e.code === "reauth" ? h("p", {}, h("a", { class: "btn small", href: "/auth/google?next=/admin" }, "다시 로그인")) : null));
    return box;
  }
  function showError(e) { put(msg, errorBox(e)); window.scrollTo({ top: 0, behavior: "smooth" }); }

  // ------------------------------------------------------------ 탭 · 주소
  function openTab(tab, arg) {
    if (!TABS.includes(tab)) tab = "overview";
    for (const b of $("tabs").querySelectorAll("button")) b.setAttribute("aria-selected", String(b.dataset.tab === tab));
    for (const [k, p] of Object.entries(panels)) p.classList.toggle("hidden", k !== tab);
    const hash = `#${tab}${arg ? `/${arg}` : ""}`;
    if (location.hash !== hash) history.replaceState(null, "", hash);
    put(msg, );
    const load = { overview: loadOverview, candidates: loadCandidates, kb: loadKB, guardians: loadGuardians, audit: loadAudit, users: loadUsers }[tab];
    load(arg).catch(showError);
  }
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button[data-tab]"); if (b) openTab(b.dataset.tab); });
  function setHashArg(tab, arg) { history.replaceState(null, "", `#${tab}${arg ? `/${arg}` : ""}`); }

  // ------------------------------------------------------------ 개요
  // LLM 호출 기록 (최근 7일): 용도별 호출·실패·토큰·응답 시간·추정 비용
const PURPOSE_LABELS = {
  "chat.agent": "챗봇 에이전트", "qa.relevance": "지식 적합성 확인", "qa.kb_focus": "지식 답변 다듬기",
  "qa.kb_context": "지식 답변 맥락 적용", "qa.web_search": "웹 검색", "qa.compose": "검색 답변 정리",
  "supervisor.routing": "요청 해석", "supervisor.report": "통합 보고서", "change.intake": "변경 요청 해석",
  "change.review": "변경 검토 설명", "ping": "연결 확인", "other": "기타",
};
const RISK_AREA_LABELS = { visibility: "가시성 부족", misconfig: "잘못된 구성", access: "액세스 관리",
  workload: "동적 워크로드", compliance: "규정 준수" };
function llmUsageCard(u) {
  const label = (k) => PURPOSE_LABELS[k] || (k.startsWith("risk.") ? `위험 담당 · ${RISK_AREA_LABELS[k.slice(5)] || k.slice(5)}` : k);
  const n = (x) => (x == null ? "-" : Number(x).toLocaleString("ko-KR"));
  const usd = (x) => `$${Number(x || 0).toFixed(4)}`;
  const t = u.total || {};
  const rows = Object.entries(u.by_purpose || {});
  return h("div", { class: "card" },
    h("h3", { class: "first" }, `AI 사용량 (최근 ${u.days}일)`),
    t.calls ? h("p", { class: "small" },
      `호출 ${n(t.calls)}회 (실패 ${n(t.errors)}) · 입력 ${n(t.input_tokens)} · 출력 ${n(t.output_tokens)} · 생각 ${n(t.thinking_tokens)} 토큰 · `
      + `응답 p50 ${n(t.ms_p50)}ms · p95 ${n(t.ms_p95)}ms · 추정 ${usd(t.cost_usd)}`
      + (t.search_calls ? ` · 웹 검색 ${n(t.search_calls)}건` : ""))
      : h("p", { class: "small muted" }, "기록된 호출이 없어요."),
    rows.length ? h("table", { class: "small" },
      h("thead", {}, h("tr", {}, ["용도", "호출", "실패", "입력", "출력+생각", "p95", "추정 비용"].map((c) => h("th", {}, c)))),
      h("tbody", {}, rows.map(([k, r]) => h("tr", {},
        h("td", {}, label(k)), h("td", {}, n(r.calls)), h("td", {}, n(r.errors)), h("td", {}, n(r.input_tokens)),
        h("td", {}, n(r.output_tokens + r.thinking_tokens)), h("td", {}, r.ms_p95 == null ? "-" : `${n(r.ms_p95)}ms`),
        h("td", {}, usd(r.cost_usd)))))) : null,
    h("p", { class: "small muted" }, u.pricing || ""));
}

async function loadOverview() {
    const [s, v, u] = await Promise.all([api("/api/admin/summary"), api("/api/kb/validate").catch(() => null),
      api("/api/admin/llm-usage?days=7").catch(() => null)]);
    const c = s.candidates || {};
    $("c-count").textContent = c.pending || 0;
    $("kb-count").textContent = s.kb_entries || 0;
    $("g-count").textContent = (s.users && s.users.pending_guardian) || 0;
    const stat = (label, num, sub, tab) => h("button", { type: "button", class: "card stat link", onclick: () => openTab(tab) },
      h("div", { class: "muted small" }, label), h("div", { class: "num" }, String(num)), sub ? h("div", { class: "small muted" }, sub) : null);
    const st = s.settings || {};
    const row = (label, value, ok) => [h("dt", {}, label), h("dd", {}, ok === false ? h("span", { class: "pill warn" }, value) : value)];
    put(panels.overview, 
      h("div", { class: "stats" },
        stat("검토 대기 후보", c.pending || 0, `보류 ${c.held || 0} · 승인 ${c.approved || 0} · 거절 ${c.rejected || 0}`, "candidates"),
        stat("지식베이스 항목", s.kb_entries || 0, v ? (v.errors ? `검증 오류 ${v.errors}건` : "검증 오류 없음") : "", "kb"),
        s.login ? stat("법정대리인 확인 대기", (s.users && s.users.pending_guardian) || 0, `회원 ${(s.users.active || 0) + (s.users.pending_guardian || 0)}명`, "guardians")
                : stat("로그인", "꺼짐", "로컬 모드 (이 PC 전용)", "overview"),
        stat("감사 기록", st.audit_rows || 0, st.audit_ok ? "해시 체인 정상" : "위·변조 의심 — 확인 필요", "audit")),
      h("div", { class: "card" }, h("h3", { class: "first" }, "운영 설정"),
        h("dl", { class: "kv" },
          row("로그인", st.login ? `Google 로그인 필수 · 관리자 ${st.admins}명` : "꺼짐 (로컬 모드)"),
          st.login ? row("요청하는 Google 권한", (st.scopes || []).join(" · ")) : [],
          row("AI(LLM)", st.llm && st.llm.enabled ? `${st.llm.model} · ${st.llm.location}` : "꺼짐 (규칙 기반 · 지식베이스만)"),
          row("웹 검색", st.web_search ? "켜짐 (검색 답변은 '미검증' 표시)" : "꺼짐"),
          row("변경 실행", st.execution && st.execution.live
            ? `실제 실행: ${st.execution.projects.map((p) => `${p} (실행 계정 가장 ${(st.execution.ready || {})[p] ? "가능" : "불가 — 관리자에게 권한 요청"})`).join(", ")} · 승인 후`
            : "꺼짐 (--dry-run · 명령만 생성)"),
          row("처리방침·약관 버전", st.policy_version || "-"),
          row("운영자·보호책임자 정보", (st.legal_missing || []).length ? `입력 필요: ${st.legal_missing.join(", ")} (환경변수 GUARDIAN_*)` : "입력됨",
              !(st.legal_missing || []).length),
          row("감사 기록 체인", st.audit_ok ? "정상" : "위·변조 의심", st.audit_ok))),
      u ? llmUsageCard(u) : null,
      v && v.items.length ? h("div", { class: "card" }, h("h3", { class: "first" }, `지식베이스 검증 (오류 ${v.errors} · 경고 ${v.warnings})`),
        h("ul", { class: "small" }, v.items.slice(0, 20).map((i) => h("li", {}, `[${i.level === "error" ? "오류" : "경고"}] ${i.where}: ${i.message}`)))) : null);
  }

  // ------------------------------------------------------------ 지식 후보
  async function loadCandidates(selectId) {
    const [data, meta] = await Promise.all([api(`/api/kb/candidates?status=${candStatus}`), Object.keys(RISK_AREAS).length ? null : api("/api/kb/entries?category=__none__")]);
    if (meta) { RISK_AREAS = meta.risk_areas || {}; CATEGORY = meta.categories || {}; }
    $("c-count").textContent = data.counts.pending || 0;
    const seg = h("div", { class: "seg", role: "group", "aria-label": "후보 상태" },
      Object.entries(STATUS).map(([k, v]) => h("button", { type: "button", "aria-pressed": String(k === candStatus),
        onclick: () => { candStatus = k; loadCandidates().catch(showError); } }, `${v} ${data.counts[k] || 0}`)));
    const list = h("div", { class: "list" });
    const detail = h("div", {}, h("div", { class: "card muted" }, "왼쪽에서 후보를 고르세요."));
    if (!data.items.length) list.append(h("p", { class: "muted small" }, "해당하는 후보가 없어요."));
    for (const c of data.items) {
      const b = h("button", { type: "button", onclick: () => { select(list, b); setHashArg("candidates", c.id); showCandidate(c.id, detail).catch(showError); } },
        h("span", { class: "t" }, c.question), h("span", { class: "s" }, `${c.id} · 질문 ${c.ask_count}회 · ${fmtTime(c.updated_at)}`));
      list.append(b);
      if (c.id === selectId) setTimeout(() => b.click(), 0);
    }
    put(panels.candidates, h("div", { class: "row" }, seg), h("div", { class: "grid-2" }, list, detail));
  }
  function select(list, btn) { list.querySelectorAll("button").forEach((x) => x.removeAttribute("aria-current")); btn.setAttribute("aria-current", "true"); }

  const lines = (text) => text.split("\n").map((s) => s.trim()).filter(Boolean);

  async function showCandidate(id, box) {
    const c = await api(`/api/kb/candidates/${id}`);
    const open = c.status === "pending" || c.status === "held";
    const sources = (c.sources || []).map((s) => h("li", {}, h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title || s.url)));
    const head = h("div", { class: "row" },
      h("span", { class: `pill ${c.status === "approved" ? "ok" : c.status === "pending" ? "warn" : ""}` }, STATUS[c.status]), h("code", {}, c.id),
      c.nearest_id ? h("span", { class: "small muted" }, "가장 가까운 기존 항목: ",
        h("a", { href: `#kb/${c.nearest_id}`, onclick: (e) => { e.preventDefault(); openTab("kb", c.nearest_id); } }, c.nearest_id), ` (유사도 ${c.nearest_score})`) : null);
    const history = h("div", {}, h("h3", {}, "기록"), h("ul", { class: "small muted" }, (c.events || []).map((e) => h("li", {}, `${fmtTime(e.at)} · ${e.action}${e.reason ? " · " + e.reason : ""}`))));
    if (!open) {
      put(box, h("div", { class: "card stack" }, head,
        h("h3", {}, "모인 질문"), h("ul", { class: "small" }, (c.questions || []).map((q) => h("li", {}, q))),
        h("h3", {}, "답변"), md(c.answer || "(답변 없음)"),
        h("p", { class: "small muted" }, `${c.decided_by || "-"} · ${fmtTime(c.decided_at)}${c.reason ? " · " + c.reason : ""}`),
        c.entry_id ? h("p", { class: "small" }, "만들어진 항목: ", h("a", { href: `#kb/${c.entry_id}`, onclick: (e) => { e.preventDefault(); openTab("kb", c.entry_id); } }, c.entry_id)) : null,
        history));
      return;
    }
    // ---- 편집 칸 (제목 · 질문 표현 · 답변 · 위험 영역 · 태그 · 출처)
    const titleIn = h("input", { maxlength: "120", value: c.question });
    const questionsIn = h("textarea", { rows: "4", "aria-describedby": "q-help" });
    questionsIn.value = (c.questions || []).join("\n");
    const answerIn = h("textarea", { rows: "10" });
    answerIn.value = c.answer || "";
    const riskIn = h("select", {}, Object.entries({ general: "일반", ...RISK_AREAS }).map(([k, v]) => h("option", { value: k }, `${v} (${k})`)));
    const tagsIn = h("input", { maxlength: "300", placeholder: "쉼표로 구분 (예: cloud-armor, 요금)" });
    const sourcesIn = h("textarea", { rows: "3", placeholder: "한 줄에 하나: 제목 | https://주소" });
    sourcesIn.value = (c.sources || []).map((s) => `${s.title || ""} | ${s.url}`).join("\n");
    const reasonIn = h("input", { maxlength: "500", placeholder: "보류·거절은 사유 필수" });
    const result = h("div", { "aria-live": "polite" });
    const previewBox = h("div", { class: "preview" }, h("p", { class: "small muted" }, "[미리보기 · 검증]을 누르면 승인했을 때 사용자에게 보일 모습과 검증 결과를 보여 줍니다."));

    function edits() {
      const e = { title: titleIn.value.trim(), questions: lines(questionsIn.value).slice(0, 8), answer: answerIn.value,
        risk_area: riskIn.value, tags: tagsIn.value.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 10) };
      e.sources = lines(sourcesIn.value).map((l) => { const [t, u] = l.includes("|") ? l.split("|").map((x) => x.trim()) : ["", l]; return { title: t || u, url: u }; })
        .filter((s) => /^https:\/\//.test(s.url)).slice(0, 10);
      return e;
    }
    function changed(e) {
      return e.title !== c.question || e.answer !== (c.answer || "") || e.risk_area !== "general" || e.tags.length
        || JSON.stringify(e.questions) !== JSON.stringify(c.questions || []) || JSON.stringify(e.sources.map((s) => s.url)) !== JSON.stringify((c.sources || []).map((s) => s.url));
    }
    async function preview() {
      put(previewBox, h("p", { class: "small muted" }, "검증하는 중…"));
      try {
        const p = await api(`/api/kb/candidates/${id}/preview`, { method: "POST", body: { edits: edits() } });
        const e = p.entry;
        put(previewBox, 
          p.ok ? notice("ok", `검증 통과 · 승인하면 ${p.file || e.id} 로 저장됩니다.`)
               : errorBox(Object.assign(new Error("이대로 승인하면 검증에 걸려요"), { issues: p.errors })),
          p.warnings.length ? h("ul", { class: "small muted" }, p.warnings.map((w) => h("li", {}, `경고: ${w}`))) : null,
          h("div", { class: "card user-view" },
            h("div", { class: "row" }, h("span", { class: "pill ok" }, icon("book"), "지식베이스"), h("code", { class: "small" }, `${e.id} · v${e.version}`)),
            h("h3", {}, e.title), md(e.answer),
            h("p", { class: "small muted" }, `이 항목으로 답할 질문: ${(e.questions || []).join(" / ")}`)));
      } catch (err) { put(previewBox, errorBox(err)); }
    }
    async function decide(decision) {
      if ((decision === "hold" || decision === "reject") && !reasonIn.value.trim()) {
        put(result, errorBox(Object.assign(new Error("보류·거절에는 사유를 남겨 주세요."), { issues: ["같은 질문이 다시 왔을 때 이 사유를 보고 일관되게 처리합니다."] })));
        reasonIn.focus();
        return;
      }
      const e = edits();
      const body = { decision: decision === "approve" && changed(e) ? "approve_edited" : decision, reason: reasonIn.value.trim() };
      if (body.decision === "approve_edited") body.edits = e;
      box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      try {
        const r = await api(`/api/kb/candidates/${id}/decision`, { method: "POST", body });
        flash("ok", r.status === "approved" ? `승인했어요. 지식베이스 항목 ${r.entry_id} 이(가) 추가됐습니다.` : `${STATUS[r.status]} 처리했어요.`);
        loadCandidates(id).catch(showError);
      } catch (err) {
        put(result, errorBox(err));
        box.querySelectorAll("button").forEach((b) => { b.disabled = false; });
      }
    }
    put(box, h("form", { class: "card stack", onsubmit: (e) => e.preventDefault() },
      head,
      h("h3", {}, "출처 (검색 근거)"), sources.length ? h("ul", { class: "small" }, sources) : h("p", { class: "small muted" }, "출처 없음 (질문만 남은 후보) — 승인하려면 출처를 넣어야 해요"),
      h("label", { class: "field" }, h("span", {}, "제목"), titleIn),
      h("label", { class: "field" }, h("span", {}, "질문 표현 (한 줄에 하나, 최대 8개)"), questionsIn,
        h("span", { class: "small muted", id: "q-help" }, "사용자가 물을 법한 말투로 적으면 검색이 이 항목을 더 잘 찾습니다.")),
      h("label", { class: "field" }, h("span", {}, "답변 (Markdown)"), answerIn),
      h("div", { class: "grid-2 tight" }, h("label", { class: "field" }, h("span", {}, "위험 영역"), riskIn), h("label", { class: "field" }, h("span", {}, "태그"), tagsIn)),
      h("label", { class: "field" }, h("span", {}, "출처 (한 줄에 하나: 제목 | https://주소)"), sourcesIn),
      h("div", { class: "row" }, h("button", { class: "btn ghost", type: "button", onclick: preview }, icon("search"), "미리보기 · 검증")),
      previewBox,
      h("label", { class: "field" }, h("span", {}, "사유 (승인은 선택 · 보류·거절은 필수)"), reasonIn),
      h("div", { class: "row" },
        h("button", { class: "btn", type: "button", onclick: () => decide("approve") }, icon("check"), "승인해 지식베이스에 추가"),
        h("button", { class: "btn ghost", type: "button", onclick: () => decide("hold") }, "보류"),
        h("button", { class: "btn ghost", type: "button", onclick: () => decide("reject") }, icon("x"), "거절")),
      result,
      h("p", { class: "small muted" }, "결정한 사람은 로그인한 관리자로 자동 기록됩니다 (감사 기록에는 가명 번호, 지식베이스 파일에는 '관리자')."),
      history));
  }

  // ------------------------------------------------------------ 지식베이스 보기
  const relId = (kind, v) => (kind === "rules" ? `rule-${String(v).toLowerCase()}` : kind === "checklist" ? `check-${v}` : v);

  async function loadKB(openId) {
    const [data, v] = await Promise.all([api(`/api/kb/entries${kbCategory ? `?category=${kbCategory}` : ""}`), api("/api/kb/validate").catch(() => null)]);
    kbItems = data.items;
    CATEGORY = data.categories || CATEGORY;
    RISK_AREAS = data.risk_areas || RISK_AREAS;
    $("kb-count").textContent = data.total;
    const cats = ["", ...Object.keys(CATEGORY)];
    const seg = h("div", { class: "seg", role: "group", "aria-label": "분류" },
      cats.map((k) => h("button", { type: "button", "aria-pressed": String(k === kbCategory), onclick: () => { kbCategory = k; loadKB().catch(showError); } }, k ? (CATEGORY[k] || k) : "전체")));
    const search = h("input", { type: "search", placeholder: "제목 · ID · 질문 표현 · 내용 검색", "aria-label": "지식베이스 검색" });
    const sort = h("select", { "aria-label": "정렬" }, h("option", { value: "default" }, "기본 순서"), h("option", { value: "hits" }, "많이 쓰인 순"), h("option", { value: "pending" }, "수정 보류 먼저"));
    sort.value = kbSort;
    const list = h("div", { class: "list" });
    const detail = h("div", {}, h("div", { class: "card muted" }, "왼쪽에서 항목을 고르세요."));
    function render() {
      const q = search.value.trim().toLowerCase();
      let items = kbItems.filter((e) => !q || [e.title, e.id, e.summary, ...(e.questions || [])].join(" ").toLowerCase().includes(q));
      if (kbSort === "hits") items = [...items].sort((a, b) => (b.hits || 0) - (a.hits || 0));
      if (kbSort === "pending") items = [...items].sort((a, b) => Number(!!b.review_note) - Number(!!a.review_note));
      put(list, h("p", { class: "small muted" }, `${items.length}개`));
      for (const e of items) {
        const b = h("button", { type: "button", onclick: () => { select(list, b); setHashArg("kb", e.id); showEntry(e.id, detail).catch(showError); } },
          h("span", { class: "t" }, e.title),
          h("span", { class: "s" }, `${e.id} · ${CATEGORY[e.category] || e.category} · v${e.version}${e.hits ? ` · 답변 ${e.hits}회` : ""}`),
          e.review_note ? h("span", { class: "pill warn" }, "수정 보류") : null);
        list.append(b);
        if (e.id === openId) setTimeout(() => { b.click(); b.scrollIntoView({ block: "nearest" }); }, 0);
      }
    }
    search.addEventListener("input", render);
    sort.addEventListener("change", () => { kbSort = sort.value; render(); });
    render();
    put(panels.kb, 
      v && v.errors ? errorBox(Object.assign(new Error(`지식베이스 검증 오류 ${v.errors}건 — 파일을 고친 뒤 다시 확인하세요`), { issues: v.items.filter((i) => i.level === "error").map((i) => `${i.where}: ${i.message}`) }))
        : notice("ok", `지식베이스 검증 통과 · 항목 ${v ? v.entries : data.total}개${v && v.warnings ? ` · 경고 ${v.warnings}건` : ""}`),
      h("div", { class: "row" }, seg, search, sort), h("div", { class: "grid-2" }, list, detail));
    if (openId && !kbItems.some((e) => e.id === openId)) showEntry(openId, detail).catch(showError);
  }

  async function showEntry(id, box) {
    const e = await api(`/api/kb/entries/${id}`);
    const item = kbItems.find((x) => x.id === id) || {};
    const rel = e.related || {};
    const links = ["rules", "checklist", "entries"].flatMap((k) => (rel[k] || []).map((v) => {
      const target = relId(k, v);
      return h("a", { href: `#kb/${target}`, class: "chip-link", onclick: (ev) => { ev.preventDefault(); kbCategory = ""; openTab("kb", target); } }, k === "rules" ? v : k === "checklist" ? `체크리스트 ${v}` : v);
    }));
    put(box, h("article", { class: "card" },
      h("div", { class: "row" }, h("code", {}, e.id), h("span", { class: "pill" }, CATEGORY[e.category] || e.category), h("span", { class: "pill" }, `v${e.version}`),
        item.hits ? h("span", { class: "pill ok" }, `답변에 ${item.hits}회 사용 · 마지막 ${fmtTime(item.last_hit)}`) : h("span", { class: "pill" }, "아직 답변에 쓰인 적 없음")),
      item.review_note ? notice("warn", `수정 보류: ${item.review_note}`) : null,
      h("h2", {}, e.title),
      h("p", { class: "small muted" }, `수정 ${e.updated || "-"} · 승인 ${e.approved_by || "-"} · 상태 ${e.status || "-"}${e.file ? ` · ${e.file}` : ""}`),
      md(e.answer),
      h("h3", {}, "이 항목으로 답하는 질문 예"), h("ul", { class: "small" }, (e.questions || []).map((q) => h("li", {}, q))),
      links.length ? h("div", {}, h("h3", {}, "연결된 항목"), h("div", { class: "row" }, links)) : null,
      (e.sources || []).length ? h("p", { class: "small muted" }, "출처: ", (e.sources || []).map((s) => s.title || s.ref || s.url).join(" · ")) : null));
    box.scrollIntoView({ block: "nearest" });
  }

  // ------------------------------------------------------------ 가입 확인 (만 14세 미만)
  async function loadGuardians() {
    const data = await api("/api/admin/guardians");
    $("g-count").textContent = data.items.length;
    const methods = data.methods || {};
    const cards = data.items.map((g) => {
      const nameEl = h("span", {}, g.guardian_name || "-");
      const contactEl = h("span", {}, g.guardian_contact || "-");
      const reveal = h("button", { class: "btn small ghost", type: "button", title: "원래 값 보기 (열람 기록이 남습니다)" }, icon("search"), "보기");
      reveal.addEventListener("click", async () => {
        try {
          const r = await api(`/api/admin/guardians/${g.user_id}/reveal`, { method: "POST" });
          nameEl.textContent = r.guardian_name || "-"; contactEl.textContent = r.guardian_contact || "-"; reveal.remove();
        } catch (e) { showError(e); }
      });
      const methodIn = h("select", { "aria-label": "확인 방법" }, h("option", { value: "" }, "확인 방법 선택"), Object.entries(methods).map(([k, v]) => h("option", { value: k }, v)));
      const noteIn = h("input", { maxlength: "200", placeholder: "메모 (예: 어머니와 통화로 동의 확인)" });
      const reasonIn = h("input", { maxlength: "300", placeholder: "확인하지 못한 사유 (필수)" });
      const out = h("div", {});
      const rejectStep = h("div", { class: "row hidden" }, reasonIn,
        h("button", { class: "btn small danger", type: "button", onclick: () => act("reject") }, "가입 정보 파기"),
        h("button", { class: "btn small ghost", type: "button", onclick: () => rejectStep.classList.add("hidden") }, "취소"));
      async function act(what) {
        if (what === "verify" && !methodIn.value) return put(out, errorBox(new Error("법정대리인에게 어떻게 확인했는지 골라 주세요.")));
        if (what === "reject" && reasonIn.value.trim().length < 2) return put(out, errorBox(new Error("확인하지 못한 사유를 적어 주세요.")));
        try {
          await api(`/api/admin/guardians/${g.user_id}/${what}`, { method: "POST", body: what === "verify" ? { method: methodIn.value, note: noteIn.value.trim() } : { reason: reasonIn.value.trim() } });
          flash("ok", what === "verify" ? "확인 방법을 기록하고 이용을 시작할 수 있게 했어요." : "가입 정보를 파기했어요.");
          loadGuardians().catch(showError);
        } catch (e) { put(out, errorBox(e)); }
      }
      const late = (g.days_waiting || 0) >= 7;
      return h("div", { class: `card stack${late ? " late" : ""}` },
        h("div", { class: "row" }, h("code", {}, g.user_id), h("span", { class: `pill ${late ? "warn" : ""}` }, `동의 ${fmtTime(g.guardian_consent_at)} · ${g.days_waiting ?? "-"}일째 대기`)),
        h("dl", { class: "kv" }, h("dt", {}, "법정대리인"), h("dd", {}, nameEl), h("dt", {}, "연락처"), h("dd", {}, h("div", { class: "row" }, contactEl, reveal))),
        h("div", { class: "row" }, methodIn, noteIn,
          h("button", { class: "btn small", type: "button", onclick: () => act("verify") }, icon("check"), "확인됨"),
          h("button", { class: "btn small ghost", type: "button", onclick: () => rejectStep.classList.remove("hidden") }, icon("x"), "확인 안 됨")),
        rejectStep, out);
    });
    put(panels.guardians, 
      h("p", { class: "small muted" }, "만 14세 미만 가입자의 법정대리인에게 직접 연락해 동의를 확인하고, 확인한 방법을 기록하세요. 확인되지 않으면 사유를 적고 정보를 파기합니다. 7일 넘게 기다린 건은 강조됩니다."),
      cards.length ? h("div", { class: "stack" }, cards) : h("div", { class: "card muted" }, "확인을 기다리는 가입이 없어요."));
  }

  // ------------------------------------------------------------ 감사 기록 (해시 체인)
  const ACTION = {
    submitted: "변경 요청 제출", intake: "요청 접수", policy_check: "정책 검사", impact_preview: "영향 미리보기",
    security_review: "보안 검토", pending_approval: "승인 대기", decision_refused: "승인 거부(정책)",
    decision_rejected_by_policy: "정책상 거절", fresh: "최신성 확인", stale_state: "설정이 바뀌어 재검토", expired: "승인 만료",
    executor_dry_run: "명령만 생성(실행 안 함)", rollback: "되돌리기", closed: "종료", closed_duplicate: "중복 요청 닫음", rereview: "재검토 (지금 설정으로 다시)", recheck: "재검토 (실행 후 지금 상태 확인)", invalid_target: "대상 오류", unsupported: "지원 안 함",
    kb_decision: "지식 후보 결정", guardian_verified: "법정대리인 확인", guardian_rejected: "법정대리인 확인 불가",
    guardian_contact_viewed: "법정대리인 연락처 열람", user_record_viewed: "회원 정보 열람", admin_erased_user: "관리자 파기(삭제 요청)",
    account_deleted: "탈퇴·파기", erased: "기록 내용 파기", admin_config: "관리자 목록 확인",
  };
  // 행위 → 분류 (색·거르기용)
  const GROUP = {
    change: { label: "변경 요청", acts: ["submitted", "intake", "policy_check", "impact_preview", "security_review", "pending_approval",
      "decision_approve", "decision_reject", "decision_hold", "decision_refused", "decision_rejected_by_policy", "fresh", "stale_state",
      "expired", "executor_dry_run", "plan_only", "executor_start", "executor_step", "verify", "rollback", "closed", "invalid_target",
      "unsupported", "live_approval_check"] },
    admin: { label: "관리자 결정", acts: ["kb_decision", "guardian_verified", "guardian_rejected", "admin_config"] },
    privacy: { label: "개인정보", acts: ["guardian_contact_viewed", "user_record_viewed", "admin_erased_user", "account_deleted", "erased"] },
  };
  const groupOf = (a) => Object.keys(GROUP).find((g) => GROUP[g].acts.includes(a)) || "change";
  Object.assign(ACTION, { decision_approve: "승인", decision_reject: "거절", decision_hold: "보류", plan_only: "계획·명령만",
    executor_start: "실제 실행 시작", executor_step: "실행 단계", verify: "재점검", live_approval_check: "실행 승인자 권한 확인" });
  const ACTOR = { system: "시스템", supervisor: "관리자 에이전트", permission_change_agent: "권한변경 에이전트",
    freshness_check: "최신성 확인", "agent-draft": "담당 에이전트", user: "사용자(로컬)", admin: "관리자(로컬)" };
  const actorText = (a) => ACTOR[a] || (/^u-[0-9a-f]{32}$/.test(a) ? `회원 ${a.slice(2, 8)}…` : a.replace(/_agent$/, " 담당"));
  // 상세 값 → 읽기 쉬운 문장 (해시·지문 같은 기술 값은 숨김)
  const KEY = { user: "회원", reason: "사유", method: "확인 방법", decision: "결정", candidate: "후보", entry: "항목", steps: "단계 수",
    ok: "성공", error: "오류", status: "상태", source: "출처", change_type: "변경 종류", from_item: "체크리스트", title: "단계",
    check: "점검 툴", changed: "설정 바뀜", admins: "관리자 수", changed_: "목록 바뀜", why: "판단", cr: "변경 요청", seqs: "파기한 기록",
    approved_at: "승인 시각", identity: "실행 계정", note: "메모", step: "승인 단계", mode: "실행 방식" };
  // 상태·실행 방식 같은 내부 코드값 → 한국어
  const CODE = { plan_only: "계획·명령만 (실행 안 함)", dry_run: "명령만 (실행 안 함)", live: "실제 실행", pending_approval: "승인 대기",
    approved: "승인됨", rejected: "거절됨", on_hold: "보류", executed: "실행됨", verified: "재점검 통과", rolled_back: "되돌림",
    closed: "종료", failed: "실패", expired: "만료", refused: "실행 거부", approve: "승인", reject: "거절", hold: "보류" };
  const HIDE = new Set(["fingerprint", "spec_hash", "reviewed", "now", "admins_hash", "erased", "hash"]);
  const val = (v) => v === true ? "예" : v === false ? "아니요" : Array.isArray(v) ? v.join(", ") : typeof v === "object" && v ? JSON.stringify(v) : (CODE[v] || String(v));
  const detailRows = (d) => Object.entries(d || {}).filter(([k, v]) => !HIDE.has(k) && v !== null && v !== "" && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => h("span", { class: "kvchip" }, h("b", {}, KEY[k] || k), " ", val(v).slice(0, 140)));

  async function loadAudit() {
    const data = await api("/api/audit?limit=500");
    const v = data.verify || {};
    const items = [...data.items].reverse();
    const count = (pred) => items.filter(pred).length;
    let group = "";
    const search = h("input", { type: "search", placeholder: "변경 요청 ID · 회원 번호 · 사유 검색", "aria-label": "감사 기록 검색" });
    const groupSeg = h("div", { class: "seg", role: "group", "aria-label": "분류" },
      [["", "전체"], ...Object.entries(GROUP).map(([k, g]) => [k, g.label])].map(([k, label]) =>
        h("button", { type: "button", "aria-pressed": String(k === group), onclick: (ev) => {
          group = k; groupSeg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === ev.currentTarget))); render(); } },
          `${label} ${k ? count((e) => groupOf(e.action) === k) : items.length}`)));
    const list = h("div", { class: "timeline" });
    function render() {
      const q = search.value.trim().toLowerCase();
      const shown = items.filter((e) => (!group || groupOf(e.action) === group)
        && (!q || [e.cr_id, e.actor, JSON.stringify(e.detail || {})].join(" ").toLowerCase().includes(q)));
      const byDay = new Map();
      for (const e of shown) {
        const day = (e.at || "").slice(0, 10);
        if (!byDay.has(day)) byDay.set(day, []);
        byDay.get(day).push(e);
      }
      put(list, [...byDay.entries()].map(([day, rows]) => h("section", { class: "tl-day" },
        h("h3", {}, `${day} · ${rows.length}건`),
        rows.map((e) => h("div", { class: `tl-item g-${groupOf(e.action)}${e.erased_at ? " erased" : ""}` },
          h("div", { class: "tl-time" }, (e.at || "").slice(11, 19), h("span", { class: "muted" }, ` #${e.seq}`)),
          h("div", { class: "tl-body" },
            h("div", { class: "tl-head" },
              h("span", { class: `tag-g g-${groupOf(e.action)}` }, GROUP[groupOf(e.action)].label),
              h("strong", {}, ACTION[e.action] || e.action),
              e.cr_id ? h("code", {}, e.cr_id) : null,
              h("span", { class: "muted small" }, e.erased_at ? "행위자 파기됨" : actorText(e.actor))),
            e.erased_at ? h("div", { class: "small muted" }, "탈퇴로 내용이 파기된 기록 (위·변조 확인용 해시만 남음)")
                        : h("div", { class: "tl-detail" }, detailRows(e.detail))))))));
      if (!shown.length) put(list, h("div", { class: "card muted" }, "조건에 맞는 기록이 없어요."));
    }
    search.addEventListener("input", render);
    render();
    put(panels.audit,
      v.ok ? notice("ok", `해시 체인 정상 · 기록 ${v.rows}건${v.erased ? ` · 탈퇴로 내용 파기 ${v.erased}건 (해시는 유지)` : ""}`)
           : notice("error", `위·변조 의심: ${v.broken_at}번 기록부터 해시가 맞지 않아요. 기록 파일을 그대로 보존하고 원인을 확인하세요.`),
      h("div", { class: "stats" },
        h("div", { class: "card stat" }, h("div", { class: "muted small" }, "탈퇴·파기"), h("div", { class: "num" }, String(count((e) => e.action === "account_deleted"))),
          h("div", { class: "small muted" }, `관리자 파기 ${count((e) => e.action === "admin_erased_user")}건 · 내용 파기된 기록 ${v.erased || 0}건`)),
        h("div", { class: "card stat" }, h("div", { class: "muted small" }, "개인정보 열람 (관리자)"), h("div", { class: "num" }, String(count((e) => e.action === "guardian_contact_viewed" || e.action === "user_record_viewed")))),
        h("div", { class: "card stat" }, h("div", { class: "muted small" }, "실제 실행"), h("div", { class: "num" }, String(count((e) => e.action === "executor_start"))),
          h("div", { class: "small muted" }, `되돌리기 ${count((e) => e.action === "rollback")}건`)),
        h("div", { class: "card stat" }, h("div", { class: "muted small" }, "지식 후보 결정"), h("div", { class: "num" }, String(count((e) => e.action === "kb_decision"))))),
      h("div", { class: "row" }, groupSeg, search),
      h("p", { class: "small muted" }, "최근 500건 · 사람은 가명 회원 번호 앞 6자리로 표시합니다 · 해시·상태 지문 같은 기술 값은 숨겼어요."),
      items.length ? list : h("div", { class: "card muted" }, "아직 기록이 없어요."));
  }

  // ------------------------------------------------------------ 회원 요청 (정보주체의 열람·삭제 요청)
  async function loadUsers(uid) {
    const idIn = h("input", { maxlength: "40", placeholder: "회원 번호 (u-로 시작, 회원의 [내 정보] 화면에 있음)", value: uid || "" });
    const out = h("div", { class: "stack" });
    async function lookup() {
      const id = idIn.value.trim();
      if (!/^u-[0-9a-f]{32}$/.test(id)) return put(out, errorBox(new Error("회원 번호 형식이 아니에요 (u- 다음 32자리).")));
      setHashArg("users", id);
      try {
        const u = await api(`/api/admin/users/${id}`);
        const c = u.consents || {};
        const reasonIn = h("input", { maxlength: "300", placeholder: "삭제 요청 사유 (예: 2026-12-01 이메일로 삭제 요청)" });
        const confirmIn = h("input", { maxlength: "10", placeholder: "파기" });
        const res = h("div", {});
        put(out, h("div", { class: "card" },
          h("h3", { class: "first" }, "저장된 정보"),
          h("dl", { class: "kv" },
            h("dt", {}, "회원 번호"), h("dd", {}, h("code", {}, u.user_id)),
            h("dt", {}, "상태"), h("dd", {}, u.status === "active" ? "이용 중" : "법정대리인 확인 대기"),
            h("dt", {}, "연령 구분"), h("dd", {}, u.age_group === "under_14" ? "만 14세 미만" : "만 14세 이상"),
            h("dt", {}, "가입 · 최근 로그인"), h("dd", {}, `${fmtTime(u.created_at)} · ${fmtTime(u.last_login_at)}`),
            h("dt", {}, "동의 버전"), h("dd", {}, `약관 ${c.terms_version} · 수집이용 ${c.collect_version} · 처리방침 ${c.privacy_version}`),
            u.guardian ? [h("dt", {}, "법정대리인"), h("dd", {}, `${u.guardian.name} · ${u.guardian.contact} · 확인 ${u.guardian.verified_at ? `${fmtTime(u.guardian.verified_at)} (${u.guardian.method || "-"})` : "전"}`)] : [],
            h("dt", {}, "이 회원의 기록"), h("dd", {}, `변경 요청 ${u.records.change_requests}건`),
            h("dt", {}, "저장하지 않는 것"), h("dd", {}, u.not_stored)),
          h("p", { class: "small muted" }, "이 화면을 연 것도 감사 기록에 '회원 정보 열람'으로 남습니다.")),
          h("div", { class: "card stack" }, h("h3", { class: "first" }, "삭제 요청 처리"),
            h("p", { class: "small" }, "탈퇴와 똑같이 회원 정보·변경 요청·승인 기록·질문·세션을 파기합니다. 되돌릴 수 없어요."),
            h("label", { class: "field" }, h("span", {}, "사유"), reasonIn),
            h("label", { class: "field" }, h("span", {}, "확인을 위해 '파기' 입력"), confirmIn),
            h("div", { class: "row" }, h("button", { class: "btn danger", type: "button", onclick: async () => {
              try {
                const r = await api(`/api/admin/users/${id}`, { method: "DELETE", body: { reason: reasonIn.value.trim(), confirm: confirmIn.value.trim() } });
                const e = r.erased || {};
                put(out, notice("ok", `파기했어요. 회원 정보 ${e.account || 0}건 · 변경 요청 ${e.change_requests || 0}건 · 감사 기록 내용 ${e.audit_rows_erased || 0}건 · 질문 ${(e.candidates_deleted || 0) + (e.candidates_stripped || 0)}건.`));
              } catch (err) { put(res, errorBox(err)); }
            } }, icon("trash"), "이 회원 정보 파기")), res));
      } catch (e) { put(out, errorBox(e)); }
    }
    put(panels.users, 
      h("p", { class: "small muted" }, "회원이 직접 화면을 쓸 수 없어 보호책임자에게 열람·삭제를 요청한 경우에 씁니다 (처리방침 11번 · 10일 이내 처리). 이메일은 저장하지 않으므로 회원 번호로 찾습니다."),
      h("div", { class: "row" }, idIn, h("button", { class: "btn", type: "button", onclick: lookup }, icon("search"), "찾기")), out);
    if (uid) lookup();
  }

  // ------------------------------------------------------------ 시작: 주소의 #탭/항목
  const [tab, arg] = location.hash.replace(/^#/, "").split("/");
  openTab(tab || "overview", arg);
  window.addEventListener("hashchange", () => { const [t, a] = location.hash.replace(/^#/, "").split("/"); openTab(t, a); });
})();
