// 지식 답변 에이전트 · 지식 후보 화면 (기획안 12장 ⑤⑥)
// app.js 의 el / api / addChat / switchTab / commandBlock / state 를 쓴다.
// 모든 텍스트는 textContent 로 넣는다 (지식베이스·검색 답변 안의 HTML 은 그대로 글자로 보임).
"use strict";

// ---------------------------------------------------------------- CSRF · API
let csrfToken = null;
async function csrf() {
  if (!csrfToken) csrfToken = (await api("/api/csrf")).token;
  return csrfToken;
}
async function kbFetch(path, options = {}) {
  const res = await fetch(path, options);
  let data = null;
  try { data = await res.json(); } catch { /* 본문 없음 */ }
  if (!res.ok) {
    const d = data && data.detail;
    const err = new Error(typeof d === "string" ? d : (d && d.message) || `HTTP ${res.status}`);
    err.issues = (d && d.issues) || [];
    err.code = (d && typeof d === "object" && d.code) || null;      // "reauth": 다시 로그인 필요
    throw err;
  }
  return data;
}
async function postCSRF(path, body) {
  const token = await csrf();
  return kbFetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": token }, body: JSON.stringify(body) });
}

// ---------------------------------------------------------------- 안전한 Markdown 일부
function inlineMd(node, line) {
  String(line).split(/(\*\*[^*]+\*\*|`[^`]+`)/g).forEach((part) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) node.append(el("b", {}, part.slice(2, -2)));
    else if (/^`[^`]+`$/.test(part)) node.append(el("code", {}, part.slice(1, -1)));
    else if (part) node.append(document.createTextNode(part));
  });
  return node;
}
function md(text) {
  const frag = document.createDocumentFragment();
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  let i = 0;
  const take = (re) => { const out = []; while (i < lines.length && re.test(lines[i])) out.push(lines[i++]); return out; };
  // 목록: 항목 사이에 빈 줄이 있어도 한 목록으로 (안 그러면 번호가 1. 1. 1. 로 끊김)
  const takeList = (re) => {
    const out = [];
    while (i < lines.length) {
      if (re.test(lines[i])) { out.push(lines[i++]); continue; }
      let j = i;
      while (j < lines.length && !lines[j].trim()) j++;
      if (out.length && j > i && j < lines.length && re.test(lines[j])) { i = j; continue; }
      break;
    }
    return out;
  };
  while (i < lines.length) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {                       // 코드 블록 → 복사 버튼 있는 명령 상자 (설명용)
      const buf = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      frag.append(commandBlock(buf.join("\n")));
    } else if (/^\s*[-*]\s+/.test(line)) {
      frag.append(el("ul", {}, takeList(/^\s*[-*]\s+/).map((l) => inlineMd(el("li"), l.replace(/^\s*[-*]\s+/, "")))));
    } else if (/^\s*\d+[.)]\s+/.test(line)) {
      const start = parseInt(line.trim(), 10) || 1;
      const ol = el("ol", {}, takeList(/^\s*\d+[.)]\s+/).map((l) => inlineMd(el("li"), l.replace(/^\s*\d+[.)]\s+/, ""))));
      if (start > 1) ol.start = start;
      frag.append(ol);
    } else if (/^\s*\|/.test(line)) {
      const rows = take(/^\s*\|/).filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r))
        .map((r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      frag.append(el("div", { class: "md-table" }, el("table", {}, rows.map((cells, n) =>
        el("tr", {}, cells.map((c) => inlineMd(el(n === 0 ? "th" : "td"), c)))))));
    } else if (/^>\s?/.test(line)) {
      frag.append(inlineMd(el("p", { class: "muted small" }), line.replace(/^>\s?/, ""))); i++;
    } else if (/^#{1,4}\s+/.test(line)) {
      frag.append(inlineMd(el("h4"), line.replace(/^#+\s+/, ""))); i++;
    } else if (!line.trim()) {
      i++;
    } else {
      frag.append(inlineMd(el("p"), line)); i++;
    }
  }
  return frag;
}

// ---------------------------------------------------------------- 답변 카드 (출처 배지)
const safeUrl = (u) => (/^https:\/\/[^\s]+$/.test(String(u || "")) ? u : null);

function qaCard(b) {
  const src = ["kb", "web", "none"].includes(b.source) ? b.source : "none";
  const cite = (b.citations || [])[0];
  const parts = [el("div", { class: "qa-head" },
    el("span", { class: `src ${src}` }, icon(src === "kb" ? "book" : src === "web" ? "search" : "info"), b.badge || "답변"),
    src === "kb" && cite ? el("button", { type: "button", class: "linkish mono small", title: "지식베이스 원문 보기", onclick: () => showKBEntry(cite.id) }, `${cite.id} · v${cite.version}`) : null)];
  if (b.title) parts.push(el("h3", {}, b.title));
  // 지식베이스 답변: '이 질문'에 대한 한 줄 요약 + 승인된 원문 전체를 그대로 보여 준다
  if (src === "kb" && b.approved && b.approved.trim() !== String(b.answer || "").trim()) {
    parts.push(el("div", { class: "qa-lead" }, md(b.answer)));
    parts.push(el("h4", { class: "qa-orig-h" }, "승인된 지식베이스 답변"));
    parts.push(el("div", { class: "qa-body" }, md(b.approved)));
  } else {
    parts.push(el("div", { class: "qa-body" }, md(b.answer)));
  }
  if (src === "web") {
    const links = (b.citations || []).filter((c) => safeUrl(c.url));
    parts.push(el("div", { class: "qa-sources" }, el("h4", {}, "출처"),
      links.length ? el("ol", {}, links.map((c) => el("li", {}, el("a", { href: c.url, target: "_blank", rel: "noopener noreferrer" }, c.title || c.url))))
        : el("p", { class: "muted small" }, "출처 링크를 받지 못했어요. 공식 문서로 꼭 다시 확인하세요.")));
    parts.push(el("p", { class: "muted small" }, b.candidate_id
      ? `검색 기반 · 미검증 답변이에요 (AI 생성). 관리자 검토 후 지식베이스에 추가될 수 있어요 (지식 후보 ${b.candidate_id}${b.candidate_merged ? " · 같은 질문에 합쳐짐" : ""}).`
      : "검색 기반 · 미검증 답변이에요 (AI 생성). 공식 문서로 한 번 더 확인하세요."));
  }
  if (b.related && b.related.length) {
    parts.push(el("div", {}, el("h4", {}, src === "none" ? "가장 가까운 지식베이스 항목" : "관련 지식베이스 항목"),
      el("div", { class: "chips" }, b.related.map((r) => el("button", { type: "button", class: "chip", onclick: () => showKBEntry(r.id) }, r.title)))));
  }
  if (b.can_leave_question && b.question) {
    const btn = el("button", { type: "button", class: "btn small ghost" }, icon("chat"), "관리자에게 질문 남기기");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const r = await postCSRF("/api/kb/candidates", { question: b.question });
        btn.textContent = `질문을 남겼어요 (${r.candidate_id})`;
        refreshKBCount();
      } catch (e) { btn.disabled = false; btn.textContent = `남기지 못했어요: ${e.message}`; }
    });
    parts.push(btn);
  }
  return el("div", { class: `mini-card qa ${src}` }, parts);
}

async function showKBEntry(id) {
  try {
    const e = await kbFetch(`/api/kb/entries/${encodeURIComponent(id)}`);
    addChat("bot", qaCard({ source: "kb", badge: "지식베이스", title: e.title, answer: e.answer,
      citations: [{ type: "kb", id: e.id, title: e.title, version: e.version }] }));
    switchTab("chat");
  } catch (err) { toastError(`지식베이스 항목을 열지 못했어요: ${err.message}`); }
}

// 그래프·상세 패널에서 "이 항목은 무슨 뜻이야?" → 맥락(점검 결과)과 함께 지식 답변 에이전트에 직접 질문
async function askKnowledge(question, finding, changeId) {
  if (state.busy) return;
  switchTab("chat");
  addChat("user", el("div", { class: "bubble" }, question));
  const typing = addChat("bot", el("div", { class: "bubble typing" }, el("span", { class: "dots" }, el("i"), el("i"), el("i")), "지식베이스에서 찾는 중…"));
  state.busy = true; $("chat-send").disabled = true;
  try {
    const out = await postCSRF("/api/qa/ask", { question, ...(finding ? { finding } : {}), ...(changeId ? { change_id: changeId } : {}) });
    typing.remove();
    addChat("bot", qaCard(out));
    if (out.candidate_id) refreshKBCount();
  } catch (e) {
    typing.remove();
    addChat("bot", el("div", { class: "bubble error" }, `답을 받지 못했어요 (${e.message}).`));
  } finally { state.busy = false; $("chat-send").disabled = false; }
}

// 지식 후보 검토·승인은 관리자 화면(/admin)으로 옮겼다. 일반 화면에서는 질문만 남긴다.
function refreshKBCount() { /* 관리자 화면에서 센다 */ }
