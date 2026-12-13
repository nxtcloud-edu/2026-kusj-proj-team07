"""팀 Lambda의 입력 이름과 검색 링크 응답을 로컬에서 재사용한다. 외부 요청 없음."""
from urllib.parse import quote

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
    return {"region": region, "food": food or None}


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
            "search_notice": "지역은 검색에만 쓰고 음식 종류는 검색어로 사용해요. 음식 선택 시 식사 활동을 우선 고려하지만 실제 메뉴·위치·가격·이동 시간은 확인되지 않았어요."}
