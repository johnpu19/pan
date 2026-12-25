# Typical price of each trade good, in dirhams.
GOODS = {
    "Spices": 12,
    "Silk": 30,
    "Dates": 8,
    "Carpets": 22,
    "Incense": 14,
}

# Made by players, see rooms.py and herbs.py. Every souq buys them, none sells them.
CRAFTED = {"Robes": 55, "Perfume": 40}

ALL_GOODS = {**GOODS, **CRAFTED}

# For crafting, see crafting.py. Every souq sells them at this price and none
# buys them back. They weigh nothing and robbers ignore them.
MATERIALS = {"Iron": 14, "Leather": 8, "Cloth": 5}

# Each grows in its own place, see herbs.py. Nobody sells them. They weigh nothing.
HERBS = ("Black Seed", "Camomile", "Damask Rose", "Liquorice", "Wild Thyme", "Wormwood")

# Every road has something worth carrying in both directions.
SPECIALTIES = {
    "baghdad": {"makes": ["Dates", "Spices"], "wants": ["Carpets", "Incense"]},
    "damascus": {"makes": ["Incense"], "wants": ["Spices", "Silk", "Carpets"]},
    "aleppo": {"makes": ["Silk"], "wants": ["Incense", "Carpets"]},
    "mosul": {"makes": ["Carpets"], "wants": ["Silk", "Dates", "Incense"]},
}

MAKES_FACTOR = 0.6
WANTS_FACTOR = 1.5

# With the 30% trade bonus cap, anything above 0.7 / 1.3 = 0.538 would let
# players buy and resell in the same city at a profit.
SELL_FACTOR = 0.5


def _city_prices(specialty):
    prices = {}

    for good, base in GOODS.items():
        if good in specialty["makes"]:
            factor = MAKES_FACTOR
        elif good in specialty["wants"]:
            factor = WANTS_FACTOR
        else:
            factor = 1

        buy = round(base * factor)
        prices[good] = {"buy": buy, "sell": round(buy * SELL_FACTOR)}

    return prices


CITIES = {city: _city_prices(spec) for city, spec in SPECIALTIES.items()}
