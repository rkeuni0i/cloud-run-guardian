"use strict";
(function () {
  const info = document.getElementById("info");
  const msg = document.getElementById("msg");
  const nav = document.getElementById("nav");
  const delCard = document.getElementById("delete-card");
  const confirmInput = document.getElementById("confirm");
  const delBtn = document.getElementById("delete-btn");

  function kv(rows) {
    return h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
  }

  async function logout() {
    try { await api("/logout", { method: "POST" }); } catch { /* 이미 끝남 */ }
    location.href = "/login?done=logout";
  }

  api("/api/me").then((me) => {
    // 로그인 모드의 관리자는 점검 화면을 쓰지 않는다 (관리자 화면으로 바로 감)
    if (!(me.login && me.is_admin)) nav.append(h("a", { href: "/" }, icon("arrowLeft"), "점검 화면"));
    if (me.is_admin) nav.append(h("a", { href: "/admin" }, icon("settings"), "관리자"));
    if (!me.login) {
      info.append(h("h2", { class: "first" }, "로컬 모드"),
        h("p", {}, "로그인 기능을 켜지 않고 이 PC 에서만 쓰는 모드예요. 회원 정보를 저장하지 않으며, ",
          "Google Cloud 조회는 이 PC 에 로그인된 gcloud 계정으로 합니다."));
      delCard.classList.add("hidden");
      return;
    }
    nav.append(h("a", { href: "#", onclick: (e) => { e.preventDefault(); logout(); } }, icon("logout"), "로그아웃"));
    if (me.status === "pending_guardian") {
      msg.append(notice("warn", "법정대리인 동의를 확인하고 있어요. 관리자가 법정대리인에게 확인한 뒤 이용할 수 있습니다."));
    }
    const c = me.consents || {};
    info.append(h("h2", { class: "first" }, "계정"), kv([
      ["Google 이메일", h("span", {}, me.email, h("span", { class: "small muted" }, "  (저장하지 않음 · 로그인 중에만 사용)"))],
      ["회원 번호(가명)", h("code", {}, me.user_id)],
      ["상태", me.status === "active" ? h("span", { class: "pill ok" }, "이용 중") : h("span", { class: "pill warn" }, "법정대리인 확인 대기")],
      ["연령 구분", me.age_group === "under_14" ? "만 14세 미만" : "만 14세 이상"],
      ["가입일", fmtTime(me.created_at)],
      ["권한", me.is_admin ? "관리자" : "일반 사용자"],
    ]), h("h2", {}, "동의 내역"), kv([
      ["이용약관", `${c.terms_version} 버전 · ${fmtTime(c.terms_at)}`],
      ["개인정보 수집·이용", `${c.collect_version} 버전 · ${fmtTime(c.collect_at)}`],
      ["개인정보 처리방침", `${c.privacy_version} 버전 · ${fmtTime(c.privacy_at)}`],
      ["생성형 AI 고지 확인", fmtTime(c.ai_notice_at)],
    ]));
    if (me.guardian) {
      info.append(h("h2", {}, "법정대리인"), kv([
        ["이름", me.guardian.name || "-"], ["연락처", me.guardian.contact || "-"],
        ["동의한 시각", fmtTime(me.guardian.consent_at)], ["관리자 확인", me.guardian.verified_at ? fmtTime(me.guardian.verified_at) : "확인 전"],
      ]));
    }
  }).catch((e) => msg.append(notice("error", e.message)));

  confirmInput.addEventListener("input", () => { delBtn.disabled = confirmInput.value.trim() !== "탈퇴"; });
  delBtn.addEventListener("click", async () => {
    delBtn.disabled = true;
    try {
      const r = await api("/api/me", { method: "DELETE", body: { confirm: confirmInput.value.trim() } });
      try { localStorage.clear(); sessionStorage.clear(); } catch { /* 저장소 막힘 */ }
      const e = r.erased || {};
      msg.replaceChildren(notice("ok", `탈퇴했어요. 회원 정보 ${e.account || 0}건, 변경 요청 ${e.change_requests || 0}건, ` +
        `감사 기록 내용 ${e.audit_rows_erased || 0}건, 질문 ${(e.candidates_deleted || 0) + (e.candidates_stripped || 0)}건을 파기했습니다.`));
      info.replaceChildren(h("a", { class: "btn ghost", href: "/login?done=deleted" }, "처음 화면으로"));
      delCard.classList.add("hidden");
      nav.replaceChildren();
    } catch (err) {
      msg.replaceChildren(notice("error", err.message));
      delBtn.disabled = false;
    }
  });
})();
