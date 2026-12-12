import { ProfileStore, ProfileStoreError, PROFILE_KEY, profileProblems } from "/js/profile_store.js";

export const SAMPLE = {
  type_code: "DTN", character_id: "character:sun",
  tendency_scores: { E: { D: 4, G: 1 }, R: { T: 3, I: 2 }, X: { N: 4, C: 1 } },
  test_version: "tt-1.0.0", activity_preferences: [],
};
const OTHER = {
  type_code: "GIC", character_id: "character:hermit",
  tendency_scores: { E: { D: 1, G: 4 }, R: { T: 2, I: 3 }, X: { N: 0, C: 5 } },
  test_version: "tt-1.0.0", activity_preferences: ["cafe", "walk"],
};

class FakeStorage {
  constructor() { this.data = new Map(); this.failSet = false; this.failGet = false; this.corruptReadback = false; this.failRemove = false; }
  getItem(k) {
    if (this.failGet) throw new Error("get blocked");
    const v = this.data.has(k) ? this.data.get(k) : null;
    return this.corruptReadback && v !== null ? v + " " : v;
  }
  setItem(k, v) { if (this.failSet) throw new Error("quota"); this.data.set(k, String(v)); }
  removeItem(k) { if (this.failRemove) throw new Error("blocked"); this.data.delete(k); }
}

export function runProfileStoreChecks() {
  const failures = [];
  const check = (name, fn) => { try { fn(); } catch (e) { failures.push(name + ": " + (e && e.message ? e.message : e)); } };
  const assert = (c, m) => { if (!c) throw new Error(m || "assertion failed"); };
  const throwsStore = (fn, kind) => {
    try { fn(); } catch (e) { assert(e instanceof ProfileStoreError, "ProfileStoreError가 아님: " + e); assert(e.code === "PROFILE_ACCESS_ERROR"); if (kind) assert(e.kind === kind, "kind=" + e.kind); return; }
    throw new Error("예외가 발생하지 않음");
  };

  check("저장 후 읽으면 같은 프로필", () => {
    const s = new ProfileStore(new FakeStorage());
    assert(s.load() === null, "처음에는 null");
    s.save(SAMPLE);
    assert(JSON.stringify(s.load()) === JSON.stringify(SAMPLE));
  });
  check("연이어 저장하면 마지막 하나만 남음", () => {
    const st = new FakeStorage(); const s = new ProfileStore(st);
    s.save(SAMPLE); s.save(OTHER);
    assert(st.data.size === 1 && st.data.has(PROFILE_KEY));
    assert(s.load().type_code === "GIC");
  });
  check("활동 선호가 비어 있어도 유효", () => { assert(profileProblems(SAMPLE).length === 0); });
  check("서버와 같은 버전 및 알 수 없는 필드 검증", () => {
    for (const mutate of [
      p => { p.test_version = "tt-9.9.9"; },
      p => { p.test_version = "broken"; },
      p => { p.extra = 1; },
      p => { p.tendency_scores.extra = {}; },
      p => { p.tendency_scores.E.extra = 1; },
      p => { p.tendency_scores.E = { D: 3.5, G: 1.5 }; },
    ]) {
      const p = structuredClone(SAMPLE); mutate(p);
      assert(profileProblems(p).length > 0);
    }
  });
  check("localStorage 속성 접근 차단도 처리", () => {
    const s = new ProfileStore(() => { throw new Error("SecurityError"); });
    throwsStore(() => s.load(), "load");
    throwsStore(() => s.save(SAMPLE), "save");
  });
  check("활동 선호 4개와 허용되지 않은 값은 거부", () => {
    assert(profileProblems({ ...SAMPLE, activity_preferences: ["cafe", "walk", "food", "home"] }).length > 0);
    assert(profileProblems({ ...SAMPLE, activity_preferences: ["skydiving"] }).length > 0);
  });
  check("점수와 유형 코드가 어긋난 프로필은 저장 거부", () => {
    const s = new ProfileStore(new FakeStorage());
    throwsStore(() => s.save({ ...SAMPLE, type_code: "GTN", character_id: "character:lovers" }), "invalid");
  });
  check("쓰기 실패 시 이전 프로필 유지", () => {
    const st = new FakeStorage(); const s = new ProfileStore(st);
    s.save(SAMPLE); st.failSet = true;
    throwsStore(() => s.save(OTHER), "save");
    st.failSet = false;
    assert(s.load().type_code === "DTN");
  });
  check("읽기 확인(read-back) 불일치 시 이전 값 복원", () => {
    const st = new FakeStorage(); const s = new ProfileStore(st);
    s.save(SAMPLE); st.corruptReadback = true;
    throwsStore(() => s.save(OTHER), "save");
    st.corruptReadback = false;
    assert(s.load().type_code === "DTN");
  });
  check("제한 시간 초과 저장은 실패하고 저장소가 비어 있음", () => {
    const st = new FakeStorage(); let t = 0;
    const s = new ProfileStore(st, { now: () => (t += 3000) });
    throwsStore(() => s.save(SAMPLE), "save");
    assert(new ProfileStore(st).load() === null);
  });
  check("깨진 JSON은 불러오기 오류", () => {
    const st = new FakeStorage(); st.data.set(PROFILE_KEY, "{not json");
    throwsStore(() => new ProfileStore(st).load(), "load");
  });
  check("올바르지 않은 프로필 내용은 불러오기 오류", () => {
    const st = new FakeStorage(); st.data.set(PROFILE_KEY, JSON.stringify({ ...SAMPLE, character_id: "character:fool" }));
    throwsStore(() => new ProfileStore(st).load(), "load");
  });
  check("저장소 접근이 막히면 불러오기 오류", () => {
    const st = new FakeStorage(); st.failGet = true;
    throwsStore(() => new ProfileStore(st).load(), "load");
  });
  check("초기화 성공", () => {
    const st = new FakeStorage(); const s = new ProfileStore(st);
    s.save(SAMPLE); s.clear();
    assert(s.load() === null);
  });
  check("초기화 실패 시 오류이며 프로필 유지", () => {
    const st = new FakeStorage(); const s = new ProfileStore(st);
    s.save(SAMPLE); st.failRemove = true;
    throwsStore(() => s.clear(), "clear");
    st.failRemove = false;
    assert(s.load().type_code === "DTN");
  });
  return failures;
}
