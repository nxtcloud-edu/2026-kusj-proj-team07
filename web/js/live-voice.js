import { h } from "/js/dom.js";

// Gemini Live 음성 상담. 한 소켓·한 세션에서 여러 번 묻고 답한다.
// 마이크는 '말하기'를 누른 동안에만 켜고, 답변 음성은 서버 검사를 마친 뒤 한 번에 받아 재생한다.
// 사용자가 다시 말하기를 누르면 재생 중인 답을 즉시 멈추고(끼어들기) 남은 음성은 버린다.
export function liveVoice({enabled, begin, complete, failed, focus}) {
  const status=h("p",{role:"status", class:"hint"});
  const talk=h("button",{type:"button", class:"btn", onclick:start},"마이크로 질문하기");
  const end=h("button",{type:"button", class:"btn primary", onclick:sendEnd, hidden:true},"말하기 완료");
  const cancel=h("button",{type:"button", class:"btn", onclick:()=>stop(true), hidden:true},"음성 상담 끝내기");
  const consent=h("input",{type:"checkbox"});
  const supported=enabled && window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode;
  const node=h("div",{class:"live-turn"},
    supported?h("label",{class:"check"},consent,"음성·현재 카드·성향과 이전 대화를 Gemini로 전송하는 데 동의해요. 음성 상담 한 번(최대 5분)에 1회 차감되며 비용이 발생할 수 있어요."):null,
    supported?h("div",{class:"row"},talk,end,cancel):null,status);
  status.textContent=!enabled?"실시간 음성 대화는 꺼져 있어요. 글로 이야기를 이어갈 수 있어요.":
    !supported?"이 브라우저에서는 마이크 대화를 지원하지 않아요.":"말하기 완료를 누르거나 20초가 지나면 마이크가 꺼져요. 답을 들은 뒤 이어서 말할 수 있어요.";
  let current=null;
  function silence(t) {
    clearTimeout(t.timer);
    t.work?.disconnect();
    t.source?.disconnect();
    t.stream?.getTracks().forEach(track=>track.stop());
    t.stream=t.work=t.source=null;
  }
  // 재생 중인 답을 멈추고 버린다. 늦게 도착한 이전 답도 재생하지 않게 순번을 올린다.
  function stopPlayback() {
    const t=current;
    if (!t) return;
    t.turn=(t.turn||0)+1;
    try { t.player?.stop(); } catch {}
    t.player=null;
  }
  function stop(report=false, replacement) {
    const t=current;
    if (!t) return;
    stopPlayback();
    current=null;
    silence(t);
    if (t.socket?.readyState===1 && !replacement) { try { t.socket.send("close"); } catch {} }
    t.socket?.close();
    t.ctx?.close().catch(()=>{});
    talk.hidden=false;
    talk.textContent="마이크로 질문하기";
    cancel.hidden=end.hidden=true;
    document.removeEventListener("visibilitychange",visibility);
    window.removeEventListener("pagehide",leave);
    if (t.waiting) failed(replacement);
    if (report) status.textContent=t.sent && t.waiting && !replacement ?
      "전송이 중단됐어요. 토큰이 사용됐을 수 있어 새 리딩이 필요할 수 있어요." : "음성 상담을 마쳤어요. 글로 이어갈 수 있어요.";
  }
  function leave(){stop(true);}
  function visibility(){ if (document.hidden) leave(); }
  function sendEnd() {
    const t=current;
    if (!t?.stream || !t.work) return;
    silence(t);
    end.hidden=true;
    status.textContent="마이크를 껐어요. 답변을 기다리고 있어요.";
    if (t.socket.readyState===1) t.socket.send("end");
    else stop(true);
  }
  async function openMic(t) {
    const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
    if (current!==t) {stream.getTracks().forEach(track=>track.stop()); return;}
    t.stream=stream;
    t.source=t.ctx.createMediaStreamSource(stream);
    t.work=new AudioWorkletNode(t.ctx,"arcana-pcm",{numberOfOutputs:0});
    t.work.port.onmessage=({data})=>{
      if(current===t && t.stream && t.socket.readyState===1) t.socket.send(data);
    };
    t.source.connect(t.work);
    end.hidden=false;
    status.textContent="지금 말씀하세요. 최대 20초 동안 Gemini로 전송해요.";
    clearTimeout(t.timer);
    t.timer=setTimeout(sendEnd,19500);
  }
  function play(t, data, turn) {
    if (!data || current!==t || t.turn!==turn) return;
    const pcm=new Int16Array(data);
    const buffer=t.ctx.createBuffer(1,pcm.length,24000);
    const samples=buffer.getChannelData(0);
    for(let i=0;i<pcm.length;i++) samples[i]=pcm[i]/32768;
    const player=t.player=t.ctx.createBufferSource();
    player.buffer=buffer;
    player.connect(t.ctx.destination);
    player.onended=()=>{
      if(current===t && t.player===player){t.player=null; if(t.closing){stop();return;} status.textContent="답변을 들었어요. 이어서 말하거나 음성 상담을 끝낼 수 있어요.";}
    };
    status.textContent="Gemini Live 답변 재생 중 · 이어서 말하기를 누르면 멈추고 바로 말할 수 있어요.";
    player.start();
  }
  function onMessage(t, evt) {
    if(current!==t) return;
    if(evt.data instanceof ArrayBuffer){t.audio=evt.data;return;}
    const packet=JSON.parse(evt.data);
    if(packet.event==="error"){
      stop(false,packet.conversation_token);
      status.textContent="음성을 확인하지 못했어요. 글로 계속할 수 있어요.";
      return;
    }
    if(packet.event==="ready"){ openMic(t).catch(()=>{ if(current===t){stop(true);status.textContent="마이크를 준비하지 못했어요. 권한과 기기 설정을 확인해 주세요.";} }); return; }
    if(packet.event!=="result") throw Error();
    const result=packet.result;
    t.waiting=false;
    silence(t);
    complete(result,t.guide);
    // 화면 강조를 먼저 적용한 뒤 음성을 재생한다(그림과 말의 순서를 맞춘다).
    for (const f of result.focus||[]) focus?.(f);
    const audio=t.audio; t.audio=null;
    const turn=t.turn||0;
    if (!result.conversation_token || result.safety || result.ai_source!=="gemini") {
      play(t,audio,turn);
      if (!audio) stop(); else t.closing=true;
      talk.hidden=true;
      return;
    }
    talk.hidden=false;
    talk.textContent="이어서 말하기";
    play(t,audio,turn);
  }
  async function start() {
    if (!supported) return;
    if (!consent.checked) {status.textContent="외부 전송에 동의한 경우에만 마이크를 켤 수 있어요."; return;}
    if (current?.closing) return;
    if (current) {
      // 같은 세션에서 다음 질문. 재생 중인 답은 멈추고 버린다.
      const t=current;
      if (t.waiting || t.stream) return;
      stopPlayback();
      const payload=begin();
      if (!payload) {status.textContent="연락 경계나 대화 횟수를 확인하고 글로 이어가 주세요.";return;}
      t.guide=payload.guide; t.waiting=true;
      talk.hidden=true;
      status.textContent="다음 질문을 준비하고 있어요.";
      t.socket.send(JSON.stringify({type:"next",guide:payload.guide}));
      return;
    }
    const payload=begin();
    if (!payload) {status.textContent="연락 경계나 대화 횟수를 확인하고 글로 이어가 주세요.";return;}
    const t=current={guide:payload.guide, waiting:true, turn:0};
    talk.hidden=true;
    cancel.hidden=false;
    status.textContent="마이크를 준비하고 있어요. 말하기 안내를 기다려 주세요.";
    document.addEventListener("visibilitychange",visibility);
    window.addEventListener("pagehide",leave);
    try {
      t.ctx=new AudioContext({sampleRate:16000});
      await t.ctx.resume();
      if (current!==t) return;
      await t.ctx.audioWorklet.addModule("/js/pcm-worklet.js");
      if (current!==t || t.ctx.sampleRate!==16000) throw Error();
      t.timer=setTimeout(()=>{if(current===t && t.waiting && !t.stream)stop(true);},12000);
      const ws=t.socket=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/api/reading/live");
      ws.binaryType="arraybuffer";
      ws.onopen=()=>{if(current===t){ws.send(JSON.stringify(payload));t.sent=true;}};
      ws.onclose=()=>{if(current===t){ if(t.player) t.closing=true; else stop(t.waiting); }};
      ws.onmessage=evt=>{ try { onMessage(t,evt); } catch { if(current===t)stop(true); } };
    } catch { if(current===t){stop();status.textContent="마이크를 준비하지 못했어요. 권한과 기기 설정을 확인해 주세요.";} }
  }
  return {node,stop,stopPlayback};
}