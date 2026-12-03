"use strict";
/* 선 아이콘 (이모지 대신). 모든 화면에서 같이 쓴다: icon("shield") → <svg class="ic"> */

const SVG_NS = "http://www.w3.org/2000/svg";

/* 선 아이콘 (24x24, stroke). 이모지 대신 쓴다. */
const ICONS = {
  shield: "M12 3 4.5 6v5.5c0 4.6 3.2 8.6 7.5 9.5 4.3-.9 7.5-4.9 7.5-9.5V6L12 3z",
  check: "M5 12.5l4.5 4.5L19 7.5",
  x: "M6 6l12 12M18 6 6 18",
  alert: "M12 4 2.8 19.5h18.4L12 4zM12 10v4.5M12 17.2v.3",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 7.8v.3",
  lock: "M7 11V8a5 5 0 0 1 10 0v3M5.5 11h13v9.5h-13z",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5c1.2-3.6 4-5.5 7.5-5.5s6.3 1.9 7.5 5.5",
  logout: "M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10",
  book: "M5 4.5h9.5a3 3 0 0 1 3 3V20H8a3 3 0 0 1-3-3V4.5zM5 17a3 3 0 0 1 3-3h9.5",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.5 20 20",
  chat: "M4.5 5.5h15v10h-9l-4.5 3.5v-3.5h-1.5z",
  folder: "M3.5 6.5h6l2 2h9v10h-17z",
  play: "M8 5.5v13l10.5-6.5z",
  radar: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 12l5.5-5.5M12 16a4 4 0 1 0 0-8",
  key: "M14.5 9.5a4.5 4.5 0 1 1-1.3-3.2M13.2 6.3 20 13l-2 2-1.5-1.5L15 15l-1.5-1.5",
  tool: "M14.5 6.5a4 4 0 0 0-5.3 5.3L4 17l3 3 5.2-5.2a4 4 0 0 0 5.3-5.3l-2.4 2.4-2.6-.4-.4-2.6z",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  trash: "M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13",
  file: "M6 3.5h8l4 4v13H6zM14 3.5v4h4",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 12l2-1-1-3-2.2.3-1.3-1.3L16.8 4.8 14 3.5l-1 2h-2l-1-2-2.8 1.3.3 2.2L6.2 8.3 4 8 3 11l2 1v0l-2 1 1 3 2.2-.3 1.3 1.3-.3 2.2L10 20.5l1-2h2l1 2 2.8-1.3-.3-2.2 1.3-1.3 2.2.3 1-3-2-1z",
  arrowRight: "M5 12h14M13 6l6 6-6 6",
  arrowLeft: "M19 12H5M11 6l-6 6 6 6",
  plus: "M12 5v14M5 12h14",
  send: "M12 19.5V5M5.5 11.5 12 5l6.5 6.5",
  stop: "M7.5 7.5h9v9h-9z",
  minus: "M5 12h14",
  external: "M14 4.5h5.5V10M19.5 4.5 11 13M18 14v5.5H4.5V6H10",
  sparkle: "M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2L5 10.5l5.2-1.8z",
};

function icon(name, cls = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `ic ${cls}`.trim());
  const p = document.createElementNS(SVG_NS, "path");
  p.setAttribute("d", ICONS[name] || ICONS.info);
  svg.appendChild(p);
  return svg;
}
