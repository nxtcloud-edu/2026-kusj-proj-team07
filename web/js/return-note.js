import { h } from "/js/dom.js";

const KEY = "tarot.return-note.v1";
const MAX_NOTE = 240;
const MAX_QUESTION = 200;

export function readReturnNote() {
  try {
    const note = JSON.parse(localStorage.getItem(KEY));
    if (!note || typeof note.topic !== "string" || !Array.isArray(note.cards) || note.cards.length !== 3 ||
        typeof note.summary !== "string" || !note.summary.trim() || note.summary.length > MAX_NOTE ||
        typeof note.question !== "string" || !note.question.trim() || note.question.length > MAX_QUESTION ||
        typeof note.noContact !== "boolean" || !note.cards.every((c, i) => c && c.position === i + 1 &&
          /^card:[a-z0-9_]+$/.test(c.card_id) && typeof c.name_ko === "string" &&
          ["upright", "reversed"].includes(c.orientation))) return null;
    return note;
  } catch {
    return null;
  }
}

export function returnCardNames(note) {
  return note.cards.map(c => c.name_ko + " (" + (c.orientation === "reversed" ? "역방향" : "정방향") + ")").join(" · ");
}

export function returnNoteHome(open, refresh) {
  const note = readReturnNote();
  if (!note) return null;
  const status = h("p", { role: "status" });
  return h("section", { class: "return-note", "aria-label": "지난 상담" },
    h("h2", {}, "지난 상담 이어가기"),
    h("p", { class: "muted" }, returnCardNames(note)),
    h("p", {}, note.question), status,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: () => open(note) }, "달라진 이야기 들려주기"),
      h("button", { class: "btn", onclick: () => {
        try {
          localStorage.removeItem(KEY);
          refresh("이 브라우저에서 지난 상담 메모를 지웠어요.");
        } catch {
          status.textContent = "메모를 지우지 못했어요. 브라우저의 저장 설정을 확인해 주세요.";
        }
      } }, "저장한 메모 지우기")));
}

export function returnNoteForm(body, topic, previous, hasContactBoundary) {
  const summary = h("textarea", { required: true, maxlength: MAX_NOTE, rows: 2, value: previous?.summary || "",
    placeholder: "예: 늘 제가 먼저 연락해서 관계에 들이는 노력이 한쪽으로 기우는 것 같았어요." });
  const question = h("input", { type: "text", required: true, maxlength: MAX_QUESTION,
    value: previous?.question || body.reading.reflection_questions?.[0]?.slice(0, MAX_QUESTION) || "" });
  const status = h("p", { role: "status" });
  const form = h("form", { class: "stack", onsubmit: e => {
    e.preventDefault();
    if (!summary.value.trim() || !question.value.trim()) {
      status.textContent = "남길 이야기와 다음에 돌아볼 질문을 적어 주세요.";
      return;
    }
    const note = {
      summary: summary.value.trim(), question: question.value.trim(), topic,
      noContact: hasContactBoundary(),
      cards: body.cards.map(({ position, card_id, name_ko, orientation }) => ({ position, card_id, name_ko, orientation }))
    };
    try {
      localStorage.setItem(KEY, JSON.stringify(note));
      status.textContent = "저장했어요. 홈에서 지난 상담을 이어갈 수 있어요.";
    } catch {
      status.textContent = "이 브라우저에서 메모를 저장할 수 없어요.";
    }
  } },
    h("label", {}, "다음에 기억하고 싶은 상황이나 관점", summary),
    h("label", {}, "다음에 돌아볼 질문", question),
    h("p", { class: "muted" }, "직접 적은 두 문장과 카드만 이 브라우저에 한 건 저장해요. 새로 저장하면 이전 메모가 바뀌어요. 공용 기기에서는 저장하지 않는 편이 좋아요."),
    h("div", { class: "row" }, h("button", { class: "btn", type: "submit" }, "이 브라우저에 저장")),
    status);
  return h("details", { class: "return-note" }, h("summary", {}, "다음에 이어볼 메모 남기기"), form);
}
