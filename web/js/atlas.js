import { h, api, cardImage } from "/js/dom.js";
import { cardList } from "/js/data.js";

const button = (label, onclick, cls="btn") => h("button",{class:cls,type:"button",onclick},label);
const link = (href, label) => h("a",{href,target:"_blank",rel:"noopener noreferrer"},label);
const pct = n => n*100+"%";
// 해석의 근거 수준. 원전과 후대 해석, 서비스의 응용을 구분해 보여 준다.
const BASIS_LABEL = {"근거 미분류":"근거 미분류","원전":"원전 근거","전통":"전통 점술 목록","후대":"후대 해석(출처 확인 중)","응용":"LOVE ARCANA 응용","관찰":"정해진 뜻 없음"};

function modal(title, cls) {
  const previous = document.activeElement;
  const dialog = h("dialog",{class:"atlas "+cls,"aria-label":title});
  const content = h("div",{class:"atlas-body"});
  const close = button("닫기 ×",()=>dialog.close(),"atlas-close");
  dialog.append(h("header",{},h("span",{},title),close),content);
  dialog.onclose = () => {
    dialog.remove();
    if (previous?.isConnected) previous.focus({preventScroll:true});
  };
  dialog.onclick = e => { if (e.target===dialog) dialog.close(); };
  document.body.append(dialog);
  dialog.showModal();
  return {dialog,content};
}

export async function library() {
  const {content} = modal("LOVE ARCANA   /   타로 도감","library");
  content.append("카드를 불러오고 있어요.");
  try {
    const {cards,illustrated=[]} = await cardList();
    const indexed = new Set(illustrated);
    const grid = h("div",{class:"plate-grid"});
    const filters = h("div",{class:"atlas-tabs"});
    const search = h("input", { type: "search", id: "atlas-search", placeholder: "예: 별, The Star", autocomplete: "off" });
    const count = h("p", { class: "muted", role: "status" });
    const groups = [["전체 78장",()=>true],["상징 위치 검토 완료",c=>indexed.has(c.card_id)],
      ...["major","cups","pentacles","swords","wands"].map((s,i)=>[
        ["메이저","컵","펜타클","소드","완드"][i], c=>c.card_id.startsWith("card:"+s+"_")])];
    let selected = 0;
    const normalize = text => text.normalize("NFKC").toLocaleLowerCase().replace(/\s+/g, "");
    function select(i) {
      selected = i;
      const query = normalize(search.value);
      const matches = cards.filter(groups[i][1]).filter(card =>
        [card.name_ko, card.name_en].some(name => name && normalize(name).includes(query)));
      [...filters.children].forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
      count.textContent = matches.length ? matches.length + "장" : "이 조건으로 찾은 카드가 없어요.";
      grid.replaceChildren(...matches.map(c=>{
        const tile=button(c.name_ko,()=>inspect(c),"plate");
        tile.dataset.cardId=c.card_id;
        tile.prepend(cardImage(c.image_url,""));
        if(indexed.has(c.card_id)) tile.append(h("small",{},"상징 탐색"));
        return tile;
      }));
    }
    groups.forEach(([name],i)=>filters.append(button(name,()=>select(i),"atlas-tab")));
    search.addEventListener("input", () => select(selected));
    content.replaceChildren(h("h2",{},"그림으로 읽는 타로"),
      h("label", { for: "atlas-search", class: "atlas-search" }, "카드 이름 검색", search),
      filters,count,grid);
    select(0);
  } catch { content.replaceChildren("도감을 불러오지 못했어요. 잠시 후 다시 열어 주세요."); }
}

// 동일한 원본을 잘라서 표시한다. 다른 그림이나 모델이 생성한 좌표를 사용하지 않는다.
function crop(card, size, [x,y,w,hgt]) {
  const ratio=w*size[0]/(hgt*size[1]);
  const box = h("div",{class:"loupe",style:{aspectRatio:String(ratio),maxWidth:190*ratio+"px"}});
  box.append(h("img",{src:card.image_url,alt:"",style:{width:pct(1/w),left:pct(-x/w),top:pct(-y/hgt)}}));
  return box;
}

// 확대 영역과 설명은 서버 도감에서만 가져온다. AI 텍스트를 좌표로 해석하지 않는다.
const references = new Map();
function reference(card) {
  const id=card.card_id;
  if (!references.has(id)) {
    references.set(id,api("/api/atlas/"+encodeURIComponent(id)).then(r=>{
      if (!r.ok) throw Error();
      return r.body;
    }).catch(error=>{ references.delete(id); throw error; }));
  }
  return references.get(id);
}

export function pictureLink(card, ref, reader) {
  const label=h("strong",{},card.name_ko," · ",card.orientation_ko);
  const detail=h("span",{},card.position_name);
  const thumb=h("span",{class:"picture-thumb"},card.image_url?
    h("img",{src:card.image_url,alt:""}):null);
  const link=button("",()=>reader.visit(ref.position,ref.symbol_id),"picture-link");
  link.append(thumb,h("span",{},label,detail),h("small",{},"그림 보기"));
  if (ref.symbol_id && card.image_url) reference(card).then(item=>{
    const s=item.symbols.find(v=>v.verified && v.symbol_id===ref.symbol_id && v.bounds?.length);
    if (!s || !item.size) return;
    detail.textContent=s.name;
    const closeup=crop(card,item.size,s.bounds[0]);
    const [,,w,hgt]=s.bounds[0];
    closeup.style.width="min(100%, "+(52*w*item.size[0]/(hgt*item.size[1]))+"px)";
    const evidence=s.waite || item.waite;
    if (evidence) detail.append(h("span",{class:"picture-source"},"도감 · ",evidence));
    thumb.replaceChildren(closeup);
    link.dataset.symbol=s.symbol_id;
  }).catch(()=>{}); // 도감이 없어도 전체 카드로 돌아갈 수 있다.
  return link;
}

export async function inspect(card, reading, selected, guide) {
  const {dialog,content} = guide || modal("ARCANA   /   "+card.name_ko+"   ·   원본 감상","viewer");
  if (!guide) content.append("그림을 준비하고 있어요.");
  let item;
  try {
    item=await reference(card);
  } catch {
    item={symbols:[],upright:"해설을 불러오지 못했어요.",reversed:"다시 열어 주세요."};
  }
  if(guide ? !content.isConnected : !dialog.open) return;
  const symbols=item.symbols.filter(s=>s.verified && s.bounds.length);
  const art=h("div",{class:"painting"});
  const img=cardImage(card.image_url,card.name_ko+" 정방향 원본",false,"",false);
  const overlay=h("div",{class:"overlay"});
  const focus=h("div",{class:"focus-boxes"});
  const note=h("section",{class:"symbol-note","aria-live":"polite"});
  const tabs=h("div",{class:"atlas-tabs"});
  const zoom=button("그림 확대",()=>{
    const large=art.classList.toggle("large");
    zoom.textContent=large?"크기 복원":"그림 확대";
    zoom.setAttribute("aria-pressed",String(large));
  },"atlas-tab");
  let index=-1;
  const counter=h("span",{class:"counter"});
  const prev=button(guide?"이전 상징":"이전",()=>step(-1),"atlas-tab");
  const next=button(guide?"다음 상징":"다음",()=>step(1),"atlas-tab");
  function step(n) { show(index<0?(n>0?0:symbols.length-1):(index+n+symbols.length)%symbols.length); }
  function show(i, clean=false, manual=true) {
    index=i;
    overlay.hidden=clean;
    toggle.textContent=clean?"상징 켜기":"원본만 보기";
    counter.textContent=(i<0?"—":i+1)+" / "+symbols.length;
    [overlay,tabs].forEach(group=>[...group.children].forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j))));
    focus.replaceChildren();
    const s=symbols[i];
    guide?.onSymbol(s,manual);
    if (guide && s) {
      note.replaceChildren(h("div",{class:"note-head"},
        h("div",{},h("small",{},"그림 속 단서"),h("h3",{},s.name)),
        h("div",{class:"crops"},art.classList.contains("missing")?[]:s.bounds.map(b=>crop(card,item.size,b)))));
    }
    if (guide?.room && s) {
      note.append(fold("상징 해설과 근거",section("그림 관찰",s.observation),
        s.waite?section("원전과 도상",s.waite):null,
        s.role_in_card?section("카드 속 역할",s.role_in_card):null,
        s.modern?section("현대적 해석 · "+(BASIS_LABEL[s.modern_basis] || "근거 미분류"),s.modern):null));
    }
    if (!s) {
      note.replaceChildren(h("h3",{},item.core||card.name_ko),
        h("p",{},item.story || item.scene || "이 카드는 기본 해설을 제공해요. 그림 위의 상징 위치는 아직 검토 중이에요."),
        item.misread?h("p",{class:"misread"},h("b",{},"오해하기 쉬운 점"),"  ",item.misread):null);
      return;
    }
    if(!art.classList.contains("missing")) {
      for (const [x,y,w,hgt] of s.bounds) {
        focus.append(h("span",{style:{left:pct(x),top:pct(y),width:pct(w),height:pct(hgt)}}));
      }
    }
    if (guide) return;
    note.replaceChildren(h("div",{class:"note-head"},
        h("div",{},h("small",{},"그림 속 단서  /  "+String(i+1).padStart(2,"0")),h("h3",{},s.name),h("p",{},s.observation)),
        h("div",{class:"crops"},art.classList.contains("missing")?[]:s.bounds.map(b=>crop(card,item.size,b)))),
      h("p",{},h("b",{},"원전과 도상"),"  ",s.waite),
      s.role_in_card?h("p",{},h("b",{},"카드 안에서"),"  ",s.role_in_card):null,
      h("p",{},h("b",{},"오늘의 관점"+(BASIS_LABEL[s.modern_basis]?" · "+BASIS_LABEL[s.modern_basis]:"")),"  ",s.modern),
      h("p",{class:"reflect"},s.relationship));
  }
  const toggle=button("원본만 보기",()=>{
    show(-1,!overlay.hidden);
  },"atlas-tab");
  symbols.forEach((s,i)=>{
    const [x,y,w,hgt]=s.bounds[0];
    const choose=()=>{
      show(i===index?-1:i);
      if(matchMedia("(max-width: 740px)").matches && art.getBoundingClientRect().top<0)
        art.scrollIntoView({block:"start"});
    };
    const marker=button(i+1,choose,"pin");
    marker.setAttribute("aria-label",s.name);
    marker.style.left=pct(x+w/2);
    marker.style.top=pct(y+hgt/2);
    marker.dataset.symbol=s.symbol_id;
    overlay.append(marker);
    tabs.append(button((i+1)+" "+s.name,choose,"atlas-tab"));
  });
  art.append(img,focus,overlay);
  const nav=h("div",{class:"atlas-tools"},symbols.length?[prev,counter,next,toggle]:null,zoom);
  const fail=()=>{
    art.classList.add("missing");
    overlay.remove(); focus.remove(); zoom.remove(); toggle.remove();
    show(index);
  };
  img.addEventListener("error",fail);
  const fold=(title,...nodes)=>h("details",{},h("summary",{},title),nodes);
  const section=(title,text)=>h("div",{},h("b",{},title),h("p",{},text));
  const extra=h("div",{class:"atlas-extra"},
    item.scene?fold("그림과 전통 해설",section("화면에서 보이는 것",item.scene),section("Waite의 설명",item.waite),
      section("전통 점술 목록",item.traditional),section("함께 읽을 때",item.pair)):null,
    fold("정방향과 역방향",section("정방향",item.upright),section("역방향",item.reversed),item.warning?section("오해하기 쉬운 점",item.warning):null),
    item.topics?fold("관계 속에서 읽기",Object.entries(item.topics).map(([k,v])=>section(k,v))):null,
    item.source?fold("자료와 해석의 출처",link(item.source,"Pamela Colman Smith · 원본 도판"),
      link("https://en.wikisource.org/wiki/The_Pictorial_Key_to_the_Tarot/Part_"+item.part,"A. E. Waite · 그림 해설"),
      link("https://en.wikisource.org/wiki/The_Pictorial_Key_to_the_Tarot/Part_3","전통 점술 목록"),
      h("p",{},"현대적 독법과 관계 질문은 LOVE ARCANA가 구성한 자기성찰용 해석입니다.")):null);
  const pane=h("div",{class:"atlas-copy"},
    guide?null:h("small",{},item.arcana ? item.arcana+"  /  "+String(item.number).padStart(2,"0")+"   ·   "+item.keywords.join("   "):"기본 해설"),
    guide?null:h("h2",{},card.name_ko," ",h("span",{},card.name_en)),
    reading?h("p",{class:"reading-tag"},card.position_name+" · 리딩은 "+card.orientation_ko+" / 그림은 정방향"):null,
    guide && symbols.length?note:null,guide?.room?null:guide?.caption,guide?null:note,tabs,reading && !guide?section("이번 리딩",reading.interpretation):null,extra);
  if (guide?.room) {
    const picture=h("details",{class:"room-art",open:matchMedia("(min-width: 850px)").matches},
      h("summary",{},"현재 살펴보는 카드 · ",card.name_ko," ",card.orientation_ko),
      h("div",{class:"atlas-art"},art,nav),
      h("small",{},card.name_ko," · ",card.name_en,card.orientation==="reversed"?" · 그림은 정방향 원본":""),
      note,tabs,extra);
    if (guide.caption.parentElement?.classList.contains("room-copy")) {
      guide.caption.parentElement.classList.remove("loading-art");
      content.firstElementChild.replaceWith(picture);
    } else content.replaceChildren(picture,h("div",{class:"room-copy"},guide.caption));
  } else content.replaceChildren(h("div",{class:"atlas-art"},art,nav),pane);
  if(!card.image_url || (img.complete && !img.naturalWidth)) fail();
  show(symbols.findIndex(s=>s.symbol_id===selected),false,false);
  if (guide) {
    guide.select=sid=>{
      const at=symbols.findIndex(s=>s.symbol_id===sid);
      if (at<0) return false;
      show(at,false,false);
      return true;
    };
    return;
  }
  dialog.onkeydown=e=>{
    if(symbols.length && ["ArrowLeft","ArrowRight"].includes(e.key)){
      e.preventDefault(); step(e.key==="ArrowLeft"?-1:1);
    }
  };
}
