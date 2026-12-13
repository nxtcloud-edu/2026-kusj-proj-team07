import { h } from "/js/dom.js";

// 공유 데이터의 허용 목록. 프로필·점수·고민은 받거나 그리지 않는다.
export function publicCharacter(character) {
  return { name: String(character.name_ko || ""), tagline: String(character.tagline || ""), image: String(character.image_url || "") };
}

export async function characterImage(character) {
  const safe = publicCharacter(character);
  const url = new URL(safe.image, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith("/img/cards/")) throw new Error("카드 이미지 경로를 확인해 주세요.");
  const img = new Image();
  img.src = url.href;
  await img.decode();
  const canvas = document.createElement("canvas");
  canvas.width = 720; canvas.height = 1080;
  const c = canvas.getContext("2d");
  c.fillStyle = "#151827"; c.fillRect(0, 0, 720, 1080);
  c.strokeStyle = "#c9aa6c"; c.lineWidth = 2; c.strokeRect(25, 25, 670, 1030);
  c.textAlign = "center"; c.fillStyle = "#dfc998"; c.font = "24px Georgia, serif";
  c.fillText("LOVE ARCANA", 360, 80);
  c.drawImage(img, 210, 125, 300, 518);
  c.fillStyle = "#f2eee5"; c.font = "bold 46px sans-serif";
  c.fillText(safe.name, 360, 728, 620);
  c.font = "30px sans-serif"; c.fillStyle = "#dfc998";
  c.fillText(safe.tagline, 360, 790, 620);
  c.font = "24px sans-serif"; c.fillStyle = "#e3ded5";
  c.fillText("나의 연애 타로 캐릭터를 만나 보세요", 360, 914, 620);
  c.font = "18px sans-serif"; c.fillStyle = "#a8a6af";
  c.fillText("재미와 자기 탐색을 위한 타로", 360, 958);
  c.font = "14px sans-serif";
  c.fillText("Rider–Waite–Smith · Pamela Colman Smith · 1909", 360, 1012);
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("이미지를 만들지 못했어요.")), "image/png"));
}

export function shareControls(character) {
  const status = h("p", { class: "muted", role: "status" });
  const preview = h("div", { class: "share-preview" });
  let objectURL;
  const make = h("button", { class: "btn", type: "button", onclick: async () => {
    make.disabled = true; status.textContent = "공유 이미지를 만들고 있어요…";
    try {
      const blob = await characterImage(character);
      if (!root.isConnected) return;
      if (objectURL) URL.revokeObjectURL(objectURL);
      objectURL = URL.createObjectURL(blob);
      const file = new File([blob], "love-arcana-character.png", { type: "image/png" });
      const share = h("button", { class: "btn", onclick: async () => {
        try { await navigator.share({ files: [file], title: "나의 LOVE ARCANA 캐릭터" }); status.textContent = "공유 창을 닫았어요."; }
        catch (e) { status.textContent = e.name === "AbortError" ? "공유를 취소했어요. 이미지 저장도 가능해요." : "공유하지 못했어요. 이미지 저장을 이용해 주세요."; }
      } }, "이미지 공유");
      let supported = false;
      try { supported = Boolean(navigator.canShare?.({ files: [file] })); } catch {}
      preview.replaceChildren(h("img", { src: objectURL, alt: `${character.name_ko} 캐릭터 공유 이미지`, width: 720, height: 1080 }),
        h("div", { class: "row" }, h("a", { class: "btn primary", href: objectURL, download: "love-arcana-character.png" }, "이미지 저장"), supported ? share : null));
      status.textContent = "캐릭터 이름과 소개만 담았어요. 세부 성향·고민은 포함하지 않아요. 저장이 안 되면 이미지를 길게 눌러 저장해 주세요.";
    } catch { status.textContent = "이미지를 만들지 못했어요. 카드 그림이 정상적으로 보이는지 확인하거나 링크 복사를 이용해 주세요."; }
    finally { make.disabled = false; }
  } }, "캐릭터 공유 이미지 만들기");
  const copy = h("button", { class: "btn ghost", onclick: async () => {
    const url = location.origin + "/"; // 결과·프로필·고민을 URL에 넣지 않는다.
    try { await navigator.clipboard.writeText(url); status.textContent = "서비스 링크를 복사했어요. 로컬 주소는 다른 기기에서 접속할 수 없어요."; }
    catch { status.replaceChildren("아래 서비스 주소를 직접 복사해 주세요: ", h("input", { value: url, readonly: true, "aria-label": "복사할 서비스 주소" })); }
  } }, "서비스 링크 복사");
  const root = h("section", { class: "share-section" }, h("div", { class: "row" }, make, copy), status, preview);
  const observer = new MutationObserver(() => {
    if (!root.isConnected) { if (objectURL) URL.revokeObjectURL(objectURL); observer.disconnect(); }
  });
  observer.observe(document.getElementById("app"), { childList: true });
  return root;
}
