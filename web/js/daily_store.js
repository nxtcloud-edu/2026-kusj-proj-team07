// 오늘의 카드만 저장한다. 날짜는 항상 한국 표준시(Asia/Seoul).
export const DAILY_KEY = "tarot.daily.v1";
export function koreaDate(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const part = name => parts.find(p => p.type === name).value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

export class DailyStore {
  constructor(storage = () => window.localStorage, now = () => new Date()) { this.storage = storage; this.now = now; this.memory = null; }
  get(cards, draw) {
    const date = koreaDate(this.now());
    const valid = x => x && x.date === date && Object.keys(x).sort().join() === "card_id,date,orientation" &&
      cards.some(c => c.card_id === x.card_id) && ["upright", "reversed"].includes(x.orientation);
    let saved = null, persistent = true;
    try { saved = JSON.parse(this.storage().getItem(DAILY_KEY) || "null"); } catch { persistent = false; }
    if (valid(saved)) { this.memory = saved; return { card: saved, persistent, reused: true }; }
    const reused = valid(this.memory);
    const chosen = reused ? this.memory : draw(cards);
    const card = { date, card_id: chosen.card_id, orientation: chosen.orientation };
    this.memory = card;
    try { this.storage().setItem(DAILY_KEY, JSON.stringify(card)); } catch { persistent = false; }
    return { card, persistent, reused };
  }
}
