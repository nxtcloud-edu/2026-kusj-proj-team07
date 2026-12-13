import { h } from "/js/dom.js";

// 기기 TTS와 별개인 명시적 1문 1답. 마이크와 소켓은 턴마다 닫는다.
export function liveVoice({enabled, begin, complete, failed}) {
  const status=h("p",{role:"status", class:"hint"});
  const talk=h("button",{type:"button", class:"btn", onclick:start},"마이크로 질문하기");
  const end=h("button",{type:"button", class:"btn primary", onclick:sendEnd, hidden:true},"말하기 완료");
  const cancel=h("button",{type:"button", class:"btn", onclick:()=>stop(true), hidden:true},"중단");
  const consent=h("input",{type:"checkbox"});
  const supported=enabled && window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode;
  const node=h("div",{class:"live-turn"},
    supported?h("label",{class:"check"},consent,"음성·현재 카드·성향과 이전 대화를 Gemini로 전송하는 데 동의해요. 질문당 1회 차감되며 비용이 발생할 수 있어요."):null,
    supported?h("div",{class:"row"},talk,end,cancel):null,status);
  status.textContent=!enabled?"실시간 음성 대화는 꺼져 있어요. 글로 이야기를 이어갈 수 있어요.":
    !supported?"이 브라우저에서는 마이크 대화를 지원하지 않아요.":"말하기 완료를 누르거나 20초가 지나면 마이크가 꺼져요.";
  let current=null;
  function silence(t) {
    clearTimeout(t.timer);
    t.work?.disconnect();
    t.source?.disconnect();
    t.stream?.getTracks().forEach(track=>track.stop());
    t.stream=null;
  }
  function stop(report=false, replacement) {
    const t=current;
    if (!t) return;
    current=null;
    silence(t);
    t.socket?.close();
    t.ctx?.close().catch(()=>{});
    talk.hidden=false;
    cancel.hidden=end.hidden=true;
    document.removeEventListener("visibilitychange",visibility);
    window.removeEventListener("pagehide",leave);
    if (!t.done) failed(replacement);
    if (report) status.textContent=t.sent && !t.done && !replacement ?
      "전송이 중단됐어요. 토큰이 사용됐을 수 있어 새 리딩이 필요할 수 있어요." : "음성을 종료했어요.";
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
  async function start() {
    if (!supported || current) return;
    if (!consent.checked) {status.textContent="외부 전송에 동의한 경우에만 마이크를 켤 수 있어요."; return;}
    const payload=begin();
    if (!payload) {status.textContent="연락 경계나 대화 횟수를 확인하고 글로 이어가 주세요.";return;}
    const t=current={};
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
      const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      if (current!==t) {stream.getTracks().forEach(track=>track.stop()); return;}
      t.stream=stream;
      t.timer=setTimeout(()=>{if(current===t)stop(true);},12000);
      const ws=t.socket=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/api/reading/live");
      ws.binaryType="arraybuffer";
      ws.onopen=()=>{if(current===t){ws.send(JSON.stringify(payload));t.sent=true;}};
      ws.onclose=()=>{if(current===t && !t.done)stop(true);};
      ws.onmessage=evt=>{
        if(current!==t || t.done) return;
        try {
          if(evt.data instanceof ArrayBuffer){t.audio=evt.data;return;}
          const packet=JSON.parse(evt.data);
          if(packet.event==="error"){
            stop(false,packet.conversation_token);
            status.textContent="음성을 확인하지 못했어요. 글로 계속할 수 있어요.";
            return;
          }
          if(packet.event==="ready"){
            t.source=t.ctx.createMediaStreamSource(stream);
            t.work=new AudioWorkletNode(t.ctx,"arcana-pcm",{numberOfOutputs:0});
            t.work.port.onmessage=({data})=>{
              if(current===t && t.stream && ws.readyState===1) ws.send(data);
            };
            t.source.connect(t.work);
            end.hidden=false;
            status.textContent="지금 말씀하세요. 최대 20초 동안 Gemini로 전송해요.";
            clearTimeout(t.timer);
            t.timer=setTimeout(sendEnd,19500);
            return;
          }
          if(packet.event!=="result") throw Error();
          t.done=true;
          silence(t);
          complete(packet.result,payload.guide);
          if(!t.audio || current!==t){stop();return;}
          const pcm=new Int16Array(t.audio);
          const buffer=t.ctx.createBuffer(1,pcm.length,24000);
          const samples=buffer.getChannelData(0);
          for(let i=0;i<pcm.length;i++) samples[i]=pcm[i]/32768;
          const player=t.ctx.createBufferSource();
          player.buffer=buffer;
          player.connect(t.ctx.destination);
          player.onended=()=>{if(current===t){stop();status.textContent="답변을 들었어요. 다시 질문할 수 있어요.";}};
          status.textContent="Gemini Live 답변 재생 중";
          player.start();
        } catch { if(current===t)stop(true); }
      };
    } catch { if(current===t){stop();status.textContent="마이크를 준비하지 못했어요. 권한과 기기 설정을 확인해 주세요.";} }
  }
  return {node,stop};
}
