import { shareControls } from "/js/share.js";
// 내 프로필 관리: 선택 분포, 활동 선호(0~3개), 선택형 심화 관계 프로필.
import { h, render, notice, characterHero, axisBars } from "/js/dom.js";
import * as data from "/js/data.js";
import { PER_AXIS } from "/js/profile_store.js";

let ctx = null;
export function setupProfile(c) { ctx = c; }

function profileError() {
  render(h("section", { class: "page" }, h("h2", {}, "프로필을 불러오지 못했어요"),
    notice("error", "저장된 프로필을 읽을 수 없어요. (프로필 저장 문제)"),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => ctx.startTest("first") }, "성향 테스트 다시 하기"))));
}

function load() {
  try {
    const p = ctx.store.load();
    if (!p) { ctx.showIntro("먼저 성향 테스트로 프로필을 만들어 주세요."); return null; }
    return p;
  } catch (e) { profileError(); return null; }
}

export async function showProfile(message, errorText, draftPrefs) {
  if (typeof message !== "string") message = null;
  const profile = load();
  if (!profile) return;
  let character, acts, deep;
  try { [character, acts, deep] = await Promise.all([data.characterFor(profile), data.activityOptions(), data.deepQuestions()]); }
  catch (e) { render(h("section", { class: "page" }, h("h2", {}, "정보를 불러오지 못했어요"), notice("error", "서버가 켜져 있는지 확인해 주세요."))); return; }
  const perAxis = PER_AXIS[profile.test_version];
  const selected = new Set(Array.isArray(draftPrefs) ? draftPrefs : profile.activity_preferences || []);
  const counter = h("span", { class: "muted", role: "status" }, `${selected.size} / ${acts.max_selections}개`);
  const prefMsg = h("div", {});
  const boxes = acts.options.map((o) => {
    const box = h("input", { type: "checkbox", id: "pref_" + o.id, checked: selected.has(o.id) });
    box.addEventListener("change", () => {
      if (box.checked && selected.size >= acts.max_selections) {
        box.checked = false;
        prefMsg.replaceChildren(notice("error", `활동 선호는 최대 ${acts.max_selections}개까지 고를 수 있어요.`));
        return;
      }
      box.checked ? selected.add(o.id) : selected.delete(o.id);
      counter.textContent = `${selected.size} / ${acts.max_selections}개`;
      prefMsg.replaceChildren();
    });
    return h("label", { class: "choice", for: "pref_" + o.id }, box, o.name_ko);
  });
  const savePrefs = () => {
    const prefs = acts.options.map((o) => o.id).filter((id) => selected.has(id));
    try { ctx.store.save({ ...profile, activity_preferences: prefs }); }
    catch (e) { showProfile(null, "활동 선호를 저장하지 못했어요. 이전 선호는 그대로 남아 있어요. (프로필 저장 문제)", prefs); return; }
    ctx.showHome("활동 선호를 저장했어요. 다음 데이트 추천부터 반영돼요.");
  };
  const answers = profile.relationship_profile?.answers || {};
  const deepList = deep.questions.map((q) => {
    const a = q.options.find((o) => o.id === answers[q.id]);
    return h("li", {}, h("div", { class: "muted" }, `${deep.areas[q.area]} · ${q.text_ko}`), h("div", {}, a ? a.text_ko : "아직 답하지 않았어요"));
  });
  render(h("section", { class: "page" },
    message ? notice("ok", message) : null,
    characterHero(character, "내 프로필", h("p", { class: "muted" },
      profile.test_version === "tt-2.0.0" ? "21문항 검사 결과예요." : "이전 15문항 검사 결과예요. 점수는 새 검사 기준으로 바꾸지 않고 그대로 써요.")),
    h("hr", { class: "divider" }),
    shareControls(character),
    h("h2", {}, "선택 분포"),
    axisBars(profile.tendency_scores, perAxis, data.DIR_LABEL),
    h("hr", { class: "divider" }),
    h("h2", { id: "prefs-title" }, "좋아하는 활동"),
    h("p", { class: "muted" }, `데이트 추천 순위에 반영돼요. 최대 ${acts.max_selections}개, 고르지 않아도 괜찮아요.`),
    h("div", { class: "choices two", role: "group", "aria-labelledby": "prefs-title" }, boxes),
    h("div", { class: "row" }, counter, h("button", { class: "btn primary", onclick: savePrefs }, "활동 선호 저장하기")),
    prefMsg,
    errorText ? notice("error", errorText) : null,
    h("hr", { class: "divider" }),
    h("h2", {}, "심화 관계 프로필"),
    h("p", { class: "muted" }, deep.note),
    h("ul", { class: "stack", style: { listStyle: "none", padding: "0" } }, deepList),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => openDeepProfile() }, "작성·수정하기")),
    h("hr", { class: "divider" }),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => ctx.startTest("retake") }, "성향 다시 검사하기"),
      h("button", { class: "btn ghost danger", onclick: () => ctx.resetProfile() }, "프로필 초기화"),
      h("button", { class: "btn ghost", onclick: () => ctx.showHome() }, "홈으로"))));
}

// ---------- 심화 관계 프로필(선택) ----------
export async function openDeepProfile(errorText, draft) {
  if (typeof errorText !== "string") errorText = null;
  const profile = load();
  if (!profile) return;
  const deep = await data.deepQuestions();
  const current = draft || profile.relationship_profile?.answers || {};
  const form = h("form", { class: "form", novalidate: "novalidate" },
    deep.questions.map((q) => h("fieldset", { class: "field", style: { border: "0", padding: "0", margin: "0" } },
      h("legend", { class: "field-label" }, `${deep.areas[q.area]} · ${q.text_ko}`),
      h("div", { class: "choices" },
        q.options.map((o) => h("label", { class: "choice" },
          h("input", { type: "radio", name: q.id, value: o.id, checked: current[q.id] === o.id }), o.text_ko)),
        h("label", { class: "choice" }, h("input", { type: "radio", name: q.id, value: "", checked: !current[q.id] }), "답하지 않기")))),
    errorText ? notice("error", errorText) : null,
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "저장하기"),
      h("button", { class: "btn ghost", type: "button", onclick: () => ctx.showHome() }, "나중에 하기")));
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const answers = {};
    for (const q of deep.questions) {
      const v = form.querySelector(`input[name="${q.id}"]:checked`)?.value;
      if (v) answers[q.id] = v;
    }
    const next = { ...profile };
    if (Object.keys(answers).length) next.relationship_profile = { version: deep.version, answers };
    else delete next.relationship_profile;
    try { ctx.store.save(next); }
    catch (e) { openDeepProfile("저장하지 못했어요. 이전 답은 그대로 남아 있어요. (프로필 저장 문제)", answers); return; }
    ctx.showHome(Object.keys(answers).length ? "심화 관계 프로필을 저장했어요. 다음 상담부터 반영돼요." : "심화 관계 프로필을 비웠어요.");
  });
  render(h("section", { class: "page" },
    h("div", { class: "eyebrow" }, "선택 사항"),
    h("h1", {}, deep.title),
    h("p", { class: "muted" }, deep.note),
    form));
}