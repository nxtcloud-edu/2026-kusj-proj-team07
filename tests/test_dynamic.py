"""외부 데이터가 없는 가상의 좌표, 장소, 모델 응답으로 통합 계약을 확인한다."""
from copy import deepcopy

import pytest

from scripts.check_reading_quality import cases
from service import cards, conversation, place_search, planning, reading
from service.ai.errors import AICallError
from service.ai.gemini_core import CallBudget, GeminiClient
from service.ai.module import AIRequest
from service.catalog import get_repository
from service.reading_content import compose_reading
from tests.service_helpers import use_stub, scripted
from tests.test_conversation import follow


def point(i, cat="카페", x=127.001):
    return dict(id=str(i),category_name=cat,place_name="가상후보"+str(i),address_name="가상주소",
                x=str(x),y="37")


def fake(p,t):
    if "radius" not in p:
        return [point(90001,"역",127)]
    if p["query"]=="카페":
        return [point(90002,"주차장",127),point(90003,"음식점 > 카페 > 커피",127.0001),
                point(90004,"카페",127.002), point(90005,"카페",127.004)]
    return [point(90006,"셀프사진관",127.003)]


def run(**changes):
    b=cases()[5][3]
    b["request"]=dict(region="홍대입구역",budget_krw=30000,time_min=180,preferred_activity="cafe",
                      mandatory_fields=["preferred_activity"],plan_version="2",use_map=True)
    b["request"].update(changes)
    return reading.handle("date",b,guest=True)[1]


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY","mock-only")
    monkeypatch.setattr(place_search,"_lookup",fake)
    return use_stub(monkeypatch)


def test_before_after_and_boundary(local):
    old=run(use_map=False,plan_version="1")["date"]["course"]
    assert (old["id"],old["total_duration_min"])==("course_cafe_walk",160)
    body=run()
    d=body["date"]
    assert d["map_status"]=="matched"
    c=d["course"]
    assert c["id"]=="dyn2_cafe_talk-photo"
    assert c["steps"][0]["place"]["name"]=="가상후보90004"  # 더 가까운 주차장, 분류가 덜 맞는 커피점 제외
    assert d["replacements"]
    for route in [c,*d["replacements"]]:
        assert sum(route["travel_min"])+route["arrival_min"]==route["travel_min_total"]
        assert sum(s["duration_min"] for s in route["steps"])+route["travel_min_total"]==route["total_duration_min"]<=180
        assert route["total_cost_per_person_krw"]<=30000
    token=body["conversation_token"]
    first=conversation._open(token)
    reply=follow(token).json()
    assert follow(token).status_code==422
    assert len(local.calls)==3
    for payload in [first,conversation._open(reply["conversation_token"]),*(r.payload for r in local.calls)]:
        for s in ("가상후보","가상주소","90004","place.map","127.002","straight_line_m","arrival_min","map_status","place_candidate"):
            assert s not in str(payload)
    assert first["context"]==local.calls[1].payload
    assert first["context"]["date_candidates"]["courses"][0]["travel_min_total"]==12


def test_short_and_distance(local,monkeypatch):
    old=run(region="강남역",budget_krw=10000,time_min=60,use_map=False,plan_version="1")["date"]["course"]
    assert old["id"]=="single_quick_cafe"
    d=run(region="강남역",budget_krw=10000,time_min=60)["date"]
    assert d["course"]["id"]=="dyn2_quick_cafe"
    assert d["course"]["total_duration_min"]<=60
    assert d["course"]["total_cost_per_person_krw"]==8000
    for x in (127.01,127.03):
        monkeypatch.setattr(place_search,"_lookup",lambda p,t: [point(1,x=x)] if "radius" in p else fake(p,t))
        assert run(time_min=60,budget_krw=10000)["date"]["map_status"]=="empty"


def test_distinct_activity_stage_cards(local):
    a=run(stage="첫 데이트")["date"]["course"]
    b=run(stage="장기 연애")["date"]["course"]
    assert a["id"]!=b["id"] and "bike" in b["id"]
    req=cases()[5][3]
    req["request"]=dict(plan_version="2",budget_krw=30000,time_min=180,preferred_activity="cafe")
    ids=[]
    for theme in ("adventure","reflection"):
        pool=[c["card_id"] for c in cards.card_list() if cards.card_info(c["card_id"],"upright")["theme"]==theme]
        for c,cid in zip(req["cards"],pool):
            c["card_id"]=cid
        ids.append(reading.handle("date",req,guest=True)[1]["date"]["course"]["id"])
    assert ids[0]!=ids[1]
    assert len(planning.RULES)==len(get_repository().list_activities())==23
    assert len(get_repository().list_courses())==25


@pytest.mark.parametrize("food",["한식","일식"])
def test_food(local,monkeypatch,food):
    def search(p,t):
        if "radius" not in p:
            return fake(p,t)
        assert p["query"]==food
        return [point(1,"중식"),point(2,food)]
    monkeypatch.setattr(place_search,"_lookup",search)
    d=run(preferred_activity="food",food=food,time_min=70)["date"]
    assert d["course"]["steps"][0]["place"]["name"]=="가상후보2"


@pytest.mark.parametrize("scenario",["empty","duplicate","wrong","ambiguous","auth","timeout"])
def test_no_fake_matches(local,monkeypatch,scenario):
    calls=[]
    def lookup(p,t):
        calls.append(p)
        if scenario=="auth":
            raise place_search.requests.HTTPError("401")
        if scenario=="timeout":
            raise place_search.requests.Timeout()
        if scenario=="ambiguous":
            return [point(1),point(2,x=128)]
        if "radius" not in p:
            return fake(p,t)
        if scenario=="empty":
            return []
        return [point(2,"공원" if scenario=="wrong" else p["query"])]
    monkeypatch.setattr(place_search,"_lookup",lookup)
    d=run()["date"]
    assert d["map_status"]==("ambiguous" if scenario=="ambiguous" else "unavailable" if scenario in ("auth","timeout") else "empty")
    assert len(calls)<=7 and all(s["place"]["source"]=="search" for s in d["course"]["steps"])
    if scenario=="empty":
        assert [p["radius"] for p in calls[1:]]==[700,1100]


@pytest.mark.parametrize("bad",[{"cost_krw":-1},{"stay_min":500},{"keyword":"명령 실행"},{"activity_id":"unknown"}])
def test_fake_model_proposals(local,monkeypatch,bad):
    def generate(req,t):
        result=compose_reading("date",req.payload)
        result["plan"][0].update(bad)
        return result
    model=scripted(monkeypatch,[generate])
    assert run()["fallback_used"] and len(model.calls)==1
    model=scripted(monkeypatch,[AICallError("TIMEOUT")])
    assert run()["ai_source"]=="fallback" and len(model.calls)==1


def test_bounds_and_guard(local):
    assert run(time_min=60,budget_krw=7000)["error"]["code"]=="NO_MATCH"
    assert run(time_min=10,budget_krw=1)["error"]["code"]=="NO_MATCH" and not local.calls
    with pytest.raises(AICallError,match="BLOCKED"):
        GeminiClient("fake").generate(AIRequest("reading_date","",{}),1)
    guard=CallBudget()
    with guard.permit(),guard.permit(),pytest.raises(AICallError),guard.permit():
        pass
    for i in range(6):
        with guard.permit():
            pass
    with pytest.raises(AICallError),guard.permit():
        pass


def test_situations_and_update(local):
    for topic,scene,word in [("crush","나만 먼저 연락해요","양쪽"),("contact","고백 고민","고백"),
                             ("couple","매번 싸워요","다툼")]:
        b=deepcopy(cases()[0][3])
        b["topic_id"]=topic
        b["situation"]["worry"]=scene
        body=reading.handle("love",b,guest=True)[1]
        assert word in body["reading"]["summary"]
        assert body["cards"][0]["symbols_ko"][0] in body["reading"]["cards"][0]["interpretation"]
    assert "멈춰" in follow(body["conversation_token"],mode="update",message="거절했어요").json()["reply"]["answer"]


def test_saved_preference_changes_plan_but_cannot_override_explicit(local):
    from tests.service_helpers import profile
    body=cases()[5][3]
    body["request"]=dict(plan_version="2",budget_krw=30000,time_min=180)
    def course(pref):
        body["profile"]=profile("GIC",[pref])
        return reading.handle("date",body)[1]["date"]["course"]["id"]
    assert "home" in course("home") and "home" not in course("walk")
    body["request"]["preferred_activity"]="cafe"
    assert "cafe" in course("home")


def test_day_cap_and_retry_budget(monkeypatch):
    from service.ai import gemini_core
    clock=[0]
    monkeypatch.setattr(gemini_core,"monotonic",lambda: clock[0])
    guard=CallBudget()
    for n in range(100):
        clock[0]+=61
        with guard.permit():
            pass
    with pytest.raises(AICallError),guard.permit():
        pass
    clock[0]+=86401
    with guard.permit():
        assert guard.active==1


def test_valid_ai_selects_schedule_before_kakao(monkeypatch):
    import json
    from google import genai
    from service.ai.schemas import GeminiDateSchema
    events=[]
    class Fake:
        def __init__(self,**kwargs):
            self.models=self

        def generate_content(self,*,model,contents,config):
            events.append("ai")
            assert config.max_output_tokens==4096 and config.response_schema is GeminiDateSchema
            assert "가상후보" not in contents
            data=compose_reading("date",json.loads(contents))
            data["plan"][0]["stay_min"]=42
            data["plan"][0]["cost_krw"]=8000
            return type("Result",(),{"text":json.dumps(data)})()

        def close(self):
            pass

    def lookup(p,t):
        events.append("map")
        return fake(p,t)

    monkeypatch.setattr(genai,"Client",Fake)
    monkeypatch.setenv("GEMINI_API_KEY","dummy-test-only")
    monkeypatch.setenv("AI_MODE","gemini")
    monkeypatch.setenv("KAKAO_REST_API_KEY","mock-only")
    monkeypatch.setattr(place_search,"_lookup",lookup)
    b=run()
    assert b["ai_source"]=="gemini" and events==["ai","map","map","map"]
    step=b["date"]["course"]["steps"][0]
    assert step["duration_min"]==42 and step["cost_per_person_krw"]==11000


def test_invalid_replacement_dropped(local,monkeypatch):
    def lookup(p,t):
        return [point(1,x=127.002),point(2,x=127.01)] if "radius" in p else fake(p,t)
    monkeypatch.setattr(place_search,"_lookup",lookup)
    d=run(time_min=60,budget_krw=10000)["date"]
    assert d["map_status"]=="matched" and d["replacements"]==[]
