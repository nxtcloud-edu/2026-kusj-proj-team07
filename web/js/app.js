import { shareControls } from "/js/share.js";
import { ProfileStore, ProfileStoreError, MAX_SAVE_RETRIES, CURRENT_TEST_VERSION, PER_AXIS } from "/js/profile_store.js";
import { marginNote } from "/js/axis_note.js";
import { h, render, notice, api, characterCard, characterHero, axisBars, cardImage } from "/js/dom.js";
import * as data from "/js/data.js";
import { returnNoteHome } from "/js/return-note.js";
import { setupReading, openReading, cancelReading, openDaily, resumeReading } from "/js/reading.js";
import { setupProfile, showProfile, openDeepProfile } from "/js/profile_page.js";

const store = new ProfileStore(() => window.localStorage);

import { library } from "/js/atlas.js";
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


async function loadQuestionnaire() {
  if (state.questionnaire) return state.questionnaire;
  state.questionnaire = await data.questions();
  return state.questionnaire;
}

// ---------- 성향 테스트 ----------
async function startTest(mode) {
  cancelReading();
  guest = false;
  state.mode = mode;
  state.answers = {};
  state.index = 0;
  state.pending = null;
  advancing = false;
  try {
    await loadQuestionnaire();
  } catch (e) {
    render(h("section", { class: "page" }, h("h2", {}, "질문을 불러오지 못했어요"), notice("error", "잠시 뒤 다시 시도해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => startTest(mode) }, "다시 시도"))));
    return;
  }
  showQuestion();
}

function showQuestion(errorText, focus) {
  const qn = state.questionnaire;
  const q = qn.questions[state.index];
  const total = qn.total;
  const chosen = state.answers[q.id];
  const last = state.index === total - 1;
  const options = Object.entries(q.options).map(([key, text]) =>
    h("button", {
      class: "option" + (chosen === key ? " selected" : ""), type: "button", "aria-pressed": chosen === key ? "true" : "false",
      onclick: () => { state.answers[q.id] = key; advancing = false; showQuestion(undefined, "option:" + key); },
    }, text));
  render(h("section", { class: "page" },
    h("div", { class: "muted" }, `질문 ${state.index + 1} / ${total}`),
    h("div", { class: "progress", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": state.index + 1 },
      h("span", { style: { width: `${((state.index + 1) / total) * 100}%` } })),
    h("p", { class: "muted", style: { fontSize: "0.85em" } }, "답변은 끝까지 마쳐야 저장돼요."),
    h("h2", { class: "q-title", tabindex: "-1" }, q.text_ko),
    h("div", { role: "group", "aria-label": "답 고르기" }, options),
    last ? h("p", { class: "last-note muted" }, "마지막 질문이에요. 고르고 '결과 보기'를 눌러 주세요.") : null,
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn", disabled: state.index === 0 ? "disabled" : false, onclick: () => { advancing = false; state.index -= 1; showQuestion(undefined, "title"); } }, "이전"),
      h("button", { class: "btn primary", onclick: () => onNext(q, last) }, last ? "결과 보기" : "다음"),
      state.mode === "retake" ? h("button", { class: "btn ghost", onclick: () => { state.answers = {}; showHome(); } }, "취소") : null),
    state.index === 0 ? h("p", { class: "muted", style: { marginTop: "24px" } }, qn.note) : null));
  if (focus === "title") document.querySelector("#app .q-title")?.focus();
  else if (focus && focus.startsWith("option:")) {
    const i = Object.keys(q.options).indexOf(focus.slice(7));
    document.querySelectorAll("#app .option")[i]?.focus({ preventScroll: true });
  }
}

// 짧은 시간의 반복 탭이 질문을 여러 칸 넘기거나 결과 요청을 중복 전송하지 않게 한다.
let advancing = false;
function onNext(q, last) {
  if (advancing) return;
  if (state.questionnaire.questions[state.index]?.id !== q.id) return; // 이미 넘어간 화면의 버튼
  if (!state.answers[q.id]) { showQuestion("답을 하나 골라 주세요."); return; }
  advancing = true;
  if (!last) {
    state.index += 1; showQuestion(undefined, "title");
    setTimeout(() => { advancing = false; }, 300);
    return;
  }
  const done = () => { advancing = false; };
  submitAnswers().then(done, done);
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
  const c = p.character;
  const perAxis = PER_AXIS[p.profile?.test_version] || state.questionnaire?.per_axis || 7;
  const detail = (title, text) => text ? h("details", { class: "detail-layer" }, h("summary", {}, title), h("p", {}, text)) : null;
  render(h("section", { class: "page result-screen" },
    h("h1", { class: "sr-only" }, "당신의 기본 타로 캐릭터"),
    characterHero(c, "당신의 기본 타로 캐릭터"),
    h("h2", {}, "핵심 성향"),
    h("p", {}, c.description),
    h("hr", { class: "divider" }),
    h("h2", {}, "세 가지 성향의 선택 분포"),
    h("p", { class: "muted" }, `축마다 ${perAxis}문항 중 더 많이 고른 쪽이 캐릭터를 정해요. 막대는 실제로 고른 횟수예요.`),
    axisBars(p.scores, perAxis, data.DIR_LABEL, (ll, rl, l, r) => marginNote(l, r, ll, rl)),
    h("hr", { class: "divider" }),
    h("div", { class: "stack" },
      h("div", {}, h("h3", {}, "관계에서 드러날 수 있는 강점"), h("p", {}, c.strength)),
      h("div", {}, h("h3", {}, "함께 조율해 볼 지점"), h("p", {}, c.friction_point))),
    h("h2", {}, "더 자세히 보기"),
    h("div", { class: "detail-list" },
      detail("애정 표현", c.affection_style),
      detail("편안한 관계 환경", c.comfort_environment),
      detail("갈등이 생기면", c.conflict_watch),
      detail("어울리는 데이트", c.date_fit),
      detail("이 카드인 이유", c.card_connection),
      detail("스스로에게 물어보기", c.reflection_question)),
    h("h2", {}, "AI 상담에서의 활용"),
    h("p", {}, "상담에서는 이 성향을 설명 방식과 대화 제안을 고를 때 참고해요. 직접 말해 준 고민이 언제나 우선이고, 내 프로필에서 개인화를 끌 수도 있어요."),
    h("hr", { class: "divider" }),
    shareControls(c),
    h("p", { class: "muted" }, "이 결과는 지금의 경향을 보여 줄 뿐, 고정된 정체성이 아니에요."),
    notice("info", c.disclaimer || p.disclaimer),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => saveProfile() },
        state.saveFailures > 0 ? `다시 저장하기 (${state.saveFailures}/${MAX_SAVE_RETRIES}회 실패)` : (isRetake ? "이 결과로 프로필 바꾸기" : "프로필 저장하고 시작하기")),
      isRetake ? null : h("button", { class: "btn", onclick: () => saveProfile("love") }, "프로필 저장하고 상담 시작"),
      isRetake ? null : h("button", { class: "btn", onclick: () => saveProfile("date") }, "저장하고 데이트 추천 보기"),
      isRetake ? h("button", { class: "btn ghost", onclick: () => { state.pending = null; showHome(); } }, "취소")
        : h("button", { class: "btn ghost", onclick: () => startTest("first") }, "다시 해 보기"))));
}

function saveProfile(next) {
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
    if (old && Object.prototype.hasOwnProperty.call(old, "personalization_enabled")) profile.personalization_enabled = old.personalization_enabled;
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
  const home = showHome();
  if (next) Promise.resolve(home).then(() => openReading(next));
}

// ---------- 공통 셸: 내비게이션, 진행 중 상담 보호, AI 모드 표시 ----------
// 상담 결과나 한 장씩 읽기 화면에서 다른 메뉴로 가면 대화가 사라진다(서버·브라우저에 저장하지 않음). 이동 전에 한 번 묻는다.
function consultationActive() {
  return Boolean(document.querySelector("#app .result, #app .guided"));
}
function testActive() {
  return Boolean(document.querySelector("#app .q-title"));
}
function leaveConsultation() {
  if (testActive()) return window.confirm("진행 중인 검사 답변은 저장되지 않아요. 나가면 처음부터 다시 해야 해요. 나갈까요?");
  if (!consultationActive()) return true;
  return window.confirm("진행 중인 상담은 저장되지 않아요. 이 화면을 떠나면 카드와 대화가 사라져요. 이동할까요?");
}
function setCurrent(name) {
  document.querySelectorAll("[data-nav]").forEach((b) => {
    if (b.classList.contains("brand")) return;
    if (b.dataset.nav === name) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
}
const NAV = {
  home: () => showHome(),
  profile: () => { setCurrent("profile"); showProfile(); },
  daily: () => { setCurrent("daily"); openDaily(); },
};
document.querySelectorAll("[data-nav]").forEach((b) =>
  b.addEventListener("click", () => {
    if (!leaveConsultation()) return;
    cancelReading();
    (NAV[b.dataset.nav] || NAV.home)();
  }));
document.querySelectorAll("[data-action=library]").forEach((b) => b.addEventListener("click", library));

// 실행 모드는 서버 상태에서 읽는다. 키나 내부 설정은 화면에 보내지 않는다.
const MODE_TEXT = {
  stub: ["체험 모드", "외부 AI 없이 규칙으로 만든 문장을 보여 줘요. 카드와 그림 해설은 그대로예요."],
  blocked: ["AI 연결 꺼짐", "지금은 AI를 쓰지 않고 기본 해설을 보여 줘요."],
  gemini: ["AI 상담", "Gemini가 고민과 카드를 함께 읽고 답해요."],
};
let modeInfo = null;
const modeReady = data.aiStatus().then((s) => {
  modeInfo = s;
  const pill = document.getElementById("mode-pill");
  if (pill && s) {
    const [label, desc] = MODE_TEXT[s.ai_mode] || MODE_TEXT.blocked;
    pill.hidden = false;
    pill.dataset.mode = s.ai_mode;
    pill.querySelector(".mode-text").textContent = label;
    pill.title = desc;
  }
  return s;
}).catch(() => null);

// ---------- 홈 (프로필 유무와 관계없이 같은 구조) ----------
const SERVICES = [
  { kind: "love", card: "/img/cards/major_06_the_lovers.jpg", kicker: "대표 상담 · 카드 세 장", title: "사랑과 관계",
    desc: "고민을 이야기하고 카드 세 장을 직접 골라요. AI 타로 리더와 그림 속 상징을 함께 보며 지금 할 수 있는 일을 찾아요.", feature: true },
  { kind: "comfort", card: "/img/cards/major_17_the_star.jpg", kicker: "카드 한 장", title: "마음의 위로",
    desc: "지금의 감정을 말하고 카드 한 장을 곁에 두어요. 해결책보다 마음을 먼저 들어요." },
  { kind: "date", card: "/img/cards/major_19_the_sun.jpg", kicker: "카드 세 장 · 실제 일정", title: "우리의 데이트",
    desc: "예산과 시간 안에서 두 사람이 실제로 즐길 수 있는 하루를 카드와 함께 짜요." },
];

function readProfile() {
  try {
    const profile = store.load();
    return { state: profile ? "ok" : "none", profile };
  } catch (e) {
    return { state: "broken", profile: null };
  }
}

function serviceCard(s) {
  const extra = s.feature ? h("span", { class: "service-mode", "data-role": "mode-hint" }) : null;
  return h("button", { class: "service" + (s.feature ? " feature" : ""), type: "button", "aria-label": `${s.title} 상담 시작`,
    onclick: () => openReading(s.kind) },
    h("span", { class: "service-art" }, h("img", { src: s.card, alt: "", loading: "lazy", width: "360", height: "621" })),
    h("span", { class: "service-body" },
      h("span", { class: "service-kicker" }, s.kicker),
      h("span", { class: "service-title" }, s.title),
      h("span", { class: "service-desc" }, s.desc),
      extra,
      h("span", { class: "service-go", "aria-hidden": "true" }, "시작하기 →")));
}

function modeHint(s) {
  if (!s) return "";
  if (s.ai_mode === "gemini") return "글로 이어서 물어볼 수 있어요.";
  return "체험 모드에서는 상담 문장을 규칙으로 만들어요.";
}

function profilePanel(st, character, profile) {
  if (st === "ok" && guest) {
    return h("aside", { class: "me-panel", "aria-label": "내 성향" },
      h("div", { class: "me-copy" }, h("strong", {}, "지금은 프로필 없이 상담하고 있어요"),
        h("p", { class: "muted" }, "저장된 성향을 다시 상담에 반영할 수 있어요.")),
      h("div", { class: "me-actions" }, h("button", { class: "btn", onclick: () => { guest = false; showHome(); } }, "내 프로필로 돌아가기")));
  }
  if (st === "ok" && character) {
    const rp = Object.keys(profile.relationship_profile?.answers || {}).length;
    const legacy = profile.test_version !== CURRENT_TEST_VERSION;
    return h("aside", { class: "me-panel", "aria-label": "내 성향" },
      characterCard(character, "나의 기본 캐릭터"),
      h("div", { class: "me-copy" },
        h("p", { class: "muted" }, "상담에서 말 꺼내는 방식과 속도를 이 성향에 맞춰 제안해요."),
        h("p", { class: "me-deep" }, rp ? `심화 관계 프로필 · ${rp}/6 응답` : "심화 관계 프로필은 선택이에요. 대화 방법과 위로를 더 맞출 수 있어요."),
        legacy ? h("p", { class: "muted" }, "이전 15문항 검사로 만든 프로필이에요. 그대로 써도 되고, 21문항 새 검사를 해 볼 수도 있어요.") : null),
      h("div", { class: "me-actions" },
        h("button", { class: "btn", onclick: () => openDeepProfile() }, rp ? "심화 프로필 수정하기" : "심화 프로필 작성하기"),
        h("button", { class: "btn", onclick: () => { setCurrent("profile"); showProfile(); } }, "내 프로필 관리"),
        h("button", { class: "btn text", onclick: () => startTest("retake") }, "성향 다시 검사하기")));
  }
  return h("aside", { class: "me-panel", "aria-label": "연애 성향 검사" },
    h("div", { class: "me-copy" },
      h("strong", {}, "나의 연애 타로 캐릭터 알아보기"),
      h("p", { class: "muted" }, "21개 질문 · 약 3~4분 · 감정 표현, 거리와 자율성, 경험 선호 세 가지를 살펴봐요."),
      h("ul", { class: "muted me-points" },
        h("li", {}, "결과: 8가지 타로 캐릭터 중 하나와 세 축의 경향, 관계에서의 강점과 조율할 점"),
        h("li", {}, "활용: AI 상담과 데이트 추천이 설명하는 방식에 참고해요. 내 프로필에서 끌 수 있어요."),
        h("li", {}, "선택: 검사를 하지 않아도 모든 상담을 이용할 수 있어요."),
        h("li", {}, "결과는 이 브라우저에만 저장돼요.")),
      h("p", { class: "muted" }, "검증된 심리 진단이 아니라 재미와 자기 이해를 위한 도구예요.")),
    h("div", { class: "me-actions" }, h("button", { class: "btn", onclick: () => startTest("first") }, "테스트 시작하기 · 연애 성향")));
}

async function showHome(message) {
  cancelReading();
  setCurrent("home");
  const { state: st, profile } = readProfile();
  if (st === "broken") guest = true; // 손상된 프로필은 지우지 않고, 상담은 프로필 없이 진행한다.
  let character = null, charError = false;
  if (st === "ok") {
    try { character = await data.characterFor(profile); } catch (e) { /* 아래에서 안내 */ }
    charError = !character;
  }
  const info = typeof message === "string" ? message : state.homeNotice;
  state.homeNotice = null;
  const personal = st === "ok" && !guest && character;
  const fan = h("div", { class: "hero-fan", "aria-hidden": "true" });
  for (const id of ["major_06_the_lovers", "major_17_the_star", "major_19_the_sun"]) fan.append(h("img", { src: `/img/cards/${id}.jpg`, alt: "", width: "360", height: "621" }));
  const services = h("section", { class: "services", id: "services", "aria-labelledby": "services-title", tabindex: "-1" },
    h("h2", { id: "services-title" }, "어떤 이야기를 나눠 볼까요?"),
    h("div", { class: "service-grid" }, SERVICES.map(serviceCard)),
    h("p", { class: "mode-note", "data-role": "mode-note", hidden: true }));
  render(h("section", { class: "page wide home" },
    info ? notice("ok", info) : null,
    st === "broken" ? notice("error", "저장된 프로필을 불러오지 못했어요. 지금은 프로필 없이 상담할 수 있고, 성향 테스트를 다시 하면 새로 저장돼요. (프로필 저장 문제)") : null,
    charError ? notice("error", "캐릭터 정보를 불러오지 못했어요. 상담은 그대로 이용할 수 있어요.") : null,
    h("div", { class: "home-hero" },
      h("div", { class: "home-hero-copy" },
        h("div", { class: "eyebrow" }, personal ? "나의 연애 타로 홈" : "LOVE ARCANA · AI 타로 상담"),
        h("h1", {}, personal ? "오늘은 어떤 이야기를 꺼내 볼까요?" : "오늘은 어떤 카드가 나올까요?"),
        h("p", { class: "lead" }, "오늘의 카드 한 장에서 그림과 의미를 살펴보세요. 연애나 관계 고민이 있다면 세 장을 직접 뽑아 AI 리더와 이야기할 수 있어요."),
        h("div", { class: "row" },
          h("button", { class: "btn primary", onclick: () => { setCurrent("daily"); openDaily(true); } }, "오늘의 카드 펼치기"),
          h("button", { class: "btn", onclick: () => {
            if (st !== "ok") guest = true;
            const target = document.getElementById("services");
            target?.scrollIntoView({ behavior: "smooth", block: "start" });
            target?.focus({ preventScroll: true });
          } }, "상담 메뉴 보기"),
          personal ? null : h("span", { class: "muted" }, "성향 검사 없이 바로 시작할 수 있어요"))),
      fan),
    returnNoteHome(resumeReading, showHome),
    services,
    h("section", { class: "explore", "aria-label": "더 둘러보기" },
      h("button", { class: "tile", type: "button", onclick: () => { setCurrent("daily"); openDaily(); } },
        h("span", { class: "tile-title" }, "오늘의 연애 타로"),
        h("span", { class: "tile-desc" }, "하루 한 장, 지금의 관계를 위한 작은 힌트"),
        h("span", { class: "tile-go" }, "오늘의 카드 보기 →")),
      h("button", { class: "tile", type: "button", onclick: library },
        h("span", { class: "tile-title" }, "타로 도감"),
        h("span", { class: "tile-desc" }, "78장을 이름으로 찾아보고, 검토된 카드의 그림 속 상징을 살펴봐요"),
        h("span", { class: "tile-go" }, "도감 열기 →"))),
    profilePanel(st, character, profile)));
  modeReady.then((s) => {
    const hint = document.querySelector("#app [data-role=mode-hint]");
    if (hint) hint.textContent = modeHint(s);
    const note = document.querySelector("#app [data-role=mode-note]");
    if (note && s && s.ai_mode !== "gemini") {
      note.hidden = false;
      note.textContent = "지금은 체험 모드예요. 카드 선택과 그림 해설은 그대로 볼 수 있지만, 상담 문장은 AI가 아니라 정해진 규칙으로 만들어져요.";
    }
  });
}

function showIntro(message) {
  // 예전 소개 화면은 홈과 합쳤다. 안내 문구만 이어받는다.
  showHome(typeof message === "string" ? message : undefined);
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
  guest = false;
  showHome("프로필을 초기화했어요.");
}

function showGuestHome() {
  // 프로필 없이 이용하기를 고른 경우. 저장된(또는 손상된) 프로필은 지우지 않는다.
  guest = true;
  showHome();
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