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

FOODS = ("한식", "양식", "일식", "중식")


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
                            params={**params, "size": 10}, timeout=timeout, allow_redirects=False)
    response.raise_for_status()
    docs = response.json()["documents"]
    if not isinstance(docs, list):
        raise ValueError()
    return docs


def _point(doc):
    pid = doc["id"]
    if not isinstance(pid, str) or not pid.isascii() or not pid.isdigit():
        raise ValueError()
    return {"name": str(doc["place_name"])[:100],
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
        if req.get("food") and req["food"] not in cat:
            return None
    if rule(sid).keyword=="카페" and any(tag in cat for tag in ("보드게임","방탈출","PC방","만화카페")):
        return None
    if sid=="act_free_exhibition" and "무료" not in name:
        return None
    return (WEIGHTS["intent"]*sum(tag in name+cat for tag in word.split())
            + WEIGHTS["category"]*int(word in cat.split(">")[-1]))


def _routes(course, pools, anchor, req):
    """완전한 일정만 반환한다. 교체 후보도 같은 검증을 거친다."""
    ranked = []
    for group in product(*pools):
        docs = [item[1] for item in group]
        if len({d["id"] for d in docs}) != len(docs):
            continue
        lengths = [meters(a,b) for a,b in zip([anchor]+docs,docs)]
        if max(lengths)>1100 or sum(lengths)>min(2200,req["time_min"]*20):
            continue
        travel = [ceil(d/55) for d in lengths]
        total = sum(travel)+sum(s["duration_min"] for s in course["steps"])
        if total>req["time_min"] or sum(s["cost_per_person_krw"] for s in course["steps"])>req["budget_krw"]:
            continue
        score = sum(item[0] for item in group) - WEIGHTS["walk"]*sum(travel)
        score += WEIGHTS["distinct"]*len({d["category_name"] for d in docs})
        ranked.append((score,docs,lengths,travel,total))
    ranked.sort(key=lambda item:item[0],reverse=True)
    if not ranked:
        return []
    result = []
    changed = set()
    for _,docs,lengths,travel,total in ranked:
        diff = [i for i,d in enumerate(docs) if d["id"]!=ranked[0][1][i]["id"]]
        if result and (len(diff)!=1 or diff[0] in changed):
            continue
        changed.update(diff)
        route = deepcopy(course)
        route.update(arrival_min=travel[0], travel_min=travel[1:], travel_min_total=sum(travel),
                     total_duration_min=total, straight_line_m=lengths)
        for step,d in zip(route["steps"],docs):
            step["place"] = {**_point(d),"source":"kakao",
                             "reason":f'{step["keyword"]} 검색 분류와 예상 이동 범위에 맞는 후보'}
        result.append(route)
    return result


def _search(req,course,info):
    deadline = time.monotonic()+6
    anchors = _lookup({"query":req["region"]},1.5)
    if not anchors:
        return "empty"
    def normalize(s):
        return s.replace(" ","").lower()
    term = normalize(req["region"])
    exact = [a for a in anchors if normalize(a["place_name"]).split("역")[0]+"역"==term
             or normalize(a["place_name"])==term]
    if term.endswith("역"):
        exact = [a for a in exact if "출구" not in a["place_name"] and
                 not any(w in a["place_name"] for w in ("주차장","정류장","화장실"))]
        if not exact and len(anchors)>1:
            info["anchor_choices"] = [_point(a) for a in anchors[:5]]
            return "ambiguous"
    options = exact or anchors
    anchor = options[0]
    _xy(anchor)
    if any(meters(anchor,a)> (300 if exact else 800) for a in options[1:]):
        info["anchor_choices"] = [_point(a) for a in options[:5]]
        return "ambiguous"
    info["anchor"] = _point(anchor)
    pools = []
    for radius in (700,1100):
        pools = []
        for step in course["steps"]:
            word = step.get("keyword")
            if not word:
                return "empty"
            remaining = deadline-time.monotonic()
            if remaining<0.2:
                return "unavailable"
            hits = _lookup({"query":word,"x":anchor["x"],"y":anchor["y"],"radius":radius,
                            "sort":"accuracy"},min(1.3,remaining))
            pool = {}
            for doc in hits:
                try:
                    _point(doc)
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
