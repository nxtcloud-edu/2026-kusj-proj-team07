// 개인화 서비스 화면: 응원 메시지, 상황별 타로·관계 조언, 데이트 코스 추천, 활동 선호 수정.
// 고민과 결과는 이 페이지의 메모리에만 두고 localStorage나 서버에 저장하지 않는다.
import { h, render, notice, api, postJson, characterCard, loadingPanel, sourceBadge } from "/js/dom.js";

const AI_TIMEOUT_MS = 45000; // 서버의 AI 최대 대기(잠정 30초)보다 길게
let ctx = null;              // { store, showHome, showIntro, startTest, characterFor }
const memory = {
  options: null, activities: null, status: null, cards: null,
  situation: { relationship_status: "", emotion: "", worry: "" },
  dateForm: null, lastCard: null, cheerCache: new Map(),
};

export function setupServices(c) { ctx = c; }

export async function aiStatus() {
  try {
    const r = await api("/api/service/status");
    memory.status = r.ok ? r.body : null;
  } catch (e) { memory.status = null; }
  return memory.status;
}

export function activityName(id) {
  const found = memory.activities?.options.find((o) => o.id === id);
  return found ? found.name_ko : id;
}

async function loadOptions() {
  if (!memory.options) {
    const [o, a] = await Promise.all([api("/api/service/options"), api("/api/profile/options")]);
    if (!o.ok || !a.ok) throw new Error("options");
    memory.options = o.body;
    memory.activities = a.body;
  }
  return memory.options;
}
loadOptions().catch(() => {});

// 프로필 오류는 AI 대체 응답과 다른 메시지로 보여 준다.
function profileProblem(message) {
  render(h("section", { class: "panel" },
    notice("error", message || "저장된 프로필을 불러오지 못했어요. (프로필 저장 문제)"),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => ctx.startTest("first") }, "성향 테스트 다시 하기"),
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로"))));
}

async function currentProfile() {
  let profile = null;
  try { profile = ctx.store.load(); } catch (e) { profileProblem(); return null; }
  if (!profile) { ctx.showIntro("먼저 성향 테스트로 프로필을 만들어 주세요."); return null; }
  try { await loadOptions(); } catch (e) {
    render(h("section", { class: "panel" }, notice("error", "서비스 정보를 불러오지 못했어요. 서버가 켜져 있는지 확인해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로"))));
    return null;
  }
  return profile;
}

function homeButton(label = "홈으로") {
  return h("button", { class: "btn", type: "button", onclick: () => ctx.showHome() }, label);
}

function selectField(id, label, values, current, placeholder, required) {
  const select = h("select", { id, name: id },
    h("option", { value: "" }, placeholder),
    values.map((v) => {
      const value = typeof v === "string" ? v : String(v.id);
      const text = typeof v === "string" ? v : v.name_ko;
      return h("option", { value, ...(value === String(current ?? "") ? { selected: "selected" } : {}) }, text);
    }));
  return h("label", { class: "field", for: id },
    h("span", { class: "field-label" }, label, required ? h("span", { class: "req" }, " *필수") : h("span", { class: "opt" }, " 선택")),
    select);
}

function privacyNotice() {
  const external = memory.status?.external_ai;
  return notice("info", (external
    ? "입력한 상황과 고민은 결과를 만들기 위해 외부 AI(Gemini)로 전송돼요. "
    : "지금은 외부 AI로 전송하지 않는 모드예요. AI 모드에서는 입력이 외부 AI로 전송될 수 있어요. ") +
    "이름, 연락처, 학교, 학번처럼 누군지 알 수 있는 정보는 적지 마세요. 고민과 결과는 저장하지 않아요.");
}
// 상황 입력 폼(응원, 조언 공통). 제출 전 검증하며 입력값을 유지한다.
function situationForm({ title, intro, submitLabel, onSubmit, errorText }) {
  const opts = memory.options;
  const s = memory.situation;
  const worry = h("textarea", { id: "worry", name: "worry", rows: "4", placeholder: "예: 연락을 먼저 해도 될지 고민돼요." });
  worry.value = s.worry || "";
  const counter = h("div", { class: "counter muted" }, `${worry.value.length} / ${opts.worry_max_length}자`);
  worry.addEventListener("input", () => {
    counter.textContent = `${worry.value.length} / ${opts.worry_max_length}자`;
    counter.classList.toggle("over", worry.value.length > opts.worry_max_length);
  });
  const form = h("form", { class: "form", novalidate: "novalidate" },
    selectField("relationship_status", "관계 상태", opts.relationship_statuses, s.relationship_status, "선택해 주세요", true),
    selectField("emotion", "지금의 감정", opts.emotions, s.emotion, "선택해 주세요", true),
    h("label", { class: "field", for: "worry" }, h("span", { class: "field-label" }, "고민", h("span", { class: "opt" }, " 선택")), worry, counter),
    privacyNotice(),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, submitLabel), homeButton()));
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    memory.situation = {
      relationship_status: form.querySelector("#relationship_status").value,
      emotion: form.querySelector("#emotion").value,
      worry: worry.value,
    };
    const again = (msg) => situationForm({ title, intro, submitLabel, onSubmit, errorText: msg });
    const missing = [];
    if (!memory.situation.relationship_status.trim()) missing.push("관계 상태");
    if (!memory.situation.emotion.trim()) missing.push("지금의 감정");
    if (missing.length) { again(`다음 항목을 선택해 주세요: ${missing.join(", ")}`); return; }
    if (worry.value.length > opts.worry_max_length) {
      again(`고민은 ${opts.worry_max_length}자 이하로 적어 주세요. (지금 ${worry.value.length}자)`);
      return;
    }
    onSubmit(situationPayload());
  });
  render(h("section", { class: "panel" }, h("h2", {}, title), h("p", { class: "muted" }, intro), form));
}

function situationPayload() {
  const s = memory.situation;
  const out = { relationship_status: s.relationship_status, emotion: s.emotion };
  if (s.worry && s.worry.trim()) out.worry = s.worry.trim();
  return out;
}

async function callService(path, body, loadingText) {
  render(loadingPanel(loadingText));
  try {
    return await postJson(path, { schema_version: "1", ...body }, AI_TIMEOUT_MS);
  } catch (e) {
    return { ok: false, status: 0, body: null };
  }
}

// 응답 오류를 범주별로 나눠 처리한다. 처리했으면 true(성공과 대체 응답은 false).
function handleFailure(r, retry) {
  if (r.ok && r.body?.success) return false;
  const err = r.body?.error;
  if (err?.category === "PROFILE_ACCESS") { profileProblem(err.message); return true; }
  const fields = err?.details?.fields?.length ? ` (${err.details.fields.join(", ")})` : "";
  retry((err?.message || "결과를 받지 못했어요. 연결을 확인한 뒤 다시 시도해 주세요.") + fields);
  return true;
}

// ---------- 응원 메시지 ----------
export async function openCheer(errorText) {
  if (!(await currentProfile())) return;
  situationForm({
    title: "개인화 응원 메시지",
    intro: "지금의 감정과 관계 상태를 알려 주면, 나의 기본 캐릭터와 성향에 맞춘 응원을 건네요. 카드는 뽑지 않아도 돼요.",
    submitLabel: "응원 받기",
    errorText: typeof errorText === "string" ? errorText : null,
    onSubmit: requestCheer,
  });
}

async function requestCheer(situation) {
  const profile = await currentProfile();
  if (!profile) return;
  const key = JSON.stringify({ profile, situation });
  if (memory.cheerCache.has(key)) { showCheer(memory.cheerCache.get(key), true); return; }
  const r = await callService("/api/service/cheer", { profile, situation }, "응원 메시지를 준비하고 있어요…");
  if (handleFailure(r, (msg) => openCheer(msg))) return;
  if (!r.body.fallback_used) memory.cheerCache.set(key, r.body);
  showCheer(r.body, false);
}

function showCheer(result, reused) {
  render(h("section", { class: "panel" },
    h("h2", { class: "center" }, "오늘의 응원 메시지"),
    characterCard(result.base_character, "나의 기본 캐릭터", true),
    sourceBadge(result),
    reused ? notice("info", "같은 상황에서 받은 메시지를 다시 보여 드려요. 새로 요청하지 않았어요.") : null,
    h("blockquote", { class: "message" }, result.cheer.message),
    h("div", { class: "info-block" }, h("strong", {}, "부담 없는 작은 행동 "), result.cheer.small_action),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => openCheer() }, "다른 상황으로 다시 받기"),
      homeButton())));
}
// ---------- 아래 서비스는 다음 단계에서 연결한다 ----------
export async function openAdvice() { ctx.showHome("상황별 타로는 곧 연결돼요."); }
export async function openDate() { ctx.showHome("데이트 코스 추천은 곧 연결돼요."); }
export async function openPreferences() { ctx.showHome("활동 선호 수정은 곧 연결돼요."); }