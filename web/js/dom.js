// 화면 공통 도구. 사용자 입력과 서버 응답은 모두 textContent로만 넣는다(innerHTML 사용 안 함).

export const SYMBOLS = {
  "character:sun": "☀", "character:empress": "♛", "character:magician": "✦", "character:star": "★",
  "character:lovers": "♥", "character:high_priestess": "☾", "character:fool": "✿", "character:hermit": "❂",
};

const app = () => document.getElementById("app");

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = Boolean(v);
    else if (v !== false && v !== null && v !== undefined) el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function render(...nodes) { app().replaceChildren(...nodes); window.scrollTo(0, 0); }

export function notice(kind, text) {
  return h("div", { class: "notice " + kind, role: kind === "error" ? "alert" : "status" }, text);
}

export function loadingPanel(text) {
  return h("section", { class: "panel center", "aria-busy": "true" },
    h("div", { class: "spinner", "aria-hidden": "true" }), h("p", {}, text));
}

export async function api(path, options = {}, timeoutMs = 10000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(path, { ...options, signal: controller.signal });
    let body = null;
    try { body = await res.json(); } catch (e) { /* 본문 없음 */ }
    return { ok: res.ok, status: res.status, body };
  } finally { clearTimeout(timer); }
}

export function postJson(path, data, timeoutMs) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }, timeoutMs);
}

// 카드 그림. 이미지가 없거나 불러오지 못하면 다른 카드 그림으로 대신하지 않고 안내 문구만 보인다.
export function cardImage(url, alt, reversed = false, extraClass = "") {
  if (!url) return h("div", { class: "img-missing" }, "카드 그림이 없어요");
  const img = h("img", { src: url, alt, class: "card-img " + extraClass + (reversed ? " reversed" : ""), decoding: "async" });
  img.addEventListener("error", () => img.replaceWith(h("div", { class: "img-missing" }, "카드 그림을 불러오지 못했어요")));
  return img;
}

// 카드 뒷면(선택 전). 앞면 정보는 담지 않는다.
export function cardBack() {
  return h("div", { class: "card-back-face", "aria-hidden": "true" },
    h("div", { class: "back-frame" },
      h("span", { class: "back-corner tl" }, "✦"), h("span", { class: "back-corner tr" }, "✦"),
      h("span", { class: "back-corner bl" }, "✦"), h("span", { class: "back-corner br" }, "✦"),
      h("div", { class: "back-emblem" }, h("span", { class: "moon" }, "☾"), h("span", { class: "star" }, "✶"), h("span", { class: "moon r" }, "☽"))));
}

export function characterCard(character, labelText, compact = false) {
  return h("div", { class: "tarot-card" + (compact ? " compact" : "") },
    character.image_url
      ? h("div", { class: "char-art" }, cardImage(character.image_url, `${character.name_ko} 캐릭터를 상징하는 카드 그림`))
      : h("div", { class: "symbol" }, SYMBOLS[character.id] || "✦"),
    h("div", { class: "label" }, labelText),
    h("div", { class: "name" }, character.name_ko),
    character.tagline ? h("div", { class: "tagline" }, character.tagline) : null,
    !compact && character.traits ? h("div", { class: "chips" }, character.traits.map((t) => h("span", { class: "chip" }, t))) : null);
}
export function sourceBadge(result) {
  if (!result || !result.source_label) return null;
  const kind = result.ai_source === "fallback" ? "warn" : "info";
  return h("div", { class: "notice " + kind + " source", role: "status" }, result.source_label);
}