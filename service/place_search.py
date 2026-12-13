"""팀 Lambda의 입력 이름과 검색 링크 응답을 로컬에서 재사용한다. 외부 요청 없음."""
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
KEYWORDS = {
    "park_walk": "공원", "cafe_talk": "카페", "quick_cafe": "카페", "dessert_cafe": "디저트 카페",
    "bookstore": "서점", "meal_casual": "음식점", "meal_new": "음식점", "market": "전통시장",
    "movie": "영화관", "exhibition": "미술관", "workshop": "공방", "boardgame": "보드게임카페",
    "bowling": "볼링장", "karaoke": "코인노래방", "photo": "셀프사진관", "picnic": "공원",
    "free_exhibition": "도서관", "riverside_walk": "산책로", "night_view": "전망대", "bike": "자전거 대여소",
}


def enabled():
    return bool(os.getenv("KAKAO_REST_API_KEY", "").strip())


def _lookup(params, timeout):
    response = requests.get("https://dapi.kakao.com/v2/local/search/keyword.json",
                            headers={"Authorization": "KakaoAK " + os.environ["KAKAO_REST_API_KEY"]},
                            params={**params, "size": 3}, timeout=timeout, allow_redirects=False)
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


def enrich(req, candidates):
    """후보에 한정한 장소 연결. 외부 조회는 명시적 선택 시 기준점 1회 + 키워드 최대 3회."""
    region = req.get("region")
    if not region:
        return {}
    local = WALKS.get(region.replace(" ", ""))
    places = {}
    info = {"map_status": "search_only"}
    if local:
        places["act_park_walk"] = {"name": " → ".join(local), "source": "guide",
            "url": "https://www.google.com/maps/search/?api=1&query=" + quote(local[0]),
            "end_url": "https://www.google.com/maps/search/?api=1&query=" + quote(local[1])}
        info["map_status"] = "guide"
    steps = [s for c in candidates["courses"] for s in c["steps"]]
    words = {}
    for s in steps:
        key = s["id"].removeprefix("act_")
        if key in KEYWORDS:
            words[s["id"]] = (req.get("food") or "음식점") if key.startswith("meal_") else KEYWORDS[key]
    if req.get("use_map") and enabled():
        deadline = time.monotonic() + 5
        try:
            anchors = _lookup({"query": region}, 1.5)
            if anchors:
                anchor = anchors[0]
                info["anchor"] = _point(anchor)
                info["map_status"] = "empty"
                for word in list(dict.fromkeys(words.values()))[:3]:
                    remaining = deadline - time.monotonic()
                    if remaining < 0.2:
                        break
                    hits = _lookup({"query": word, "x": anchor["x"], "y": anchor["y"],
                                    "radius": 700, "sort": "distance"}, min(1.2, remaining))
                    if not hits:
                        continue
                    place = {**_point(hits[0]), "source": "kakao"}
                    for sid, keyword in words.items():
                        if keyword == word:
                            places.setdefault(sid, place)
                    info["map_status"] = "matched"
            else:
                info["map_status"] = "empty"
        except (requests.RequestException, KeyError, ValueError, TypeError, IndexError):
            info["map_status"] = "unavailable"
    elif req.get("use_map"):
        info["map_status"] = "unavailable"
    for s in steps:
        sid = s["id"]
        if sid not in places and sid in words:
            places[sid] = {"source": "search", "name": words[sid],
                           "url": "https://www.google.com/maps/search/?api=1&query=" + quote(region + " " + words[sid], safe="")}
    for c in candidates["courses"]:
        for s in c["steps"]:
            if s["id"] in places and places[s["id"]]["source"] != "search":
                s["place_candidate"] = places[s["id"]]["name"]
    info["step_places"] = places
    return info
