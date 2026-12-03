"use strict";
(function () {
  const MESSAGES = {
    denied: "Google 로그인을 취소했어요.",
    expired: "로그인 시간이 지났어요. 다시 시도해 주세요.",
    scope: "Google 동의 화면의 '보기' 권한(Google Cloud 데이터 보기 · Cloud Run 보기)에 모두 동의해야 프로젝트를 점검할 수 있어요. 다시 로그인하면서 해당 항목을 선택해 주세요.",
    failed: "로그인 확인에 실패했어요. 잠시 후 다시 시도해 주세요.",
    deleted: "탈퇴가 완료됐어요. 저장된 정보는 모두 파기했습니다.",
    logout: "로그아웃했어요.",
  };
  const code = new URLSearchParams(location.search).get("error") || new URLSearchParams(location.search).get("done");
  if (code && MESSAGES[code]) {
    const kind = code === "deleted" || code === "logout" ? "ok" : "error";
    document.getElementById("msg").appendChild(notice(kind, MESSAGES[code]));
  }
})();
