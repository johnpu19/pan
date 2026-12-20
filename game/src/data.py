# Typical price of each trade good, in dirhams.
GOODS = {
    "Spices": 12,
    "Silk": 30,
    "Dates": 8,
    "Carpets": 22,
    "Incense": 14,
}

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


TREND_MARGIN = 0.10  # 10% away from the average counts as high or low


def price_trend(city, good):
    """'high', 'low' or 'average': this city's price against all four cities."""
    average = sum(prices[good]["buy"] for prices in CITIES.values()) / len(CITIES)
    price = CITIES[city][good]["buy"]
    if price >= average * (1 + TREND_MARGIN):
        return "high"
    if price <= average * (1 - TREND_MARGIN):
        return "low"
    return "average"
