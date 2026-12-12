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
// ---------- 상황별 타로 · 관계 조언 ----------
export async function openAdvice(errorText) {
  if (!(await currentProfile())) return;
  situationForm({
    title: "상황별 타로 · 관계 조언",
    intro: "지금의 상황을 알려 주면 나의 기본 캐릭터와 성향을 바탕으로 돌아볼 관점과 대화 방법을 정리해 드려요. 다음 단계에서 카드를 뽑거나 카드 없이 받을 수 있어요.",
    submitLabel: "다음: 카드 선택",
    errorText: typeof errorText === "string" ? errorText : null,
    onSubmit: cardStep,
  });
}

function cardStep(situation) {
  render(h("section", { class: "panel" },
    h("h2", {}, "오늘의 상황 카드"),
    h("p", { class: "muted" }, "상황 카드는 지금을 돌아볼 관점을 하나 더해 줄 뿐이에요. 나의 기본 캐릭터와는 별개이고, 미래나 상대의 마음을 정하지 않아요."),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => pickCards(situation) }, "카드 뽑기"),
      h("button", { class: "btn", onclick: () => requestAdvice(situation, null) }, "카드 없이 조언 받기"),
      h("button", { class: "btn", onclick: () => openAdvice() }, "상황 다시 입력하기"))));
}

async function pickCards(situation) {
  if (!memory.cards) {
    render(loadingPanel("카드를 섞고 있어요…"));
    try {
      const r = await api("/api/cards");
      if (!r.ok) throw new Error("cards");
      memory.cards = r.body.cards;
    } catch (e) {
      render(h("section", { class: "panel" }, notice("error", "카드 목록을 불러오지 못했어요. 카드 없이 조언을 받을 수도 있어요."),
        h("div", { class: "row" },
          h("button", { class: "btn", onclick: () => pickCards(situation) }, "다시 시도"),
          h("button", { class: "btn", onclick: () => requestAdvice(situation, null) }, "카드 없이 조언 받기"))));
      return;
    }
  }
  const deck = [...memory.cards];
  for (let i = deck.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
  const choices = deck.slice(0, 5);
  render(h("section", { class: "panel center" },
    h("h2", {}, "마음이 가는 카드 한 장을 골라 주세요"),
    h("div", { class: "card-grid" }, choices.map((c, i) =>
      h("button", { class: "card-back", type: "button", "aria-label": `카드 ${i + 1}`,
        onclick: () => revealCard(situation, c, Math.random() < 0.5 ? "upright" : "reversed") }, "✦"))),
    h("div", { class: "row center" }, h("button", { class: "btn", onclick: () => cardStep(situation) }, "뒤로"))));
}

function revealCard(situation, card, orientation) {
  render(h("section", { class: "panel center" },
    h("h2", {}, "오늘의 상황 카드"),
    h("div", { class: "situational-card" },
      h("div", { class: "label" }, "오늘의 상황 카드"),
      h("div", { class: "name" }, card.name_ko),
      h("div", { class: "muted" }, `${card.name_en} · ${orientation === "upright" ? "정방향" : "역방향"}`)),
    h("div", { class: "row center" },
      h("button", { class: "btn primary", onclick: () => requestAdvice(situation, { card_id: card.card_id, orientation }) }, "이 카드로 조언 받기"),
      h("button", { class: "btn", onclick: () => pickCards(situation) }, "다시 뽑기"))));
}

async function requestAdvice(situation, cardReading) {
  const profile = await currentProfile();
  if (!profile) return;
  const body = { profile, situation };
  if (cardReading) body.card_reading = cardReading;
  const r = await callService("/api/service/advice", body, "나의 성향과 상황을 함께 살펴보고 있어요…");
  if (handleFailure(r, (msg) => openAdvice(msg))) return;
  if (r.body.situational_card) memory.lastCard = r.body.situational_card;
  showAdvice(r.body, situation);
}

function listSection(title, items) {
  return [h("h3", { class: "section-title" }, title), h("ul", { class: "list" }, items.map((t) => h("li", {}, t)))];
}

function showAdvice(result, situation) {
  const adv = result.advice;
  const card = result.situational_card;
  const cardBox = card
    ? h("div", { class: "situational-card" },
        h("div", { class: "label" }, "오늘의 상황 카드"),
        h("div", { class: "name" }, card.name_ko),
        h("div", { class: "muted" }, `${card.orientation_ko} · 테마: ${card.theme_label}`),
        h("p", {}, card.meaning))
    : h("div", { class: "situational-card" },
        h("div", { class: "label" }, "오늘의 상황 카드"),
        h("div", { class: "name" }, "카드 없음"),
        h("p", { class: "muted" }, "카드를 뽑지 않고 성향과 현재 상황만으로 만든 조언이에요."));
  render(h("section", { class: "panel" },
    h("h2", { class: "center" }, "상황별 타로 · 관계 조언"),
    sourceBadge(result),
    h("div", { class: "pair" }, characterCard(result.base_character, "나의 기본 캐릭터", true), cardBox),
    adv.card_insight ? h("div", { class: "info-block" }, h("strong", {}, "카드가 건네는 관점 "), adv.card_insight) : null,
    listSection("나를 돌아보는 관점", adv.perspectives),
    listSection("이렇게 말해 보면 어떨까요", adv.conversation_methods),
    h("blockquote", { class: "message" }, adv.message),
    notice("info", adv.disclaimer),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => cardStep(situation) }, card ? "다른 카드로 다시 보기" : "카드 뽑고 다시 보기"),
      h("button", { class: "btn", onclick: () => openAdvice() }, "상황 다시 입력하기"),
      homeButton())));
}
// ---------- 데이트 코스 추천 ----------
const won = (n) => `${Number(n).toLocaleString("ko-KR")}원`;
function fmtMin(m) {
  const hours = Math.floor(m / 60), mins = m % 60;
  return hours ? `${hours}시간${mins ? ` ${mins}분` : ""}` : `${mins}분`;
}

export async function openDate(errorText) {
  if (typeof errorText !== "string") errorText = null; // 버튼 클릭 이벤트가 넘어올 수 있다
  if (!(await currentProfile())) return;
  const opts = memory.options;
  const f = memory.dateForm || { budget_krw: "", time_min: "", companion: "", preferred_activity: "", mood: "", must_activity: false, must_mood: false, use_card: false };
  const budget = h("input", { id: "budget_krw", type: "number", min: "0", step: "1000", inputmode: "numeric", placeholder: "예: 30000" });
  budget.value = f.budget_krw;
  const mustActivity = h("input", { id: "must_activity", type: "checkbox", checked: f.must_activity });
  const mustMood = h("input", { id: "must_mood", type: "checkbox", checked: f.must_mood });
  const useCard = memory.lastCard ? h("input", { id: "use_card", type: "checkbox", checked: f.use_card }) : null;
  const form = h("form", { class: "form", novalidate: "novalidate" },
    h("label", { class: "field", for: "budget_krw" }, h("span", { class: "field-label" }, "1인당 예산(원)", h("span", { class: "req" }, " *필수")), budget),
    selectField("time_min", "이용 가능한 시간", opts.time_options_min.map((m) => ({ id: m, name_ko: fmtMin(m) })), f.time_min, "선택해 주세요", true),
    selectField("companion", "누구와 함께하나요? (고르면 꼭 지키는 조건)", opts.companions, f.companion, "정하지 않음", false),
    selectField("preferred_activity", "오늘 하고 싶은 활동", memory.activities.options, f.preferred_activity, "정하지 않음", false),
    h("label", { class: "check" }, mustActivity, "이 활동은 꼭 포함하기"),
    selectField("mood", "원하는 분위기", opts.moods, f.mood, "정하지 않음", false),
    h("label", { class: "check" }, mustMood, "이 분위기는 꼭 맞추기"),
    useCard ? h("label", { class: "check" }, useCard, `오늘 뽑은 상황 카드(${memory.lastCard.name_ko})의 테마 '${memory.lastCard.theme_label}' 참고하기`) : null,
    notice("info", "비용은 1인당 기준 추정치이고, 시간은 이동 시간을 포함한 추정치예요. 실제 장소나 가격을 보장하지 않아요. 예산·시간·동행·'꼭' 표시한 조건은 반드시 지켜요."),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "코스 추천 받기"), homeButton()));
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = (id) => form.querySelector("#" + id).value;
    memory.dateForm = {
      budget_krw: budget.value, time_min: v("time_min"), companion: v("companion"), preferred_activity: v("preferred_activity"), mood: v("mood"),
      must_activity: mustActivity.checked, must_mood: mustMood.checked, use_card: Boolean(useCard?.checked),
    };
    const df = memory.dateForm;
    const problems = [];
    const budgetNum = Number(df.budget_krw);
    if (df.budget_krw === "" || !Number.isInteger(budgetNum) || budgetNum < 0) problems.push("1인당 예산(0 이상의 숫자)");
    if (!df.time_min) problems.push("이용 가능한 시간");
    if (df.must_activity && !df.preferred_activity) problems.push("꼭 포함할 활동");
    if (df.must_mood && !df.mood) problems.push("꼭 맞출 분위기");
    if (problems.length) { openDate(`다음 항목을 확인해 주세요: ${problems.join(", ")}`); return; }
    requestDate();
  });
  render(h("section", { class: "panel" }, h("h2", {}, "데이트 코스 추천"),
    h("p", { class: "muted" }, "나의 성향 점수와 저장한 활동 선호, 오늘의 조건을 함께 반영해 추천해요. AI 없이 규칙으로 동작해요."), form));
}

async function requestDate() {
  const profile = await currentProfile();
  if (!profile) return;
  const df = memory.dateForm;
  const request = { budget_krw: Number(df.budget_krw), time_min: Number(df.time_min), mandatory_fields: [] };
  for (const k of ["companion", "preferred_activity", "mood"]) if (df[k]) request[k] = df[k];
  if (df.must_activity) request.mandatory_fields.push("preferred_activity");
  if (df.must_mood) request.mandatory_fields.push("mood");
  const body = { profile, request };
  if (df.use_card && memory.lastCard) body.card_reading = { card_id: memory.lastCard.card_id, orientation: memory.lastCard.orientation };
  const r = await callService("/api/service/date", body, "조건에 맞는 코스를 찾고 있어요…");
  if (handleFailure(r, (msg) => openDate(msg))) return;
  showDate(r.body);
}

function showDate(result) {
  const d = result.date;
  const names = Object.fromEntries([...memory.options.companions, ...memory.options.moods, ...memory.activities.options].map((o) => [o.id, o.name_ko]));
  const must = new Set(d.applied.mandatory_fields);
  const cond = [`1인당 ${won(d.budget_krw)} 이하`, `${fmtMin(d.time_min)} 이내`];
  for (const k of ["companion", "preferred_activity", "mood"]) if (d.applied[k]) cond.push(`${names[d.applied[k]]}${must.has(k) ? "(필수)" : ""}`);
  if (d.applied.activity_preferences.length) cond.push(`선호: ${d.applied.activity_preferences.map((a) => names[a]).join(", ")}`);
  const courses = d.courses.map((c) => h("div", { class: "course" },
    h("h3", {}, c.name_ko),
    h("div", { class: "meta" }, `1인당 약 ${won(c.total_cost_per_person_krw)} · 이동 포함 약 ${fmtMin(c.total_duration_min)} (이동 약 ${fmtMin(c.travel_min_total)})`),
    h("ol", {}, c.steps.map((s) => h("li", {}, `${s.name_ko} — ${s.kind_ko}, 약 ${won(s.cost_per_person_krw)} · ${fmtMin(s.duration_min)}. ${s.description}`))),
    c.reasons.length ? h("ul", { class: "reasons" }, c.reasons.map((x) => h("li", {}, x))) : null));
  render(h("section", { class: "panel" },
    h("h2", { class: "center" }, "데이트 코스 추천"),
    characterCard(result.base_character, "나의 기본 캐릭터", true),
    sourceBadge(result),
    h("p", { class: "muted" }, "적용한 조건: " + cond.join(" · ")),
    d.courses.length ? notice("info", d.notice) : notice("warn", d.notice),
    !d.courses.length && d.closest ? h("p", { class: "muted" }, `참고: 가장 가까운 코스는 '${d.closest.name_ko}'로 1인당 약 ${won(d.closest.total_cost_per_person_krw)}, 약 ${fmtMin(d.closest.total_duration_min)}이 필요해요.`) : null,
    d.notes.map((n) => notice("info", n)),
    courses,
    d.activities.length ? [h("h3", { class: "section-title" }, "조건 안에서 즐길 수 있는 활동"),
      h("ul", { class: "list" }, d.activities.map((a) => h("li", {}, `${a.name_ko} — 1인당 약 ${won(a.cost_per_person_krw)} · ${fmtMin(a.duration_min)}`)))] : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => openDate() }, "조건 바꾸기"),
      h("button", { class: "btn", onclick: () => openPreferences() }, "활동 선호 수정"),
      homeButton())));
}
// ---------- 활동 선호 수정 (0~3개, 선택 사항) ----------
export async function openPreferences(errorText, draft) {
  if (typeof errorText !== "string") errorText = null; // 버튼 클릭 이벤트가 넘어올 수 있다
  if (!Array.isArray(draft)) draft = null;
  const profile = await currentProfile();
  if (!profile) return;
  const max = memory.activities.max_selections;
  const selected = new Set(draft || profile.activity_preferences || []);
  const status = h("div", { class: "muted", role: "status" }, `${selected.size} / ${max}개 선택`);
  const message = h("div", {});
  const items = memory.activities.options.map((o) => {
    const box = h("input", { type: "checkbox", id: "pref_" + o.id, value: o.id, checked: selected.has(o.id) });
    const label = h("label", { class: "pref-option" + (selected.has(o.id) ? " on" : ""), for: "pref_" + o.id }, box, o.name_ko);
    box.addEventListener("change", () => {
      if (box.checked && selected.size >= max) {
        box.checked = false;
        message.replaceChildren(notice("error", `활동 선호는 최대 ${max}개까지 고를 수 있어요.`));
        return;
      }
      if (box.checked) selected.add(o.id); else selected.delete(o.id);
      label.classList.toggle("on", box.checked);
      status.textContent = `${selected.size} / ${max}개 선택`;
      message.replaceChildren();
    });
    return label;
  });
  const save = () => {
    const prefs = memory.activities.options.map((o) => o.id).filter((id) => selected.has(id));
    try {
      ctx.store.save({ ...profile, activity_preferences: prefs });
    } catch (e) {
      openPreferences("활동 선호를 저장하지 못했어요. 이전 선호는 그대로 남아 있어요. 다시 시도해 주세요. (프로필 저장 문제)", prefs);
      return;
    }
    ctx.showHome("활동 선호를 저장했어요. 다음 데이트 추천부터 반영돼요.");
  };
  render(h("section", { class: "panel" },
    h("h2", {}, "활동 선호 수정"),
    h("p", { class: "muted" }, `좋아하는 활동을 최대 ${max}개까지 골라 주세요. 고르지 않아도 괜찮아요. 저장한 선호는 데이트 코스 추천 순위에 반영돼요.`),
    h("div", { class: "pref-grid" }, items),
    status, message,
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", type: "button", onclick: save }, "저장하기"),
      homeButton("취소하고 홈으로"))));
}