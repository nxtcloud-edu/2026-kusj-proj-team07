import json
from pathlib import Path

import pytest

from scripts.check_reading_quality import cases
from service import cards, reading, conversation
from service.ai.schemas import ReadingAIResult
from service.reading_content import compose_reading
from tests.service_helpers import use_stub, client


def unique(items):
    assert len(dict(items))==len(items)
    return dict(items)


def test_atlas_index_and_coverage():
    all_cards = client.get("/api/cards").json()
    deck = {c["card_id"] for c in all_cards["cards"]}
    assert len(deck)==78
    db=json.loads(Path("data/card_knowledge.json").read_text(encoding="utf8"),object_pairs_hook=unique)
    assert set(db)==set(all_cards["illustrated"])<=deck
    assert {cards.card_id_for(name) for name in ("The Star","The Moon","The Lovers","Death","The Devil","The Tower","Two of Cups")}<=set(db)
    for cid in deck:
        entry=client.get("/api/atlas/"+cid).json()
        assert entry["upright"] and entry["reversed"]
        if cid not in db:
            assert entry["symbols"]==[]
    assert client.get("/api/atlas/unknown").status_code==404


@pytest.mark.parametrize("cid",cards.knowledge())
def test_art_bounds_and_sources(cid):
    entry=cards.knowledge()[cid]
    assert entry["name_en"]==cards.id_to_name()[cid]
    assert entry["source"].startswith("https://commons.wikimedia.org/wiki/File:")
    assert entry["scene"] and entry["traditional"] and entry["waite"] and len(entry["topics"])==8
    symbols=entry["symbols"]
    assert len({s["symbol_id"] for s in symbols})==len(symbols)>=3
    for s in symbols:
        assert all(s[k] for k in ["observation","modern","relationship","verified","bounds","waite"])
        for x,y,w,h in s["bounds"]:
            assert 0<=x<x+w<=1 and 0<=y<y+h<=1


def test_verified_id_only(monkeypatch):
    stub=use_stub(monkeypatch)
    _,kind,guest,request=cases()[0]
    _,body=reading.handle(kind,request,guest=guest)
    payload=stub.calls[0].payload
    assert len(payload["cards"])==3
    assert "bounds" not in str(payload) and "source_page" not in str(payload)
    # 연락 주제에서는 applies_to가 contact인 상징(두 물병)을 자리 기본값보다 먼저 고른다.
    assert body["reading"]["cards"][0]["symbol_id"]=="jugs"
    result=compose_reading(kind,payload)
    result["cards"][0]["symbol_id"]="chain"
    assert not reading.validate_ai(kind,ReadingAIResult.model_validate(result),payload["cards"],None)["cards"][0].get("symbol_id")
    assert len(body["conversation_token"])<conversation.MAX_TOKEN//2
    monkeypatch.setitem(cards.knowledge()[payload["cards"][0]["card_id"]]["symbols"][0],"verified",False)
    assert "light" not in [s["symbol_id"] for s in cards.verified_symbols(payload["cards"][0]["card_id"])]
