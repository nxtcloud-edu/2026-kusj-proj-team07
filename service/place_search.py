"""계획 확정 후 한 요청 안에서만 지도 결과를 조합한다."""
from copy import deepcopy
from itertools import product
from math import ceil, cos, hypot, radians
from service.planning import keywords, rule
import os
import time
from urllib.parse import quote

import requests

from service.services.common import ServiceError

FOODS = ("한식", "양식", "일식", "중식", "파스타")


def preferences(raw):
    region = raw.get("region")
    food = raw.get("food")
    if region is not None:
        if not isinstance(region, str) or len(region) > 50 or not region.isprintable():
            raise ServiceError("INVALID_REQUEST", "지역은 50자 이내로 입력해 주세요.", {"fields": ["region"]})
        region = region.strip() or None
    if food not in (None, "", *FOODS):
        raise ServiceError("INVALID_REQUEST", "음식 선호를 확인해 주세요.", {"fields": ["food"]})
    use_map = raw.get("use_map", False)
    if type(use_map) is not bool or (use_map and not region):
        raise ServiceError("INVALID_REQUEST", "지도 검색에는 기준 장소가 필요해요.", {"fields": ["region"]})
    return {"region": region, "food": food or None, "use_map": use_map}


def search_info(req):
    # main의 create_place_links와 동일한 고정 목적지만 사용한다.
    region, food = req["region"], req["food"]
    if not region and not food:
        return {}
    links = {}
    if region:
        activity = {"walk": "산책로", "culture": "전시", "activity": "체험",
                    "cafe": "카페", "food": "맛집", "travel": "관광지"}.get(req["preferred_activity"])
        query = region + " " + (activity or "데이트")
        links["google_maps"] = "https://www.google.com/maps/search/?api=1&query=" + quote(query, safe="")
        links["place_search"] = "https://www.google.com/maps/search/?api=1&query=" + quote(
            region + " " + (food or "음식점") + " 맛집", safe="")
        if activity == "전시":
            links["exhibition_search"] = "https://www.google.com/search?q=" + quote(
                region + " 전시 일정 공식 홈페이지", safe="")
    return {"region": region, "food": food, "links": links, "places_verified": False,
            "search_notice": "지도 검색 결과는 방문 후보예요. 실제 메뉴·가격·영업시간·도보 이동 시간은 확인되지 않았어요."}


# 공식 안내에서 확인한 공원 내 지점. 실시간 영업 정보나 경로 계산이 아니다.
WALKS = {
    "서울숲": ("서울숲 거울연못", "서울숲 가족마당"),
    "세종호수공원": ("세종호수공원 수상무대섬", "세종호수공원 물꽃섬"),
}
def enabled():
    return bool(os.getenv("KAKAO_REST_API_KEY", "").strip())


def _lookup(params, timeout):
    response = requests.get("https://dapi.kakao.com/v2/local/search/keyword.json",
                            headers={"Authorization": "KakaoAK " + os.environ["KAKAO_REST_API_KEY"]},
                            params={**params, "size": 15}, timeout=timeout, allow_redirects=False)
    response.raise_for_status()
    docs = response.json()["documents"]
    if not isinstance(docs, list):
        raise ValueError()
    return docs


def _point(doc):
    pid = doc["id"]
    if not isinstance(pid, str) or not pid.isascii() or not pid.isdigit():
        raise ValueError()
    x,y = _xy(doc)
    if not isinstance(doc.get("place_name"),str) or not doc["place_name"].strip():
        raise ValueError()
    return {"id":pid,"x":x,"y":y,"phone":str(doc.get("phone") or "")[:32],
            "category":str(doc.get("category_name") or "")[:150],
            "name": doc["place_name"][:100],
            "address": str(doc.get("road_address_name") or doc.get("address_name") or "")[:160],
            "url": "https://place.map.kakao.com/" + pid}



WEIGHTS = {"intent": 5, "category": 4, "walk": 0.35, "distinct": 2}


def _xy(doc):
    x, y = float(doc["x"]), float(doc["y"])
    if not (124 <= x <= 132 and 32 <= y <= 39):
        raise ValueError()
    return x,y


def meters(a,b):
    x,y = _xy(a)
    u,v = _xy(b)
    return ceil(111320*hypot((u-x)*cos(radians((y+v)/2)),v-y))


def _score(doc, sid, word, req):
    cat = doc.get("category_name", "")
    name = doc["place_name"]
    if not isinstance(cat,str) or not isinstance(name,str) or not cat or not name or any(s in name+cat for s in ("주차장","화장실","어린이공원","놀이터","관리사무소","쓰레기")):
        return None
    if not any(tag in cat for tag in rule(sid).categories.split("|")):
        return None
    if sid.startswith("act_meal_"):
        if any(tag in cat for tag in ("카페","주점","제과","디저트")):
            return None
        if req.get("food")=="파스타":
            if "양식" not in cat or not any(k in name+cat for k in ("파스타","이탈리안","스파게티")):
                return None
        elif req.get("food") and req["food"] not in cat:
            return None
    if sid=="act_park_walk" and any(k in cat for k in ("주차","시설물","공원관리","화장실","묘지")):
        return None
    if rule(sid).keyword=="카페" and any(tag in cat for tag in ("보드게임","방탈출","PC방","만화카페")):
        return None
    if sid=="act_free_exhibition" and "무료" not in name:
        return None
    return (WEIGHTS["intent"]*sum(tag in name+cat for tag in word.split())
            + WEIGHTS["category"]*int(word in cat.split(">")[-1]))


def _walk(points,timeout):
    a,b = points[0],points[-1]
    params = dict(start_x=a["x"],start_y=a["y"],end_x=b["x"],end_y=b["y"])
    if len(points)>2:
        for axis in ("x","y"):
            params["via_"+axis] = ",".join(str(p[axis]) for p in points[1:-1])
    r=requests.get("https://dapi.kakao.com/v2/routing/walk",params=params,timeout=timeout,
                   headers={"Authorization":"KakaoAK "+os.environ["KAKAO_REST_API_KEY"]},allow_redirects=False)
    r.raise_for_status()
    route=r.json()["route"]
    legs=route["legs"]
    if len(legs)!=len(points)-1:
        raise ValueError()
    times,distances,paths=[],[],[]
    for leg in legs:
        t,d = leg["properties"]["time"],leg["properties"]["distance"]
        if type(t)!=int or type(d)!=int or t<0 or d<0:
            raise ValueError()
        times.append(ceil(t/60))
        distances.append(d)
        path=[]
        for step in leg["steps"]:
            for x,y in step["path"]["points"]:
                path.append(_xy(dict(x=x,y=y)))
        if d and len(path)<2:
            raise ValueError()
        if path:
            index=len(paths)
            for endpoint,stop in [(path[0],points[index]),(path[-1],points[index+1])]:
                if meters(dict(x=endpoint[0],y=endpoint[1]),stop)>300:
                    raise ValueError()
        paths.append(path)
    return times,distances,paths


def _schedule(route,anchor,req,deadline):
    stops=route["steps"]
    points=[_point(anchor)]+[s["place"] for s in stops]
    times=[route["arrival_min"],*route["travel_min"]]
    distances=route["straight_line_m"]
    paths=[]
    if time.monotonic()<deadline-.25:
        try:
            times,distances,paths=_walk(points,min(2.5,deadline-time.monotonic()))
        except (requests.RequestException,TypeError,ValueError,KeyError,IndexError,OverflowError):
            pass
    if req["outing"]["mobility"]=="short" and (sum(distances)>1600 or max(distances)>850):
        return False
    # 활동별 최저 체류시간을 침범하지 않고 이동과 15분 여유 확보
    spare=req["time_min"]-sum(times)-15
    minima=[rule(s["id"]).minimum for s in stops]
    if sum(minima)>spare:
        return False
    for i,s in enumerate(stops):
        s["duration_min"]=min(s["duration_min"],spare-sum(minima[i+1:]))
        spare-=s["duration_min"]
    links=["https://map.kakao.com/link/by/walk/"+"/".join(
        f'{quote(p["name"],safe="")},{p["y"]},{p["x"]}' for p in segment)
        for segment in zip(points,points[1:])]
    total=2*sum(s["cost_per_person_krw"] for s in stops)
    route.update(arrival_min=times[0], travel_min=times[1:],travel_min_total=sum(times),
                 distance_m=distances,walking_paths=paths,walk_links=links,
                 total_duration_min=req["time_min"]-15-spare,total_pair_krw=total)
    return total<=req["outing"]["total_budget"]


def _routes(course, pools, anchor, req):
    """완전한 일정만 반환한다. 교체 후보도 같은 검증을 거친다."""
    ranked = []
    for group in product(*pools):
        docs = [item[1] for item in group]
        if len({d["id"] for d in docs}) != len(docs) or anchor["id"] in {d["id"] for d in docs}:
            continue
        if req.get("outing") and len({(d["place_name"],d.get("address_name")) for d in docs}) != len(docs):
            continue
        lengths = [meters(a,b) for a,b in zip([anchor]+docs,docs)]
        if max(lengths)>1100 or sum(lengths)>min(2200,req["time_min"]*20):
            continue
        travel = [ceil(d/55) for d in lengths]
        total = sum(travel)+sum(s["duration_min"] for s in course["steps"])
        if (total>req["time_min"] and not req.get("outing")) or sum(s["cost_per_person_krw"] for s in course["steps"])>req["budget_krw"]:
            continue
        score = sum(item[0] for item in group) - WEIGHTS["walk"]*sum(travel)
        score += WEIGHTS["distinct"]*len({d["category_name"] for d in docs})
        if req.get("outing",{}).get("mobility")=="short":
            score-=sum(lengths)/30
        ranked.append((score,docs,lengths,travel,total))
    ranked.sort(key=lambda item:item[0],reverse=True)
    if not ranked:
        return []
    result = []
    changed = set()
    deadline=time.monotonic()+7
    attempts=0
    baseline=None
    for _,docs,lengths,travel,total in ranked:
        diff = [i for i,d in enumerate(docs) if baseline and d["id"]!=baseline[i]["id"]]
        if result and (len(diff)!=1 or diff[0] in changed):
            continue
        route = deepcopy(course)
        route.update(arrival_min=travel[0], travel_min=travel[1:], travel_min_total=sum(travel),
                     total_duration_min=total, straight_line_m=lengths)
        for step,d in zip(route["steps"],docs):
            step["place"] = {**_point(d),"source":"kakao",
                             "reason":f'{step["keyword"]} 검색 분류와 예상 이동 범위에 맞는 후보'}
        if req.get("outing"):
            if attempts>=4:
                break
            attempts+=1
            if not _schedule(route,anchor,req,deadline):
                continue
        if baseline is None:
            baseline=docs
        changed.update(diff)
        result.append(route)
    return result


def _search(req,course,info):
    deadline = time.monotonic()+6
    area=req["region"].strip()
    district=area.split()[-1]
    civic=area.endswith("동") and req.get("outing")
    anchors = _lookup({"query":area+(" 행정복지센터" if civic else "")},2.5)
    if not anchors:
        return "empty"
    def normalize(s):
        return s.replace(" ","").lower()
    term = normalize(district if req.get("outing") else area)
    if civic:
        anchors=[a for a in anchors if normalize(a["place_name"]) in (term+"행정복지센터",term+"주민센터")]
        if not anchors:
            return "empty"
    exact = [a for a in anchors if normalize(a["place_name"]).split("역")[0]+"역"==term
             or normalize(a["place_name"])==term]
    if term.endswith("역"):
        if req.get("outing"):
            exact=[a for a in exact if a.get("category_group_code")=="SW8" or "철도역" in a.get("category_name","") or a["place_name"]==term]
            if not exact:
                return "ambiguous"
        exact = [a for a in exact if "출구" not in a["place_name"] and
                 not any(w in a["place_name"] for w in ("주차장","정류장","화장실"))]
        if not exact and len(anchors)>1:
            info["anchor_choices"] = [_point(a) for a in anchors[:5]]
            return "ambiguous"
    options = exact or anchors
    if req.get("outing") and len(area.split())>1:
        prefix=area.split()[0]
        located=[a for a in options if prefix in (a.get("address_name") or "")+" "+(a.get("road_address_name") or "")+" "+a["place_name"]]
        if not located:
            return "ambiguous"
        options=located
    anchor = options[0]
    _xy(anchor)
    if req.get("outing") and not exact and not civic and term not in normalize(anchor["place_name"]):
        return "ambiguous"
    if any(meters(anchor,a)> (300 if exact else 800) for a in options[1:]):
        info["anchor_choices"] = [_point(a) for a in options[:5]]
        return "ambiguous"
    info["anchor"] = _point(anchor)
    pools = []
    for radius in ((1100,) if req.get("outing") else (700,1100)):
        pools = []
        for step in course["steps"]:
            word = step.get("keyword")
            if not word:
                return "empty"
            remaining = deadline-time.monotonic()
            if remaining<0.2:
                return "unavailable"
            params={"query":word,"x":anchor["x"],"y":anchor["y"],"radius":radius,"sort":"accuracy"}
            if req.get("outing"):
                if step["id"].startswith("act_meal_"):
                    params.update(category_group_code="FD6",sort="distance")
                elif rule(step["id"]).keyword=="카페":
                    params.update(category_group_code="CE7",sort="distance")
            hits = _lookup(params,min(2,remaining))
            pool = {}
            for doc in hits:
                try:
                    place=_point(doc)
                    if req.get("outing") and not place["address"]:
                        continue
                    score = _score(doc,step["id"],word,req)
                    if score is not None and meters(anchor,doc)<=radius:
                        pool[doc["id"]] = (score,doc)
                except (KeyError,ValueError,TypeError):
                    continue
            if not pool:
                break
            pools.append(list(pool.values())[:10])
        if len(pools)==len(course["steps"]):
            routes = _routes(course,pools,anchor,req)
            if routes:
                info.update(course=routes[0], replacements=routes[1:])
                return "matched"
    return "empty"


def enrich(req, course):
    region = req.get("region")
    if not region:
        return {}
    info = {"map_status":"search_only"}
    local = WALKS.get(region.replace(" ",""))
    for step in course["steps"]:
        words = keywords(step["id"],req)
        if not words:
            continue
        word = step.setdefault("keyword",words[0])
        step["place"] = {"source":"search","name":word,
            "url":"https://www.google.com/maps/search/?api=1&query="+quote(region+" "+word,safe="")}
        if local and step["id"]=="act_park_walk":
            step["place"] = {"name":" → ".join(local),"source":"guide",
                "url":"https://www.google.com/maps/search/?api=1&query="+quote(local[0]),
                "end_url":"https://www.google.com/maps/search/?api=1&query="+quote(local[1])}
            info["map_status"]="guide"
    if req["use_map"]:
        try:
            info["map_status"] = _search(req,course,info) if enabled() else "unavailable"
        except (requests.RequestException,KeyError,ValueError,TypeError,IndexError,AttributeError,OverflowError):
            info["map_status"]="unavailable"
    return info
