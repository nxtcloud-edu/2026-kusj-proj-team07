import { shareControls } from "/js/share.js";
import { ProfileStore, ProfileStoreError, MAX_SAVE_RETRIES, CURRENT_TEST_VERSION } from "/js/profile_store.js";
import { h, render, notice, api, characterCard, characterHero, axisBars, cardImage } from "/js/dom.js";
import * as data from "/js/data.js";
import { setupReading, openReading, cancelReading, openDaily } from "/js/reading.js";
import { setupProfile, showProfile, openDeepProfile } from "/js/profile_page.js";

const store = new ProfileStore(() => window.localStorage);

import { library } from "/js/atlas.js";
document.querySelector("#library").addEventListener("click",library);
let guest = false;
const state = {
  questionnaire: null,
  answers: {},        // { q01: "a", ... }
  index: 0,
  mode: "first",      // first | retake
  pending: null,      // 결과 화면에서 아직 저장하지 않은 결과
  saveFailures: 0,
  homeNotice: null,
};

document.querySelectorAll("[data-nav]").forEach((b) =>
  b.addEventListener("click", () => { cancelReading(); return b.dataset.nav === "profile" ? showProfile() : showHome(); }));

async function loadQuestionnaire() {
  if (state.questionnaire) return state.questionnaire;
  state.questionnaire = await data.questions();
  return state.questionnaire;
}

// ---------- 랜딩 ----------
function showIntro(message) {
  cancelReading();
  const fan = h("div", { class: "hero-fan", "aria-hidden": "true" });
  render(h("section", { class: "page wide" },
    h("div", { class: "hero" },
      h("div", {},
        h("div", { class: "eyebrow" }, "Love Arcana  ·  Tarot Atelier"),
        h("h1", {}, "카드를 펼치면,", h("br"), "마음이 보여요"),
        h("p", { class: "lead" }, "78장의 타로를 직접 섞고 뽑아 보세요. 그림 속 작은 단서에서 나의 마음과 두 사람의 이야기를 읽어요."),
        h("button", { class: "btn ghost", onclick: openDaily }, "오늘의 연애 타로 · 한 장 뽑기"),
        message ? notice("info", message) : null,
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: showGuestHome }, "바로 타로 보기"),
          h("button", { class: "btn", onclick: () => startTest("first") }, "테스트 시작하기 · 연애 성향")),
        h("p", { class: "muted", style: { marginTop: "12px" } }, "성향 테스트 약 4분 · 결과는 이 브라우저에만 저장돼요")),
      fan),
    h("div", { class: "steps" },
      h("div", {}, h("b", {}, "나를 알아보기"), h("span", { class: "muted" }, "감정 표현, 관계의 거리, 경험 선호를 바탕으로 8가지 타로 캐릭터 중 하나를 만나요.")),
      h("div", {}, h("b", {}, "주제 고르기"), h("span", { class: "muted" }, "사랑과 관계, 마음의 위로, 우리의 데이트 가운데 지금 필요한 상담을 골라요.")),
      h("div", {}, h("b", {}, "카드 뽑고 읽기"), h("span", { class: "muted" }, "78장의 덱을 직접 섞고 골라, 배열 위치에 맞춘 리딩을 받아요.")))));
  data.characters().then((body) => {
    const byId = Object.fromEntries(body.characters.map((c) => [c.id, c]));
    for (const id of ["character:lovers", "character:star", "character:sun"]) {
      if (byId[id]?.image_url) fan.append(h("img", { src: byId[id].image_url, alt: "", width: "360", height: "621" }));
    }
  }).catch(() => {});
}

// ---------- 성향 테스트 ----------
async function startTest(mode) {
  cancelReading();
  guest = false;
  state.mode = mode;
  state.answers = {};
  state.index = 0;
  state.pending = null;
  try {
    await loadQuestionnaire();
  } catch (e) {
    render(h("section", { class: "page" }, h("h2", {}, "질문을 불러오지 못했어요"), notice("error", "잠시 뒤 다시 시도해 주세요."),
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
  render(h("section", { class: "page" },
    h("div", { class: "muted" }, `질문 ${state.index + 1} / ${total}`),
    h("div", { class: "progress", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": state.index + 1 },
      h("span", { style: { width: `${((state.index + 1) / total) * 100}%` } })),
    h("h2", { class: "q-title" }, q.text_ko),
    h("div", { role: "group", "aria-label": "답 고르기" }, options),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn", disabled: state.index === 0 ? "disabled" : false, onclick: () => { state.index -= 1; showQuestion(); } }, "이전"),
      h("button", { class: "btn primary", onclick: () => onNext(q, last) }, last ? "결과 보기" : "다음"),
      state.mode === "retake" ? h("button", { class: "btn ghost", onclick: () => { state.answers = {}; showHome(); } }, "취소") : null),
    state.index === 0 ? h("p", { class: "muted", style: { marginTop: "24px" } }, qn.note) : null));
}

function onNext(q, last) {
  if (!state.answers[q.id]) { showQuestion("답을 하나 골라 주세요."); return; }
  if (!last) { state.index += 1; showQuestion(); return; }
  submitAnswers();
}

async function submitAnswers() {
  render(h("section", { class: "page loading" }, h("div", { class: "spinner" }), h("p", {}, "답변을 정리하고 있어요…")));
  const answers = state.questionnaire.questions.map((q) => ({ question_id: q.id, option: state.answers[q.id] }));
  let r;
  try {
    r = await api("/api/tendency/analyze", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ test_version: state.questionnaire.test_version, answers }) });
  } catch (e) { r = { ok: false, body: null }; }
  if (!r.ok) {
    state.index = state.questionnaire.total - 1;
    showQuestion(r.body?.error?.message || "결과를 만들지 못했어요. 답변은 그대로 두었으니 다시 시도해 주세요.");
    return;
  }
  state.pending = { profile: r.body.profile, character: r.body.character, scores: r.body.tendency_scores, disclaimer: r.body.disclaimer };
  state.saveFailures = 0;
  showResult();
}

// ---------- 성향 결과 ----------
function showResult(errorText) {
  const p = state.pending;
  const isRetake = state.mode === "retake";
  const perAxis = state.questionnaire?.per_axis || 7;
  render(h("section", { class: "page" },
    h("h1", { class: "sr-only" }, "당신의 기본 타로 캐릭터"),
    characterHero(p.character, "당신의 기본 타로 캐릭터", h("p", {}, p.character.description)),
    h("hr", { class: "divider" }),
    h("h2", {}, "세 가지 성향의 선택 분포"),
    h("p", { class: "muted" }, `축마다 ${perAxis}문항 중 더 많이 고른 쪽이 캐릭터를 정해요. 막대는 실제로 고른 횟수예요.`),
    axisBars(p.scores, perAxis, data.DIR_LABEL),
    h("hr", { class: "divider" }),
    h("div", { class: "stack" },
      h("div", {}, h("h3", {}, "관계에서 드러날 수 있는 장점"), h("p", {}, p.character.strength)),
      h("div", {}, h("h3", {}, "함께 돌아볼 수 있는 관점"), h("p", {}, p.character.tip))),
    shareControls(p.character),
    notice("info", p.disclaimer),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: saveProfile },
        state.saveFailures > 0 ? `다시 저장하기 (${state.saveFailures}/${MAX_SAVE_RETRIES}회 실패)` : (isRetake ? "이 결과로 프로필 바꾸기" : "프로필 저장하고 시작하기")),
      isRetake ? h("button", { class: "btn ghost", onclick: () => { state.pending = null; showHome(); } }, "취소")
        : h("button", { class: "btn ghost", onclick: () => startTest("first") }, "다시 해 보기"))));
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
    // 재검사해도 활동 선호와 심화 관계 프로필은 그대로 둔다.
    profile = { ...profile, activity_preferences: old?.activity_preferences ?? [] };
    if (old?.relationship_profile) profile.relationship_profile = old.relationship_profile;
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

// ---------- 개인화 홈 ----------
const TOPICS = [
  { kind: "love", card: "/img/cards/major_06_the_lovers.jpg", title: "사랑과 관계", desc: "지금의 관계와 고민을 세 장의 카드로 살펴보고, 내가 고를 수 있는 다음 걸음을 찾아요." },
  { kind: "comfort", card: "/img/cards/major_17_the_star.jpg", title: "마음의 위로", desc: "오늘의 감정 곁에 놓아둘 카드 한 장과, 나에게 맞는 위로와 작은 실천을 건네요." },
  { kind: "date", card: "/img/cards/major_19_the_sun.jpg", title: "우리의 데이트", desc: "세 장의 카드가 그리는 하루를 예산과 시간 안에서 실제로 즐길 수 있는 코스로 이어요." },
];

async function showHome(message) {
  cancelReading();
  if (guest) { showGuestHome(); return; }
  let profile;
  try {
    profile = store.load();
  } catch (e) {
    showIntro("저장된 프로필을 불러오지 못해서 새로 시작해요. (프로필 저장 문제)");
    return;
  }
  if (!profile) { showIntro(); return; }
  let character = null;
  try { character = await data.characterFor(profile); } catch (e) { /* 아래에서 처리 */ }
  if (!character) {
    render(h("section", { class: "page" }, h("h2", {}, "캐릭터 정보를 불러오지 못했어요"), notice("error", "서버가 켜져 있는지 확인해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => showHome() }, "다시 시도"))));
    return;
  }
  const info = typeof message === "string" ? message : state.homeNotice;
  state.homeNotice = null;
  const rpCount = Object.keys(profile.relationship_profile?.answers || {}).length;
  const legacy = profile.test_version !== CURRENT_TEST_VERSION;
  render(h("section", { class: "page wide" },
    info ? notice("ok", info) : null,
    h("div", { class: "eyebrow" }, "나의 연애 타로 홈"),
    h("h1", {}, "오늘은 어떤 이야기를 꺼내 볼까요?"),
    characterCard(character, "나의 기본 캐릭터"),
    legacy ? notice("info", "이전 15문항 검사로 만든 프로필이에요. 그대로 계속 쓸 수 있고, 21문항으로 늘어난 새 검사를 해 볼 수도 있어요.") : null,
    dailyEntry(),
    h("div", { class: "topics" }, TOPICS.map((t) =>
      h("button", { class: "topic", type: "button", onclick: () => openReading(t.kind), "aria-label": `${t.title} 상담 시작` },
        h("div", { class: "topic-art" }, h("img", { src: t.card, alt: "", loading: "lazy", width: "360", height: "621" })),
        h("div", { class: "topic-body" }, h("h3", {}, t.title), h("p", {}, t.desc))))),
    h("div", { class: "profile-strip" },
      h("div", { class: "symbol", "aria-hidden": "true" }, "✶"),
      h("div", {},
        h("strong", {}, rpCount ? `심화 관계 프로필 · ${rpCount}/6 응답` : "심화 관계 프로필 (선택)"),
        h("div", { class: "muted" }, rpCount ? "갈등 대응, 위로 방식, 관계 가치관이 상담에 반영되고 있어요." : "6개 질문에 답하면 대화 방법과 위로를 더 나에게 맞출 수 있어요.")),
      h("button", { class: "btn", onclick: () => openDeepProfile() }, rpCount ? "수정하기" : "작성하기")),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => showProfile() }, "내 프로필 관리"),
      h("button", { class: "btn", onclick: () => startTest("retake") }, "성향 다시 검사하기"),
      h("button", { class: "btn ghost danger", onclick: resetProfile }, "프로필 초기화"))));
}

function resetProfile() {
  if (!window.confirm("저장된 프로필을 삭제하고 처음부터 다시 시작할까요?")) return;
  try {
    store.clear();
  } catch (e) {
    render(h("section", { class: "page" }, h("h2", {}, "초기화하지 못했어요"),
      notice("error", "프로필 초기화에 실패했어요. 저장된 프로필은 그대로 남아 있어요. (프로필 저장 문제)"),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => showHome() }, "돌아가기"))));
    return;
  }
  showIntro("프로필을 초기화했어요.");
}

// ---------- 시작 ----------
function dailyEntry() {
  return h("div", { class: "profile-strip" }, h("div", { class: "symbol", "aria-hidden": "true" }, "✶"),
    h("div", {}, h("strong", {}, "오늘의 연애 타로"), h("div", { class: "muted" }, "하루 한 장, 지금의 관계를 위한 작은 힌트")),
    h("button", { class: "btn", onclick: openDaily }, "오늘의 카드 보기"));
}
function showGuestHome() {
  cancelReading();
  // 사용자가 명시적으로 선택한 게스트 모드. 손상된 프로필은 삭제하지 않는다.
  guest = true;
  render(h("section", { class: "page wide" },
    h("div", { class: "eyebrow" }, "지금의 마음에서 시작하기"),
    h("h1", {}, "어떤 이야기를 꺼내 볼까요?"),
    h("p", { class: "lead" }, "성향 정보 없이, 고른 카드와 지금의 상황만으로 함께 살펴봐요."),
    dailyEntry(),
    h("div", { class: "topics" }, TOPICS.map(t => h("button", { class: "topic", onclick: () => openReading(t.kind), "aria-label": `${t.title} 상담 시작` },
      h("div", { class: "topic-art" }, h("img", { src: t.card, alt: "", width: 360, height: 621 })),
      h("div", { class: "topic-body" }, h("h3", {}, t.title), h("p", {}, t.desc))))),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => { guest = false; showHome(); } }, "내 프로필로 돌아가기"),
      h("button", { class: "btn ghost", onclick: () => startTest("first") }, "나의 연애 타로 캐릭터 알아보기"))));
}
const ctx = { store, showHome, showIntro, startTest, resetProfile, showGuestHome, guestMode: () => guest };
setupReading(ctx);
setupProfile(ctx);
if (new URLSearchParams(location.search).get("reading") === "date") {
  history.replaceState(null, "", location.pathname);
  openReading("date");
} else {
  showHome();
}