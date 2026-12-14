"""실제 키와 지도 서비스에 의존하지 않는 일정 검증."""
import pytest
from service import place_search as search
from service.services import date
from service.routers.services import map_config
from tests.test_dynamic import point, run
from tests.service_helpers import use_stub


def request():
    return dict(region="가상역",time_min=300,budget_krw=50000,preferred_activity=None,
                mandatory_fields=[],food="파스타",use_map=True,plan_version="2",
                outing=dict(day="2026-12-19",start="14:00",total_budget=100000,
                            order=["전시","카페","식사"],note="",mobility="walk"))


@pytest.mark.parametrize("stops,expected",[(1,[0,0,0]),(2,[0,1,1]),(3,[0,1,2])])
def test_card_slots(stops,expected):
    from service.planning import card_slots
    assert card_slots(3,stops)==expected


def test_hard_constraints():
    for change in [dict(total_budget=123),dict(start="21:00"),dict(order=["카페","카페"]),
                   dict(day="2026-02-30"),dict(mobility="flight")]:
        raw=request()
        raw["outing"].update(change)
        assert date.preview(raw)[0] != 200
    for field,value in [("budget_krw",45000),("time_min",100)]:
        raw=request()
        raw[field]=value
        raw["outing"]["total_budget"]=raw["budget_krw"]*2
        assert date.preview(raw)[1]["count"]==0


def lookup(p,t):
    if "radius" not in p:
        return [dict(point(1,"역",127),place_name="가상역")]
    return {"미술관":[point(2,"미술관",127.001)],
            "카페":[point(3,"카페",127.002),point(4,"카페",127.003)],
            "파스타":[point(5,"음식점 > 한식"),point(6,"음식점 > 양식 > 이탈리안",127.004),
                    point(7,"음식점 > 양식 > 이탈리안",128)]}[p["query"]]


@pytest.mark.parametrize("mode",["ok","offline","too_long"])
def test_outing(monkeypatch,mode):
    ai=use_stub(monkeypatch)
    monkeypatch.setenv("KAKAO_REST_API_KEY","mock")
    monkeypatch.setattr(search,"_lookup",lookup)
    calls=[]
    def walk(points,timeout):
        calls.append([p["id"] for p in points])
        if mode=="offline":
            raise search.requests.Timeout()
        return [8,9,1000 if mode=="too_long" else len(calls)], [210,290,70], [[[127,37],[127.001,37]]]*3
    monkeypatch.setattr(search,"_walk",walk)
    d=run(**request())["date"]
    assert "가상후보" not in str(ai.calls[0].payload)
    if mode=="too_long":
        assert d["map_status"]=="empty"
        return
    assert d["map_status"]=="matched" and len(calls)==2
    first=d["course"]
    alt=d["replacements"][0]
    assert calls==[["1","2","3","6"],["1","2","4","6"]]
    for c in (first,alt):
        assert c["total_pair_krw"]==96000
        assert c["total_duration_min"]+15<=300
        assert bool(c["walking_paths"]) == (mode=="ok")
        assert all(x.startswith("https://map.kakao.com/link/by/walk/") for x in c["walk_links"])
    if mode=="ok":
        assert alt["travel_min_total"]==first["travel_min_total"]+1


def test_routing_contract(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY","mock")
    class Fake:
        def raise_for_status(self):
            pass
        def json(self):
            leg=dict(properties=dict(distance=120,time=91),steps=[dict(path=dict(points=[[127,37],[127.002,37]]))])
            return {"route":{"legs":[leg,leg]}}
    def fake(url,params,**kw):
        assert url.endswith("/v2/routing/walk") and params["via_x"]=="127.001"
        return Fake()
    monkeypatch.setattr(search.requests,"get",fake)
    assert search._walk([point(1,x=127),point(2),point(3,x=127.002)],1)[:2]==([2,2],[120,120])


def test_rest_key_never_in_public_config(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY","x"*32)
    monkeypatch.setenv("KAKAO_JS_KEY","x"*32)
    assert b"xxxxxxxx" not in map_config().body
