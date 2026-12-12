// 서버의 고정 데이터를 한 번만 받아 메모리에 둔다(사용자 고민이나 결과는 담지 않는다).
import { api } from "/js/dom.js";

const cache = new Map();

async function load(key, path) {
  if (cache.has(key)) return cache.get(key);
  const r = await api(path);
  if (!r.ok || !r.body) throw new Error(`${key} 불러오기 실패`);
  cache.set(key, r.body);
  return r.body;
}

export const questions = () => load("questions", "/api/tendency/questions");
export const characters = () => load("characters", "/api/characters");
export const deepQuestions = () => load("deep", "/api/profile/deep-questions");
export const activityOptions = () => load("activities", "/api/profile/options");
export const serviceOptions = () => load("options", "/api/service/options");
export const spreads = () => load("spreads", "/api/spreads");
export const cardList = () => load("cards", "/api/cards");

export async function characterFor(profile) {
  const body = await characters();
  return body.characters.find((c) => c.id === profile.character_id) || null;
}

export async function aiStatus() {
  try {
    const r = await api("/api/service/status");
    return r.ok ? r.body : null;
  } catch (e) { return null; }
}

export const DIR_LABEL = { D: "적극적으로 표현", G: "신중하게 표현", T: "함께하는 시간", I: "각자의 시간", N: "새로운 경험", C: "익숙한 편안함" };
export const AXIS_NAME = { E: "감정 표현", R: "거리와 자율성", X: "경험 선호" };
export const readingTopics = () => load("readingTopics", "/api/reading/topics");
