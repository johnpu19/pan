"""The one place for player defaults and for upgrading old saves."""

from copy import deepcopy

from .data import GOODS
from .map import MAP
from .stats import DEFAULT_BASE_STATS
from .utils import compute_total_stats


DEFAULT_TRAVEL = {
    "active": False,
    "from": None,
    "to": None,
    "progress": 0,
    "distance": 0,
    "danger": 0,
    "route_name": None,
    "escort": False,
    "encounter": None,  # {"enemy": name, "toll": dirhams or None}
}

DEFAULT_PLAYER = {
    "name": "Traveler",
    "city": "baghdad",
    "gold": 100,  # in dirhams, see money.py
    "reputation": 0,
    "level": 1,
    "xp": 0,
    "trade_xp": 0,
    "base_stats": DEFAULT_BASE_STATS,
    "trade_inventory": {good: 0 for good in GOODS},
    "owned_items": {},
    "inventory_ids": [],
    "equipment": {
        "weapon": None,
        "head": None,
        "chest": None,
        "ring_1": None,
        "ring_2": None,
    },
    "caravan": {"camels": 0, "cargo": {}},
    "travel": DEFAULT_TRAVEL,
}


def create_new_player(name="Traveler"):
    return normalize_player({"name": name})


def normalize_player(data):
    """Fill in missing fields and repair values, so old saves keep working."""
    player = deepcopy(DEFAULT_PLAYER)

    for key, value in data.items():
        if value is None:
            continue
        if key in ("base_stats", "trade_inventory", "equipment", "caravan", "travel"):
            player[key].update(value)
        elif key in player:
            player[key] = value

    # Very old saves kept these directly on the player.
    if "base_stats" not in data:
        for stat in ("strength", "intellect"):
            if stat in data:
                player["base_stats"][stat] = data[stat]

    player["city"] = str(player["city"]).lower()
    if player["city"] not in MAP:
        player["city"] = "baghdad"

    if player["caravan"]["cargo"] is None:
        player["caravan"]["cargo"] = {}

    max_health = compute_total_stats(player)["max_health"]
    health = data.get("current_health")
    if health is None:
        health = data.get("health", max_health)
    player["current_health"] = max(1, min(health, max_health))

    return player
