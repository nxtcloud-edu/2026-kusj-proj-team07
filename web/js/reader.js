import { h, render, sourceBadge, notice, cardBack, cardImage } from "/js/dom.js";
import { inspect } from "/js/atlas.js";

const button = (text, onclick, primary=false) =>
  h("button",{class:primary?"btn primary":"btn",type:"button",onclick},text);

// 두 화면은 한 개의 대화 폼과 그 안의 순환 토큰을 공유한다.
// 그림 관찰 → 원전 근거 → 카드 안의 역할 → (근거가 있을 때만) 오늘의 관점. 의미가 정해지지 않은 요소에 뜻을 붙이지 않는다.
export function symbolLine(s) {
  const parts=[s.observation,s.waite,s.role_in_card];
  if (!['관찰','후대'].includes(s.modern_basis)) parts.push(s.modern);
  return parts.filter(Boolean).join(' ');
}

export function readerSession(body, exit, safety) {
  let showChat, previous, room=false, revealed=0;
  let collapsed=matchMedia("(max-width:849px)").matches;
  const remembered = new Map();
  let showPicture=false;
  let index=0, symbol=null, busy=false, active=false, full, chat, view=null, controls=[];
  const bridges = new Map();
  let latest, revision=0;
  const updates = h("div",{class:"reader-updates"});
  const reopen = button("한 장씩 함께 읽기",()=>open(index));
  function stop() {
    view=null;
  }
  function finish() { stop(); exit(); }
  function summary() {
    if (busy) return;
    stop();
    active=false;
    revealed=body.cards.length;
    chat.classList.add("sheet");
    full.querySelector(".reader-chat").append(chat);
    render(full);
  }
  function open(i, automatic=false) {
    if (busy && !room) return;
    if (!automatic) revision++;
    active=true;
    index=i;
    revealed=Math.max(revealed,i+1);
    symbol=null;
    const card=body.cards[i], n=body.cards.length;
    const original=body.reading.cards.find(r=>r.position===card.position);
    const selected = remembered.has(i) ? remembered.get(i) : original.symbol_id;
    const content=h("div",{class:"atlas-body"},h("p",{role:"status"},"그림을 준비하고 있어요…"));
    const caption=h("div",{class:"reader-caption"});
    const back=button("이전 카드",()=>open(i-1));
    back.disabled=i===0;
    const next=button(i+1===n?"종합 리딩 보기":i+1<revealed?"다음 카드":"다음 카드 공개",()=>i+1===n?summary():open(i+1),true);
    const all=button("전체 결과 보기",summary);
    showChat=()=>{
      seat.hidden=false;
      const opener=chat.querySelector(".conversation-open");
      if(!opener.hidden) opener.click();
    };
    const ask=button("내 생각 나누기",()=>{
      const input=chat.querySelector("textarea");
      showChat();
      if (!input.disabled) input.focus();
      chat.scrollIntoView({block:"start"});
    });
    controls=[all,next,ask,...(i?[back]:[])];
    const nav=h("div",{class:"row reader-step"},back,ask,next);
    const subtitle=h("p",{class:"reader-line","aria-live":"polite"});
    const prompt=h("p",{class:"reader-question"});
    const bridge=bridges.get(i+1);
    const current=h("div",{class:"reader-current"},subtitle,prompt);
    const seat=h("div",{class:"reader-seat",hidden:!room});
    if (room) {
      caption.append(current,seat);
    } else {
      caption.append(current,nav,seat);
    }
    const cards = room ? body.cards.map((c,j)=>{
      const shown=j<revealed;
      const tile=button("",()=>open(j));
      tile.className="table-card";
      tile.setAttribute("aria-pressed",String(i===j));
      tile.disabled=j>revealed;
      tile.append(shown ? cardImage(c.image_url,c.name_ko,c.orientation==="reversed","",false) : cardBack(),
        h("strong",{},shown ? c.name_ko : j===revealed ? "다음 카드 공개" : "공개 전"),
        h("small",{},c.position_name),
        shown ? h("small",{},(j===i?"✦ 설명 중 · ":"")+c.orientation_ko) : "");
      return tile;
    }) : [];
    const table = room ? h("div",{class:"card-table",role:"group","aria-label":"이번 상담 카드"},cards) : null;
    const toggle = button("",()=>{
      collapsed=!collapsed;
      syncCards();
    });
    function syncCards() {
      toggle.textContent=collapsed?"뽑은 카드 펼치기":"뽑은 카드 접기";
      toggle.setAttribute("aria-expanded",String(!collapsed));
      table.classList.toggle("folded",collapsed);
    }
    toggle.classList.add("toggle-table");
    if (room) syncCards();
    const scene=h("section",{class:"page wide guided"+(room?" reading-room":"")},
      h("div",{class:"row reader-top"},h("div",{class:"eyebrow"},"함께 읽기  ·  "+(i+1)+" / "+n),all,button("상담 종료",finish)),
      h("h1",{},card.position_name+" · "+card.name_ko+" "+card.orientation_ko),
      room ? null : previous?.(),
      sourceBadge(body),
      room ? toggle : null, table,
      h("div",{class:"atlas viewer reader-view"},content));
    seat.append(chat);
    if (room) {
      chat.classList.remove("sheet");
      chat.querySelector(".conversation-open").hidden=true;
      chat.querySelector(".conversation-inside").hidden=false;
      caption.append(nav);
    }
    if (busy) for (const el of controls) el.disabled=true;
    // 그림 데이터가 도착하기 전에도 진행 중인 대화와 입력창을 유지한다.
    if (room) content.append(h("div",{class:"room-copy loading-art"},caption));
    render(scene);
    function onSymbol(s, manual) {
      if (view?.content !== content) return;
      if (manual) revision++;
      const earlier=current.closest(".earlier-line");
      if (earlier && manual) earlier.open=true;
      symbol=s?.symbol_id;
      remembered.set(i,symbol);
      if (room) {
        current.hidden=!bridge && (automatic || i===0 || body.listening);
        subtitle.textContent=bridge || original.interpretation;
        if (bridge) subtitle.classList.add("bridge");
        return;
      }
      const primary=!s || symbol===original.symbol_id;
      const lead=latest || (i===0 || body.listening ? body.reading.summary : "");
      const line=primary
        ? [bridge || lead, bridge || body.listening ? "" : original.interpretation].filter(Boolean).join(" ")
        : symbolLine(s);
      subtitle.textContent=bridge && primary ? "" : line;
      prompt.textContent=primary || body.listening ? "" : s?.relationship || "";
      const prior=caption.querySelector(".bridge");
      prior?.remove();
      if (bridge && primary) current.prepend(h("p",{class:"bridge"},"앞선 대화에서 · "+bridge));
    }
    view={content,caption,onSymbol,room};
    inspect(card,original,selected,view).then(()=>{
      if (view?.content!==content || !room) return;
      const log=chat.querySelector('[aria-label="이어가는 대화"]');
      if (showPicture) {
        const art=content.querySelector(".room-art");
        art.open=true;
        art.scrollIntoView({block:"nearest"});
        showPicture=false;
      } else {
        log.scrollTop=log.scrollHeight;
        if (matchMedia("(max-width:849px)").matches && automatic) {
          log.scrollIntoView({block:"center"});
        }
      }
    });
  }
  return {
    reopen,updates,stop,
    revision:()=>revision,
    visit(position,sid){
      if (position<1 || position>body.cards.length) return;
      showPicture=true;
      if (sid) remembered.set(position-1,sid);
      open(position-1);
    },
    highlight(f) {
      if (!active || !f || f.position>revealed || f.card_id!==body.cards[f.position-1]?.card_id) return false;
      if (f.position!==index+1) {
        remembered.set(f.position-1,f.symbol_id);
        open(f.position-1,true);
        return true;
      }
      return f.symbol_id ? view?.select?.(f.symbol_id) : true;
    },
    showChat:()=>showChat(),
    mount(page,panel,guided,recap,threaded) {
      room=body.kind==="love" && threaded;
      if (room && !guided) revealed=body.cards.length;
      previous=recap;
      full=page; chat=panel;
      if (guided || room) open(0); else summary();
    },
    focus:()=>active?{position:index+1,revealed,card_id:body.cards[index].card_id,...(symbol?{symbol_id:symbol}:{})}:null,
    waiting(value) {
      busy=value;
      if(active && !room) document.querySelectorAll(".reader-view .atlas-tools,.reader-view .overlay,.reader-view .atlas-tabs").forEach(el=>{el.inert=value;});
      for (const el of controls) el.disabled=value;
      reopen.disabled=value;
    },
    answer(result,focus) {
      const note=result.next_card_note;
      latest=result.reply.answer;
      if (active && room && focus && !view.caption.querySelector(".reader-current").hidden) {
        const line=view.caption.querySelector(".reader-current");
        if (line && !line.closest("details")) {
          const fold=h("details",{class:"earlier-line"},h("summary",{},"처음 카드 해설 보기"));
          line.replaceWith(fold);
          fold.append(line);
        }
      }
      if (body.kind!=="date" && !full.querySelector(".initial-archive")) {
        const initial=full.querySelector(".initial-reading");
        const archive=h("details",{class:"initial-archive"},h("summary",{},"처음 리딩 다시 보기"));
        initial.replaceWith(archive);
        const lead=full.querySelector(".lead");
        if (lead) archive.append(lead);
        archive.append(initial);
      }
      if (focus) {
        bridges.delete(focus.position+1);
        if (note && note.position===focus.position+1 && body.cards[note.position-1]?.card_id===note.card_id)
          bridges.set(note.position,note.text);
      }
      updates.replaceChildren(h("h2",{},"마지막 대화에서"),sourceBadge(result),
        h("p",{},result.reply.answer),result.reply.action?h("p",{},result.reply.action):null);
    },
    interrupt(result) {
      stop();
      if (result.safety) { safety(result); return; }
      render(h("section",{class:"page"},h("h1",{},"연락을 멈춰 달라는 뜻을 존중해 주세요"),
        notice("warn",result.reply.answer),h("p",{},result.reply.action),
        button("상담 종료",finish)));
    }
  };
}
