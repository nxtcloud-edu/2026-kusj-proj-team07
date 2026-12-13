import { h } from "/js/dom.js";

// 브라우저가 기기 내 한국어 음성이라고 명시한 경우에만, 사용자가 누른 뒤 재생한다.
export function narration() {
  const synth = window.speechSynthesis;
  const status = h("span", {class:"hint", role:"status"});
  const voices = h("select", {"aria-label":"기기 내 한국어 음성"});
  const rate = h("select", {"aria-label":"음성 속도"},
    [0.8,1,1.2].map(n=>h("option",{value:n,selected:n===1},n+"배")));
  const start = h("button",{class:"btn",onclick:play},"▶ 해설 듣기");
  const pause = h("button",{class:"btn",disabled:true,onclick:()=>{
    if (!current) return;
    if (paused) synth.resume(); else synth.pause();
    paused = !paused;
    pause.textContent = paused ? "계속 듣기" : "일시정지";
  }},"일시정지");
  const end = h("button",{class:"btn",onclick:stop,disabled:true},"정지");
  const controls = h("div",{class:"row"},voices,rate,start,pause,end);
  const node = h("div",{class:"reader-audio"},controls,status);
  let current, paused=false, caption="";
  function local() {
    try {
      if (!window.SpeechSynthesisUtterance) return [];
      return synth.getVoices().filter(v=>v.localService===true && /^ko(-|_|$)/i.test(v.lang));
    } catch { return []; }
  }
  function refresh() {
    const list=local(), prior=voices.value;
    voices.replaceChildren(...list.map(v=>h("option",{value:v.voiceURI,selected:v.voiceURI===prior},v.name)));
    controls.hidden=!list.length;
    if (!list.length) stop();
    status.textContent=list.length?"기기 내 음성 · 현재 해설만 읽어요.":"기기 내 한국어 음성이 확인되지 않아 글로 안내해요.";
  }
  function stop() {
    const old=current;
    current=null;
    if (old) { synth.cancel(); if (paused) synth.resume(); }
    paused=false;
    pause.textContent="일시정지";
    pause.disabled=end.disabled=true;
  }
  function play() {
    stop();
    const voice=local().find(v=>v.voiceURI===voices.value);
    if (!voice || !caption) { refresh(); return; }
    const fail=()=>{ stop(); status.textContent="음성을 재생할 수 없어 글로 안내해요."; };
    try {
      const line=new SpeechSynthesisUtterance(caption);
      line.voice=voice;
      line.lang=voice.lang;
      line.rate=Number(rate.value);
      line.onend=()=>{ if (current===line) stop(); };
      line.onerror=()=>{ if (current===line) fail(); };
      current=line;
      pause.disabled=end.disabled=false;
      start.textContent="다시 듣기";
      synth.speak(line);
    } catch { fail(); }
  }
  refresh();
  synth?.addEventListener?.("voiceschanged",refresh);
  window.addEventListener("pagehide",stop);
  const library=document.getElementById("library");
  library?.addEventListener("click",stop);
  return {node,stop,set(text){ stop(); caption=text; start.textContent="▶ 해설 듣기"; },
    dispose(){ stop(); library?.removeEventListener("click",stop); synth?.removeEventListener?.("voiceschanged",refresh); window.removeEventListener("pagehide",stop); }};
}
