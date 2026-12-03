"use strict";
(function () {
  const form = document.getElementById("form");
  const msg = document.getElementById("msg");
  const all = document.getElementById("all");
  const reqs = [...form.querySelectorAll("input.req")];
  const guardianBox = document.getElementById("guardian-box");
  let reconsent = false;

  function show(kind, text) { msg.replaceChildren(notice(kind, text)); msg.scrollIntoView({ block: "nearest" }); }

  api("/api/signup").then((info) => {
    reconsent = info.reconsent;
    if (reconsent) {
      document.getElementById("title").textContent = "변경된 약관·처리방침 동의";
      document.getElementById("lead").textContent = `처리방침·약관이 바뀌었어요 (${info.policy_version}). 다시 확인하고 동의해 주세요.`;
      document.getElementById("age-box").classList.add("hidden");
    }
  }).catch((e) => show("error", e.message));

  all.addEventListener("change", () => reqs.forEach((c) => { c.checked = all.checked; }));
  reqs.forEach((c) => c.addEventListener("change", () => { all.checked = reqs.every((x) => x.checked); }));
  form.querySelectorAll("input[name=age]").forEach((r) => r.addEventListener("change", () => {
    guardianBox.classList.toggle("hidden", form.age.value !== "under14");
  }));

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (!reqs.every((c) => c.checked)) return show("error", "필수 항목에 모두 동의해야 가입할 수 있어요.");
    const age = form.age.value;
    if (!reconsent && !age) return show("error", "만 14세 이상인지 선택해 주세요.");
    const body = { agree_terms: form.agree_terms.checked, agree_collect: form.agree_collect.checked,
      agree_privacy: form.agree_privacy.checked, ack_ai: form.ack_ai.checked,
      age_14_plus: reconsent ? null : age === "14plus" };
    if (!reconsent && age === "under14") {
      body.guardian = { name: form.g_name.value.trim(), contact: form.g_contact.value.trim(), agree: form.g_agree.checked };
      if (!body.guardian.agree || body.guardian.name.length < 2 || body.guardian.contact.length < 5)
        return show("error", "법정대리인 이름·연락처를 입력하고 법정대리인 동의에 체크해 주세요.");
    }
    document.getElementById("submit").disabled = true;
    try {
      const r = await api("/api/signup", { method: "POST", body });
      location.href = r.next || "/";
    } catch (e) {
      show("error", e.message);
      document.getElementById("submit").disabled = false;
    }
  });

  document.getElementById("cancel").addEventListener("click", async () => {
    try { await api("/api/signup/cancel", { method: "POST" }); } catch { /* 이미 만료 */ }
    location.href = "/login?error=denied";
  });
})();
