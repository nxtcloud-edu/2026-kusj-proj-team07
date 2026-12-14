// 같은 화면에 있는 동안만 대화 유지. 토큰과 고민은 저장소·URL에 기록하지 않는다.
import { h, notice, postJson, sourceBadge, cardBack, cardImage } from "/js/dom.js";
import { pictureLink } from "/js/atlas.js";
import { sendDialogue } from "/js/dialogue.js";
import { cardList } from "/js/data.js";

export function conversationPanel(body, { isActive, shuffle, reader, prior }) {
  if (!body.conversation_token || body.daily) return null;
  let token = body.conversation_token, turns = 8, cardsLeft = 2, busy = false, selected = null, deck = null;
  const used = new Set(body.cards.map(c => c.card_id));
  const log = h("div", { class: "stack", "aria-live": "polite", "aria-label": "이어가는 대화" });
  const room = !!prior?.length && !!reader && body.kind==="love";
  const mine = message => h("section",{class:"course thread-mine"},h("p",{},message));
  if (room) {
    const intro = h("details",{class:"log-intro",open:true},h("summary",{},"카드 선택 전 이야기"));
    for (const turn of prior) {
      intro.append(mine(turn.user),h("p",{},turn.source==="gemini"?"":turn.source==="rules"?"경계 안내 · ":"기본 안내 · ",turn.assistant.reply));
    }
    const first=body.reading.cards[0];
    log.append(intro,h("section",{class:"course initial-chat"},
      h("h3",{},body.ai_source==="gemini"?"✦ AI 타로 리더":"✦ 기본 해설"),
      h("p",{},body.reading.summary),
      body.listening?null:pictureLink(body.cards[0],first,reader),
      body.listening?null:h("p",{},first.interpretation)));
  }
  function latest() { log.scrollTop=log.scrollHeight; }
  const errors = h("div", {});
  const count = h("p", { class: "hint" }, "추가 대화 8회 · 추가 카드 최대 2장");
  const text = h("textarea", { id: "followup-message", rows: "3", maxlength: "500", placeholder: "앞선 답에서 더 궁금한 점이나 실제로 해 본 결과를 알려 주세요." });
  const mode = h("select", { id: "followup-mode" },
    h("option", { value: "question" }, "추가로 질문하기"),
    h("option", { value: "update" }, "실제로 해 본 결과 알려주기"),
    h("option", { value: "card" }, "새 관점으로 카드 한 장 더 보기"));
  const boundary = h("select", { id: "followup-boundary" },
    h("option", { value: "" }, "앞서 알려 준 상황 유지"),
    h("option", { value: "no_contact" }, "상대가 연락하지 말아 달라고 했어요"));
  const cardSlot = h("div", { class:"extra-slot" });
  const send = h("button", { class: "btn primary", type: "submit" }, "이어서 이야기하기");
  const threaded = body.kind==="love" && !!reader;
  const controls = h("fieldset", { style: { border: "0", padding: "0", minWidth: "0" } },
    h("label", { class: "field", for: "followup-mode" }, "어떻게 이어갈까요?", mode),
    h("label", { class: "field", for: "followup-message" }, "이어갈 이야기 (1~500자)", text),
    h("label", { class: "field", for: "followup-boundary" }, "연락 경계에 새로 알려 줄 내용", boundary),
    cardSlot, send);
  if (threaded) {
    const options=h("details",{class:"conversation-options"},
      h("summary",{},"추가 카드 · 상황 변화 · 연락 경계"),mode.parentElement,boundary.parentElement);
    controls.prepend(options);
    const label=text.parentElement;
    label.firstChild.textContent="";
    text.setAttribute("aria-label","이어갈 이야기 (1~500자)");
    text.placeholder="이 카드나 지금 상황에 대해 더 이야기해 주세요.";
    text.rows=2;
    controls.className="thread-compose";
    label.classList.add("thread-message");
  }
  if (room) {
    send.setAttribute("aria-label","이어서 이야기하기");
    send.title="전송 · Enter (줄바꿈 Shift+Enter)";
    text.addEventListener("keydown",e=>{
      if(e.key==="Enter" && !e.shiftKey && !e.isComposing && e.keyCode!==229) {
        e.preventDefault();
        if(!busy) form.requestSubmit();
      }
    });
  }
  const form = h("form", { class: "form", novalidate: "novalidate" }, controls);
  const inside = h("div", { class: "stack conversation-inside", hidden: true },
    notice("info", "처음 고민과 카드, 이전 답변을 함께 참고해요. AI 모드에서는 이 대화도 Gemini로 전송돼요. 대화는 저장하지 않으며 새로고침·화면 이동 시 사라져요. 2시간 또는 추가 대화 8회까지 이어갈 수 있어요."),
    h("p", { class: "hint" }, "추가 카드는 다른 질문을 살펴볼 때만 선택하세요. 같은 질문에 원하는 답이 나올 때까지 뽑을 필요는 없어요."),
    log, count, errors, form);
  const opener = h("button", { class: "btn primary conversation-open", type: "button", onclick: () => {
    inside.hidden = false; opener.hidden = true; text.focus();
  } }, "이 이야기 이어가기");

  if (threaded) {
    const info=inside.firstElementChild, hint=info.nextElementSibling;
    inside.append(h("details",{class:"session-info"},h("summary",{},"상담과 개인정보 안내"),info,hint));
  }
  async function chooseCard() {
    cardSlot.replaceChildren();
    if (mode.value !== "card") return;
    if (!cardsLeft) { cardSlot.append(notice("info", "추가 카드 두 장을 모두 봤어요. 기존 카드로 질문을 이어갈 수 있어요.")); return; }
    if (selected) { showSelected(); return; }
    try {
      if (!deck) deck = shuffle((await cardList()).cards.filter(c => !used.has(c.card_id)));
      if (!isActive() || mode.value !== "card" || busy) return;
      const track = h("div", { class: "track", "aria-label": "추가 카드 선택" });
      deck.forEach((c, i) => track.append(h("button", { class: "pick", type: "button", "aria-label": `추가 카드 ${i + 1}`, onclick: () => {
        if (busy || selected) return;
        const n = crypto.getRandomValues(new Uint32Array(1))[0];
        selected = { ...c, position: 1, orientation: n % 2 ? "upright" : "reversed" };
        showSelected();
      } }, cardBack())));
      const buttons = [...track.querySelectorAll("button")];
      buttons.forEach((button, i) => {
        button.tabIndex = i === 0 ? 0 : -1;
        button.addEventListener("keydown", ev => {
          const offset = { ArrowRight: 1, ArrowLeft: -1, Home: -i, End: buttons.length - 1 - i }[ev.key];
          if (offset === undefined) return;
          ev.preventDefault();
          const next = buttons[(i + offset + buttons.length) % buttons.length];
          buttons.forEach(b => b.tabIndex = -1); next.tabIndex = 0; next.focus();
          next.scrollIntoView({ block: "nearest", inline: "center" });
        });
      });
      cardSlot.replaceChildren(h("p", {}, "기존 카드와 겹치지 않는 카드 한 장을 골라 주세요."), track);
    } catch { if (isActive()) cardSlot.replaceChildren(notice("error", "카드를 불러오지 못했어요. 대화 방식을 다시 선택해 재시도할 수 있어요.")); }
  }
  function showSelected() {
    cardSlot.replaceChildren(h("div", { class: "reading-card" },
      cardImage(selected.image_url, selected.name_ko, selected.orientation === "reversed"),
      h("p", {}, `${selected.name_ko} · ${selected.orientation === "reversed" ? "역방향" : "정방향"}`)));
  }
  mode.addEventListener("change", chooseCard);
  form.addEventListener("submit", async ev => {
    ev.preventDefault();
    if (busy || !token || !isActive()) return;
    const message = text.value.trim(), chosenMode = mode.value;
    if (!message || message.length > 500) { errors.replaceChildren(notice("error", "이어갈 이야기를 1~500자로 적어 주세요.")); return; }
    if (body.date) {
      const places = [body.date.anchor, ...(body.date.anchor_choices || []),
        ...[body.date.course, ...(body.date.replacements || [])].flatMap(c => c.steps.map(s => s.place))];
      if (message.includes("place.map.kakao.com") ||
          places.some(p => p && p.url?.startsWith("https://place.map.kakao.com/") &&
            [p.name, p.address].some(v => v && message.includes(v)))) {
        errors.replaceChildren(notice("error", "검색한 지점명·주소 대신 ‘첫 번째 활동’처럼 일정 순서로 질문해 주세요."));
        return;
      }
    }
    if (chosenMode === "card" && (!selected || !cardsLeft)) { errors.replaceChildren(notice("error", "추가 카드를 선택하거나 대화 방식을 바꿔 주세요.")); return; }
    const payload = { schema_version: "1", conversation_token: token, message, mode: chosenMode };
    const guide = reader?.focus();
    if (guide && chosenMode !== "card") payload.guide = guide;
    if (boundary.value) payload.contact_boundary = boundary.value;
    if (chosenMode === "card") payload.card = { position: 1, card_id: selected.card_id, orientation: selected.orientation };
    const options=controls.querySelector(".conversation-options");
    if (options && chosenMode!=="card") options.open=false;
    const visit = reader?.revision();
    reader?.waiting(true);
    busy = true; controls.disabled = true; send.textContent = "앞선 이야기를 함께 읽고 있어요…";
    errors.replaceChildren();
    const bubble=mine(message);
    const line=h("p",{class:"typing"},"답변을 준비하고 있어요…");
    const partial=h("section",{class:"course streaming"},line);
    log.append(bubble,partial);
    latest();
    let response, generated="";
    try {
      response = threaded ? await sendDialogue("/api/reading/continue",payload,delta=>{
        if (!isActive()) return;
        generated+=delta;
        line.textContent=generated;
        latest();
      }) : await postJson("/api/reading/continue", payload, 45000);
    }
    catch { response = { ok: false }; }
    if (!isActive()) return;
    partial.remove();
    reader?.waiting(false);
    busy = false; controls.disabled = false; send.textContent = "이어서 이야기하기";
    if (!response.ok || !response.body?.success) {
      bubble.remove();
      errors.replaceChildren(notice("error", response.body?.error?.message || "응답을 받지 못했어요. 입력과 카드는 유지했어요. 다시 시도할 수 있어요."));
      return;
    }
    record(response.body,guide,visit);
  });
  function record(next,guide,visit) {
    if (reader && (next.safety || next.ai_source === "rules")) {
      reader.interrupt(next);
      return;
    }
    if (next.safety) {
      log.append(notice("warn", next.safety.message), ...next.safety.resources.map(r => h("p", {}, `${r.name}: ${r.contact} · ${r.note}`)));
      token = null; controls.disabled = true; count.textContent = "타로 대화를 멈추고 안전한 도움을 먼저 확인해 주세요."; return;
    }
    const reply = next.reply;
    const ref=next.focus || (next.ai_source==="gemini"?null:guide);
    log.append(h("section", { class: "course" }, h("h3", {}, room ? (next.ai_source==="gemini"?"✦ AI 타로 리더":"✦ 기본 안내") : "앞선 이야기에 이어서"),
      ref && body.cards[ref.position-1] ? pictureLink(body.cards[ref.position-1],ref,reader) : null,
      room && next.ai_source===body.ai_source ? null : sourceBadge(next),
      next.fallback_used ? notice("warn", next.error.message) : null,
      next.card ? h("p", {}, `추가 카드: ${next.card.name_ko} · ${next.card.orientation_ko}`) : null,
      h("p", {}, reply.answer), reply.card_insight ? h("p", {}, reply.card_insight) : null,
      reply.action ? h("p", {}, "선택할 수 있는 행동: ", reply.action) : null,
      reply.question ? h("p", {}, "더 살펴볼 점: ", reply.question) : null));
    reader?.answer(next,guide);
    if (next.suggest_card && next.remaining_cards && token) {
      log.lastElementChild.append(h("button",{class:"btn",type:"button",onclick:()=>{
        if (busy || !token || !cardsLeft) return;
        mode.value="card";
        controls.querySelector("details").open=true;
        chooseCard();
      }},"추가 카드 직접 고르기"));
    }
    const note=next.next_card_note;
    if (guide && note && note.position===guide.position+1 && body.cards[note.position-1]?.card_id===note.card_id) {
      log.lastElementChild.append(h("button",{class:"btn",type:"button",
        onclick:()=>reader.visit(note.position)},"다음 카드로 이어서 보기"));
    }
    token = next.conversation_token; turns = next.remaining_turns; cardsLeft = next.remaining_cards;
    if (next.card) { used.add(next.card.card_id); selected = null; deck = null; }
    text.value = ""; mode.value = "question"; cardSlot.replaceChildren();
    count.textContent = `추가 대화 ${turns}회 · 추가 카드 ${cardsLeft}장 남음`;
    if (!token) { controls.disabled = true; count.textContent += " · 현재 대화가 끝났어요. 아래에서 새 리딩을 시작할 수 있어요."; }
    if (room) {
      if (next.focus && visit===reader.revision()) reader.highlight(next.focus);
      latest();
      if (token && visit===reader.revision()) text.focus({preventScroll:true});
    } else if (guide) log.lastElementChild.scrollIntoView({block:"center"});
    else if (token) text.focus();
  }
  return h("section", { class: "sheet conversation"+(threaded?" thread":""), "aria-label": "연속 타로 대화" }, h("h2", {}, "한 번의 답으로 끝내지 않아도 괜찮아요"), opener, inside);
}
