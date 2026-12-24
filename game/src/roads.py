"""Roads remember: fights make them safer or more dangerous for everyone.

A road's danger offset moves one step back toward 0 for every day since it
was last changed. That is worked out when the road is read; nothing ticks.
"""

import time

from .map import MAP
from .storage import execute
from .world import record_event, road_id

MIN_OFFSET = -1
MAX_OFFSET = 2
MIN_DANGER = 1
MAX_DANGER = 5
DECAY_SECONDS = 24 * 60 * 60


def get_danger_offset(road):
    row = execute(
        "SELECT danger_offset, updated_at FROM road_state WHERE road_id = ?", (road,)
    ).fetchone()
    if row is None:
        return 0

    offset, updated_at = row
    steps = max(0, int(time.time()) - updated_at) // DECAY_SECONDS
    if offset > 0:
        return max(0, offset - steps)
    return min(0, offset + steps)


def is_guarded(road):
    """True while any caravanserai on this road has guards."""
    row = execute(
        "SELECT 1 FROM caravanserais WHERE road_id = ? AND guarded_until > ? LIMIT 1",
        (road, int(time.time())),
    ).fetchone()
    return row is not None


def effective_danger(city_a, city_b):
    """Returns (danger, offset) for the road between two connected cities.

    Guards take one step off the danger, and off the offset that is shown.
    They are never written to road_state.
    """
    road = road_id(city_a, city_b)
    base = MAP[city_a]["connections"][city_b]["danger"]
    offset = get_danger_offset(road)
    danger = max(MIN_DANGER, min(MAX_DANGER, base + offset))
    if danger > MIN_DANGER and is_guarded(road):
        return danger - 1, offset - 1
    return danger, offset


def all_road_dangers():
    """{road_id: (danger, offset)} for every road on the map."""
    return {
        road_id(city, other): effective_danger(city, other)
        for city, data in MAP.items()
        for other in data["connections"]
    }


def change_danger_offset(road, delta):
    """Move the offset, within its limits. Returns True if it changed."""
    before = get_danger_offset(road)
    after = max(MIN_OFFSET, min(MAX_OFFSET, before + delta))
    if after == before:
        return False

    execute(
        "INSERT INTO road_state (road_id, danger_offset, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT (road_id) DO UPDATE "
        "SET danger_offset = excluded.danger_offset, updated_at = excluded.updated_at",
        (road, after, int(time.time())),
    )
    return True


def road_fight_result(player, enemy_text, won, tell=True):
    """Make the road safer after a win, more dangerous after a robbery.

    When the road really changes, both end cities hear about it, unless tell is
    False because they already have better news.
    """
    travel = player["travel"]
    road = road_id(travel["from"], travel["to"])
    if not change_danger_offset(road, -1 if won else 1):
        return []

    route = travel["route_name"]
    if won:
        news = f"The {route} has been quiet since {player['name']} drove off {enemy_text}."
        line = f"The {route} is safer now."
    else:
        news = (
            f"Robbers grow bolder on the {route} after {player['name']} "
            f"was robbed by {enemy_text}."
        )
        line = f"The {route} is more dangerous now."

    for city_id in (travel["from"], travel["to"]) if tell else ():
        record_event(
            "road",
            news,
            player_id=player["id"],
            city_id=city_id,
            data={"road_id": road, "offset": get_danger_offset(road)},
        )
    return [line]
