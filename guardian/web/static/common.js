"use strict";
/* 로그인·가입·내 정보·관리자 화면의 도우미: DOM 만들기 · CSRF 요청 · 안전한 Markdown 표시 (아이콘은 icons.js) */

function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
  }
  return node;
}

let csrfToken = null;
async function csrf() {
  if (!csrfToken) {
    const r = await fetch("/api/csrf", { credentials: "same-origin" });
    csrfToken = (await r.json()).token;
  }
  return csrfToken;
}

/* JSON 요청. 실패하면 서버가 준 한국어 설명으로 Error 를 던진다. */
async function api(path, { method = "GET", body } = {}) {
  const headers = { "Accept": "application/json" };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRF-Token"] = await csrf();
  }
  const r = await fetch(path, { method, headers, credentials: "same-origin", body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await r.json(); } catch { /* 본문 없음 */ }
  const d = data && data.detail;
  const reauth = d && typeof d === "object" && d.code === "reauth";       // 관리자 작업 전 '최근 로그인' 필요
  if (r.status === 401 && !reauth && !path.startsWith("/api/signup")) { location.href = "/login"; throw new Error("로그인이 필요해요."); }
  if (!r.ok) {
    const err = new Error(typeof d === "string" ? d : (d && d.message) || `요청 실패 (${r.status})`);
    err.issues = (d && Array.isArray(d.issues)) ? d.issues : [];     // 지식베이스 검증 오류 목록 등
    err.code = reauth ? "reauth" : null;
    throw err;
  }
  return data;
}

/* 아주 작은 Markdown → DOM (먼저 글자를 이스케이프하므로 HTML 을 주입할 수 없음).
   지원: 제목(###), 굵게, `코드`, ```코드 블록```, 목록(- * 1.), 표, 인용(>), 링크(https 만) */
function mdInline(text) {
  const frag = document.createDocumentFragment();
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https:\/\/[^)\s]+\))/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
    const t = m[0];
    if (t.startsWith("**")) frag.appendChild(h("strong", {}, t.slice(2, -2)));
    else if (t.startsWith("`")) frag.appendChild(h("code", {}, t.slice(1, -1)));
    else {
      const mm = /^\[([^\]]+)\]\((https:\/\/[^)\s]+)\)$/.exec(t);
      frag.appendChild(h("a", { href: mm[2], target: "_blank", rel: "noopener noreferrer" }, mm[1]));
    }
    last = m.index + t.length;
  }
  if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
  return frag;
}

function md(src) {
  const root = h("div", { class: "md" });
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (line.startsWith("```")) {
      const buf = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
      i++;
      root.appendChild(h("pre", {}, h("code", {}, buf.join("\n"))));
      continue;
    }
    const hd = /^(#{1,4})\s+(.*)$/.exec(line);
    if (hd) { root.appendChild(h(`h${Math.min(hd[1].length + 2, 6)}`, {}, mdInline(hd[2]))); i++; continue; }
    if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(line); i += 2;
      const body = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) body.push(cells(lines[i++]));
      root.appendChild(h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, head.map((c) => h("th", {}, mdInline(c))))),
        h("tbody", {}, body.map((r) => h("tr", {}, r.map((c) => h("td", {}, mdInline(c)))))))));
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const list = h(ordered ? "ol" : "ul");
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        list.appendChild(h("li", {}, mdInline(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ""))));
        i++;
      }
      root.appendChild(list);
      continue;
    }
    if (line.startsWith(">")) {
      const buf = [];
      while (i < lines.length && lines[i].startsWith(">")) buf.push(lines[i++].replace(/^>\s?/, ""));
      root.appendChild(h("blockquote", {}, mdInline(buf.join(" "))));
      continue;
    }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*([-*]|\d+\.)\s|>|\|)/.test(lines[i])) buf.push(lines[i++]);
    if (!buf.length) { root.appendChild(h("p", {}, mdInline(line))); i++; continue; }
    root.appendChild(h("p", {}, mdInline(buf.join(" "))));
  }
  return root;
}

function notice(kind, text) {
  return h("div", { class: `notice ${kind}`, role: kind === "error" ? "alert" : "status" },
    icon(kind === "error" ? "alert" : kind === "ok" ? "check" : "info"), h("span", {}, text));
}

function fmtTime(iso) {
  if (!iso) return "-";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" });
}
