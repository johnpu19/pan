"""Rooms in a caravanserai. Level decides how many, standing decides which.

Rooms open options and never add combat stats. The checks that the player is
standing at their own inn are in caravanserai.py.
"""

import random
import time

from .data import CITIES
from .map import MAP
from .levels import ROOM_LEVELS
from .prices import percent_from_normal
from .roads import all_road_dangers
from .storage import execute

KNOWN, RESPECTED, HONOURED = 15, 40, 75

WAREHOUSE_SPACE = 50
SWIFT_DAYS = 1  # how much shorter Stables make the next journey
SILK_PER_ROBE = 2
HOST_COST = 60
HOST_STANDING = 1
GARDEN_TITLE = "Keeper of the Garden"

ROOMS = {
    "Warehouse": {
        "standing": KNOWN,
        "cost": 400,
        "text": f"{WAREHOUSE_SPACE} more storage",
    },
    "Stables": {
        "standing": KNOWN,
        "cost": 400,
        "text": "after a stop here, your next journey is a day shorter",
    },
    "Barracks": {
        "standing": RESPECTED,
        "cost": 800,
        "text": "a free escort from here to the end of the journey",
    },
    "Workshop": {
        "standing": RESPECTED,
        "cost": 800,
        "text": f"turns {SILK_PER_ROBE} Silk into 1 robe; robes sell well everywhere. Makes every recipe and remedy too",
    },
    "Majlis": {
        "standing": HONOURED,
        "cost": 1500,
        "text": "hear a true rumour on arrival, and host guests",
    },
    "Garden": {
        "standing": HONOURED,
        "cost": 1500,
        "text": "a place of beauty, and a title for you",
    },
}


def room_slots(player):
    return sum(player["level"] >= level for level in ROOM_LEVELS)


def get_rooms(player_id):
    """Names of the rooms in this player's inn, oldest first."""
    rows = execute(
        "SELECT room FROM caravanserai_rooms WHERE player_id = ? ORDER BY built_at, room",
        (player_id,),
    ).fetchall()
    return [room for (room,) in rows]


def add_room(player_id, room):
    execute(
        "INSERT INTO caravanserai_rooms (player_id, room, built_at) VALUES (?, ?, ?)",
        (player_id, room, int(time.time())),
    )


def remove_room(player_id, room):
    execute(
        "DELETE FROM caravanserai_rooms WHERE player_id = ? AND room = ?",
        (player_id, room),
    )


def player_title(player):
    return GARDEN_TITLE if "Garden" in get_rooms(player["id"]) else None


def stop_effects(player, rooms):
    """What the rooms do by themselves when the owner stops. Returns lines."""
    lines = []
    if "Stables" in rooms and not player["swift_journey"]:
        player["swift_journey"] = True
        lines.append("Fresh camels are ready: your next journey is one day shorter.")
    if "Barracks" in rooms and not player["travel"]["escort"]:
        player["travel"]["escort"] = True
        lines.append("Your guards escort you for the rest of this journey.")
    return lines


def unusual_prices_and_roads():
    """Every price and road that is not as usual right now, one line each."""
    rumours = []
    for city, prices in CITIES.items():
        for good in prices:
            percent = percent_from_normal(city, good)
            if percent:
                side = "above" if percent > 0 else "below"
                rumours.append(
                    f"{good} sells {abs(percent)}% {side} normal in {MAP[city]['name']}"
                )
    for road, (danger, _) in all_road_dangers().items():
        start, end = road.split("-")
        usual = MAP[start]["connections"][end]["danger"]
        if danger != usual:
            change = "more dangerous" if danger > usual else "safer"
            rumours.append(
                f"the road between {MAP[start]['name']} and {MAP[end]['name']} "
                f"is {change} than usual"
            )
    return rumours


def true_rumour():
    """One line about a price or a road that is not as usual right now."""
    rumours = unusual_prices_and_roads()
    if not rumours:
        return "Your guests agree: prices and roads are all as usual."
    return f"A guest in your majlis tells you: {random.choice(rumours)}."
