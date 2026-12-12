import { ProfileStore, ProfileStoreError, MAX_SAVE_RETRIES } from "/js/profile_store.js";

const SYMBOLS = {
  "character:sun": "☀", "character:empress": "♛", "character:magician": "✦", "character:star": "★",
  "character:lovers": "♥", "character:high_priestess": "☾", "character:fool": "✿", "character:hermit": "❂",
};
const AXIS_LABEL = { E: ["D", "G"], R: ["T", "I"], X: ["N", "C"] };
const DIR_LABEL = { D: "먼저 표현", G: "천천히 표현", T: "함께하는 시간", I: "각자의 시간", N: "새로운 경험", C: "익숙한 편안함" };

const app = document.getElementById("app");
const store = new ProfileStore(() => window.localStorage);

const state = {
  questionnaire: null,
  answers: {},        // { q01: "a", ... }
  index: 0,
  mode: "first",      // first | retake
  pending: null,      // 결과 화면에서 아직 저장하지 않은 { profile, character, disclaimer }
  saveFailures: 0,
  homeNotice: null,
};

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v !== false && v !== null && v !== undefined) el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}
function render(...nodes) { app.replaceChildren(...nodes); window.scrollTo(0, 0); }
function notice(kind, text) { return h("div", { class: "notice " + kind, role: kind === "error" ? "alert" : "status" }, text); }

async function api(path, options) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  try {
    const res = await fetch(path, { ...options, signal: controller.signal });
    let body = null;
    try { body = await res.json(); } catch (e) { /* 본문 없음 */ }
    return { ok: res.ok, status: res.status, body };
  } finally { clearTimeout(timer); }
}

async function loadQuestionnaire() {
  if (state.questionnaire) return state.questionnaire;
  const r = await api("/api/tendency/questions");
  if (!r.ok) throw new Error("질문을 불러오지 못했어요.");
  state.questionnaire = r.body;
  return r.body;
}

// ---------- 화면: 소개 ----------
function showIntro(message) {
  render(h("section", { class: "panel center" },
    h("div", { class: "tarot-card" },
      h("div", { class: "symbol" }, "✦"),
      h("div", { class: "name" }, "나의 연애 타로"),
      h("div", { class: "tagline" }, "15개의 질문으로 나의 연애 성향을 상징하는 타로 캐릭터를 만나 보세요.")),
    message ? notice("info", message) : null,
    h("p", { class: "muted" }, "연애 경험이 없어도 괜찮아요. '만약 ~라면'을 떠올리며 편하게 골라 보세요."),
    h("p", { class: "muted" }, "결과는 이 브라우저에 저장되어 다음 방문 때 테스트 없이 바로 이어서 쓸 수 있어요."),
    h("div", { class: "row center" }, h("button", { class: "btn primary", onclick: () => startTest("first") }, "테스트 시작하기"))));
}

// ---------- 화면: 테스트 ----------
async function startTest(mode) {
  state.mode = mode;
  state.answers = {};
  state.index = 0;
  state.pending = null;
  try {
    await loadQuestionnaire();
  } catch (e) {
    render(h("section", { class: "panel" }, notice("error", "질문을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => startTest(mode) }, "다시 시도"))));
    return;
  }
  showQuestion();
}

function showQuestion(errorText) {
  const qn = state.questionnaire;
  const q = qn.questions[state.index];
  const total = qn.total;
  const chosen = state.answers[q.id];
  const last = state.index === total - 1;
  const options = Object.entries(q.options).map(([key, text]) =>
    h("button", {
      class: "option" + (chosen === key ? " selected" : ""), type: "button", "aria-pressed": chosen === key ? "true" : "false",
      onclick: () => { state.answers[q.id] = key; showQuestion(); },
    }, text));
  render(h("section", { class: "panel" },
    h("div", { class: "muted" }, `질문 ${state.index + 1} / ${total}`),
    h("div", { class: "progress", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": state.index + 1 },
      h("span", { style: `width:${((state.index + 1) / total) * 100}%` })),
    h("div", { class: "q-title" }, q.text_ko),
    options,
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn", disabled: state.index === 0 ? "disabled" : false, onclick: () => { state.index -= 1; showQuestion(); } }, "이전"),
      h("button", { class: "btn primary", onclick: () => onNext(q, last) }, last ? "결과 보기" : "다음"),
      state.mode === "retake" ? h("button", { class: "btn", onclick: () => { state.answers = {}; showHome(); } }, "취소") : null)));
}

function onNext(q, last) {
  if (!state.answers[q.id]) { showQuestion("답을 하나 골라 주세요."); return; }
  if (!last) { state.index += 1; showQuestion(); return; }
  submitAnswers();
}

async function submitAnswers() {
  render(h("section", { class: "panel center" }, h("p", {}, "성향을 분석하고 있어요…")));
  const answers = state.questionnaire.questions.map((q) => ({ question_id: q.id, option: state.answers[q.id] }));
  let r;
  try {
    r = await api("/api/tendency/analyze", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ test_version: state.questionnaire.test_version, answers }),
    });
  } catch (e) {
    r = { ok: false, body: null };
  }
  if (!r.ok) {
    const msg = r.body?.error?.message || "결과를 만들지 못했어요. 답변은 그대로 두었으니 다시 시도해 주세요.";
    state.index = state.questionnaire.total - 1;
    showQuestion(msg);
    return;
  }
  state.pending = { profile: r.body.profile, character: r.body.character, scores: r.body.tendency_scores, disclaimer: r.body.disclaimer };
  state.saveFailures = 0;
  showResult();
}

// ---------- 화면: 결과 ----------
function characterCard(character, labelText) {
  return h("div", { class: "tarot-card" },
    h("div", { class: "symbol" }, SYMBOLS[character.id] || "✦"),
    h("div", { class: "label" }, labelText),
    h("div", { class: "name" }, character.name_ko),
    h("div", { class: "tagline" }, character.tagline),
    h("div", { class: "chips" }, character.traits.map((t) => h("span", { class: "chip" }, t))));
}

function scoreLine(scores) {
  const parts = [];
  for (const axis of ["E", "R", "X"]) {
    const [a, b] = AXIS_LABEL[axis];
    parts.push(`${DIR_LABEL[a]} ${scores[axis][a]} : ${scores[axis][b]} ${DIR_LABEL[b]}`);
  }
  return parts.join(" · ");
}

function showResult(errorText) {
  const p = state.pending;
  const isRetake = state.mode === "retake";
  render(h("section", { class: "panel" },
    h("h2", { class: "center" }, "당신의 기본 타로 캐릭터"),
    characterCard(p.character, "나의 기본 캐릭터"),
    h("p", {}, p.character.description),
    h("div", { class: "info-block" }, h("strong", {}, "강점 "), p.character.strength),
    h("div", { class: "info-block" }, h("strong", {}, "작은 팁 "), p.character.tip),
    h("div", { class: "score" }, scoreLine(p.scores)),
    notice("info", p.disclaimer),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: saveProfile },
        state.saveFailures > 0 ? `다시 저장하기 (${state.saveFailures}/${MAX_SAVE_RETRIES}회 실패)` : (isRetake ? "이 결과로 프로필 바꾸기" : "프로필 저장하고 시작하기")),
      isRetake ? h("button", { class: "btn", onclick: () => { state.pending = null; showHome(); } }, "취소") : h("button", { class: "btn", onclick: () => startTest("first") }, "다시 해 보기"))));
}

function saveProfile() {
  const p = state.pending;
  if (state.saveFailures >= MAX_SAVE_RETRIES) {
    showResult("저장에 계속 실패했어요. 브라우저의 저장 공간(시크릿 모드, 저장 차단 설정)을 확인한 뒤 페이지를 새로고침해 주세요. 결과는 이 화면에 남아 있어요.");
    return;
  }
  let profile = p.profile;
  if (state.mode === "retake") {
    let old = null;
    try { old = store.load(); } catch (e) {
      showResult("이전 프로필을 읽지 못해 변경하지 않았어요. 저장소 접근을 확인한 뒤 다시 시도해 주세요.");
      return;
    }
    profile = { ...profile, activity_preferences: old?.activity_preferences ?? [] };
  }
  try {
    store.save(profile);
  } catch (e) {
    if (e instanceof ProfileStoreError) {
      state.saveFailures += 1;
      showResult("프로필 저장에 실패했어요. 결과는 그대로 두었어요. 다시 저장해 보세요. (프로필 저장 문제)");
      return;
    }
    throw e;
  }
  state.homeNotice = "프로필을 저장했어요. 같은 브라우저로 다시 방문하면 테스트 없이 이 프로필을 불러와요.";
  state.pending = null;
  showHome();
}

// ---------- 화면: 개인화 홈 ----------
async function showHome() {
  let profile;
  try {
    profile = store.load();
  } catch (e) {
    showIntro("저장된 프로필을 불러오지 못해서 새로 시작해요. (프로필 저장 문제)");
    return;
  }
  if (!profile) { showIntro(); return; }
  let character = null;
  try {
    const r = await api("/api/characters");
    character = r.body.characters.find((c) => c.id === profile.character_id);
  } catch (e) { /* 아래에서 처리 */ }
  if (!character) {
    render(h("section", { class: "panel" }, notice("error", "캐릭터 정보를 불러오지 못했어요. 서버가 켜져 있는지 확인해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: showHome }, "다시 시도"))));
    return;
  }
  const notices = state.homeNotice ? notice("ok", state.homeNotice) : null;
  state.homeNotice = null;
  render(h("section", { class: "panel" },
    notices,
    h("h2", { class: "center" }, "나의 연애 타로 홈"),
    characterCard(character, "나의 기본 캐릭터"),
    h("p", { class: "muted center" }, "상황에 따라 뽑는 카드는 기본 캐릭터와 별개예요. 오늘의 고민이 기본 성향을 바꾸지 않아요."),
    h("div", { class: "services" },
      serviceBox("상황별 타로 · 관계 조언", "현재 상황에 새로운 관점을 더해 줘요."),
      serviceBox("개인화 응원 메시지", "지금의 감정에 맞는 응원을 건네요."),
      serviceBox("데이트 코스 추천", "예산과 시간에 맞춰 추천해 드려요.")),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => startTest("retake") }, "성향 다시 검사하기"),
      h("button", { class: "btn danger", onclick: resetProfile }, "프로필 초기화"))));
}

function serviceBox(title, desc) {
  return h("div", { class: "service" }, h("span", { class: "badge" }, "준비 중"), h("h3", {}, title), h("div", { class: "muted" }, desc));
}

function resetProfile() {
  if (!window.confirm("저장된 프로필을 삭제하고 처음부터 다시 시작할까요?")) return;
  try {
    store.clear();
  } catch (e) {
    render(h("section", { class: "panel" }, notice("error", "프로필 초기화에 실패했어요. 저장된 프로필은 그대로 남아 있어요. (프로필 저장 문제)"),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: showHome }, "돌아가기"))));
    return;
  }
  showIntro("프로필을 초기화했어요.");
}

// ---------- 시작 ----------
showHome();
