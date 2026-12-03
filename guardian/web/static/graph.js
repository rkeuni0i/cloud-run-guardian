// 마인드맵 그래프: 프로젝트 → 영역 → 취약점(규칙) → 서비스
// 왼쪽→오른쪽 트리 배치, 곡선 연결, 접기/펼치기, 드래그 이동, 휠 확대.
"use strict";

(function () {
  const NS = "http://www.w3.org/2000/svg";
  const FONT = '"Pretendard","Apple SD Gothic Neo","Malgun Gothic",system-ui,sans-serif';
  const H = { root: 66, category: 42, service: 42, rule: 36, finding: 32, pass: 32 };
  const TOP_PAD = 110;   // 위쪽 도구 막대 + 서비스 선택 막대 높이
  const GAP = 10, COL_GAP = 80;

  const measureCtx = document.createElement("canvas").getContext("2d");
  function textWidth(text, size = 13, weight = 600) {
    measureCtx.font = `${weight} ${size}px ${FONT}`;
    return measureCtx.measureText(text).width;
  }

  function svgEl(tag, attrs = {}, parent) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null) n.setAttribute(k, v);
    if (parent) parent.append(n);
    return n;
  }

  function scoreText(s, w) { return s == null ? "점검 대상 없음" : `${s.toFixed(1)} / ${w}`; }

  class MindMap {
    constructor(svg, { onSelect } = {}) {
      this.svg = svg;
      this.onSelect = onSelect || (() => {});
      this.tree = null;
      this.collapsed = new Set();
      this.showPassed = false;
      this.selectedId = null;
      this.view = { x: 40, y: 40, k: 1 };
      this.byId = new Map();
      this._bindPanZoom();
    }

    setData(tree) {
      this.tree = tree;
      this.collapsed.clear();
      this.selectedId = null;
      this.render();
      this.fit();
    }

    setShowPassed(v) { this.showPassed = v; this.render(); }

    // 화면에 보일 자식만 고른다 (통과 항목 숨김 / 접힌 노드)
    visibleChildren(node) {
      if (this.collapsed.has(node.id)) return [];
      return (node.children || []).filter((c) => {
        if (this.showPassed) return true;
        if (c.kind === "pass") return false;
        if (c.kind === "rule" && c.failed === 0 && !c.manual) return false;   // 수동 확인 항목은 숨기지 않는다
        return true;
      });
    }

    hasHiddenOrChildren(node) {
      return (node.children || []).some((c) => this.showPassed || (c.kind !== "pass" && !(c.kind === "rule" && c.failed === 0 && !c.manual)));
    }

    // ------------------------------------------------------------ 배치
    layout() {
      const cols = [];
      const nodes = [];
      const label = (n) => {
        if (n.kind === "root") return Math.max(textWidth(n.label, 16, 700), textWidth(n.sub || "", 12, 400)) + 110;
        const big = n.kind === "category" || n.kind === "service";
        const mono = (n.kind === "finding" || n.kind === "pass") && n.label_type !== "rule";
        let w = textWidth(n.label, big ? 14 : 13, mono ? 500 : 600) * (n.kind === "service" ? 1.12 : 1) + 24;
        w += textWidth(n.num || "", 11, 700) + 18;
        w += textWidth(this.badgeText(n), 11, 700) + 22;
        return w;
      };
      const walk = (n, depth, num) => {
        n.num = num; n.depth = depth; n.h = H[n.kind] || 32; n.w = label(n);
        cols[depth] = Math.max(cols[depth] || 0, n.w);
        nodes.push(n);
        this.visibleChildren(n).forEach((c, i) => walk(c, depth + 1, num ? `${num}.${i + 1}` : `${i + 1}`));
      };
      walk(this.tree, 0, "");
      const xs = [0];
      for (let d = 1; d < cols.length; d++) xs[d] = xs[d - 1] + cols[d - 1] + COL_GAP;

      let cursor = 0;
      const place = (n) => {
        n.x = xs[n.depth];
        const kids = this.visibleChildren(n);
        if (!kids.length) {
          n.y = cursor + n.h / 2;
          cursor += n.h + GAP;
        } else {
          kids.forEach(place);
          n.y = (kids[0].y + kids[kids.length - 1].y) / 2;
          if (n.kind === "category") cursor += 12;   // 영역 사이 여유
        }
      };
      place(this.tree);
      return nodes;
    }

    badgeText(n) {
      if (n.kind === "root") return "";
      if (n.badge) return n.badge;            // '5대 위험' 보기: P0 위반 · 수동 확인 등
      if (n.kind === "category") return n.failed ? `위반 ${n.failed}` : (n.score == null ? "해당 없음" : "위반 없음");
      if (n.kind === "service") return `${n.score == null ? "-" : n.score.toFixed(1)}점 · ${n.failed ? `위반 ${n.failed}` : "통과"}`;
      if (n.kind === "rule") return n.failed ? `${n.severity} · ${n.failed}` : "통과";
      if (n.kind === "pass") return "통과";
      return n.severity;
    }

    // ------------------------------------------------------------ 그리기
    render() {
      if (!this.tree) return;
      const svg = this.svg;
      svg.textContent = "";
      this.byId.clear();
      const nodes = this.layout();
      this.bounds = nodes.reduce((b, n) => ({
        x0: Math.min(b.x0, n.x), y0: Math.min(b.y0, n.y - n.h / 2),
        x1: Math.max(b.x1, n.x + n.w), y1: Math.max(b.y1, n.y + n.h / 2),
      }), { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity });

      this.vp = svgEl("g", { class: "viewport" }, svg);
      const edges = svgEl("g", { class: "edges" }, this.vp);
      const layer = svgEl("g", { class: "nodes" }, this.vp);

      for (const n of nodes) {
        for (const c of this.visibleChildren(n)) {
          const x1 = n.x + n.w, y1 = n.y, x2 = c.x, y2 = c.y, dx = (x2 - x1) / 2;
          svgEl("path", {
            class: `edge cat-${c.category || "root"}${c.kind === "pass" ? " faint" : ""}`,
            d: `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`,
          }, edges);
        }
      }
      for (const n of nodes) this.drawNode(layer, n);
      this.applyView();
    }

    drawNode(layer, n) {
      const g = svgEl("g", {
        class: `node kind-${n.kind} cat-${n.category || "root"} sev-${n.severity || ""}${n.id === this.selectedId ? " selected" : ""}`,
        transform: `translate(${n.x},${n.y - n.h / 2})`,
        tabindex: "0", role: "treeitem", "aria-label": `${n.num || ""} ${n.label} ${this.badgeText(n)}`,
      }, layer);
      this.byId.set(n.id, { data: n, g });
      svgEl("rect", { class: "box", width: n.w, height: n.h, rx: n.kind === "root" ? 12 : 9 }, g);

      if (n.kind === "root") {
        const t = svgEl("text", { class: "t-root", x: 16, y: 27 }, g); t.textContent = n.label;
        const s = svgEl("text", { class: "t-sub", x: 16, y: 47 }, g); s.textContent = n.sub || "";
        const sc = svgEl("text", { class: `t-score ${n.score == null ? "" : n.score >= 80 ? "good" : n.score >= 60 ? "mid" : "bad"}`, x: n.w - 16, y: 30, "text-anchor": "end" }, g);
        sc.textContent = n.score == null ? "-" : n.score.toFixed(1);
        const u = svgEl("text", { class: "t-sub", x: n.w - 16, y: 48, "text-anchor": "end" }, g); u.textContent = "/ 100점";
      } else {
        let x = 10;
        if (n.num) {
          const nw = textWidth(n.num, 11, 700) + 10;
          svgEl("rect", { class: "num", x, y: n.h / 2 - 9, width: nw, height: 18, rx: 5 }, g);
          const nt = svgEl("text", { class: "t-num", x: x + nw / 2, y: n.h / 2 + 4, "text-anchor": "middle" }, g);
          nt.textContent = n.num;
          x += nw + 8;
        }
        const t = svgEl("text", { class: `t-label t-${n.kind}${n.label_type === "rule" ? " t-rulelabel" : ""}`, x, y: n.h / 2 + 4.5 }, g);
        t.textContent = n.label;
        const bt = this.badgeText(n);
        if (bt) {
          const bw = textWidth(bt, 11, 700) + 14;
          const bx = n.w - bw - 10;
          const bcls = n.kind === "category" ? (n.failed ? "fail" : "ok")
            : n.manual ? "MANUAL"
            : (n.kind === "rule" || n.kind === "service") && !n.failed ? "PASS" : n.severity;
          svgEl("rect", { class: `badge b-${bcls}`, x: bx, y: n.h / 2 - 9, width: bw, height: 18, rx: 9 }, g);
          const btxt = svgEl("text", { class: "t-badge", x: bx + bw / 2, y: n.h / 2 + 4, "text-anchor": "middle" }, g);
          btxt.textContent = bt;
        }
      }

      // 접기/펼치기 점
      if (n.kind !== "finding" && n.kind !== "pass" && this.hasHiddenOrChildren(n)) {
        const collapsed = this.collapsed.has(n.id);
        const dot = svgEl("g", { class: `toggle${collapsed ? " collapsed" : ""}`, transform: `translate(${n.w},${n.h / 2})` }, g);
        svgEl("circle", { r: 6.5 }, dot);
        const sign = svgEl("text", { y: 3.5, "text-anchor": "middle" }, dot);
        sign.textContent = collapsed ? "+" : "−";
        dot.addEventListener("click", (e) => { e.stopPropagation(); this.toggle(n.id); });
      }

      const choose = () => this.select(n.id);
      g.addEventListener("click", choose);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } });
    }

    toggle(id) {
      if (this.collapsed.has(id)) this.collapsed.delete(id); else this.collapsed.add(id);
      this.render();
    }

    select(id) {
      // 숨겨진 노드면 조상을 펼친다
      const path = this.pathTo(id);
      if (!path) return;
      path.slice(0, -1).forEach((n) => this.collapsed.delete(n.id));
      const target = path[path.length - 1];
      if (target.kind === "pass" || (target.kind === "rule" && target.failed === 0 && !target.manual)) this.showPassed = true;
      this.selectedId = id;
      this.render();
      const item = this.byId.get(id);
      if (item) this.ensureVisible(item.data);
      this.onSelect(target, path);
    }

    pathTo(id, node = this.tree, acc = []) {
      if (!node) return null;
      const next = [...acc, node];
      if (node.id === id) return next;
      for (const c of node.children || []) {
        const r = this.pathTo(id, c, next);
        if (r) return r;
      }
      return null;
    }

    find(id) { const p = this.pathTo(id); return p ? p[p.length - 1] : null; }

    // ------------------------------------------------------------ 이동/확대
    applyView() {
      if (this.vp) this.vp.setAttribute("transform", `translate(${this.view.x},${this.view.y}) scale(${this.view.k})`);
    }

    fit() {
      if (!this.bounds) return;
      const r = this.svg.getBoundingClientRect();
      const bw = this.bounds.x1 - this.bounds.x0, bh = this.bounds.y1 - this.bounds.y0;
      const k = Math.max(0.35, Math.min((r.width - 60) / bw, (r.height - TOP_PAD - 30) / bh, 1.15));
      this.view = { k, x: (r.width - bw * k) / 2 - this.bounds.x0 * k, y: TOP_PAD + (r.height - TOP_PAD - 20 - bh * k) / 2 - this.bounds.y0 * k };
      this.applyView();
    }

    zoomBy(f, cx, cy) {
      const r = this.svg.getBoundingClientRect();
      const px = cx ?? r.width / 2, py = cy ?? r.height / 2;
      const k = Math.max(0.3, Math.min(2.5, this.view.k * f));
      this.view.x = px - (px - this.view.x) * (k / this.view.k);
      this.view.y = py - (py - this.view.y) * (k / this.view.k);
      this.view.k = k;
      this.applyView();
    }

    ensureVisible(n) {
      const r = this.svg.getBoundingClientRect();
      const { x, y, k } = this.view;
      const sx = n.x * k + x, sy = n.y * k + y, sw = n.w * k;
      if (sx < 10 || sx + sw > r.width - 10 || sy < TOP_PAD || sy > r.height - 20) {
        this.view.x = r.width / 2 - (n.x + n.w / 2) * k;
        this.view.y = r.height / 2 - n.y * k;
        this.applyView();
      }
    }

    _bindPanZoom() {
      let drag = null;
      this.svg.addEventListener("pointerdown", (e) => {
        if (e.target.closest(".node")) return;
        drag = { x: e.clientX, y: e.clientY, vx: this.view.x, vy: this.view.y };
        this.svg.setPointerCapture(e.pointerId);
        this.svg.classList.add("dragging");
      });
      this.svg.addEventListener("pointermove", (e) => {
        if (!drag) return;
        this.view.x = drag.vx + (e.clientX - drag.x);
        this.view.y = drag.vy + (e.clientY - drag.y);
        this.applyView();
      });
      const end = () => { drag = null; this.svg.classList.remove("dragging"); };
      this.svg.addEventListener("pointerup", end);
      this.svg.addEventListener("pointercancel", end);
      this.svg.addEventListener("wheel", (e) => {
        if (!this.tree) return;
        e.preventDefault();
        const r = this.svg.getBoundingClientRect();
        this.zoomBy(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top);
      }, { passive: false });
    }
  }

  window.MindMap = MindMap;
})();
