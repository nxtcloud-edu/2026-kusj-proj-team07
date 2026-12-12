// 화면 공통 도구. 사용자 입력과 서버·AI 응답은 모두 텍스트 노드로만 넣는다(innerHTML을 쓰지 않는다).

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
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (v !== false && v !== null && v !== undefined) el.setAttribute(k, v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function render(...nodes) {
  app().replaceChildren(...nodes);
  window.scrollTo(0, 0);
  const heading = app().querySelector("h1, h2");
  if (heading) { heading.setAttribute("tabindex", "-1"); heading.focus({ preventScroll: true }); }
}

export function notice(kind, text) {
  return h("div", { class: "notice " + kind, role: kind === "error" ? "alert" : "status" }, text);
}

export function loadingPanel(text) {
  return h("section", { class: "page loading", "aria-busy": "true" }, h("div", { class: "spinner", "aria-hidden": "true" }), h("p", {}, text));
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

export const reduceMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const sleep = (ms) => new Promise((r) => setTimeout(r, reduceMotion() ? 0 : ms));

// 카드 그림. 그림이 없거나 불러오지 못하면 다른 카드로 대신하지 않고 안내만 한다.
export function cardImage(url, alt, reversed = false, extraClass = "", lazy = true) {
  if (!url) return h("div", { class: "img-missing" }, "카드 그림이 없어요");
  const img = h("img", { src: url, alt, class: ("card-img " + extraClass + (reversed ? " reversed" : "")).trim(),
    decoding: "async", loading: lazy ? "lazy" : "eager", width: "360", height: "621" });
  img.addEventListener("error", () => img.replaceWith(h("div", { class: "img-missing" }, "카드 그림을 불러오지 못했어요")));
  return img;
}

// LOVE ARCANA 카드 뒷면. 앞면 정보는 담지 않는다.
export function cardBack() {
  return h("div", { class: "card-back-face", "aria-hidden": "true" },
    h("div", { class: "back-frame" },
      h("span", { class: "back-corner tl" }, "✦"), h("span", { class: "back-corner tr" }, "✦"),
      h("span", { class: "back-corner bl" }, "✦"), h("span", { class: "back-corner br" }, "✦"),
      h("div", { class: "back-emblem" }, h("span", {}, "☾"), h("span", { class: "star" }, "✶"), h("span", {}, "☽"))));
}

function characterArt(character) {
  return character.image_url
    ? h("div", { class: "char-art art" }, cardImage(character.image_url, `${character.name_ko} 카드 그림`, false, "", false))
    : h("div", { class: "symbol" }, SYMBOLS[character.id] || "✦");
}

// 작은 캐릭터 카드(홈, 결과 상단). .tarot-card .name 구조를 유지한다.
export function characterCard(character, labelText) {
  return h("div", { class: "tarot-card" }, characterArt(character),
    h("div", {}, h("div", { class: "label" }, labelText), h("div", { class: "name" }, character.name_ko),
      character.tagline ? h("div", { class: "tagline" }, character.tagline) : null));
}

// 큰 캐릭터 소개(성향 결과, 프로필).
export function characterHero(character, labelText, ...extra) {
  return h("div", { class: "character" }, characterArt(character),
    h("div", { class: "tarot-card hero-text" }, h("div", { class: "eyebrow" }, labelText),
      h("div", { class: "name" }, character.name_ko), character.tagline ? h("div", { class: "tagline" }, character.tagline) : null, extra));
}

export function sourceBadge(result) {
  if (!result || !result.source_label) return null;
  return h("div", { class: "source-label" + (result.ai_source === "fallback" ? " fallback" : ""), role: "status" }, result.source_label);
}

export function axisBars(scores, perAxis, labels) {
  const pairs = { E: ["D", "G"], R: ["T", "I"], X: ["N", "C"] };
  return h("div", { class: "axes" }, ["E", "R", "X"].map((axis) => {
    const [a, b] = pairs[axis];
    const left = scores[axis][a], right = scores[axis][b];
    return h("div", { class: "axis" },
      h("div", { class: "axis-head" },
        h("span", { class: left > right ? "on" : "" }, `${labels[a]} ${left}`),
        h("span", { class: right > left ? "on" : "" }, `${right} ${labels[b]}`)),
      h("div", { class: "axis-bar", role: "img", "aria-label": `${labels[a]} ${left}번, ${labels[b]} ${right}번 (총 ${perAxis}문항)` },
        Array.from({ length: perAxis }, (_, i) => h("span", { class: i < left ? "left" : "right" }))));
  }));
}