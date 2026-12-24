"""The one place for player defaults and for upgrading old saves."""

from copy import deepcopy

from .data import GOODS
from .map import MAP
from .stats import DEFAULT_BASE_STATS
from .storage import load_save, write_save
from .utils import compute_total_stats
from .world import change_rep

MAX_MIGRATED_REP = 39  # the top of Known


DEFAULT_TRAVEL = {
    "active": False,
    "from": None,
    "to": None,
    "progress": 0,
    "distance": 0,
    "danger": 0,
    "route_name": None,
    "escort": False,
    "inn_rested": False,  # one free rest per journey, see caravanserai.py
    "inn_hosted": False,
    "encounter": None,  # {"enemy": name, "toll": dirhams or None}
}

DEFAULT_PLAYER = {
    "id": None,  # the id of the save
    "name": "Traveler",
    "city": "baghdad",
    "gold": 100,  # in dirhams, see money.py
    "level": 1,
    "xp": 0,
    "trade_xp": 0,
    "swift_journey": False,  # the next journey is a day shorter, see rooms.py
    "visit_trade_rep": 0,  # standing earned by trading since arriving here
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


def create_new_player(player_id, name="Traveler"):
    return normalize_player({"id": player_id, "name": name})


def load_player(save_id):
    """Returns (player, message), or None if there is no such save."""
    save = load_save(save_id)
    if save is None:
        return None

    data, message = save
    player = normalize_player({**data, "id": save_id})

    # Old saves had one reputation for the whole world. It becomes standing in
    # the current city. Saving right away makes sure this happens only once.
    if "reputation" in data:
        old_reputation = min(data["reputation"] or 0, MAX_MIGRATED_REP)
        change_rep(save_id, player["city"], old_reputation, name=player["name"])
        write_save(save_id, player, message)

    return player, message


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
