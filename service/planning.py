"""자체 활동 자료만 사용하는 일정 설계. 지도 검색 결과와 독립적이다."""
from dataclasses import dataclass, replace
from itertools import combinations

from service.catalog import Course
from service.date_recommender import rank_parts, violations


@dataclass(frozen=True)
class Rule:
    minimum: int
    maximum: int
    upper: int  # 하한은 카탈로그의 1인 비용
    order: int
    indoor: bool
    keyword: str
    categories: str  # 허용 분류 부분 문자열, | 로 구분
    mission: str


RULES = {
    "cafe_talk": Rule(40,100,11000,3,True,"카페","카페|커피","서로 요즘 기다리는 일 하나씩 나누기"),
    "quick_cafe": Rule(30,50,8000,3,True,"카페","카페|커피","다음에 같이 해 보고 싶은 일 하나 고르기"),
    "dessert_cafe": Rule(50,90,18000,3,True,"디저트 카페","디저트|제과|카페","서로 다른 맛을 골라 취향 비교하기"),
    "bookstore": Rule(35,75,15000,2,True,"서점","서점","상대에게 보여 주고 싶은 책 제목 찾기"),
    "park_walk": Rule(25,70,0,4,False,"공원","공원","각자 눈길이 머문 풍경을 하나씩 알려 주기"),
    "riverside_walk": Rule(40,100,0,4,False,"산책로","산책|하천|공원","걸음을 맞추며 편안한 침묵 즐기기"),
    "night_view": Rule(30,65,0,5,False,"전망대","전망|명소","가장 먼저 눈에 들어온 빛 찾아보기"),
    "picnic": Rule(70,130,15000,2,False,"공원","공원","서로 좋아하는 간식 하나씩 준비하기"),
    "movie": Rule(150,180,20000,2,True,"영화관","영화관","끝난 뒤 기억에 남은 장면 비교하기"),
    "exhibition": Rule(55,110,22000,2,True,"미술관","미술관|전시|박물관","작품 하나를 골라 각자 제목 붙이기"),
    "free_exhibition": Rule(35,70,0,2,True,"무료 전시","전시|미술관|박물관","무료 입장을 확인한 뒤 서로 다른 작품 고르기"),
    "workshop": Rule(100,150,60000,2,True,"공방","공방|체험","완성품에 서로 별명 붙여 주기"),
    "boardgame": Rule(60,125,18000,2,True,"보드게임카페","보드게임","협력 게임 한 판으로 호흡 맞추기"),
    "bowling": Rule(45,95,22000,2,True,"볼링장","볼링","둘이 합쳐 달성할 목표 정하기"),
    "karaoke": Rule(25,45,8000,2,True,"코인노래방","노래방|노래연습","서로의 추억이 있는 한 곡 들려주기"),
    "photo": Rule(15,25,8000,4,True,"셀프사진관","사진|포토","둘만의 포즈 하나 만들기"),
    "bike": Rule(40,65,7000,2,False,"자전거 대여소","자전거대여|공공자전거","둘 중 더 편한 속도에 맞추기"),
    "meal_casual": Rule(45,75,15000,1,True,"음식점","음식점|한식|양식|중식|일식","어릴 때 좋아했던 메뉴 이야기하기"),
    "meal_new": Rule(55,85,27000,1,True,"음식점","음식점|한식|양식|중식|일식","둘 다 처음인 메뉴를 찾아보기"),
    "market": Rule(50,95,17000,1,False,"전통시장","시장","정한 금액 안에서 간식 두 가지 고르기"),
    "home_movie": Rule(150,170,9000,2,True,"","","각자 한 편 추천하고 예고편 함께 보기"),
    "home_cook": Rule(90,140,18000,1,True,"","","재료 고르기와 요리 역할 바꿔 보기"),
    "day_trip": Rule(240,330,55000,2,False,"관광지","관광|명소","같은 풍경을 각자의 시선으로 찍기"),
}
STAGES = {"첫 데이트":"conversation", "썸":"romance", "연애 초기":"conversation", "장기 연애":"adventure", "기타":""}
GOALS = {"서로 알아가기":"conversation", "편안하게 쉬기":"rest", "새로운 추억 만들기":"adventure",
         "기념일":"romance", "깊은 대화":"reflection", "함께 즐기기":"adventure"}


# 사용자 지정 순서는 카탈로그의 검증된 활동으로만 구성한다.
STOPS = {"전시":"exhibition", "카페":"cafe_talk", "산책":"park_walk", "식사":"meal_casual",
         "공방":"workshop", "볼링":"bowling", "서점":"bookstore", "보드게임":"boardgame"}


def outing(raw, budget, minutes):
    from datetime import date, time
    from service.services.common import ServiceError
    try:
        if not isinstance(raw, dict) or set(raw) - {"day","start","order","note","mobility","total_budget"}:
            raise ValueError()
        day = raw.get("day")
        if day and date.fromisoformat(day).isoformat() != day:
            raise ValueError()
        start = raw.get("start")
        if start:
            t = time.fromisoformat(start)
            if t.strftime("%H:%M") != start or t.hour*60+t.minute+minutes>1440:
                raise ValueError()
        order = raw.get("order", [])
        note = raw.get("note","")
        total = raw.get("total_budget")
        if (type(total) is not int or total//2 != budget or not isinstance(order,list)
                or len(order)>3 or len(set(order))!=len(order) or any(s not in STOPS for s in order)
                or not isinstance(note,str) or len(note)>300
                or raw.get("mobility") not in ("walk","short")
                or not isinstance(day,str) or not isinstance(start,str)):
            raise ValueError()
        return dict(day=day,start=start,order=order,note=note.strip(),mobility=raw["mobility"],total_budget=total)
    except (ValueError,TypeError):
        raise ServiceError("INVALID_REQUEST","날짜, 시작·종료 시각, 활동 순서와 두 사람의 총예산을 확인해 주세요.") from None


def rule(sid):
    return RULES[sid.removeprefix("act_")]


def keywords(sid, req):
    r = rule(sid)
    if sid.startswith("act_meal_") and req.get("food"):
        return [req["food"]]
    if r.keyword == "카페" and req.get("goal") in ("기념일", "새로운 추억 만들기"):
        return ["디저트 카페", "카페"]
    return [r.keyword] if r.keyword else []


def details(step, req):
    r = rule(step["id"])
    return dict(minimum_min=r.minimum, maximum_min=r.maximum, keywords=keywords(step["id"],req),
                min_cost_krw=step["cost_per_person_krw"], max_cost_krw=r.upper, indoor=r.indoor, mission=r.mission)


def card_slots(count, steps):
    """세 자리(분위기·경험·마무리)를 방문 순서에 맞춰 배치한다."""
    from math import ceil
    return [ceil(i * (steps - 1) / max(1, count - 1)) for i in range(count)] if steps else []


def plans(repo, q, req):
    """모든 후보를 조건으로 거른 뒤 현재 요청 → 카드·성향 → 여유 시간 순으로 비교."""
    acts = sorted(repo.list_activities(), key=lambda a: (rule(a.id).order, a.id))
    outing = req.get("outing") or {}
    order = ["act_"+STOPS[k] for k in outing.get("order",[])]
    ranked = []
    for size in (1,2,3):
        for group in combinations(acts, size):
            if order:
                if {a.id for a in group} != set(order):
                    continue
                group = sorted(group,key=lambda a:order.index(a.id))
            if outing and req.get("food") and not any(a.id.startswith("act_meal_") for a in group):
                continue
            kinds = {a.activity_type for a in group}
            if len(kinds) != size or (size > 1 and kinds & {"home","travel"}):
                continue
            if (req.get("region") and req["region"].replace(" ","") in ("서울숲","세종호수공원")
                    and q.preferred_activity=="walk" and not any(a.id=="act_park_walk" for a in group)):
                continue
            if req.get("use_map") and "home" in kinds and q.preferred_activity!="home":
                continue
            if q.prefer_meal and any(a.id=="act_market" for a in group):
                continue
            if not order and q.preferred_activity == "cafe" and any(a.id=="act_bookstore" for a in group):
                continue
            if any(a.id=="act_quick_cafe" for a in group) and q.time_min > 90 and q.budget_krw >= 11000:
                continue
            spare = q.time_min - (15 if outing else 0) - (size-1)*12 - sum(rule(a.id).minimum for a in group)
            if spare < 0 or sum(rule(a.id).upper for a in group) > q.budget_krw:
                continue
            if req.get("use_map"):
                spare = max(0,spare-10)
            steps = []
            for i,a in enumerate(group):
                spec = rule(a.id)
                extra = min(a.duration_min-spec.minimum, spare//(size-i))
                spare -= extra
                steps.append(replace(a, duration_min=spec.minimum+extra,cost_per_person_krw=spec.upper))
            c = Course("dyn2_"+"-".join(a.id[4:] for a in group), " → ".join(a.name_ko for a in group),
                       tuple(steps), (12,)*(size-1))
            if violations(c,q):
                continue
            p = rank_parts(c,q)
            def fit(theme):
                return int(any(theme in a.theme_tags for a in group))
            score = (-6*sum(a.id in ("act_night_view","act_free_exhibition") for a in group) + 6*p["D"] + 13*p["C1"] + p["C2"]/3
                     + sum(3 for i,t in zip(card_slots(len(q.card_themes), size), q.card_themes) if t in group[i].theme_tags)
                     - abs(c.duration_min - q.time_min*.83)/12 - 6*abs(size-(1 if q.time_min<=75 else 2 if q.time_min<210 else 3)))
            explicit = (p["A"],p["B"],int(q.prefer_meal and "food" in kinds))
            rank = (*explicit,fit(GOALS.get(req.get("goal"))),fit(STAGES.get(req.get("stage"))),int(p["C1"]>0),score)
            ranked.append((rank,c))
    ranked.sort(key=lambda x:x[0],reverse=True)
    return [c for rank,c in ranked if rank[:3]==ranked[0][0][:3]][:6]


class ConservativeCatalog:
    """동적 조합이 없을 때도 기존 코스의 비용 상한을 유지한다."""
    def __init__(self, repo):
        self.repo = repo
        self.activities = {a.id:replace(a,cost_per_person_krw=rule(a.id).upper) for a in repo.list_activities()}

    def list_activities(self):
        return list(self.activities.values())

    def list_courses(self):
        return [replace(c,steps=tuple(self.activities[a.id] for a in c.steps)) for c in self.repo.list_courses()]

    def catalog_version(self):
        return self.repo.catalog_version()

    def notice(self):
        return self.repo.notice()
