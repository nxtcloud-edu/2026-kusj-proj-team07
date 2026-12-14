import { h, api } from "/js/dom.js";

const btn=(text,onclick,cls="trip-action")=>h("button",{type:"button",class:cls,onclick},text);
const won=n=>n.toLocaleString("ko-KR")+"원";
const time=n=>String(Math.floor(n/60)).padStart(2,"0")+":"+String(n%60).padStart(2,"0");
const external=(text,url)=>h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},text);

export function outingFields(form,v,profile) {
  const o=v.outing||{};
  form.classList.add("trip-form");
  const field=(id,label,type,value)=>h("label",{class:"field",for:id},label,h("input",{id,type,value:value||""}));
  const get=id=>form.querySelector("#"+id);
  const label=id=>get(id).closest("label");
  const order=form.stopOrder=[...(o.order||[])];
  const stops=h("div",{class:"trip-chips"});
  const status=h("small",{role:"status"});
  function refresh() {
    stops.replaceChildren(...["전시","카페","식사","산책","공방","서점","볼링","보드게임"].map(name=>{
      const i=order.indexOf(name);
      const b=btn((i<0?"":(i+1)+" · ")+name,()=>{
        if(i>=0) order.splice(i,1);
        else if(order.length<3) order.push(name);
        refresh();
        stops.children[b.dataset.i].focus();
      });
      b.setAttribute("aria-pressed",String(i>=0));
      b.disabled=i<0&&order.length===3;
      return b;
    }));
    [...stops.children].forEach((b,i)=>b.dataset.i=i);
    status.textContent=order.join(" → ") || "선택하지 않으면 카드와 취향에 맞춰 추천해요.";
  }
  refresh();
  const timeLabel=label("time_min");
  timeLabel.querySelector("span").textContent="또는 이용 시간";
  const map=get("use_map");
  const more=h("details",{class:"trip-more"},h("summary",{},"추가 선호 · 동행, 활동과 분위기 조건"),
    label("companion"),label("preferred_activity"),label("must_activity"),label("must_mood"));
  const main=h("div",{class:"trip-main"},
    h("div",{class:"eyebrow"},"LOVE ARCANA   /   TAROT DATE"),
    h("div",{class:"trip-grid"},label("stage"),label("goal")),
    label("region"),map?label("use_map"):null,
    h("div",{class:"trip-grid"},label("budget_krw"),field("meet-day","만나는 날","date",o.day)),
    h("div",{class:"trip-clock"},field("meet-start","시작","time",o.start),field("meet-end","종료","time",v.end),timeLabel),
    h("div",{class:"trip-grid"},label("food"),label("mood")),
    h("label",{class:"field"},"이동 수단",h("select",{id:"mobility"},h("option",{value:"walk"},"도보"),
      h("option",{value:"short",selected:o.mobility==="short"},"도보 최소화 · 전체 1.6km 이내 목표"))),
    h("div",{class:"trip-order"},h("strong",{},"꼭 방문할 순서 · 최대 3곳"),stops,status),
    h("label",{class:"field"},"어떤 하루를 보내고 싶나요?",h("textarea",{id:"date-note",maxlength:300,rows:3,placeholder:"예: 두 번째 만남이라 조용히 이야기하고 싶어요. 꼭 필요한 조건은 위에서 선택해 주세요."},o.note||"")),
    profile?h("small",{},"내 성향을 참고하되 오늘 선택한 조건을 우선해요."):null,more);
  form.prepend(main);
  get("meet-end").oninput=()=>{get("time_min").value="";};
  get("time_min").onchange=()=>{get("meet-end").value="";};
}

let sdk;
async function loadMap() {
  if(window.kakao?.maps?.Map) return window.kakao.maps;
  if(!sdk) sdk=(async()=>{
    const config=await api("/api/date/map-config");
    if(!config.ok||!config.body.js_key) throw Error();
    return new Promise((resolve,reject)=>{
      const script=document.createElement("script");
      const timer=setTimeout(()=>reject(Error()),9000);
      script.src="https://dapi.kakao.com/v2/maps/sdk.js?autoload=false&appkey="+encodeURIComponent(config.body.js_key);
      script.onerror=()=>reject(Error());
      script.onload=()=>{
        if(!window.kakao?.maps) return reject(Error());
        window.kakao.maps.load(()=>{clearTimeout(timer);resolve(window.kakao.maps);});
      };
      document.head.append(script);
    });
  })().catch(e=>{sdk=null;throw e;});
  return sdk;
}

async function drawMap(host,places,paths,select) {
  try {
    const k=await loadMap();
    if(!host.isConnected) return;
    host.replaceChildren();
    const coords=places.map(p=>new k.LatLng(p.y,p.x));
    const bounds=new k.LatLngBounds();
    const map=new k.Map(host,{center:coords[0],level:4});
    const badges=coords.map((pos,i)=>{
      bounds.extend(pos);
      const el=btn(i?String(i):"출발",()=>select(i,true),"trip-marker");
      el.title=places[i].name;
      el.setAttribute("aria-label",(i||"출발")+" "+places[i].name);
      new k.CustomOverlay({map,position:pos,content:el,clickable:true,yAnchor:1,zIndex:3});
      return el;
    });
    for(const leg of paths) {
      if(leg.length<2) continue;
      const path=leg.map(([x,y])=>new k.LatLng(y,x));
      path.forEach(p=>bounds.extend(p));
      new k.Polyline({map,path,strokeWeight:5,strokeColor:"#704091",strokeOpacity:.88});
    }
    map.setBounds(bounds,55,36,36,36);
    return i=>{
      badges.forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
      if(!map.getBounds().contain(coords[i])) map.panTo(coords[i]);
    };
  } catch {
    if(host.isConnected) host.replaceChildren(h("p",{},"지도를 불러오지 못했어요. 일정의 길찾기로 카카오맵을 열 수 있어요."));
    return null;
  }
}

export function dateBoard(d,cards,reading={},inspect) {
  const wrap=h("section",{class:"trip-board"});
  const routes=[d.course,...d.replacements];
  const links=cards.flatMap(card=>{
    const pick=d.picks?.find(p=>p.position===card.position);
    const detail=reading.cards?.find(r=>r.position===card.position && r.card_id===card.card_id);
    return pick?[{card,pick,detail}]:[];
  });
  function show(route,initial=1,position=null) {
    const o=d.outing, paths=route.walking_paths;
    const places=[d.anchor,...route.steps.map(s=>s.place)];
    const host=h("div",{class:"trip-map"},"지도를 준비하고 있어요…");
    const info=h("div",{class:"trip-focus","aria-live":"polite"});
    const list=h("div",{class:"trip-list"});
    const rail=h("div",{class:"trip-arc","aria-label":"카드별 일정 살펴보기"});
    const insight=h("div",{class:"trip-insight","aria-live":"polite"});
    let mark,current=initial,active=position;
    for(const {card,pick} of links) {
      const index=route.steps.findIndex(s=>s.id===pick.activity.id);
      if(index<0) continue;
      const tile=btn("",()=>select(index+1,false,card.position),"trip-tile");
      tile.dataset.position=card.position;
      tile.append(h("img",{src:card.image_url,alt:"",class:card.orientation==="reversed"?"trip-reversed":""}),
        h("span",{},h("small",{},card.position_name," · ",card.orientation_ko),
          h("strong",{},card.name_ko),h("span",{},card.theme_label),
          h("b",{},"→ ",index+1,". ",route.steps[index].place.name)));
      rail.append(tile);
    }
    function select(i,scroll=false,requested=null) {
      current=i;
      const linked=links.filter(l=>i && l.pick.activity.id===route.steps[i-1].id);
      const chosen=linked.find(l=>l.card.position===requested) || linked[0];
      if(chosen) {
        const {card,pick,detail}=chosen;
        active=card.position;
        for(const tile of rail.children) tile.setAttribute("aria-pressed",String(+tile.dataset.position===active));
        insight.replaceChildren(h("strong",{},card.position_name," · ",card.name_ko," ",card.orientation_ko),
          h("p",{},detail?.interpretation || card.meaning),
          h("p",{class:"trip-reason"},"이 활동을 제안한 이유 · ",pick.reason));
        if(inspect) insight.append(btn(detail?.symbol_id?"그림에서 보기 · "+detail.symbol:"카드 그림과 의미 보기",
          ()=>inspect(card,detail||{},detail?.symbol_id),"trip-art"));
      }
      const p=places[i];
      info.replaceChildren(h("strong",{},i?i+" · "+p.name:"출발 · "+p.name),h("p",{},p.address," ",p.phone),external("장소 상세",p.url));
      [...list.children].forEach((row,n)=>row.classList.toggle("active",n+1===i));
      mark?.(i);
      if(scroll && i) list.children[i-1].scrollIntoView({block:"nearest"});
    }
    const [hour,min]=(o.start||"00:00").split(":").map(Number);
    let clock=hour*60+min;
    const stamp=n=>o.start?time(n):"+"+n+"분";
    route.steps.forEach((s,i)=>{
      const p=s.place, move=i===0?route.arrival_min:route.travel_min[i-1];
      clock+=move;
      const arrival=clock;
      clock+=s.duration_min;
      const related=links.filter(l=>l.pick.activity.id===s.id);
      const other=routes.find(r=>r!==route&&r.steps.every((step,j)=>(step.place.id!==route.steps[j].place.id)===(i===j)));
      const title=btn("",()=>select(i+1),"trip-title");
      title.append(h("small",{},stamp(arrival)+" – "+stamp(clock)+" · "+s.duration_min+"분"),
        h("strong",{},(i+1)+". "+p.name));
      const row=h("article",{class:"trip-stop"},
        h("div",{class:"trip-move"},(i?"이전 장소":"출발점")+" → "+route.distance_m[i]+"m · 약 "+move+"분  ",external("길찾기",route.walk_links[i])),
        title,h("div",{class:"trip-meta"},p.category," · 2인 예상 ",won(s.cost_per_person_krw*2)),
        h("p",{},p.address),related.map(({card,pick})=>h("p",{class:"trip-reason"},h("strong",{},card.name_ko)," · ",pick.reason)),
        h("p",{},s.mission?h("strong",{},"함께 해보기 · "):null,s.mission||s.description),h("div",{class:"trip-links"},external("카카오맵 상세",p.url),
          other?btn(other===routes[0]?"기존 코스 복원":"장소 교체 · "+other.steps[i].place.name,()=>show(other,i+1,current===i+1?active:null)):null));
      row.onclick=e=>{if(!e.target.closest("button,a")) select(i+1);};
      list.append(row);
    });
    const stats=(text,value)=>h("div",{},h("small",{},text),h("strong",{},value));
    wrap.replaceChildren(h("h2",{},d.theme||"오늘의 데이트"),
      h("p",{},[o.day,d.stage,d.goal,d.anchor.name+" 출발",o.start?o.start+" – "+time(clock):null].filter(Boolean).join(" · ")),
      rail.childElementCount?h("section",{class:"trip-story"},
        h("h3",{},"세 장의 카드로 그린 하루"),
        h("p",{class:"trip-meta"},o.order?.length?"직접 고른 방문 순서에 맞춰 카드마다 함께 해 볼 일을 제안해요.":"예산과 시간에 맞는 활동 중 카드의 주제와 두 분의 취향을 함께 고려했어요."),
        reading.connection?h("p",{},reading.connection):null,rail,insight):null,
      h("div",{class:"trip-stats"},stats("두 사람 예상",won(route.total_pair_krw)),stats("일정 · 이동 포함",route.total_duration_min+"분"),
        stats(paths.length?"도보 경로":"직선거리 합계",route.distance_m.reduce((a,b)=>a+b,0)+"m · "+route.travel_min_total+"분"),stats("여유",d.time_min-route.total_duration_min+"분")),
      h("p",{class:"trip-meta"},"장소 출처 · 카카오맵 | ",paths.length?"카카오 도보 경로 기준":"직선거리와 분당 55m 기준 추정 · 실제 경로와 다를 수 있어요."),
      h("div",{class:"trip-split"},h("div",{class:"trip-map-side"},host,info),list),
      h("p",{class:"trip-meta"},"비용은 활동별 추정치입니다. 영업일, 메뉴와 가격, 전시 일정은 방문 전에 확인하세요. 교통비는 제외했어요."));
    select(initial,false,position);
    const open=()=>drawMap(host,places,paths,select).then(fn=>{
      mark=fn;
      if(host.isConnected) mark?.(current);
    });
    // 한 장씩 읽을 때는 전체 일정이 DOM에 들어온 뒤 지도를 초기화한다.
    queueMicrotask(()=>{
      if(host.isConnected) return open();
      const observer=new IntersectionObserver(entries=>{
        if(entries.some(entry=>entry.isIntersecting)) { observer.disconnect();open(); }
      });
      observer.observe(host);
    });
  }
  show(routes[0]);
  return wrap;
}
