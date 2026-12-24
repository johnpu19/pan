"""Moving prices: trade pushes a good's price in one city, for every player.

Pressure is counted in units: each unit bought adds one, each unit sold takes
one off. It fades back to 0, worked out when the price is read; nothing ticks.
"""

import time

from .data import CITIES, CRAFTED
from .storage import execute

UNITS_PER_PERCENT = 4
MAX_PERCENT = 10  # at 15, one flooded market makes Baghdad to Mosul worthless
RECOVERY_PERCENT_PER_DAY = 5
TREND_MARGIN = 0.10  # 10% away from the average counts as high or low

MAX_PRESSURE = MAX_PERCENT * UNITS_PER_PERCENT
DAY = 24 * 60 * 60


def get_pressure(city, good):
    row = execute(
        "SELECT pressure, updated_at FROM price_state WHERE city_id = ? AND good = ?",
        (city, good),
    ).fetchone()
    if row is None:
        return 0

    pressure, updated_at = row
    elapsed = max(0, int(time.time()) - updated_at)
    faded = elapsed * RECOVERY_PERCENT_PER_DAY * UNITS_PER_PERCENT // DAY
    if pressure > 0:
        return max(0, pressure - faded)
    return min(0, pressure + faded)


def _limit(pressure):
    return max(-MAX_PRESSURE, min(MAX_PRESSURE, pressure))


def _factor(pressure):
    return 1 + pressure / (UNITS_PER_PERCENT * 100)


def price_factor(city, good):
    """What the normal price is multiplied by right now, 0.9 to 1.1."""
    return _factor(get_pressure(city, good))


def percent_from_normal(city, good):
    """Whole percent above (+) or below (-) the normal price."""
    return round(get_pressure(city, good) / UNITS_PER_PERCENT)


def trade_total(city, good, normal_price, change):
    """Price of a whole trade. change is +units bought or -units sold.

    Every unit is charged at the price on its way up or down, so that one big
    trade costs the same as many small ones.
    """
    start = get_pressure(city, good)
    step = 1 if change > 0 else -1
    units = abs(change)
    # Past the limit every unit has the same price, so huge numbers stay cheap.
    moving = min(units, MAX_PRESSURE * 2)
    factors = sum(
        _factor((_limit(start + step * n) + _limit(start + step * (n + 1))) / 2)
        for n in range(moving)
    )
    factors += (units - moving) * _factor(step * MAX_PRESSURE)
    return round(normal_price * factors)


def move_price(city, good, change):
    """Record a trade: +units bought or -units sold."""
    execute(
        "INSERT INTO price_state (city_id, good, pressure, updated_at) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (city_id, good) DO UPDATE "
        "SET pressure = excluded.pressure, updated_at = excluded.updated_at",
        (city, good, _limit(get_pressure(city, good) + change), int(time.time())),
    )


def price_trend(city, good):
    """'high', 'low' or 'average': today's price against all four cities."""
    prices = {
        c: (CRAFTED[good] if good in CRAFTED else CITIES[c][good]["buy"])
        * price_factor(c, good)
        for c in CITIES
    }
    average = sum(prices.values()) / len(prices)
    if prices[city] >= average * (1 + TREND_MARGIN):
        return "high"
    if prices[city] <= average * (1 - TREND_MARGIN):
        return "low"
    return "average"
