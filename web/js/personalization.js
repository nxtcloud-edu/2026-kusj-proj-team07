// 개인화 토글 해석. personalization_enabled 필드가 없으면 켜짐으로 본다(하위 호환).
export function personalizationEnabled(profile) {
  if (!profile || typeof profile !== "object") return false;
  return profile.personalization_enabled !== false;
}

// 요청에 쓸 프로필을 결정한다.
// undefined(읽기 실패)와 null(프로필 없음)은 그대로 통과시키고,
// 토글이 꺼진 실제 프로필만 null(게스트 경로)로 바꾼다.
export function profileForRequest(profile) {
  if (profile === undefined || profile === null) return profile;
  return personalizationEnabled(profile) ? profile : null;
}
