// Cloud Run Guardian — 그래프 + 상세 패널 + 챗봇
// 모든 텍스트는 textContent 로 넣어 HTML 주입을 막는다.
"use strict";

const $ = (id) => document.getElementById(id);
const CAT_LABEL = { IAM: "IAM·인증/인가", NETWORK: "네트워크·경계 방어", DATA: "데이터·시크릿 보호", SUPPLY: "컨테이너 공급망", OPS: "가용성·감사 로깅" };
const PUBLIC_KEY = "guardian.publicServices";
const UPLOAD_EXT = /\.(json|ya?ml)$/i;

// ---------------------------------------------------------------- 상태
const state = { analysis: null, project: null, focus: null, busy: false, view: "category", serviceFilter: null,
  history: [], llm: null };
let publicSet = (() => { try { return new Set(JSON.parse(localStorage.getItem(PUBLIC_KEY) || "[]")); } catch { return new Set(); } })();
function savePublic() { try { localStorage.setItem(PUBLIC_KEY, JSON.stringify([...publicSet])); } catch { /* 무시 */ } }

// ---------------------------------------------------------------- DOM 도우미
// node.append 는 null 을 "null" 글자로 넣으므로, 조건부로 빠진 자리를 걸러서 붙인다
function appendAll(node, ...kids) { node.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false)); return node; }
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}
function rich(text) {
  const frag = document.createDocumentFragment();
  String(text).split("\n").forEach((line) => {
    const p = el("p");
    line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).forEach((part) => {
      if (/^\*\*[^*]+\*\*$/.test(part)) p.append(el("b", {}, part.slice(2, -2)));
      else if (/^`[^`]+`$/.test(part)) p.append(el("code", {}, part.slice(1, -1)));
      else if (part) p.append(document.createTextNode(part));
    });
    frag.append(p);
  });
  return frag;
}
// 생성형 AI 가 쓴 글에 붙이는 표시 (AI 기본법 · 이용약관 제6조)
const aiTag = (text = "AI 생성") => el("div", { class: "ai-tag" }, icon("sparkle"), text);
const sevBadge = (s) => el("span", { class: `sev ${s}` }, s === "PASS" ? "통과" : s);
const scoreCls = (s) => (s == null ? "mid" : s >= 80 ? "good" : s >= 60 ? "mid" : "bad");

function ring(score) {
  const r = 34, c = 2 * Math.PI * r, v = score == null ? 0 : Math.max(0, Math.min(100, score));
  const wrap = el("div", { class: `ring ${scoreCls(score)}`, role: "img", "aria-label": `보안 점수 ${score ?? "없음"}점` });
  wrap.innerHTML = `<svg viewBox="0 0 84 84"><circle class="track" cx="42" cy="42" r="${r}"/><circle class="val" cx="42" cy="42" r="${r}" stroke-dasharray="${(c * v) / 100} ${c}"/></svg>`;
  appendAll(wrap, el("div", { class: "num" }, el("div", {}, el("b", {}, score == null ? "-" : score.toFixed(1)), el("span", {}, "/ 100"))));
  return wrap;
}

function commandBlock(cmd) {
  const btn = el("button", { type: "button" }, "복사");
  btn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(cmd); btn.textContent = "복사됨"; } catch { btn.textContent = "직접 선택"; }
    setTimeout(() => { btn.textContent = "복사"; }, 1500);
  });
  return el("div", { class: "cmd" }, el("pre", {}, cmd), btn);
}

function conceptChips(concepts) {
  if (!concepts || !concepts.length) return null;
  const desc = el("div", { class: "concept-desc" });
  return el("div", {}, el("h4", {}, "관련 개념 (눌러서 뜻 보기)"),
    el("div", { class: "concepts" }, concepts.map((c) => el("button", {
      class: "concept", type: "button", title: c.desc, onclick: () => { desc.textContent = `${c.name}: ${c.desc}`; },
    }, c.name))), desc);
}

// 취약점 설명 섹션 (예상 위험 · 개선 방향 강조)
function explainSections(ex, { evidence, commandsNote } = {}) {
  const out = [];
  if (evidence) out.push(el("div", {}, el("h4", {}, "근거 (실제 설정)"), el("div", { class: "evidence" }, evidence)));
  if (ex.what) out.push(el("div", {}, el("h4", {}, "무슨 문제인가요?"), el("p", {}, ex.what)));
  if (ex.analogy) out.push(el("div", { class: "box analogy" }, el("h4", {}, icon("book"), "비유"), el("p", {}, ex.analogy)));
  if (ex.risk) out.push(el("div", { class: "box risk" }, el("h4", {}, icon("alert"), "예상 위험"), el("p", {}, ex.risk)));
  if (ex.when_ok) out.push(el("div", { class: "box okcase" }, el("h4", {}, icon("check"), "괜찮은 경우"), el("p", {}, ex.when_ok)));
  if (ex.steps && ex.steps.length) out.push(el("div", { class: "box fix" }, el("h4", {}, icon("tool"), "개선 방향"), el("ol", { class: "steps" }, ex.steps.map((s) => el("li", {}, s)))));
  if (ex.commands && ex.commands.length) {
    out.push(el("div", {}, el("h4", {}, "제안 명령 (이 화면은 실행하지 않아요)"),
      el("div", { class: "cmd-list" }, ex.commands.map(commandBlock)),
      el("div", { class: "muted small" }, "교육기관 계정이라면 실행 전 담당자와 영향 범위를 꼭 확인하세요.")));
  } else if (commandsNote) {
    out.push(el("div", { class: "muted small" }, commandsNote));
  }
  if (ex.impact) out.push(el("div", { class: "box impact" }, el("h4", {}, icon("info"), "바꾸면 영향받는 것"), el("p", {}, ex.impact)));
  const cc = conceptChips(ex.concepts);
  if (cc) out.push(cc);
  return out;
}

// ---------------------------------------------------------------- API
async function api(path, options = {}) {
  const res = await fetch(path, options);
  let data = null;
  try { data = await res.json(); } catch { /* 본문 없음 */ }
  if (res.status === 401) { location.href = "/login"; throw new Error("로그인이 필요해요."); }   // 세션 만료
  if (!res.ok) throw new Error((data && data.detail) || `HTTP ${res.status}`);
  return data;
}
const postJSON = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function setLoading(text) {
  const box = $("loading");
  if (text) { $("loading-text").textContent = text; box.hidden = false; } else box.hidden = true;
  ["analyze-project", "demo-btn", "project-select", "service-select", "agent-btn"].forEach((id) => { if ($(id)) $(id).disabled = !!text; });
}

// ---------------------------------------------------------------- 그래프
const graph = new MindMap($("graph"), { onSelect: (node, path) => showNode(node, path) });
$("zoom-in").addEventListener("click", () => graph.zoomBy(1.2));
$("zoom-out").addEventListener("click", () => graph.zoomBy(1 / 1.2));
$("zoom-fit").addEventListener("click", () => graph.fit());
$("show-passed").addEventListener("change", (e) => graph.setShowPassed(e.target.checked));
window.addEventListener("resize", () => graph.fit());

function applyAnalysis(payload, { keepSelection } = {}) {
  const prevSelected = keepSelection ? graph.selectedId : null;
  state.analysis = payload;
  if (!payload.services.some((s) => s.name === state.serviceFilter)) state.serviceFilter = null;
  $("empty").hidden = true;
  renderServiceBar();
  if (state.view === "risk") return setView("category");      // Cloud Run 분석을 새로 하면 그 보기로
  redraw();
  if (prevSelected && graph.find(prevSelected)) graph.select(prevSelected);
  else showRoot();
  $("show-passed").checked = graph.showPassed;
}

// ---------------------------------------------------------------- 보기 전환 · 서비스 선택
const summaryOf = (name) => state.analysis && state.analysis.services.find((s) => s.name === name);
const leafId = (ruleId, svc) => (state.view === "service" ? `sf-${ruleId}-${svc}` : `f-${ruleId}-${svc}`);

// 영역별 트리에서 서비스 하나의 결과만 남긴다 (점수·건수는 그 서비스 기준으로 다시 계산)
function filterCategoryTree(tree, name) {
  const summ = summaryOf(name);
  const copy = structuredClone(tree);
  copy.label = `${tree.label} › ${name}`;
  copy.sub = "선택한 서비스만 보는 중";
  copy.score = summ.score;
  copy.failed = summ.failed;
  copy.services = 1;
  copy.children.forEach((cat) => {
    cat.children = cat.children
      .map((r) => ({ ...r, children: r.children.filter((l) => l.service === name) }))
      .filter((r) => r.children.length);
    cat.children.forEach((r) => {
      const failed = r.children.filter((l) => l.kind === "finding");
      r.failed = failed.length;
      r.passed = r.children.length - failed.length;
      r.severity = failed.length ? failed[0].severity : "PASS";
    });
    const sc = summ.categories.find((c) => c.key === cat.category);
    cat.score = sc ? sc.score : null;
    cat.failed = cat.children.reduce((n, r) => n + r.failed, 0);
    cat.passed = cat.children.reduce((n, r) => n + r.passed, 0);
  });
  return copy;
}

function currentTree() {
  if (state.view === "risk") return state.risk.graph_risk;     // agent.js — 5대 위험 점검 결과
  const a = state.analysis;
  if (state.view === "service") {
    if (!state.serviceFilter) return a.graph_service;
    const copy = structuredClone(a.graph_service);
    copy.children = copy.children.filter((s) => s.service === state.serviceFilter);
    const summ = summaryOf(state.serviceFilter);
    Object.assign(copy, { label: `${a.graph_service.label} › ${state.serviceFilter}`, sub: "선택한 서비스만 보는 중",
      score: summ.score, failed: summ.failed, services: 1 });
    return copy;
  }
  return state.serviceFilter ? filterCategoryTree(a.graph, state.serviceFilter) : a.graph;
}

function redraw() {
  graph.showPassed = $("show-passed").checked;
  graph.setData(currentTree());
}

function renderServiceBar() {
  const bar = $("svc-bar");
  bar.textContent = "";
  const items = state.analysis ? state.analysis.services : [];
  bar.hidden = !items.length;
  const chip = (name, label, extra) => el("button", {
    type: "button", class: `svc-chip${state.serviceFilter === name ? " active" : ""}`,
    "aria-pressed": String(state.serviceFilter === name), onclick: () => setServiceFilter(name),
  }, label, extra);
  bar.append(el("span", { class: "svc-label" }, "서비스"), chip(null, `전체 ${items.length}`, null));
  items.forEach((s) => bar.append(chip(s.name, el("span", { class: "mono" }, s.name),
    el("span", { class: `pill ${scoreCls(s.score)}` }, s.score == null ? "-" : s.score.toFixed(1)),
  )));
}

function setServiceFilter(name) {
  state.serviceFilter = name;
  renderServiceBar();
  redraw();
  showRoot();
}

function setView(view) {
  if (view === "risk" && !(state.risk && state.risk.graph_risk)) {
    toastError("아직 5대 위험 점검 결과가 없어요. 위의 **5대 위험 점검**을 눌러 보세요.");
    return;
  }
  state.view = view;
  ["category", "service", "risk"].forEach((v) => {
    const b = $(`view-${v}`);
    b.classList.toggle("active", v === view);
    b.setAttribute("aria-pressed", String(v === view));
  });
  $("svc-bar").hidden = view === "risk" || !(state.analysis && state.analysis.services.length);
  const has = view === "risk" ? !!state.risk : !!state.analysis;
  $("empty").hidden = has;
  if (has) { redraw(); showRoot(); }
}
$("view-category").addEventListener("click", () => setView("category"));
$("view-service").addEventListener("click", () => setView("service"));
$("view-risk").addEventListener("click", () => setView("risk"));

function showRoot() {
  graph.selectedId = null;
  graph.render();
  if (state.view === "risk") return showRiskOverview();      // agent.js
  if (state.serviceFilter) showServiceSummary(state.serviceFilter);
  else showOverview();
}

function showServiceSummary(name, path) {
  const s = summaryOf(name);
  if (!s) return showOverview();
  setFocus(null);
  const sc = s.severity_counts || {};
  showDetail(crumb(path),
    el("div", { class: "d-head" }, ring(s.score), el("div", {},
      el("div", { class: "muted small" }, "Cloud Run 서비스"),
      el("h2", { class: "mono" }, s.name),
      el("div", { class: "muted small" }, `${s.region || "-"} · ${s.revision || "-"}`),
      el("div", { class: "muted small" }, `실행 계정: ${s.service_account}`))),
    el("div", { class: "sev-row" }, s.failed
      ? ["CRITICAL", "HIGH", "MEDIUM", "LOW"].filter((k) => sc[k]).map((k) => el("span", { class: `sev ${k}` }, `${k} ${sc[k]}`))
      : el("span", { class: "sev PASS" }, "위반 없음")),
    el("h3", {}, "이 서비스의 영역별 점수"),
    el("div", { class: "cats" }, s.categories.map((c) => [
      el("div", {}, CAT_LABEL[c.key] || c.label),
      c.score == null ? el("div", { class: "na" }, "점검 대상 없음") : el("div", { class: "bar" }, el("i", { style: `width:${(c.score / c.weight) * 100}%` })),
      el("div", { class: "v" }, c.score == null ? `– / ${c.weight}` : `${c.score} / ${c.weight}`),
    ])),
    el("h3", {}, `점검 결과 ${s.findings.length}건 (눌러서 위험·개선 방향 보기)`),
    el("div", { class: "list" }, s.findings.map((f) => el("button", {
      type: "button", class: "row-btn",
      onclick: () => {
        if (state.serviceFilter !== s.name) setServiceFilter(s.name);
        graph.select(leafId(f.rule_id, s.name));
      },
    }, sevBadge(f.severity), el("span", { class: "grow" }, f.title), el("span", { class: "muted mono small" }, f.rule_id)))),
    el("div", { class: "actions" },
      state.serviceFilter === s.name
        ? el("button", { type: "button", class: "btn ghost", onclick: () => setServiceFilter(null) }, "전체 서비스 보기")
        : el("button", { type: "button", class: "btn ghost", onclick: () => setServiceFilter(s.name) }, "이 서비스만 그래프에 보기")),
  );
}

async function analyzeProject() {
  const project = $("project-select").value;
  const service = $("service-select").value || null;
  state.project = project;
  const started = Date.now();
  const target = service ? `${project} · ${service}` : project;
  setLoading(`${target}의 Cloud Run 설정을 Google Cloud에서 읽는 중…`);
  const tick = setInterval(() => {
    $("loading-text").textContent = `${target}의 Cloud Run 설정을 읽는 중… ${Math.round((Date.now() - started) / 1000)}초`
      + (service ? "" : " (서비스가 많으면 더 걸려요 · 서비스 하나만 고르면 빨라요)");
  }, 500);
  try {
    applyAnalysis(await postJSON("/api/analyze/project", { project, service, public: [...publicSet] }));
    announce(`**${target}** 분석을 마쳤어요 (${Math.round((Date.now() - started) / 1000)}초). 그래프에서 취약점을 눌러 보거나, 여기서 질문해 주세요.`);
  } catch (e) { toastError(e.message); } finally { clearInterval(tick); setLoading(null); }
}

// 프로젝트를 고르면 그 프로젝트의 Cloud Run 서비스 목록을 '서비스' 선택 상자에 채운다
async function loadServices(project) {
  const sel = $("service-select");
  sel.textContent = "";
  sel.append(el("option", { value: "" }, "전체 서비스"));
  if (!project) return;
  sel.disabled = true;
  try {
    const d = await api(`/api/services?project=${encodeURIComponent(project)}`);
    d.items.forEach((s) => sel.append(el("option", { value: s.name }, `${s.name} (${s.region})`)));
  } catch { /* 목록을 못 읽어도 전체 분석은 가능 */ } finally { sel.disabled = false; }
}

async function analyzeDemo() {
  setLoading("실습 데이터로 분석하는 중…");
  try {
    applyAnalysis(await postJSON("/api/analyze/demo", { analysis_id: "", public: [...publicSet] }));
    announce("데모 분석을 마쳤어요. 서비스 계정 교체 실습 당시 '교체 전' 실제 설정이에요.");
  } catch (e) { toastError(e.message); } finally { setLoading(null); }
}

async function analyzeUpload(fileList) {
  const files = [...fileList].filter((f) => UPLOAD_EXT.test(f.name));
  if (!files.length) { toastError("폴더 안에 .json / .yaml 파일이 없어요."); return; }
  const fd = new FormData();
  files.forEach((f) => { fd.append("files", f, f.name); fd.append("paths", f.webkitRelativePath || f.name); });
  fd.append("public", [...publicSet].join(","));
  setLoading(`설정 파일 ${files.length}개를 읽는 중…`);
  try {
    const data = await api("/api/analyze/upload", { method: "POST", body: fd });
    applyAnalysis(data);
    announce(`업로드한 폴더에서 Cloud Run 서비스 **${data.stats.services || 0}개**를 찾아 점검했어요.`);
  } catch (e) { toastError(e.message); } finally { setLoading(null); $("folder-input").value = ""; }
}

// 재판정 요청이 겹쳐도 '가장 마지막 요청'의 결과만 화면에 반영한다 (늦게 온 옛 응답은 버림)
let rerunSeq = 0;
async function rerunLatest({ stay = true } = {}) {
  const seq = ++rerunSeq;
  try {
    const p = await postJSON("/api/analyze/rerun", { analysis_id: state.analysis.analysis_id, public: [...publicSet] });
    if (seq !== rerunSeq) return;
    if (stay) fromChat(() => applyAnalysis(p, { keepSelection: true }));
    else applyAnalysis(p, { keepSelection: true });
  } catch (e) { toastError(e.message); }
}

async function rerunWithPublic(service, makePublic) {
  if (makePublic) publicSet.add(service); else publicSet.delete(service);
  savePublic();
  await rerunLatest({ stay: false });
}

$("analyze-project").addEventListener("click", analyzeProject);
if ($("demo-btn")) $("demo-btn").addEventListener("click", analyzeDemo);
$("folder-input").addEventListener("change", (e) => analyzeUpload(e.target.files));
document.querySelector(".file-btn").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("folder-input").click(); } });

// ---------------------------------------------------------------- 상세 패널
function showDetail(...nodes) {
  const d = $("detail");
  d.textContent = "";
  nodes.flat().forEach((n) => n && d.append(n));
  d.scrollTop = 0;
  if (!state.stayInChat) switchTab("detail");   // 대화 중 그래프가 바뀔 때는 챗봇 탭 유지
}

// 챗봇 응답이 그래프를 바꿀 때: 상세 패널 내용은 갱신하되 탭은 챗봇에 그대로 둔다
function fromChat(fn) {
  state.stayInChat = true;
  try { return fn(); } finally { state.stayInChat = false; }
}

function crumb(path) {
  if (!path || path.length < 2) return null;
  return el("div", { class: "crumb" }, path.map((n, i) => [
    i ? el("span", { class: "sep" }, "›") : null,
    el("button", { type: "button", class: "crumb-btn", onclick: () => (n.kind === "root" ? showRoot() : graph.select(n.id)) },
      n.kind === "root" ? (state.serviceFilter ? state.serviceFilter : "전체") : n.label),
  ]));
}

function showOverview() {
  const a = state.analysis;
  if (!a) return;
  const g = a.graph;
  const sc = g.severity_counts || {};
  const cats = el("div", { class: "cats" }, g.categories.map((c) => [
    el("button", { type: "button", class: "cat-name link", onclick: () => graph.select(`c-${c.key}`) }, CAT_LABEL[c.key] || c.label),
    c.score == null ? el("div", { class: "na" }, "점검 대상 없음") : el("div", { class: "bar" }, el("i", { style: `width:${(c.score / c.weight) * 100}%` })),
    el("div", { class: "v" }, c.score == null ? `– / ${c.weight}` : `${c.score} / ${c.weight}`),
  ]));
  const worst = [];
  g.children.forEach((c) => c.children.forEach((r) => { if (r.failed) worst.push({ c, r }); }));
  const order = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
  worst.sort((x, y) => order[x.r.severity] - order[y.r.severity]);

  showDetail(
    el("div", { class: "d-head" }, ring(g.score), el("div", {},
      el("h2", {}, g.label), el("div", { class: "muted" }, g.sub),
      el("div", { class: "muted" }, `서비스 ${g.services}개 · 위반 ${g.failed}건`))),
    el("div", { class: "sev-row" }, ["CRITICAL", "HIGH", "MEDIUM", "LOW"].filter((s) => sc[s]).map((s) => el("span", { class: `sev ${s}` }, `${s} ${sc[s]}`))),
    el("h3", {}, "서비스별 점수 (눌러서 그 서비스만 보기)"),
    el("div", { class: "list" }, a.services.map((s) => el("button", { type: "button", class: "row-btn", onclick: () => setServiceFilter(s.name) },
      el("span", { class: `pill ${scoreCls(s.score)}` }, s.score == null ? "-" : s.score.toFixed(1)),
      el("span", { class: "grow mono" }, s.name),
      s.failed ? sevBadge(s.worst) : sevBadge("PASS"),
      el("span", { class: "muted small" }, s.failed ? `위반 ${s.failed}` : "")))),
    el("h3", {}, "영역별 점수"), cats,
    worst.length ? el("h3", {}, "먼저 볼 취약점") : el("p", { class: "ok-msg" }, "위반한 규칙이 없어요."),
    el("div", { class: "list" }, worst.map(({ c, r }) => el("button", { type: "button", class: "row-btn", onclick: () => graph.select(r.id) },
      sevBadge(r.severity), el("span", { class: "grow" }, r.label), el("span", { class: "muted small" }, `서비스 ${r.failed}개 · ${CAT_LABEL[c.category] || ""}`)))),
    a.warnings && a.warnings.length ? el("div", { class: "box warn" }, el("h4", {}, "확인할 점"), el("ul", {}, a.warnings.map((w) => el("li", {}, w)))) : null,
    a.source.type === "upload" ? el("div", { class: "muted small" }, `읽은 파일 ${a.stats.read ?? 0}개 · 서비스 ${a.stats.services ?? 0}개 · IAM 파일 ${a.stats.iam_files ?? 0}개 · 건너뛴 파일 ${a.stats.skipped ?? 0}개`) : null,
  );
  setFocus(null);
}

function showNode(node, path) {
  $("show-passed").checked = graph.showPassed;
  if (node.risk) return showRiskNode(node, path);            // agent.js — 5대 위험 보기의 노드
  if (node.kind === "root") return state.serviceFilter ? showServiceSummary(state.serviceFilter, path) : showOverview();
  if (node.kind === "service") return showServiceSummary(node.service, path);
  if (node.kind === "category") {
    setFocus(null);
    return showDetail(crumb(path),
      el("h2", {}, node.label),
      el("div", { class: "muted" }, node.score == null ? "이 영역을 점검하는 규칙이 아직 없어요." : `${node.score} / ${node.weight}점 · 위반 ${node.failed}건 · 통과 ${node.passed}건`),
      node.score == null ? null : el("div", { class: "bar big" }, el("i", { style: `width:${(node.score / node.weight) * 100}%` })),
      el("div", { class: "list" }, node.children.map((r) => el("button", { type: "button", class: "row-btn", onclick: () => graph.select(r.id) },
        sevBadge(r.failed ? r.severity : "PASS"), el("span", { class: "grow" }, r.label), el("span", { class: "muted small" }, r.failed ? `위반 서비스 ${r.failed}개` : "모두 통과")))));
  }
  if (node.kind === "rule") {
    setFocus({ rule_id: node.rule_id, service: null, label: node.label });
    const failed = node.children.filter((c) => c.kind === "finding");
    return showDetail(crumb(path),
      el("div", { class: "d-title" }, sevBadge(node.failed ? node.severity : "PASS"), el("span", { class: "muted mono" }, node.rule_id)),
      el("h2", {}, node.label),
      failed.length ? el("div", {}, el("h4", {}, `영향받는 서비스 ${failed.length}개 (눌러서 맞춤 해결 방법 보기)`),
        el("div", { class: "list" }, failed.map((f) => el("button", { type: "button", class: "row-btn", onclick: () => graph.select(f.id) },
          sevBadge(f.severity), el("span", { class: "grow mono" }, f.service), el("span", { class: "muted small" }, f.region))))) : el("p", { class: "ok-msg" }, "모든 서비스가 이 규칙을 통과했어요."),
      explainSections(node.detail, { commandsNote: "서비스를 선택하면 그 서비스에 맞춘 명령을 보여 드려요." }),
      askButton());
  }
  // finding / pass
  setFocus({ rule_id: node.rule_id, service: node.service, label: `${node.detail.plain_title || node.rule_id} · ${node.service}` });
  const intent = (node.rule_id === "IAM-01" || node.rule_id === "NET-01");
  const actions = el("div", { class: "actions" }, askButton(),
    el("button", { type: "button", class: "btn ghost", onclick: () => askKnowledge(`${node.detail.plain_title || node.rule_id}은(는) 무슨 뜻이야?`,
      state.analysis ? { analysis_id: state.analysis.analysis_id, rule_id: node.rule_id, service: node.service } : null) }, icon("book"), "이 항목은 무슨 뜻이야?"));
  // 위반 노드 → [개선 요청 만들기]: 관리자 에이전트 → 권한변경 에이전트가 검토하고 승인 대기에서 멈춤 (실제 프로젝트 분석일 때만)
  const FIX_TEXT = {
    "IAM-01": (s) => `${s} 누구나 호출 공개를 해제해 줘`, "NET-01": (s) => `${s} ingress 제한해 줘`,
    "SUP-02": (s) => `${s} 이미지 digest 로 고정해 줘`, "IAM-02": (s) => `${s} 전용 서비스 계정으로 바꿔 줘`,
    "DATA-01": (s) => `${s} 평문 환경변수를 시크릿으로 옮겨 줘`,
  };
  if (node.kind === "finding" && FIX_TEXT[node.rule_id] && state.analysis && state.analysis.source && state.analysis.source.type === "project") {
    actions.prepend(el("button", { type: "button", class: "btn", onclick: () => runAgent(FIX_TEXT[node.rule_id](node.service)) },
      icon("key"), "개선 요청 만들기"));
  } else if (node.kind === "finding" && FIX_TEXT[node.rule_id]) {
    actions.append(el("span", { class: "muted small" }, "개선 요청은 실제 프로젝트 분석 결과에서만 만들 수 있어요 (데모·업로드는 설정을 바꿀 대상이 없음)."));
  }
  if (intent && state.analysis) {
    actions.append(node.is_public_declared
      ? el("button", { type: "button", class: "btn ghost", onclick: () => rerunWithPublic(node.service, false) }, "공개 지정 해제하고 다시 판정")
      : (node.kind === "finding" ? el("button", { type: "button", class: "btn ghost", onclick: () => rerunWithPublic(node.service, true) }, "일부러 공개한 서비스예요 → 공개 지정하고 다시 판정") : null));
  }
  showDetail(crumb(path),
    el("div", { class: "d-title" }, sevBadge(node.severity), el("span", { class: "muted mono" }, node.rule_id)),
    el("h2", {}, node.detail.plain_title || node.rule_id),
    el("div", { class: "muted" }, el("b", { class: "mono" }, node.service), ` · ${node.region || "-"}${node.revision ? ` · ${node.revision}` : ""}`),
    node.kind === "pass" ? el("p", { class: "ok-msg" }, "이 서비스는 이 규칙을 통과했어요.") : null,
    explainSections(node.kind === "pass" ? { what: node.detail.what, concepts: node.detail.concepts } : node.detail, { evidence: node.evidence }),
    actions);
}

function askButton() {
  return el("button", { type: "button", class: "btn", onclick: () => { switchTab("chat"); sendChat("어떻게 고쳐?"); } }, icon("chat"), "챗봇에게 해결 방법 묻기");
}

// ---------------------------------------------------------------- 탭
const TABS = ["detail", "chat", "changes"];
function switchTab(which) {
  TABS.forEach((t) => {
    const on = t === which;
    $(`tab-${t}`).classList.toggle("active", on); $(`tab-${t}`).setAttribute("aria-selected", String(on));
    $(`panel-${t}`).hidden = !on;
  });
  if (which === "chat") { scrollChat(); $("chat-input").focus(); }
  if (which === "changes" && typeof loadChanges === "function") loadChanges();
}
TABS.forEach((t) => $(`tab-${t}`).addEventListener("click", () => switchTab(t)));

// ---------------------------------------------------------------- 챗봇
const GENERAL_CHIPS = ["IAM-02가 뭐야?", "내 서비스 목록 보여줘", "전체 점검해줘"];
const FOCUS_CHIPS = ["왜 위험해?", "어떻게 고쳐?", "바꾸면 뭐가 영향받아?"];

function setFocus(f) {
  state.focus = f;
  $("focus-bar").hidden = !f;
  $("focus-text").textContent = f ? `선택: ${f.label}` : "";
  renderChips();
}
$("focus-clear").addEventListener("click", () => setFocus(null));

function renderChips() {
  const box = $("chips");
  box.textContent = "";
  (state.focus ? FOCUS_CHIPS : GENERAL_CHIPS).forEach((t) => box.append(el("button", { type: "button", class: "chip", onclick: () => sendChat(t) }, t)));
}

function scrollChat() { const l = $("chat-log"); requestAnimationFrame(() => { l.scrollTop = l.scrollHeight; }); }

function addChat(role, content) {
  const msg = el("div", { class: `msg ${role}` }, content);
  $("chat-log").append(msg);
  scrollChat();
  return msg;
}

function announce(text) { addChat("bot", el("div", { class: "bubble" }, rich(text))); }
function toastError(text) { addChat("bot", el("div", { class: "bubble error" }, rich(text))); switchTab("chat"); }

const CHAT_RENDER = {
  // 대화로 '일부러 공개한 서비스' 지정/해제 → 브라우저에 저장하고, 열린 그래프도 다시 판정
  set_public: (b) => {
    if (b.value) publicSet.add(b.service); else publicSet.delete(b.service);
    savePublic();
    state.pendingRerun = true;   // 응답 블록을 다 처리한 뒤 한 번만 재판정 (sendChat 끝에서)
    return null;
  },
  // Gemini 가 analyze_project 도구로 새로 분석한 결과 → 그래프 갱신
  analysis: (b) => { fromChat(() => applyAnalysis(b.payload)); return null; },
  text: (b) => el("div", { class: "bubble" }, rich(b.text)),
  error: (b) => el("div", { class: "bubble error" }, rich(b.text)),
  suggestions: (b) => el("div", { class: "chips" }, b.items.map((t) => el("button", { type: "button", class: "chip", onclick: () => sendChat(t) }, t))),
  commands: (b) => el("div", { class: "cmd-list" },
    el("div", { class: "muted small" }, `${b.title || "제안 명령"} (규칙 엔진이 만든 검증된 명령 · 이 화면은 실행하지 않아요)`),
    b.items.map(commandBlock)),
  services: (b) => el("div", { class: "list" }, b.items.map((s) => el("div", { class: "row" },
    el("span", { class: "grow mono" }, s.name), el("span", { class: "muted small" }, s.region),
    el("button", { type: "button", class: "btn small", onclick: () => sendChat(`${s.name} 점검해줘`) }, "점검")))),
  overview: (b) => el("div", { class: "list" }, b.items.map((it) => el("div", { class: "row" },
    el("span", { class: `pill ${scoreCls(it.score)}` }, it.score == null ? "-" : it.score.toFixed(1)),
    el("div", { class: "grow" }, el("div", { class: "mono" }, it.name), el("div", { class: "muted small" }, it.top ? `위반 ${it.failed}건 · ${it.top.title}` : "위반 없음")),
    el("button", { type: "button", class: "btn small ghost", onclick: () => sendChat(`${it.name} 점검해줘`) }, "자세히")))),
  report: (b) => {
    const failed = b.findings.filter((f) => !f.passed);
    return el("div", { class: "mini-card" },
      el("div", { class: "d-head" }, ring(b.score), el("div", {}, el("h3", { class: "mono" }, b.service), el("div", { class: "muted small" }, `${b.region} · ${b.revision}`))),
      failed.length ? failed.map((f) => el("details", { class: "finding" },
        el("summary", {}, sevBadge(f.severity), el("span", {}, f.explain.plain_title || f.title)),
        el("div", { class: "f-body" }, explainSections(f.explain, { evidence: f.evidence })))) : el("p", { class: "ok-msg" }, "모든 규칙 통과"));
  },
  rule: (b) => el("div", { class: "mini-card" }, el("div", { class: "muted mono small" }, `규칙 ${b.rule_id}`), el("h3", {}, b.plain_title),
    el("div", { class: "f-body" }, explainSections({ ...b, commands: [] }))),
  // 지식 답변 에이전트 답변 (출처 배지) — kb.js
  qa: (b) => qaCard(b),
};

// ---------------------------------------------------------------- 보내기 ↔ 멈춤 버튼 (챗봇·5대 위험 공통)
let chatAbort = null;            // 진행 중인 요청을 멈출 때 쓰는 AbortController
function setChatBusy(busy, controller = null) {
  chatAbort = busy ? controller : null;
  const b = $("chat-send");
  b.textContent = "";
  b.append(icon(busy ? "stop" : "send"));
  b.type = busy ? "button" : "submit";
  b.classList.toggle("stop", busy);
  b.title = busy ? "답변 멈추기" : "보내기";
  b.setAttribute("aria-label", b.title);
  b.disabled = busy && !controller;
}
$("chat-send").addEventListener("click", (e) => {
  if (chatAbort) { e.preventDefault(); chatAbort.abort(); }
});
setChatBusy(false);

async function sendChat(message) {
  if (state.busy) return;
  if (message && typeof wantsAgent === "function" && wantsAgent(message)) return runAgent(message);   // agent.js
  if (message) addChat("user", el("div", { class: "bubble" }, message));
  const typing = addChat("bot", el("div", { class: "bubble typing" }, el("span", { class: "dots" }, el("i"), el("i"), el("i")),
    state.llm ? "Gemini가 생각하는 중… (필요하면 Google Cloud도 조회해요)" : (/점검|목록|전체/.test(message) ? "Google Cloud에서 읽는 중…" : "생각하는 중…")));
  const ctrl = new AbortController();
  state.busy = true; setChatBusy(true, ctrl);
  try {
    const body = { message, public: [...publicSet], project: state.project || $("project-select").value || null,
      analysis_id: state.analysis ? state.analysis.analysis_id : null, history: state.history.slice(-12) };
    if (state.focus && state.analysis) body.focus = { analysis_id: state.analysis.analysis_id, rule_id: state.focus.rule_id, service: state.focus.service };
    const data = await api("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctrl.signal });
    typing.remove();
    const wrap = el("div", { class: "stack" });
    state.pendingRerun = false;
    if (data.engine === "llm" && (data.messages || []).some((b) => b.type === "text")) appendAll(wrap, aiTag("AI 생성 · 판정과 명령은 규칙 엔진"));
    (data.messages || []).forEach((b) => { const r = CHAT_RENDER[b.type]; const n = r && r(b); if (n) appendAll(wrap, n); });
    addChat("bot", wrap);
    if (state.pendingRerun && state.analysis) {
      state.pendingRerun = false;
      rerunLatest();
    }
    // 대화 기록 (문맥 유지용, 최근 12개)
    // 지식 답변 카드만 오는 경우(마무리 문장 없음)에도 다음 질문의 문맥이 끊기지 않게 답변 본문을 함께 남긴다
    const botText = (data.messages || []).map((b) => (b.type === "text" ? b.text : b.type === "qa" ? b.answer : ""))
      .filter(Boolean).join("\n");
    if (message) state.history.push({ role: "user", text: message.slice(0, 2000) });
    if (botText) state.history.push({ role: "bot", text: botText.slice(0, 2000) });
    state.history = state.history.slice(-12);
  } catch (e) {
    typing.remove();
    if (e.name === "AbortError") addChat("bot", el("div", { class: "bubble muted" }, "답변을 멈췄어요."));
    else addChat("bot", el("div", { class: "bubble error" }, `서버와 통신하지 못했어요 (${e.message}).`));
  } finally { state.busy = false; setChatBusy(false); }
}

$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const t = $("chat-input").value.trim();
  if (!t) return;
  $("chat-input").value = "";
  sendChat(t);
});

// ---------------------------------------------------------------- 사이드바 너비·글자 크기 (이 브라우저에만 저장)
(function sideControls() {
  const root = document.documentElement;
  const KEY = "guardian.side";
  let pref = { w: 480, f: 15 };
  try { pref = { ...pref, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { /* 저장소 막힘 */ }
  const clampW = (w) => Math.round(Math.max(360, Math.min(window.innerWidth * 0.7, w)));
  const apply = () => { root.style.setProperty("--side-w", `${clampW(pref.w)}px`); root.style.setProperty("--side-font", `${pref.f}px`); };
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(pref)); } catch { /* 무시 */ } };
  apply();
  const handle = $("side-resizer");
  handle.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    document.body.classList.add("resizing");
    const move = (ev) => { pref.w = clampW(window.innerWidth - ev.clientX); apply(); };
    const up = () => { document.body.classList.remove("resizing"); handle.removeEventListener("pointermove", move); save(); };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up, { once: true });
  });
  handle.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { pref.w += e.key === "ArrowLeft" ? 40 : -40; apply(); save(); e.preventDefault(); }
  });
  $("font-up").addEventListener("click", () => { pref.f = Math.min(19, pref.f + 1); apply(); save(); });
  $("font-down").addEventListener("click", () => { pref.f = Math.max(13, pref.f - 1); apply(); save(); });
  $("side-wide").addEventListener("click", () => { pref.w = pref.w < 600 ? Math.round(window.innerWidth * 0.5) : 480; apply(); save(); });
  window.addEventListener("resize", apply);
})();

// ---------------------------------------------------------------- 사용자 메뉴 (로그인 · 관리자 · 내 정보)
function renderUserMenu(user) {
  const box = $("user-menu");
  box.textContent = "";
  state.user = user;            // 승인 화면이 로그인 여부·계정을 보여 줄 때 쓴다
  const link = (href, ic, text) => el("a", { class: "menu-link", href, title: text, "aria-label": text }, icon(ic), el("span", {}, text));
  if (user.is_admin) box.append(link("/admin", "settings", "관리자"));
  if (user.login) {
    box.append(link("/account", "user", user.email || "내 정보"));
    const out = el("button", { type: "button", class: "menu-link", title: "로그아웃" }, icon("logout"), el("span", { class: "sr" }, "로그아웃"));
    out.addEventListener("click", async () => {
      try { await fetch("/logout", { method: "POST", headers: { "X-CSRF-Token": await csrf() } }); } catch { /* 무시 */ }
      location.href = "/login?done=logout";
    });
    box.append(out);
  }
}

// ---------------------------------------------------------------- 시작
(async function init() {
  renderChips();
  try {
    const info = await api("/api/info");
    state.llm = info.llm && info.llm.enabled ? info.llm.model : null;
    state.demoOnly = !!info.demo_only;
    $("status-line").textContent = `${state.demoOnly ? "공개 데모 · 가짜 데이터 · 실제 변경 없음 · " : ""}조회만 함 · ${state.llm ? `AI ${state.llm}` : "AI 꺼짐 (규칙 기반)"} · 지식베이스 ${info.kb ? info.kb.entries : 0}개`;
    renderUserMenu(info.user || {});
    if (state.demoOnly) {                                     // 공개 데모: 업로드 없음 · 안내 문구를 데모용으로
      document.querySelector(".file-btn").hidden = true;
      document.querySelectorAll("[data-real-only]").forEach((n) => { n.hidden = true; });
      document.querySelectorAll("[data-demo-only]").forEach((n) => { n.hidden = false; });
    }
  } catch { /* 무시 */ }
  announce(state.demoOnly
    ? "안녕하세요! **Cloud Run Guardian 공개 데모**예요. 실습 프로젝트 설정을 가짜 ID로 바꾼 데이터로 동작하고, 실제 클라우드는 바꾸지 않아요. 위의 **[5대 위험 점검]**을 누르거나 \"방화벽 로깅은 왜 켜야 해?\"처럼 물어보세요."
    : "안녕하세요! **Cloud Run Guardian**이에요. 위에서 프로젝트를 고르거나 설정 폴더를 올리면, 보안 취약점을 그래프로 보여 드려요. 노드를 누른 뒤 여기서 **왜 위험한지, 어떻게 고치는지** 물어보세요.");
  try {
    const p = await api("/api/projects");
    const sel = $("project-select");
    sel.textContent = "";
    p.items.forEach((it) => sel.append(el("option", { value: it.id, selected: it.id === p.default }, it.name && it.name !== it.id ? `${it.id} (${it.name})` : it.id)));
    state.project = sel.value;
    loadServices(sel.value);
    sel.addEventListener("change", () => { state.project = sel.value; loadServices(sel.value); });
  } catch (e) {
    try {
      const info = await api("/api/info");
      $("project-select").textContent = "";
      $("project-select").append(el("option", { value: info.project }, info.project));
      state.project = info.project;
    } catch { /* 무시 */ }
    toastError(`프로젝트 목록을 불러오지 못했어요: ${e.message}`);
  }
})();
