
# 메이저 아르카나 22종
MAJOR_ARCANA = [
    "The Fool",
    "The Magician",
    "The High Priestess",
    "The Empress",
    "The Emperor",
    "The Hierophant",
    "The Lovers",
    "The Chariot",
    "Strength",
    "The Hermit",
    "Wheel of Fortune",
    "Justice",
    "The Hanged Man",
    "Death",
    "Temperance",
    "The Devil",
    "The Tower",
    "The Star",
    "The Moon",
    "The Sun",
    "Judgement",
    "The World"
]

# 마이너 아르카나 56종
SUITS = [
    "Wands",
    "Cups",
    "Swords",
    "Pentacles"
]

RANKS = [
    "Ace", "Two", "Three", "Four",
    "Five", "Six", "Seven", "Eight",
    "Nine", "Ten", "Page", "Knight",
    "Queen", "King"
]

MINOR_ARCANA = [
    f"{rank} of {suit}"
    for suit in SUITS
    for rank in RANKS
]

TAROT_CARDS = MAJOR_ARCANA + MINOR_ARCANA

CARD_LOOKUP = {
    name.casefold(): name
    for name in TAROT_CARDS
}


def validate_card(name):
    if not isinstance(name, str):
        return False

    return name.strip().casefold() in CARD_LOOKUP


def normalize_card(name):
    if not validate_card(name):
        raise ValueError("존재하지 않는 타로카드입니다.")

    return CARD_LOOKUP[name.strip().casefold()]


if __name__ == "__main__":
    print("메이저 카드:", len(MAJOR_ARCANA))
    print("마이너 카드:", len(MINOR_ARCANA))
    print("전체 카드:", len(TAROT_CARDS))
    print("카드 검증:", validate_card("The Star"))
    print("잘못된 카드 검증:", validate_card("Test Card"))
