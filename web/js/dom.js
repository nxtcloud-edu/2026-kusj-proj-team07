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

export function characterCard(character, labelText, compact = false) {
  return h("div", { class: "tarot-card" + (compact ? " compact" : "") },
    h("div", { class: "symbol" }, SYMBOLS[character.id] || "✦"),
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