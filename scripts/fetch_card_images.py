"""Rider–Waite–Smith(1909, Pamela Colman Smith) 카드 이미지를 Wikimedia Commons에서 받는다.

수동 도구다. 자동 테스트에서 실행하지 않는다.
    python scripts/fetch_card_images.py            # 라이선스 확인만
    python scripts/fetch_card_images.py --download  # 확인 후 web/img/cards/에 저장하고 data/card_images.json 작성
파일별로 Commons의 라이선스 표시가 Public domain이 아니면 받지 않고 중단한다.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from service.cards import card_id_for  # noqa: E402
from tarot_cards import MAJOR_ARCANA, RANKS, SUITS  # noqa: E402

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "kusj-team07-tarot-mvp/0.1 (student project; local build script)"}
WIDTH = 360
OUT_DIR = ROOT / "web" / "img" / "cards"
MAJOR_FILES = ["Fool", "Magician", "High Priestess", "Empress", "Emperor", "Hierophant", "Lovers", "Chariot",
               "Strength", "Hermit", "Wheel of Fortune", "Justice", "Hanged Man", "Death", "Temperance", "Devil",
               "Tower", "Star", "Moon", "Sun", "Judgement", "World"]
SUIT_FILES = {"Wands": "Wands", "Cups": "Cups", "Swords": "Swords", "Pentacles": "Pents"}


def commons_files() -> dict[str, str]:
    files = {}
    for i, name in enumerate(MAJOR_ARCANA):
        files[card_id_for(name)] = f"File:RWS Tarot {i:02d} {MAJOR_FILES[i]}.jpg"
    for suit in SUITS:
        for r, rank in enumerate(RANKS, start=1):
            files[card_id_for(f"{rank} of {suit}")] = f"File:{SUIT_FILES[suit]}{r:02d}.jpg"
    return files


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def query(titles: list[str]) -> dict[str, dict]:
    r = requests.get(API, headers=UA, timeout=30, params={
        "action": "query", "format": "json", "prop": "imageinfo", "titles": "|".join(titles),
        "iiprop": "url|extmetadata", "iiurlwidth": WIDTH})
    r.raise_for_status()
    out = {}
    for page in r.json()["query"]["pages"].values():
        out[page["title"]] = page
    return out


def main() -> int:
    download = "--download" in sys.argv
    files = commons_files()
    titles = list(files.values())
    pages = {}
    for i in range(0, len(titles), 40):
        pages.update(query(titles[i:i + 40]))
        time.sleep(1)
    records, problems = {}, []
    for card_id, title in files.items():
        page = pages.get(title.replace("_", " "))
        if not page or "missing" in page or not page.get("imageinfo"):
            problems.append(f"{card_id}: 파일 없음 {title}")
            continue
        info = page["imageinfo"][0]
        meta = info.get("extmetadata", {})
        license_name = strip_html(meta.get("LicenseShortName", {}).get("value"))
        if "public domain" not in license_name.lower():
            problems.append(f"{card_id}: 라이선스 확인 실패 '{license_name}'")
            continue
        records[card_id] = {
            "file": card_id.removeprefix("card:") + ".jpg",
            "source_page": info["descriptionurl"],
            "source_file": title,
            "license": license_name,
            "artist": strip_html(meta.get("Artist", {}).get("value")) or "Pamela Colman Smith",
            "thumb_url": info.get("thumburl"),
        }
    print(f"확인 {len(records)}/78, 문제 {len(problems)}")
    for p in problems:
        print("  -", p)
    if problems or not download:
        return 1 if problems else 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for card_id, rec in records.items():
        target = OUT_DIR / rec["file"]
        if not target.exists():
            resp = requests.get(rec.pop("thumb_url"), headers=UA, timeout=60)
            resp.raise_for_status()
            if not resp.headers.get("content-type", "").startswith("image/"):
                raise SystemExit(f"{card_id}: 이미지가 아님")
            target.write_bytes(resp.content)
            time.sleep(0.5)
        else:
            rec.pop("thumb_url", None)
    meta = {
        "deck": "Rider–Waite–Smith tarot (1909), illustrated by Pamela Colman Smith",
        "source": "Wikimedia Commons",
        "license_note": "1929년 이전 출판으로 미국에서 퍼블릭 도메인이며, 작가(1951년 사망) 사후 70년이 지나 저작권 보호 기간이 끝난 국가에서도 퍼블릭 도메인이다. 파일별 라이선스 표시는 cards 항목에 기록한다. 1971년 이후 U.S. Games Systems 재채색판은 사용하지 않는다.",
        "width_px": WIDTH,
        "cards": records,
    }
    (ROOT / "data" / "card_images.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("저장 완료", len(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())