// 한 축에서 두 방향 점수 차이가 1 이하일 때 보여 줄 안내 문구를 만든다.
// tt-1.0.0(축당 5문항)과 tt-2.0.0(축당 7문항) 모두 같은 규칙을 쓴다.
const isCount = (n) => Number.isInteger(n) && n >= 0;

// 왼쪽 라벨 마지막 글자가 받침 있는 한글이면 "과", 없으면 "와", 한글이 아니면 "과(와)".
function particle(label) {
  const code = label.charCodeAt(label.length - 1);
  if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 !== 0 ? "과" : "와";
  return "과(와)";
}


export function marginNote(left, right, leftLabel, rightLabel) {
  if (!isCount(left) || !isCount(right)) return null;
  if (Math.abs(left - right) > 1) return null;
  const base = "두 방향이 거의 비슷해요. 상황에 따라 양쪽 성향이 모두 나타날 수 있어요.";
  if (typeof leftLabel === "string" && leftLabel && typeof rightLabel === "string" && rightLabel) {
    return `${leftLabel}${particle(leftLabel)} ${rightLabel} 성향이 거의 비슷해요. 상황에 따라 양쪽 성향이 모두 나타날 수 있어요.`;
  }
  return base;
}
