// 브라우저 localStorage에 사용자 프로필을 저장하고 복원한다.
// 저장소는 주입받는다(테스트에서 가짜 저장소를 쓴다). 서버는 프로필을 저장하지 않는다.

export const PROFILE_KEY = "tarot.profile.v1";
export const MAX_SAVE_RETRIES = 3;
export const SAVE_TIMEOUT_MS = 2000;

const AXES = { E: ["D", "G"], R: ["T", "I"], X: ["N", "C"] };
const AXIS_ORDER = ["E", "R", "X"];
const CHARACTER_BY_CODE = {
  DTN: "sun", DTC: "empress", DIN: "magician", DIC: "star",
  GTN: "lovers", GTC: "high_priestess", GIN: "fool", GIC: "hermit",
};
const ACTIVITY_IDS = ["cafe", "walk", "culture", "food", "activity", "home", "travel"];
// 질문지 버전별 축당 문항 수. 기존 15문항 프로필도 그대로 지원하고 점수를 환산하지 않는다.
export const PER_AXIS = { "tt-1.0.0": 5, "tt-2.0.0": 7 };
export const CURRENT_TEST_VERSION = "tt-2.0.0";

export class ProfileStoreError extends Error {
  constructor(message, kind) {
    super(message);
    this.name = "ProfileStoreError";
    this.code = "PROFILE_ACCESS_ERROR"; // AI 호출 오류와 구분되는 오류 범주
    this.kind = kind; // save | load | clear | invalid
  }
}

const isInt = (v) => Number.isInteger(v);
const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const sameKeys = (value, keys) => isObject(value) && Object.keys(value).length === keys.length && keys.every((k) => Object.hasOwn(value, k));

// 서버(service/profile.py)와 같은 일관성 규칙. 위반 사유 목록을 돌려준다.
export function profileProblems(p) {
  if (p === null || typeof p !== "object" || Array.isArray(p)) return ["not_an_object"];
  const problems = [];
  for (const k of ["type_code", "character_id", "tendency_scores", "test_version"]) {
    if (!(k in p)) problems.push("missing:" + k);
  }
  if (problems.length) return problems;
  if (Object.keys(p).some((k) => !["type_code", "character_id", "tendency_scores", "test_version", "activity_preferences", "relationship_profile", "personalization_enabled"].includes(k))) problems.push("unknown_fields");
  if (p.personalization_enabled !== undefined && typeof p.personalization_enabled !== "boolean") problems.push("personalization_enabled_type");
  const perAxis = PER_AXIS[p.test_version];
  if (!perAxis) return ["unsupported_test_version"];
  const code = p.type_code;
  const codeOk = typeof code === "string" && code.length === 3 &&
    AXIS_ORDER.every((a, i) => AXES[a].includes(code[i]));
  if (!codeOk) return ["type_code_format"];
  if (p.character_id !== "character:" + CHARACTER_BY_CODE[code]) problems.push("character_mismatch");
  const s = p.tendency_scores;
  if (!sameKeys(s, AXIS_ORDER)) {
    problems.push("scores_axes");
  } else {
    AXIS_ORDER.forEach((axis, i) => {
      const [first, second] = AXES[axis];
      const a = s[axis];
      if (!sameKeys(a, [first, second]) || !isInt(a[first]) || !isInt(a[second])) { problems.push("scores_" + axis); return; }
      if (a[first] < 0 || a[second] < 0 || a[first] + a[second] !== perAxis) { problems.push("scores_" + axis + "_sum"); return; }
      const winner = a[first] >= Math.floor(perAxis / 2) + 1 ? first : second;
      if (code[i] !== winner) problems.push("scores_" + axis + "_code_mismatch");
    });
  }
  const prefs = p.activity_preferences === undefined ? [] : p.activity_preferences;
  if (!Array.isArray(prefs) || prefs.length > 3 || new Set(prefs).size !== prefs.length ||
      !prefs.every((x) => ACTIVITY_IDS.includes(x))) {
    problems.push("activity_preferences");
  }
  const rp = p.relationship_profile;
  if (rp !== undefined && rp !== null && (!isObject(rp) || rp.version !== "rp-1.0.0" || !isObject(rp.answers) ||
      !Object.values(rp.answers).every((v) => typeof v === "string"))) problems.push("relationship_profile");
  return problems;
}

export class ProfileStore {
  constructor(storage, { now = () => Date.now(), timeoutMs = SAVE_TIMEOUT_MS, key = PROFILE_KEY } = {}) {
    this.storageSource = storage;
    this.now = now;
    this.timeoutMs = timeoutMs;
    this.key = key;
  }

  // localStorage 속성 접근 자체가 차단되어도 load/save의 오류 처리 안에서 감지한다.
  get storage() {
    return typeof this.storageSource === "function" ? this.storageSource() : this.storageSource;
  }

  // 저장된 프로필이 없으면 null. 읽을 수 없거나 내용이 올바르지 않으면 ProfileStoreError.
  load() {
    let raw;
    try {
      raw = this.storage.getItem(this.key);
    } catch (e) {
      throw new ProfileStoreError("프로필을 불러오지 못했어요.", "load");
    }
    if (raw === null || raw === undefined) return null;
    let profile;
    try {
      profile = JSON.parse(raw);
    } catch (e) {
      throw new ProfileStoreError("저장된 프로필을 읽을 수 없어요.", "load");
    }
    if (profileProblems(profile).length) {
      throw new ProfileStoreError("저장된 프로필이 올바르지 않아요.", "load");
    }
    if (profile.activity_preferences === undefined) profile.activity_preferences = [];
    return profile;
  }

  // 쓴 뒤 다시 읽어 일치를 확인한다. 실패하거나 제한 시간을 넘기면 이전 값으로 되돌리고 오류를 낸다.
  save(profile) {
    if (profileProblems(profile).length) {
      throw new ProfileStoreError("저장할 프로필이 올바르지 않아요.", "invalid");
    }
    const normalized = { ...profile, activity_preferences: profile.activity_preferences ?? [] };
    const text = JSON.stringify(normalized);
    let previous = null;
    try {
      previous = this.storage.getItem(this.key);
    } catch (e) {
      throw new ProfileStoreError("프로필을 저장하지 못했어요.", "save");
    }
    const started = this.now();
    try {
      this.storage.setItem(this.key, text);
      if (this.storage.getItem(this.key) !== text) throw new Error("readback mismatch");
      if (this.now() - started > this.timeoutMs) throw new Error("timeout");
    } catch (e) {
      this._restore(previous);
      throw new ProfileStoreError("프로필을 저장하지 못했어요.", "save");
    }
    return normalized;
  }

  clear() {
    try {
      this.storage.removeItem(this.key);
      if (this.storage.getItem(this.key) !== null && this.storage.getItem(this.key) !== undefined) {
        throw new Error("still present");
      }
    } catch (e) {
      throw new ProfileStoreError("프로필을 초기화하지 못했어요.", "clear");
    }
  }

  _restore(previous) {
    try {
      if (previous === null || previous === undefined) this.storage.removeItem(this.key);
      else this.storage.setItem(this.key, previous);
    } catch (e) { /* 복원 실패는 호출자에게 저장 오류로 이미 전달된다 */ }
  }
}
