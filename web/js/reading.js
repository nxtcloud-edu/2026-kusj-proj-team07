// 타로 리딩 흐름: 상담 입력 → 배열법 안내 → 셔플(선택: 덱 나누기) → 78장에서 직접 선택 → 공개 → 리딩.
// 카드는 브라우저에서 무작위로 섞이고 사용자가 고른다. 서버와 AI는 카드를 고르지 않는다.
// 전체 대화는 메모리에만 둔다. 사용자가 저장한 메모는 별도 모듈에서 관리한다.
import { h, render, notice, postJson, loadingPanel, sourceBadge, cardImage, cardBack, sleep } from "/js/dom.js";
import { dateBoard, outingFields } from "/js/date-board.js";
import { sendDialogue } from "/js/dialogue.js";
import { readerSession } from "/js/reader.js";
import { inspect } from "/js/atlas.js";
import { returnNoteForm, returnCardNames } from "/js/return-note.js";
import { DailyStore, koreaDate } from "/js/daily_store.js";
import * as data from "/js/data.js";
import { conversationPanel } from "/js/conversation.js";
import { profileForRequest } from "/js/personalization.js";

const AI_TIMEOUT_MS = 45000; // 서버의 AI 최대 대기(잠정 30초)보다 길게
let ctx = null;
const R = { kind: null, spread: null, inputs: {}, deck: [], shuffles: 0, cut: false, picked: [], locked: false, cards: null };
const resultCache = new Map();
const dailyStore = new DailyStore();
let epoch = 0;
let pending = false;
let reader;
function closeReader() { reader?.stop(); reader=null; }
export function cancelReading() { closeReader(); epoch++; pending = false; R.inputs = {}; resultCache.clear(); }


export function setupReading(c) { ctx = c; }

// 편향 없는 정수 난수(거부 표본추출)와 Fisher–Yates 셔플.
function randInt(n) {
  const limit = Math.floor(0x100000000 / n) * n;
  const buf = new Uint32Array(1);
  do { crypto.getRandomValues(buf); } while (buf[0] >= limit);
  return buf[0] % n;
}
export function shuffleInPlace(arr) {
  for (let i = arr.length - 1; i > 0; i--) { const j = randInt(i + 1); [arr[i], arr[j]] = [arr[j], arr[i]]; }
  return arr;
}

function loadProfile() {
  try {
    if (ctx.guestMode()) return null;
    return profileForRequest(ctx.store.load());
  } catch (e) {
    render(h("section", { class: "page" }, h("h2", {}, "프로필을 불러오지 못했어요"), notice("error", "저장된 프로필을 읽을 수 없어요. (프로필 저장 문제)"),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => ctx.startTest("first") }, "성향 테스트 다시 하기"), h("button", { class: "btn", onclick: ctx.showGuestHome }, "프로필 없이 이용하기"))));
    return undefined;
  }
}

function selectField(id, label, values, current, placeholder, required) {
  return h("label", { class: "field", for: id },
    h("span", { class: "field-label" }, label, h("span", { class: required ? "req" : "opt" }, required ? "필수" : "선택")),
    h("select", { id, name: id }, h("option", { value: "" }, placeholder),
      values.map((v) => {
        const value = typeof v === "string" ? v : String(v.id);
        return h("option", { value, ...(value === String(current ?? "") ? { selected: "selected" } : {}) }, typeof v === "string" ? v : v.name_ko);
      })));
}

function textArea(id, label, value, max, placeholder) {
  const ta = h("textarea", { id, name: id, rows: "4", placeholder });
  ta.value = value || "";
  const counter = h("div", { class: "counter" }, `${ta.value.length} / ${max}자`);
  ta.addEventListener("input", () => { counter.textContent = `${ta.value.length} / ${max}자`; counter.classList.toggle("over", ta.value.length > max); });
  return h("label", { class: "field", for: id }, h("span", { class: "field-label" }, label, h("span", { class: "opt" }, "선택")), ta, counter);
}

function privacyNotice(status) {
  return notice("info", (status?.external_ai
    ? "적어 주신 상황과 고민은 리딩을 만들기 위해 외부 AI(Gemini)로 전송돼요. "
    : "지금은 외부 AI로 보내지 않는 모드예요. AI 모드에서는 입력이 외부 AI로 전송될 수 있어요. ") +
    "이름, 연락처, 학교처럼 누군지 알 수 있는 정보는 적지 말아 주세요. 전체 대화는 저장하지 않아요. 결과에서 원할 때 메모 한 건만 이 브라우저에 남길 수 있어요.");
}

const fmtMin = (m) => { const hh = Math.floor(m / 60), mm = m % 60; return hh ? `${hh}시간${mm ? ` ${mm}분` : ""}` : `${mm}분`; };
const won = (n) => `${Number(n).toLocaleString("ko-KR")}원`;

const HELP_GOALS = [
  ["understand", "상황을 이해하고 싶어요"], ["decide", "어떻게 할지 고민돼요"],
  ["comfort", "마음을 위로받고 싶어요"], ["message", "무슨 말을 할지 알고 싶어요"],
];

function transcript(turns) {
  const labels = { stub: "체험 안내", fallback: "AI 연결 실패 · 기본 안내", rules: "경계 안내", gemini: "AI 타로 리더" };
  return turns.map(({ user, assistant, source }) => [
    h("p", { class: "story-mine" }, user),
    h("div", { class: "story-reply" }, h("small", {}, labels[source]), h("p", {}, assistant.reply)),
  ]);
}

function recap(v) {
  if (!v?.turns?.length) return null;
  return h("details", { class: "story-recap" },
    h("summary", {}, "앞선 대화 · " + v.turns.at(-1).assistant.focus),
    transcript(v.turns));
}

function renderLoveIntake(v, profile, opts, status, topics) {
  const turns = v.turns ||= [];
  const last = turns.at(-1)?.assistant;
  const finished = v.remaining === 0;
  const limit = opts.worry_max_length;
  const story = h("textarea", {
    id: "worry", name: "worry", rows: 3, autocomplete: "off",
    "aria-label": "마음에 걸리는 이야기", "aria-describedby": "story-error story-count",
    placeholder: last ? "더 들려주고 싶은 이야기가 있나요?" : "예를 들면,\n답장은 잘 오는데 늘 제가 먼저 연락해요. 계속 다가가도 괜찮을까요?",
  });
  story.value = last ? "" : v.worry || "";
  const count = h("span", { id: "story-count" });
  const error = h("span", { id: "story-error", role: "alert" });
  const refresh = () => {
    const n = Array.from(story.value).length;
    count.textContent = `${n} / ${limit}자`;
    error.textContent = n > limit ? `고민은 ${limit}자 이하로 적어 주세요.` : "";
    story.setAttribute("aria-invalid", String(n > limit));
    return n;
  };
  story.addEventListener("input", refresh);
  refresh();

  let goal = v.help_goal || "";
  const choices = HELP_GOALS.map(([id, label]) => h("button", {
    type: "button", class: "goal", "data-goal": id, "aria-pressed": String(goal === id),
    onclick: () => {
      goal = goal === id ? "" : id;
      choices.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.goal === goal)));
    },
  }, label));
  const details = h("details", { class: "story-details", open: v.expanded },
    h("summary", {}, "조금 더 알려주기", h("span", {}, "관계 · 감정 · 연락 상황")),
    h("div", { class: "story-extras" },
      selectField("relationship_status", "관계 상태", opts.relationship_statuses, v.relationship_status, "선택 안 함", false),
      selectField("emotion", "지금의 감정", opts.emotions, v.emotion, "선택 안 함", false),
      selectField("contact_boundary", "연락에 관한 상황", [
        { id: "unknown", name_ko: "잘 모르겠어요 / 해당 없음" },
        { id: "open", name_ko: "현재 서로 연락을 주고받아요" },
        { id: "no_contact", name_ko: "상대가 연락하지 말아 달라고 했어요" },
      ], v.contact_boundary, "선택 안 함", false),
      selectField("topic_id", "상담 주제", topics.filter(t => t.id !== "free"), v.topic_id, "자유롭게 이야기하기", false)));
  details.insertBefore(h("fieldset", { class: "story-goals" },
    h("legend", {}, "어떤 도움이 필요하세요?", h("span", { class: "opt" }, " 선택")),
    h("div", { class: "goal-list" }, choices)), details.querySelector(".story-extras"));
  const draw = h("button", { type: "button", class: last?.ready || finished ? "btn primary" : "btn ghost",
    onclick: () => advance(true) }, "카드 고르러 가기", h("span", { "aria-hidden": "true" }, " →"));
  if (last) story.addEventListener("input", () => {
    draw.textContent = story.value.trim() ? "전송하고 카드 고르기 →" : "카드 고르러 가기 →";
  });
  const send = h("button", { type: "submit", class: "btn primary" }, "메시지 전송");
  const progress = h("div", { role: "status", class: "story-progress" });
  const log = h("div", { class: "story-log", role: "log", "aria-label": "카드 전 대화" },
    h("div", { class: "story-reply" }, h("small", {}, status?.external_ai ? "AI 타로 리더" : "타로 리더 · 체험 모드"),
      h("p", {}, "안녕하세요. 오늘은 어떤 이야기를 나눠 볼까요? 마음에 걸리는 일이 있다면 편하게 들려주세요.")),
    transcript(turns));
  const topicField = details.querySelector("#topic_id");
  const chips = h("div", { class: "story-chips", role: "group", "aria-label": "상담 주제 선택" });
  const syncChips = () => {
    for (const b of chips.children) b.setAttribute("aria-pressed", String(b.dataset.topic === topicField.value));
  };
  for (const t of topics.filter(t => ["crush","couple","breakup","contact"].includes(t.id))) {
    chips.append(h("button", { type: "button", "data-topic": t.id, onclick: () => {
      topicField.value = topicField.value === t.id ? "" : t.id;
      syncChips();
      story.focus();
    } }, t.name_ko));
  }
  topicField.addEventListener("change", syncChips);
  syncChips();
  const form = h("form", { class: "story-form", novalidate: true, autocomplete: "off" },
    log, progress, last ? null : chips,
    last ? h("div", { class: "story-focus" },
      last.ready ? [h("small", {}, "세 장으로 함께 살펴볼 질문"), h("p", {}, last.focus)] : null,
      draw) : null,
    finished ? h("p", { class: "muted" }, "다음 이야기는 카드를 펼친 뒤 이어가요.") : null,
    finished ? error : h("div", { class: "story-box" }, story,
      h("div", { class: "story-meta" }, error, count, send)),
    last ? null : details,
    h("p", { class: "story-privacy" },
      status?.external_ai ? "전송하거나 카드를 공개하면 대화가 Gemini에 전달돼요. " : "체험 모드에서는 실제 AI 대신 기본 안내를 제공해요. ",
      "이름이나 연락처는 빼 주세요. 대화는 이 화면에서만 유지돼요."),
    last ? h("button", { class: "btn ghost", type: "button", onclick: () => {
      if (window.confirm("지금 대화를 끝내고 새 이야기를 시작할까요?")) {
        cancelReading();
        openReading("love");
      }
    } }, "새 이야기 시작하기") : draw);
  form.addEventListener("submit", ev => { ev.preventDefault(); advance(false); });
  function drawCards() {
    const topic = topics.find(t => t.id === (v.topic_id || "free"));
    R.topic = topic;
    R.spread = { ...R.spread, name_ko: topic.name_ko, intro: turns.at(-1)?.assistant.focus || topic.question,
      positions: topic.positions };
    spreadIntro();
  }
  async function advance(drawing) {
    if (pending) return;
    const message = story.value.trim();
    if (last && drawing && !message) return drawCards();
    if (refresh() > limit || !message) {
      if (!message) error.textContent = "마음에 걸리는 일을 한 줄만 들려주세요.";
      story.setAttribute("aria-invalid", "true");
      story.focus();
      return;
    }
    if (!last) {
      Object.assign(v, { worry: story.value, help_goal: goal, expanded: details.open,
        topic_id: form.elements.topic_id.value, emotion: form.elements.emotion.value,
        relationship_status: form.elements.relationship_status.value, contact_boundary: form.elements.contact_boundary.value });
      if (drawing) return drawCards();
    }
    const token = epoch;
    const { situation, topic_id } = buildPayload(profile);
    const payload = { schema_version: "1", situation, topic_id, ...(profile ? { profile } : {}),
      ...(last ? { pre_token: v.pre_token, message } : {}) };
    chips.inert = true;
    pending = send.disabled = draw.disabled = story.readOnly = details.inert = true;
    progress.textContent = "이야기를 읽고 있어요…";
    const bubble = h("p", { class: "story-mine" }, message);
    log.append(bubble);
    log.scrollTop = log.scrollHeight;
    let response;
    let streamed = "";
    try {
      response = await sendDialogue("/api/reading/prepare", payload, delta => {
        if (token !== epoch) return;
        streamed += delta;
        progress.textContent = streamed;
      });
    }
    catch { response = null; }
    if (token !== epoch) return;
    chips.inert = false;
    pending = send.disabled = draw.disabled = story.readOnly = details.inert = false;
    progress.textContent = "";
    const body = response?.body;
    if (!response?.ok || !body?.success) {
      bubble.remove();
      error.textContent = body?.error?.message || "전송하지 못했어요. 작성한 내용은 그대로예요. 다시 시도해 주세요.";
      story.focus();
      return;
    }
    if (body.safety) { cancelReading(); return showSafety(body); }
    turns.push(body.turn);
    v.pre_token = body.pre_token;
    v.remaining = body.remaining;
    if (drawing) return drawCards();
    renderLoveIntake(v, profile, opts, status, topics);
  }
  render(h("section", { class: "page story-intake" },
    h("div", { class: "eyebrow" }, "✦  사랑과 관계 · " + (last?.ready || finished ? "카드 선택 준비" : "이야기 나누기")),
    last ? null : h("div", { class: "reader-star", "aria-hidden": "true" }, "✦"),
    h("h1", {}, last ? "함께 살펴볼 이야기" : "당신의 이야기를 들려주세요."),
    last ? null : h("p", { class: "muted" }, "카드에 담긴 이야기와 함께 마음을 살펴보는 시간"),
    profile ? h("p", { class: "story-personal" }, "이번 상담에는 저장한 연애 성향을 참고해요.") : null,
    form));
  log.scrollTop = log.scrollHeight;
  if (last) {
    log.lastElementChild.tabIndex = -1;
    log.lastElementChild.focus({ preventScroll: true });
    draw.scrollIntoView({ block: "nearest" });
  }
}

const COMFORT_STYLES = [
  { id: "listen", name_ko: "판단 없이 들어 주기" }, { id: "empathy", name_ko: "따뜻한 공감" },
  { id: "solution", name_ko: "현실적인 방법" }, { id: "space", name_ko: "혼자 쉴 시간" },
];
const INTRO = {
  comfort: ["마음의 위로", "지금의 감정과, 오늘 받고 싶은 위로의 모양을 알려 주세요."],
  date: ["우리의 데이트", "예산과 시간, 꼭 지키고 싶은 조건을 먼저 알려 주세요. 조건은 카드보다 언제나 우선해요."],
};

export async function openReading(kind, errorText) {
  if (typeof errorText !== "string") errorText = null;
  const profile = loadProfile();
  if (profile === undefined) return;
  const token = ++epoch;
  pending = false;
  closeReader();
  R.guided = false;
  R.daily = false;
  let opts, acts, spreads, status, topics;
  try { [opts, acts, spreads, status, topics] = await Promise.all([data.serviceOptions(), data.activityOptions(), data.spreads(), data.aiStatus(), data.readingTopics()]); }
  catch (e) { if (token !== epoch) return; render(h("section", { class: "page" }, h("h2", {}, "상담을 준비하지 못했어요"), notice("error", "서버가 켜져 있는지 확인해 주세요."))); return; }
  if (token !== epoch) return;
  R.kind = kind;
  R.spread = spreads.spreads[kind];
  const v = (R.inputs[kind] ||= {});
  const fields = [];
  if (kind === "love") {
    renderLoveIntake(v, profile, opts, status, topics.topics);
    return;
  } else if (kind === "comfort") {
    fields.push(selectField("emotion", "지금의 감정", opts.emotions, v.emotion, "선택해 주세요", true),
      h("fieldset", { class: "field", style: { border: "0", padding: "0", margin: "0" } },
        h("legend", { class: "field-label" }, "오늘 받고 싶은 위로", h("span", { class: "opt" }, "선택")),
        h("div", { class: "choices two" },
          [{ id: "", name_ko: "평소 선호대로" }, ...COMFORT_STYLES].map((s) => h("label", { class: "choice" },
            h("input", { type: "radio", name: "comfort_style", value: s.id, checked: (v.comfort_style || "") === s.id }), s.name_ko)))),
      textArea("worry", "마음에 걸리는 일이 있다면", v.worry, opts.worry_max_length, "적지 않아도 괜찮아요."));
  } else {
    const region = h("input", { id: "region", type: "text", maxlength: "50", value: v.region || "", placeholder: "예: 서울 성수동" });
    region.setAttribute("list", "walk-guides");
    fields.push(h("label", { class: "field", for: "region" }, "기준 장소 또는 지역 (선택)", region),
      h("datalist", { id: "walk-guides" }, (opts.walk_guides || []).map(name => h("option", { value: name }))),
      opts.map_enabled ? h("label", { class: "check" }, h("input", { id: "use_map", type: "checkbox", checked: v.use_map }),
        "카카오맵에서 주변 찾기 · 기준 장소와 활동 검색어를 카카오에 보내요. 검색 결과는 AI에 전달하지 않아요.")
        : h("p", { class: "hint" }, "서울숲·세종호수공원은 산책 지점을 안내해요. 그 외 장소는 일정별 지도 검색을 지원해요."),
      selectField("stage", "관계 단계", ["첫 데이트", "썸", "연애 초기", "장기 연애", "기타"], v.stage, "선택하지 않음", false),
      selectField("goal", "오늘의 목적", ["서로 알아가기", "편안하게 쉬기", "새로운 추억 만들기", "기념일", "깊은 대화", "함께 즐기기"], v.goal, "정하지 않음", false),
      selectField("food", "먹고 싶은 음식", ["한식", "양식", "일식", "중식", "파스타"], v.food, "상관없음", false),
    );
    const budget = h("input", { id: "budget_krw", type: "number", min: "0", step: "1000", inputmode: "numeric", placeholder: "예: 100000" });
    budget.value = v.budget_krw ?? "";
    fields.push(h("label", { class: "field", for: "budget_krw" }, h("span", { class: "field-label" }, "두 사람 총예산(원)", h("span", { class: "req" }, "필수")), budget),
      selectField("time_min", "함께할 수 있는 시간", [...new Set([...opts.time_options_min,300])].sort((a,b)=>a-b).map((m) => ({ id: m, name_ko: fmtMin(m) })), v.time_min, "선택해 주세요", true),
      selectField("companion", "누구와 함께하나요? (고르면 꼭 지켜요)", opts.companions, v.companion, "정하지 않음", false),
      selectField("preferred_activity", "오늘 하고 싶은 활동", acts.options, v.preferred_activity, "정하지 않음", false),
      h("label", { class: "check" }, h("input", { id: "must_activity", type: "checkbox", checked: v.must_activity }), "이 활동은 꼭 포함하기"),
      selectField("mood", "원하는 분위기", opts.moods, v.mood, "정하지 않음", false),
      h("label", { class: "check" }, h("input", { id: "must_mood", type: "checkbox", checked: v.must_mood }), "이 분위기는 꼭 맞추기"));
  }
  const form = h("form", { class: "form", novalidate: "novalidate" }, fields,
    privacyNotice(status),
    kind === "date" && notice("info", "두 사람의 총예산으로 계획해요. 방문 전 실제 메뉴와 요금, 운영 시간을 확인해 주세요."),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "다음: 배열법 보기"),
      h("button", { class: "btn ghost", type: "button", onclick: () => ctx.showHome() }, "홈으로")));
  if (kind==="date") outingFields(form,v,profile);
  form.addEventListener("submit", (ev) => { ev.preventDefault(); submitIntake(kind, form, opts); });
  render(h("section", { class: "page" }, h("div", { class: "eyebrow" }, "상담 주제"), h("h1", {}, INTRO[kind][0]), h("p", { class: "muted" }, INTRO[kind][1]), form));
}

async function submitIntake(kind, form, opts) {
  const val = (id) => form.querySelector("#" + id)?.value ?? "";
  const v = R.inputs[kind];
  const problems = [];
  if (kind === "comfort") {
    Object.assign(v, { emotion: val("emotion"), worry: val("worry"), comfort_style: form.querySelector('input[name="comfort_style"]:checked')?.value || "" });
    if (!v.emotion) problems.push("지금의 감정");
  } else {
    Object.assign(v, { stage: val("stage"), goal: val("goal"), region: val("region").trim(), food: val("food"), budget_krw: val("budget_krw"), time_min: val("time_min"), companion: val("companion"), preferred_activity: val("preferred_activity"),
      mood: val("mood"), must_activity: form.querySelector("#must_activity").checked, must_mood: form.querySelector("#must_mood").checked });
    v.use_map = !!form.querySelector("#use_map")?.checked;
    if (v.use_map && !v.region) problems.push("주변 검색 기준 장소");
    const b = Number(v.budget_krw);
    const start=val("meet-start"),end=val("meet-end");
    const minute=t=>Number(t.slice(0,2))*60+Number(t.slice(3));
    if(end) {
      if (!start || minute(end)<=minute(start)) problems.push("같은 날의 시작·종료 시각");
      else v.time_min=String(minute(end)-minute(start));
    }
    if(start && minute(start)+Number(v.time_min)>1440) problems.push("자정 이전에 마치는 일정");
    v.end=end;
    v.outing={day:val("meet-day"),start,total_budget:b,mobility:val("mobility"),
      note:val("date-note").trim(),order:form.stopOrder.slice()};
    if (v.outing.note.length>300) problems.push("추가 요청 300자 이하");
    if (v.food && v.outing.order.length && !v.outing.order.includes("식사")) problems.push("선택한 음식에 맞게 식사도 순서에 추가");
    if (v.budget_krw === "" || !Number.isInteger(b) || b < 0) problems.push("두 사람 총예산(0 이상의 숫자)");
    if (!v.time_min) problems.push("함께할 수 있는 시간");
    if (v.must_activity && !v.preferred_activity) problems.push("꼭 포함할 활동");
    if (v.must_mood && !v.mood) problems.push("꼭 맞출 분위기");
  }
  if (problems.length) { openReading(kind, `다음 항목을 확인해 주세요: ${problems.join(", ")}`); return; }
  if ((v.worry || "").length > opts.worry_max_length) { openReading(kind, `고민은 ${opts.worry_max_length}자 이하로 적어 주세요. (지금 ${v.worry.length}자)`); return; }
  if (kind === "date") {
    if (form.getAttribute("aria-busy") === "true") return;
    const token = epoch;
    form.setAttribute("aria-busy", "true");
    const controls = [...form.querySelectorAll("input,select,button[type=submit]")];
    controls.forEach(el => { el.disabled = true; });
    const feedback = h("div", { role: "status" }, "예산과 시간에 맞는 일정을 확인하고 있어요…");
    form.querySelector(".date-feedback")?.remove();
    feedback.className = "date-feedback";
    form.querySelector(".row").before(feedback);
    try {
      const check = await postJson("/api/date/preview", buildPayload(null).request);
      if (token !== epoch) return;
      if (!check.ok || !check.body?.count) {
        const reason = check.body?.notes?.join(" ") || check.body?.error?.message || "조건을 확인하지 못했어요. 다시 시도해 주세요.";
        feedback.replaceChildren(notice("warn", reason));
        feedback.scrollIntoView({ block: "nearest" });
        return;
      }
    } catch {
      feedback.replaceChildren(notice("error", "연결을 확인한 뒤 다시 시도해 주세요."));
      return;
    } finally {
      controls.forEach(el => { el.disabled = false; });
      form.removeAttribute("aria-busy");
    }
  }
  spreadIntro();
}

function editStoryButton() {
  if (R.kind !== "love") return null;
  return h("button", { class: "btn ghost", type: "button", onclick: () => {
    if (!R.picked.length || window.confirm("카드는 다시 고르게 돼요. 이전 단계로 돌아갈까요?")) openReading("love");
  } }, R.inputs.love.pre_token ? "대화로 돌아가기" : "고민 수정하기");
}

function deckDialogue() {
  const v = R.inputs.love;
  if (R.kind !== "love" || !v?.turns?.length) return null;
  return h("div", { class: "deck-dialogue" },
    v.turns.length > 1 ? h("details", {}, h("summary", {}, "이전 이야기"), transcript(v.turns.slice(0,-1))) : null,
    transcript(v.turns.slice(-1)));
}

function spreadIntro() {
  const s = R.spread;
  const v = R.inputs[R.kind];
  const mode=h("input",{type:"checkbox",id:"guided-reading",onchange:e=>{ R.guided=e.target.checked; }});
  render(h("section", { class: "page" },
    h("div", { class: "eyebrow" }, `배열법 · 카드 ${s.positions.length}장`),
    h("h1", {}, s.name_ko),
    deckDialogue(),
    h("p", { class: "spread-focus" }, s.intro),
    h("div",{class:"reader-choice"},
      h("label",{class:"check"},mode,"한 장씩 함께 읽기"),
      h("p",{},v.pre_token ? "앞서 나눈 이야기를 떠올리며 카드를 골라 볼까요?" : "안녕하세요. "+(v.worry || v.question ? "적어 주신 이야기를 마음에 두고" : "지금 가장 궁금한 장면을 떠올리며")+" 그림을 하나씩 살펴볼까요?"),
      v.pre_token ? h("p",{class:"hint"},"한 장씩 열거나, 세 장을 모두 펼치고 원하는 카드부터 이야기할 수 있어요.") :
      h("p",{class:"hint"},"선택하면 카드마다 내 생각을 나눌 수 있어요. AI 또는 체험용 해설이며 전문 상담을 대신하지 않아요. 선택하지 않으면 전체 결과를 바로 봐요.")),
    h("ol", { class: "positions" }, s.positions.map((p) => h("li", {}, h("div", {}, h("strong", {}, p.name_ko), h("div", { class: "muted" }, p.role))))),
    notice("info", "78장의 덱을 직접 섞고, 펼쳐진 카드에서 마음이 가는 카드를 골라요. 섞을 때마다 각 카드의 방향(정방향·역방향)도 절반의 확률로 새로 정해져요. 카드는 무작위이며, AI나 서버가 대신 고르지 않아요."),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: prepareDeck }, "덱 준비하기"),
      h("button", { class: "btn", onclick: () => prepareDeck(true) }, "바로 섞고 고르기"),
      h("button", { class: "btn ghost", onclick: () => openReading(R.kind) }, v.pre_token ? "대화로 돌아가기" : "입력 고치기"))));
}

async function prepareDeck(quick = false) {
  const token = ++epoch;
  let list;
  try { list = (await data.cardList()).cards; } catch (e) {
    if (token !== epoch) return;
    render(h("section", { class: "page" }, h("h2", {}, "카드를 불러오지 못했어요"), notice("error", "잠시 뒤 다시 시도해 주세요."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: prepareDeck }, "다시 시도"))));
    return;
  }
  if (token !== epoch) return;
  R.deck = list.map((c) => ({ ...c, orientation: "upright" }));
  R.shuffles = 0; R.cut = false; R.picked = []; R.locked = false; R.cards = null;
  if (quick === true) { randomizeDeck(); pickStage(); } else shuffleStage();
}
function randomizeDeck() {
  shuffleInPlace(R.deck);
  for (const c of R.deck) c.orientation = randInt(2) ? "reversed" : "upright";
  R.shuffles += 1;
}

export function cutDeck(deck, k) {
  return deck.slice(k).concat(deck.slice(0,k));
}

function shuffleStage(message) {
  const deck = h("div", { class: "deck", "aria-hidden": "true" }, Array.from({ length: 6 }, () => cardBack()));
  const count = h("p", { class: "muted center", role: "status" }, R.shuffles ? `${R.shuffles}번 섞었어요${R.cut ? " · 덱을 나눴어요" : ""}` : "아직 섞지 않았어요");
  const spreadBtn = h("button", { class: "btn primary", disabled: R.shuffles ? false : "disabled", onclick: () => pickStage() }, "카드 펼치기");
  const cutBtn = h("button", { class: "btn", disabled: R.shuffles ? false : "disabled" }, "덱 나누기");
  const table = h("div", { class:"deck-stage" }, deck);
  const mix = h("button", { class:"btn", onclick: shuffle }, "카드 섞기");
  let busy = false;
  async function shuffle() {
    if (busy) return;
    busy = true;
    mix.disabled = spreadBtn.disabled = cutBtn.disabled = true;
    R.cut = false;
    randomizeDeck();
    count.textContent = "섞는 중…";
    deck.classList.add("shuffling");
    await sleep(810);
    if (!table.isConnected) return;
    deck.classList.remove("shuffling");
    count.textContent = `${R.shuffles}번 섞었어요`;
    busy = mix.disabled = spreadBtn.disabled = cutBtn.disabled = false;
  }

  function doCut() {
    mix.disabled = cutBtn.disabled = spreadBtn.disabled = true;
    count.textContent = "위로 올릴 묶음을 고르세요";
    function finish(k) {
      if (!table.isConnected || deck.isConnected) return;
      if (k) R.deck = cutDeck(R.deck, k);
      R.cut = !!k;
      table.replaceChildren(deck);
      mix.disabled = cutBtn.disabled = spreadBtn.disabled = false;
      count.textContent = `${R.shuffles}번 섞었어요 · ${k ? k+"장 뒤에서 덱을 나눴어요" : "기존 순서를 유지해요"}`;
      spreadBtn.focus();
    }
    const options = [0,26,52].map((k,i) => h("button", {class:"cut-option", onclick:()=>finish(k)},
      cardBack(), h("span",{},i ? (k+1)+"번째부터" : "그대로")));
    table.replaceChildren(...options);
    options[1].focus();
  }
  cutBtn.addEventListener("click", doCut);
  render(h("section", { class: "page" },
    h("div", { class: "eyebrow" }, R.spread.name_ko),
    h("h1", {}, "질문을 떠올리며 덱을 섞어 주세요"),
    h("p", { class: "muted" }, "원하는 만큼 섞은 뒤 카드를 펼쳐요. 덱 나누기는 선택이에요."),
    message ? notice("info", message) : null,
    table, count,
    h("div", { class: "row center" },
      mix,
      cutBtn,
      spreadBtn, editStoryButton())));
}

function pickStage() {
  if (R.locked) return;
  const need = R.spread.positions.length;
  const status = h("p", { class: "muted", role: "status" });
  const slots = h("div", { class: "slots", style: { "--n": String(need) } });
  const revealBtn = h("button", { class: "btn primary", disabled: "disabled", onclick: () => revealStage() }, R.guided ? "첫 카드 함께 읽기" : "카드 공개하기");
  const one = h("button", {class:"btn", disabled:true, onclick:()=>revealStage(true)}, "한 장씩 뒤집기");
  const range = h("span", {class:"range"});
  const buttons = R.deck.map((c, i) => {
    const b = h("button", { class: "pick", type: "button", "aria-label": `${i + 1}번째 카드`, "aria-pressed": "false" }, cardBack());
    b.tabIndex = i === 0 ? 0 : -1;
    b.addEventListener("keydown", ev => {
      const offset = { ArrowRight: 1, ArrowLeft: -1, Home: -i, End: R.deck.length - 1 - i }[ev.key];
      if (offset === undefined) return;
      ev.preventDefault();
      const next = buttons[(i + offset + buttons.length) % buttons.length];
      buttons.forEach(x => x.tabIndex = -1); next.tabIndex = 0; next.focus();
      next.scrollIntoView({ block: "nearest", inline: "center" });
    });
    b.addEventListener("click", () => toggle(i));
    return b;
  });
  function update() {
    buttons.forEach((b, i) => {
      const order = R.picked.indexOf(i);
      b.classList.toggle("picked", order >= 0);
      b.setAttribute("aria-pressed", order >= 0 ? "true" : "false");
      b.setAttribute("aria-label", order >= 0 ? `${i + 1}번째 카드, ${order + 1}번 자리에 선택됨` : `${i + 1}번째 카드`);
    });
    const left = need - R.picked.length;
    status.textContent = `선택 ${R.picked.length}/${need} · 남은 카드 ${R.deck.length - R.picked.length}장 · ` + (left > 0 ? `${left}장 더 골라 주세요` : "모두 골랐어요. 공개할 준비가 됐어요");
    slots.replaceChildren(...R.spread.positions.map((p, k) => {
      const idx = R.picked[k];
      return h("div", { class: "slot" + (idx !== undefined ? " filled" : "") },
        h("span", { class: "slot-name" }, `${k + 1}. ${p.name_ko}`),
        idx !== undefined
          ? [cardBack(), h("div", {}, `${idx + 1}번째 카드`), h("button", { class: "btn ghost", type: "button", "aria-label": `${k + 1}번 자리 선택 취소`, onclick: () => toggle(idx) }, "취소")]
          : h("div", { class: "muted" }, "비어 있어요"));
    }));
    one.disabled = revealBtn.disabled = left !== 0;
  }
  function toggle(i) {
    if (R.locked) return;
    const at = R.picked.indexOf(i);
    if (at >= 0) R.picked.splice(at, 1);
    else if (R.picked.length < need) R.picked.push(i);
    const origin = buttons[i].getBoundingClientRect();
    update();
    const target = slots.querySelectorAll(".card-back-face")[R.picked.indexOf(i)];
    if (target && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const to = target.getBoundingClientRect();
      target.animate([{transform:`translate(${origin.x-to.x}px,${origin.y-to.y}px) rotate(8deg)`,opacity:.5},
        {transform:"none",opacity:1}], {duration:340,easing:"ease-out"});
    }
  }
  const track = h("div",{class:"track",role:"group","aria-label":"펼쳐진 덱"},buttons);
  function layout() {
    if (!track.isConnected) return;
    const step = buttons[1].offsetLeft-buttons[0].offsetLeft;
    const start = Math.floor(track.scrollLeft/step);
    const end = Math.min(78,Math.ceil((track.scrollLeft+track.clientWidth-24)/step));
    range.textContent = `${start+1} – ${end} / 78`;
    for (let i=Math.max(0,start-3);i<Math.min(78,end+2);i++) {
      const t = (i*step+step/2-track.scrollLeft)/track.clientWidth-.5;
      buttons[i].style.setProperty("--arc", (44*t*t)+"px");
      buttons[i].style.setProperty("--tilt", (13*t)+"deg");
    }
  }
  track.onscroll = layout;
  new ResizeObserver(layout).observe(track);
  const move = dir => track.scrollBy({left:dir*track.clientWidth*.8,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  render(h("section", { class: "page wide picking" },
    h("div", { class: "eyebrow" }, R.spread.name_ko),
    deckDialogue(),
    h("h1", {}, `마음이 가는 카드 ${need}장을 골라 주세요`),
    h("p", { class: "muted" }, "옆으로 넘기거나 방향키와 Enter로 골라요. 공개 전에는 바꿀 수 있어요."),
    track,
    h("div",{class:"row center rail"},h("button",{class:"btn ghost",onclick:()=>move(-1),"aria-label":"앞쪽 카드"},"←"),range,
      h("button",{class:"btn ghost",onclick:()=>move(1),"aria-label":"뒤쪽 카드"},"→")),
    status, slots,
    R.kind === "love" ? h("button", { class: "btn ghost", onclick: () => {
      for (let i = 0; R.picked.length < need; i++) if (!R.picked.includes(i)) R.picked.push(i);
      update();
    } }, "섞인 순서로 빈자리 채우기") : null,
    h("div", { class: "row center" }, revealBtn, R.guided ? null : one, editStoryButton(),
      h("button", { class: "btn ghost", onclick: () => { if (window.confirm("다시 섞으면 지금 고른 카드는 사라지고 새로운 리딩으로 시작해요. 다시 섞을까요?")) { R.picked = []; R.shuffles = 0; R.cut = false; shuffleStage("새로운 리딩으로 다시 섞어요."); } } }, "다시 섞기"))));
  update();
}
// ---------- 공개 ----------
// 고른 카드와 방향은 여기서 고정되고, 해석 요청에도 그대로 쓰인다.
const ORI_KO = { upright: "정방향", reversed: "역방향" };
const cardAlt = (name, ori) => `${name} 카드 그림${ori === "reversed" ? " (역방향으로 뒤집혀 있음)" : ""}`;

async function revealStage(manual = false) {
  if (R.locked || R.picked.length !== R.spread.positions.length) return;
  const token = epoch;
  R.locked = true;
  R.cards = R.picked.map((i, k) => ({ position: k + 1, card_id: R.deck[i].card_id, orientation: R.deck[i].orientation }));
  if (R.guided && !R.daily) return requestReading();
  const items = R.cards.map((sel, k) => {
    const c = R.deck[R.picked[k]];
    const p = R.spread.positions[k];
    const caption = h("div", { class: "card-caption" });
    const el = h("div", { class: "flip-card" },
      h("div", { class: "pos-name" }, `${k + 1}. ${p.name_ko}`),
      h("div", { class: "flip-inner" },
        h("div", { class: "face back" }, cardBack()),
        h("div", { class: "face front" })),
      caption);
    return { el, caption, c, sel, p };
  });
  const status = h("p", { class: "muted center", role: "status" }, "카드를 한 장씩 공개할게요.");
  const below = h("div", {});
  render(h("section", { class: "page wide" },
    h("div", { class: "eyebrow" }, R.spread.name_ko),
    deckDialogue(),
    h("h1", {}, "고른 카드를 공개해요"),
    h("div", { class: "spread-row", style: { "--n": String(items.length) } }, items.map((x) => x.el)),
    status, below));
  let index = 0, turning = false;
  const next = h("button",{class:"btn primary",onclick:()=>turn(false)},"첫 카드 뒤집기");
  const all = h("button",{class:"btn",onclick:()=>turn(true)},"모두 공개");
  async function turn(rest) {
    if (turning || index>=items.length || token!==epoch) return;
    turning = next.disabled = all.disabled = true;
    do {
      const x = items[index++];
      x.el.dataset.cardId = x.sel.card_id;
      x.el.dataset.orientation = x.sel.orientation;
      x.el.querySelector(".front").append(cardImage(x.c.image_url,cardAlt(x.c.name_ko,x.sel.orientation),x.sel.orientation==="reversed","",false));
      x.el.classList.add("flipped");
      await sleep(340);
      if (token!==epoch) return;
      x.caption.replaceChildren(h("div",{class:"card-title"},x.c.name_ko),
        h("div",{class:"ori"+(x.sel.orientation==="reversed"?" reversed":"")},ORI_KO[x.sel.orientation]));
    } while (rest && index<items.length);
    if (index===items.length) {
      status.textContent="카드의 이야기를 엮고 있어요.";
      below.replaceChildren();
      await sleep(650);
      if (token===epoch) requestReading(below);
    } else {
      status.textContent = items[index].p.name_ko;
      next.textContent = (index+1)+"번째 카드 뒤집기";
      turning = next.disabled = all.disabled = false;
      next.focus();
    }
  }
  if (manual) {
    below.append(h("div",{class:"row center"},next,all));
    next.focus();
  } else turn(true);
}

export async function resumeReading(note) {
  cancelReading();
  R.daily = false;
  R.guided = false;
  R.kind = "love";
  const token = epoch;
  render(loadingPanel("지난 상담의 카드를 준비하고 있어요…"));
  try {
    const [spreadData, opts, catalog] = await Promise.all([data.spreads(), data.serviceOptions(), data.cardList()]);
    if (token !== epoch) return;
    R.spread = spreadData.spreads.love;
    R.cards = note.cards.map(({ position, card_id, orientation }) => ({ position, card_id, orientation }));
    const images = h("div", { class: "return-cards" }, note.cards.map(saved => {
      const card = catalog.cards.find(c => c.card_id === saved.card_id);
      if (!card) return null;
      return h("button", {
        class: "return-card", type: "button", onclick: () => inspect(card)
      }, cardImage(card.image_url, "", saved.orientation === "reversed"), card.name_ko);
    }));
    const update = h("textarea", { required: true, maxlength: opts.worry_max_length, rows: 5,
      placeholder: "예: 이번에는 상대가 먼저 만나자고 했는데 날짜는 아직 정하지 않았어요." });
    const error = h("p", { role: "alert" });
    const resultSlot = h("div", {});
    render(h("section", { class: "page return-intake" },
      h("h1", {}, "그 후 어떤 일이 있었나요?"),
      images,
      h("p", { class: "muted" }, returnCardNames(note)),
      h("div", { class: "return-note" }, h("p", {}, note.summary), h("strong", {}, note.question)),
      h("form", { class: "stack", onsubmit: e => {
        e.preventDefault();
        if (!update.value.trim()) {
          error.textContent = "달라진 상황이나 지금 궁금한 점을 한 줄 적어 주세요.";
          return;
        }
        error.textContent = "";
        R.inputs.love = { topic_id: note.topic, worry: update.value.trim(), returnNote: note,
          contact_boundary: note.noContact ? "no_contact" : undefined };
        requestReading(resultSlot);
      } },
        h("label", {}, "지난 상담 이후 달라진 점이나 새 질문", update),
        h("p", { class: "muted" }, "같은 카드로 다시 살펴봐요. 실제 AI 모드에서는 저장한 메모와 이번 이야기가 Gemini에 함께 전송돼요."),
        error, h("div", { class: "row" },
          h("button", { class: "btn primary", type: "submit" }, "지난 카드로 이어보기"),
          h("button", { class: "btn", type: "button", onclick: () => ctx.showHome() }, "홈으로"))),
      resultSlot));
  } catch {
    if (token !== epoch) return;
    render(h("section", { class: "page" }, h("h1", {}, "지난 카드를 불러오지 못했어요"),
      h("button", { class: "btn", onclick: () => resumeReading(note) }, "다시 시도"),
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로")));
  }
}

function buildPayload(profile) {
  const v = R.inputs[R.kind];
  const situation = {};
  if (R.kind === "love") {
    if (v.relationship_status) situation.relationship_status = v.relationship_status;
    if (v.help_goal) situation.help_goal = v.help_goal;
    if (v.contact_boundary) situation.contact_boundary = v.contact_boundary;
    if (v.emotion) situation.emotion = v.emotion;
  } else if (R.kind === "comfort") {
    situation.emotion = v.emotion;
    if (v.comfort_style) situation.comfort_style = v.comfort_style;
  }
  if (R.kind !== "date" && v.worry && v.worry.trim()) situation.worry = v.worry.trim();
  const body = { schema_version: "1", ...(profile ? { profile } : {}), spread_id: R.spread.id, situation, cards: R.cards };
  if (R.kind === "love") {
    body.topic_id = v.topic_id || "free";
    if (v.pre_token) body.pre_token = v.pre_token;
    if (v.returnNote) body.return_note = { summary: v.returnNote.summary, question: v.returnNote.question };
  }
  if (R.kind === "date") {
    body.request = {
      plan_version: "2", stage: v.stage || null, goal: v.goal || null,
      ...(v.use_map ? { use_map: true } : {}), ...(v.region ? { region: v.region } : {}), ...(v.food ? { food: v.food } : {}),
      budget_krw: Math.floor(Number(v.budget_krw)/2), outing:v.outing, time_min: Number(v.time_min),
      companion: v.companion || null, preferred_activity: v.preferred_activity || null, mood: v.mood || null,
      mandatory_fields: [...(v.must_activity ? ["preferred_activity"] : []), ...(v.must_mood ? ["mood"] : [])],
    };
  }
  return body;
}

function profileProblem(message) {
  render(h("section", { class: "page" }, h("h2", {}, "프로필을 확인해 주세요"),
    notice("error", message || "저장된 프로필을 불러오지 못했어요. (프로필 저장 문제)"),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => ctx.startTest("first") }, "성향 테스트 다시 하기"),
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로"))));
}

async function requestReading(slot) {
  if (pending) return;
  const token = epoch;
  const profile = R.daily ? null : loadProfile();
  if (profile === undefined) return;
  if (R.daily && dailyStore.memory?.date !== koreaDate()) { openDaily(); return; }
  const body = R.daily ? { schema_version: "1", spread_id: "comfort_one", cards: R.cards } : buildPayload(profile);
  const key = JSON.stringify(body);
  if (resultCache.has(key)) { showResult(resultCache.get(key)); return; }
  const target = slot || h("div", {});
  if (!slot) render(h("section", { class: "page" }, h("h1", {}, "리딩을 준비하고 있어요"), target,
    R.guided ? h("button",{class:"btn",onclick:()=>{cancelReading();ctx.showHome();}},"상담 종료") : null));
  target.replaceChildren(loadingPanel("카드와 지금의 이야기를 함께 읽고 있어요…"));
  let r;
  pending = true;
  try { r = await postJson(`/api/reading/${profile ? "" : "guest/"}${R.daily ? "daily" : R.kind}`, body, R.kind==="date" ? AI_TIMEOUT_MS+16000 : AI_TIMEOUT_MS); }
  catch (e) { r = { ok: false, status: 0, body: null }; }
  if (token !== epoch) return;
  pending = false;
  if (r.ok && r.body?.success) {
    if (!r.body.conversation_token && R.kind !== "date" && !r.body.fallback_used) { if (resultCache.size >= 5) resultCache.delete(resultCache.keys().next().value); resultCache.set(key, r.body); }
    showResult(r.body);
    return;
  }
  if (r.ok && r.body?.error?.code === "NO_MATCH") { showNoMatch(r.body); return; }
  const err = r.body?.error;
  if (err?.category === "PROFILE_ACCESS") { profileProblem(err.message); return; }
  const fields = err?.details?.fields?.length ? ` (${err.details.fields.join(", ")})` : "";
  const canRetry = !r.status || r.status >= 500;
  target.replaceChildren(
    notice("error", (err?.message || "리딩을 받지 못했어요. 연결을 확인한 뒤 다시 시도해 주세요.") + fields),
    h("p", { class: "muted" }, canRetry ? "고른 카드는 그대로 두고 해석만 다시 요청할 수 있어요." : "입력을 고친 뒤 새로운 리딩으로 다시 시작해 주세요."),
    h("div", { class: "row" },
      canRetry ? h("button", { class: "btn primary", onclick: () => requestReading(target) }, "다시 요청하기") : null,
      !R.daily ? h("button", { class: "btn", onclick: () => openReading(R.kind) }, "입력 고치기") : null,
      h("button", { class: "btn ghost", onclick: () => ctx.showHome() }, "홈으로")));
}
// ---------- 결과 ----------
const KIND_LABEL = { love: "사랑과 관계", comfort: "마음의 위로", date: "우리의 데이트" };
const eyebrowText = (kind, body) => [...new Set([KIND_LABEL[kind], body.spread?.name_ko].filter(Boolean))].join(" · ");

function showResult(body) {
  const resultEpoch = epoch;
  if (body.ai_source === "safety") return showSafety(body);
  if (body.error?.code === "NO_MATCH") return showNoMatch(body);
  const rd = body.reading;
  const parts = [];
  if (body.daily) return showDailyResult(body);
  const boundary = body.kind === "love" && body.ai_source === "rules";
  if (body.kind === "date" && body.date?.map_status==="matched" && body.date.outing) {
    parts.push(dateBoard(body.date,body.cards,rd,inspect));
  } else if (body.kind === "date") parts.push(readingCards(body));
  if (body.kind === "love" && !boundary && !body.listening && rd.synthesis)
    parts.push(section("종합 리딩", h("p",{},rd.synthesis)));
  if (body.kind === "comfort") {
    if (rd.message) parts.push(section("지금 나에게 필요한 메시지", h("p", { class: "quote" }, rd.message)));
    if (!body.listening && rd.small_action) parts.push(section("오늘의 작은 실천", h("p", {}, rd.small_action)));
  }
  if (body.kind === "date" && body.date && !(body.date.outing && body.date.map_status==="matched")) parts.push(...dateSections(body.date, rd.title));
  if (body.kind !== "comfort" && !body.listening && rd.actions.length) parts.push(section(body.kind === "date" ? "함께 해 보면 좋은 것" : "해 볼 수 있는 일", list(rd.actions)));
  if (rd.conversation_examples?.length) {
    const unsent = rd.conversation_examples.every(t => t.startsWith("보내지 않을 메모:") || t.startsWith("나에게 할 말"));
    parts.push(section(unsent ? "보내지 않고 내 마음 정리하기" : "이렇게 말을 꺼내 볼 수 있어요", h("div", { class: "stack" }, rd.conversation_examples.map((t) => h("p", { class: "example" }, t)))));
  }
  if (body.kind !== "date") parts.push(readingCards(body));
  if (body.kind === "date" && body.date?.conversation_topics?.length) parts.push(section("함께 나눌 이야기", list(body.date.conversation_topics)));
  if (!body.listening && rd.reflection_questions?.length) parts.push(section("스스로에게 묻기", list(rd.reflection_questions)));
  if (body.kind !== "love" || boundary) parts.push(section("종합 리딩", h("p", {}, rd.synthesis)));
  if (!body.listening && rd.perspective) parts.push(section("다른 시각으로 보기", h("p", {}, rd.perspective)));
  if (!body.listening && rd.connection && !(body.date?.outing && body.date.map_status==="matched")) parts.push(section("카드 사이의 흐름", h("p", {}, rd.connection)));
  closeReader();
  if (body.conversation_token && body.ai_source !== "rules" && !body.daily) {
    reader = readerSession(body, () => { cancelReading(); ctx.showHome(); }, result => { cancelReading(); showSafety(result); });
  }
  const storyContext = body.kind === "love" ? R.inputs.love : null;
  let noContact = boundary;
  const savedNoteForm = body.kind === "love" && !body.listening
    ? returnNoteForm(body, storyContext?.topic_id || "free", storyContext?.returnNote, () => noContact)
    : null;
  const conversation = conversationPanel(body, {
    isActive: () => epoch === resultEpoch, shuffle: shuffleInPlace, reader, prior: storyContext?.turns,
    opening: storyContext?.worry, guided: R.guided,
    onSafetyUpdate: next => {
      if (next.safety) savedNoteForm?.remove();
      else noContact = true;
    }
  });
  const chat = conversation?.element;
  const workspace = body.kind === "love" && !!chat && !!reader;
  const readingSheet = h("article", { class: "sheet" }, reader?.updates, h("div", { class: "initial-reading" }, parts));
  const chatSeat = h("div", { class: "reader-chat" }, chat);
  const cardTable = workspace ? h("aside", { class: "session-table", "aria-label": "이번 상담 카드" },
    h("h2", {}, "함께 볼 카드"),
    h("div", { class: "session-cards" }, body.cards.map(card => {
      const detail = rd.cards.find(r => r.position === card.position);
      const image = h("button", {
        class: "table-card", type: "button", "aria-label": card.name_ko + " 그림 살펴보기",
        onclick: () => inspect(card, detail, detail?.symbol_id)
      }, cardImage(card.image_url, "", card.orientation === "reversed"),
        h("strong", {}, card.name_ko), h("small", {}, card.position_name), h("small", {}, card.orientation_ko));
      return h("div", { class: "session-card" }, image,
        h("button", { class: "btn", type: "button", "aria-label": card.name_ko + " 카드에 대해 묻기",
          onclick: () => conversation.askAboutOriginal(card) }, "질문하기"));
    })),
    reader?.reopen) : null;
  const session = workspace ? h("div", { class: "love-workspace" }, cardTable,
    h("div", { class: "session-main" }, chatSeat, savedNoteForm,
      h("details", { class: "session-reading" }, h("summary", {}, "세 장의 전체 해석"), readingSheet)))
    : [reader?.reopen, readingSheet, chatSeat, savedNoteForm];
  const page = h("section", { class: "page wide result" + (workspace ? " session-result" : ""), "data-kind": body.kind },
    h("div", { class: "eyebrow" }, eyebrowText(body.kind, body)),
    recap(storyContext),
    storyContext?.returnNote ? h("section", { class: "return-note", "aria-label": "이어보는 이야기" },
      h("strong", {}, "지난 카드로 돌아보기"), h("p", {}, storyContext.returnNote.question),
      h("strong", {}, "이번 이야기"), h("p", {}, storyContext.worry)) : null,
    h("h1", {}, rd.title),
    sourceBadge(body),
    body.fallback_used ? notice("warn", body.error?.message || "AI 해석을 받지 못해 기본 리딩을 보여 드려요.") : null,
    storyContext?.returnNote && body.ai_source !== "gemini" && !boundary
      ? notice("info", "기본 해설이에요. 이번 이야기와 지난 메모를 함께 읽으며 달라진 점을 돌아볼 수 있어요.")
      : null,
    workspace || (body.kind === "date" && body.ai_source !== "gemini") ? null : h("p", { class: "lead" }, rd.summary),
    session,
    resultFooter(body));
  if (reader) reader.mount(page,chat,R.guided, () => recap(storyContext), !!storyContext?.pre_token);
  else render(page);
}

function showDailyResult(body) {
  const [card] = body.cards;
  const reading = body.reading;
  const detail = reading.cards[0];
  const viewArt = () => inspect(card, undefined, detail?.symbol_id);
  const figure = h("button", {
    class: "daily-art", type: "button", "aria-label": card.name_ko + " 그림 자세히 보기", onclick: viewArt
  }, cardImage(card.image_url, "", card.orientation === "reversed", "", false));
  render(h("section", { class: "page wide result daily-result", "data-kind": "comfort" },
    h("div", { class: "eyebrow" }, "오늘의 연애 타로"),
    h("h1", {}, card.name_ko),
    h("p", { class: "muted" }, card.orientation_ko, " · ", dailyStore.memory?.date),
    h("div", { class: "daily-reading" }, figure,
      h("div", { class: "daily-copy" },
        h("h2", {}, "오늘 이 카드가 건네는 관점"),
        h("p", {}, reading.summary),
        reading.message ? h("p", {}, reading.message) : null,
        h("button", { class: "btn", onclick: viewArt },
          detail?.symbol_id ? "그림에서 보기 · " + detail.symbol : "카드 그림 자세히 보기"),
        h("div", { class: "daily-reflection" },
          h("h2", {}, "내 상황에 비춰 보기"),
          h("p", {}, reading.reflection_questions?.[0] || reading.small_action)))),
    sourceBadge(body),
    h("p", { class: "muted" }, body.disclaimer),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => openReading("love") }, "내 고민으로 세 장 뽑기"),
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로"))));
}

function section(title, ...content) {
  return h("section", {}, h("h3", {}, title), content);
}

function list(items) {
  return h("ul", {}, (items || []).map((t) => h("li", {}, t)));
}

// 공개한 카드 그대로(같은 ID, 같은 방향) 해석을 붙여 보여 준다.
function readingCards(body) {
  const byPos = new Map((body.reading?.cards || []).map((c) => [c.position, c]));
  return section(body.cards.length > 1 ? "카드별 해석" : "카드 해석", h("div", { class: "reading-cards" }, body.cards.map((c) => {
    const r = byPos.get(c.position) || {};
    const reversed = c.orientation === "reversed";
    return h("div", { class: "reading-card", "data-card-id": c.card_id, "data-orientation": c.orientation },
      h("button",{class:"art-open", "aria-label":c.name_ko+" 그림 감상", onclick:()=>inspect(c,r)},
        cardImage(c.image_url, cardAlt(c.name_ko, c.orientation), reversed)),
      h("div", {},
        h("div", { class: "pos" }, `${c.position}. ${c.position_name}`),
        h("h3", {}, `${c.name_ko} · ${c.orientation_ko}`),
        h("p",{class:"muted"},c.meaning),
        h("button",{class:"symbol-link",onclick:()=>inspect(c,r,r.symbol_id)},r.symbol_id ? "그림에서 찾기 · "+r.symbol : "카드 크게 보기"),
        h("details", {open:body.cards.length===1}, h("summary", {}, "해석 자세히 보기"), h("p", {}, r.interpretation || c.meaning))));
  })));
}

function resultFooter(body) {
  return h("div", {},
    h("p", { class: "muted", style: { marginTop: "var(--sp-5)" } }, body.disclaimer),
    h("div", { class: "row" },
      body.daily ? null : h("button", { class: "btn primary", onclick: () => { if (body.kind === "love") delete R.inputs.love; openReading(body.kind); } }, "새로운 리딩 시작하기"),
      !body.base_character ? h("button", { class: "btn", onclick: () => ctx.startTest("first") }, "나의 연애 타로 캐릭터 알아보기") : null,
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "다른 상담 고르기")));
}
// 비용과 시간은 서버가 카탈로그에서 다시 읽은 값이다(AI가 만든 숫자를 쓰지 않는다).
function visitLink(url, label) {
  try {
    const dest = new URL(url);
    if (!["https://place.map.kakao.com", "https://www.google.com"].includes(dest.origin)) return null;
    return h("a", { class: "btn", href: dest.href, target: "_blank", rel: "noopener noreferrer" }, label);
  } catch { return null; }
}

function stepPlace(p) {
  if (!p) return null;
  if (p.source === "search") return visitLink(p.url, p.name + " 지도 검색");
  return h("div", { class: "stack" }, h("strong", {}, p.name),
    h("span", { class: "muted" }, p.source === "guide" ? "공원 안내 자료 기반 · 산책 순서는 제안이에요." : p.address),
    p.source === "kakao" ? h("small", {}, "장소 출처 · 카카오맵 / ", p.reason) : null,
    h("div", { class: "row" }, visitLink(p.url, p.end_url ? "출발 지점" : "카카오맵 보기"),
      p.end_url ? visitLink(p.end_url, "도착 지점") : null));
}

function courseBlock(course, title) {
  const steps = [];
  if (course.arrival_min) steps.push(h("li", { class: "travel" }, "기준점에서 약 " + fmtMin(course.arrival_min)));
  course.steps.forEach((s, i) => {
    if (i > 0 && course.travel_min?.[i - 1]) steps.push(h("li", { class: "travel" }, `이동 약 ${fmtMin(course.travel_min[i - 1])}`));
    steps.push(h("li", {},
      h("div", {}, h("strong", {}, s.name_ko), h("span", { class: "muted" }, ` · ${s.kind_ko}`), s.description ? h("div", { class: "muted" }, s.description) : null, stepPlace(s.place),
        s.mission ? h("p", {}, "함께 해보기 · ", s.mission) : null),
      h("div", { class: "muted" }, `${s.min_cost_krw != null && s.min_cost_krw !== s.cost_per_person_krw ? won(s.min_cost_krw) + " ~ " : ""}${won(s.cost_per_person_krw)} · ${fmtMin(s.duration_min)}`)));
  });
  return h("div", { class: "course" },
    title ? h("div", { class: "eyebrow" }, title) : null,
    h("h3", {}, course.name_ko),
    h("ol", { class: "course-steps" }, steps),
    h("div", { class: "totals meta" },
      h("div", {}, course.min_cost_krw != null && course.min_cost_krw !== course.total_cost_per_person_krw ? won(course.min_cost_krw) + " ~ " : null,
        h("b", {}, won(course.total_cost_per_person_krw)), "1인당 예상 비용"),
      h("div", {}, h("b", {}, fmtMin(course.total_duration_min)), "이동 포함 예상 시간"),
      h("div", {}, h("b", {}, fmtMin(course.travel_min_total || 0)), "이동 시간")),
    course.reasons?.length ? h("div", { class: "chips" }, course.reasons.map((r) => h("span", { class: "chip" }, r))) : null);
}

function placeSearch(d) {
  if (!d.search_notice) return null;
  const links = [];
  for (const [key, label] of [["google_maps", "지도에서 활동 찾기"], ["place_search", "음식점 찾기"], ["exhibition_search", "전시 일정 검색"]]) {
    if (!d.links?.[key]) continue;
    let url;
    try { url = new URL(d.links[key], location.origin); } catch { continue; }
    const path = key === "exhibition_search" ? "/search" : "/maps/search/";
    if (url.origin !== "https://www.google.com" || url.pathname !== path) continue;
    links.push(h("a", { class: "btn", href: url.href, target: "_blank", rel: "noopener noreferrer" }, label));
  }
  return section([d.region, d.food].filter(Boolean).join(" · "),
    h("p", {}, d.search_notice), links.length ? h("div", { class: "row" }, links)
      : h("p", {}, "지역을 입력하면 해당 지역의 지도 검색 링크도 볼 수 있어요."));
}

function itinerary(d) {
  const panel = h("div", { "aria-live": "polite" });
  const routes = [d.course, ...(d.replacements || [])];
  function choose(index) {
    const options = [];
    routes.forEach((route, i) => {
      if (i === index || (index && i)) return;
      const changed = route.steps.find((s, j) => s.place.url !== routes[index].steps[j].place.url);
      options.push(h("button", { type: "button", class: "btn", onclick: () => choose(i) },
        (i ? "장소 교체 · " : "기존 코스 복원 · ") + changed.place.name + " (" + fmtMin(route.total_duration_min) + ")"));
    });
    panel.replaceChildren(courseBlock(routes[index]), h("div", { class: "row" }, options));
  }
  choose(0);
  return panel;
}

function dateSections(d, title) {
  const out = [];
  out.push(section(d.theme && d.theme !== title ? d.theme : "추천 일정",
    d.stage || d.goal ? h("p", {}, [d.stage, d.goal].filter(Boolean).join(" · ")) : null,
    h("p", { class: "muted" }, `조건: 두 사람 ${won(d.budget_krw*2)} (1인당 ${won(d.budget_krw)}) 이하 · ${fmtMin(d.time_min)} 이내(이동 포함)`),
    d.anchor ? h("p", {}, "검색 기준 · ", visitLink(d.anchor.url, d.anchor.name), " ", d.anchor.address, " · 최대 반경 1.1km 검색") : null,
    d.map_status === "unavailable" ? notice("warn", "지도 조회가 완료되지 않아 확인 가능한 정보와 검색 링크를 보여 드려요.") : null,
    d.map_status === "empty" ? notice("info", "주변 후보를 찾지 못했어요. 역 이름이나 구체적인 장소로 다시 검색해 보세요.") : null,
    d.map_status === "ambiguous" ? notice("warn", "기준점이 여러 곳이에요. 시·구와 역명 또는 건물명을 함께 입력해 주세요.") : null,
    ...(d.anchor_choices || []).map(a => h("p", {}, visitLink(a.url, a.name), " ", a.address)),
    d.map_status === "matched" ? notice("info", "카카오맵 장소 후보 · 이동은 기준점부터 직선거리 기준 분당 55m로 추정했어요. 실제 도보 경로와 다를 수 있어요.") : null,
    d.plan_version === "1" ? notice("info", "동적 조합이 어려워 조건에 맞는 기존 코스를 골랐어요.") : null,
    itinerary(d)));
  out.push(placeSearch(d));
  if (d.picks?.length) {
    out.push(section("카드와 어울리는 활동", h("p", { class: "muted" }, "위 코스의 활동과 카드를 연결했어요. 같은 활동에 여러 카드의 관점이 담길 수 있으며, 별도 활동이나 추가 비용이 아니에요."), h("div", { class: "reading-cards" }, d.picks.map((p) =>
      h("div", { class: "pick-reason" },
        h("div", { class: "pos" }, `${p.position}. ${p.position_name} · ${p.card_name_ko}(${p.orientation_ko})`),
        h("h3", {}, p.activity.name_ko),
        h("p", { class: "muted" }, `${won(p.activity.cost_per_person_krw)} · ${fmtMin(p.activity.duration_min)}`),
        h("p", {}, p.reason))))));
  }
  if (d.alternatives?.length) out.push(h("details", {}, h("summary", {}, "다른 코스도 보기"), d.alternatives.map((c) => courseBlock(c))));
  out.push(h("p", { class: "muted" }, d.notice));
  return out;
}

function showNoMatch(body) {
  const d = body.date || {};
  const c = d.closest;
  render(h("section", { class: "page result", "data-kind": "date" },
    h("div", { class: "eyebrow" }, eyebrowText("date", body)),
    h("h1", {}, "조건에 맞는 코스를 찾지 못했어요"),
    sourceBadge(body),
    placeSearch(d),
    notice("warn", d.notice || "조건을 만족하는 코스가 없습니다."),
    h("p", {}, `입력한 조건: 1인당 ${won(d.budget_krw ?? 0)} 이하 · ${fmtMin(d.time_min ?? 0)} 이내(이동 포함)`),
    c ? h("p", { class: "muted" }, `가장 가까운 코스는 '${c.name_ko}'(1인당 ${won(c.total_cost_per_person_krw)}, ${fmtMin(c.total_duration_min)})예요. 조건을 자동으로 바꾸지는 않아요.`) : null,
    h("p", { class: "muted" }, "조건을 지키는 코스가 없어 AI에게 묻지 않았어요. 카드 해석은 조건에 맞는 코스가 있을 때 함께 보여 드려요."),
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => openReading("date") }, "조건 바꾸기"),
      h("button", { class: "btn", onclick: () => ctx.showHome() }, "다른 상담 고르기"))));
}

function showSafety(body) {
  const s = body.safety || {};
  render(h("section", { class: "page result", "data-kind": body.kind },
    h("h1", {}, "지금은 당신의 안전이 먼저예요"),
    sourceBadge(body),
    h("div", { class: "safety", role: "alert" },
      h("p", {}, s.message),
      h("ul", { class: "resources" }, (s.resources || []).map((x) => h("li", {},
        h("strong", {}, x.name), " ",
        /^[\d-]+$/.test(x.contact) ? h("a", { href: `tel:${x.contact}` }, x.contact) : h("span", {}, x.contact),
        x.note ? h("span", { class: "muted" }, ` · ${x.note}`) : null)))),
    h("p", { class: "muted" }, "이번에는 카드 해석을 하지 않았어요. 마음이 조금 가라앉은 뒤에 언제든 다시 찾아와 주세요."),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로"))));
}

export async function openDaily(reveal = false) {
  closeReader(); R.guided=false;
  cancelReading();
  const token = epoch;
  render(loadingPanel("오늘의 카드를 준비하고 있어요…"));
  try {
    const [cards, spreadData] = await Promise.all([data.cardList(), data.spreads()]);
    if (token !== epoch) return;
    R.kind = "comfort"; R.daily = true; R.spread = spreadData.spreads.comfort;
    const daily = dailyStore.get(cards.cards, list => ({ ...list[randInt(list.length)], orientation: randInt(2) ? "upright" : "reversed" }));
    R.cards = [{ position: 1, card_id: daily.card.card_id, orientation: daily.card.orientation }];
    R.dailyNotice = `${daily.card.date} · 한국 시간 자정 기준. ` + (daily.persistent ? "같은 브라우저에서는 오늘의 카드가 유지돼요." : "저장소를 사용할 수 없어 이 화면을 닫기 전까지만 카드가 유지돼요.");
    if (reveal === true) return requestReading();
    render(h("section", { class: "page daily-intro" },
      h("div", { class: "eyebrow" }, "하루, 하나의 관점"), h("h1", {}, "오늘의 연애 타로"),
      h("p", { class: "lead" }, "고민을 적지 않아도 괜찮아요. 카드 한 장과 함께 오늘의 관계를 돌아봐요."),
      notice("info", R.dailyNotice),
      h("div", { class: "daily-back", "aria-hidden": "true" }, cardBack()),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => requestReading() }, daily.reused ? "오늘의 카드 다시 보기" : "오늘의 카드 펼치기"),
        h("button", { class: "btn", onclick: () => ctx.showHome() }, "홈으로")),
      h("p", { class: "muted" }, "AI 호출 없이 준비된 카드 메시지를 보여 드려요. 날짜와 카드 ID·방향만 이 브라우저에 저장해요.")));
  } catch {
    if (token !== epoch) return;
    render(h("section", { class: "page" }, h("h1", {}, "오늘의 카드를 불러오지 못했어요"),
      h("button", { class: "btn", onclick: openDaily }, "다시 시도")));
  }
}
