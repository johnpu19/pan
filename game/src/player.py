"""The one place for player defaults and for upgrading old saves."""

import time
from copy import deepcopy

from .data import GOODS, HERBS, MATERIALS
from .map import MAP
from .stats import DEFAULT_BASE_STATS
from .storage import all_saves, load_save, write_save
from .utils import compute_total_stats
from .world import change_rep

MAX_NAME_LENGTH = 30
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
    "hunted": False,  # one hunt per journey, see encounters.py
    "herbs_found": 0,  # at most two per journey, see herbs.py
    "explored": False,  # one ruin per journey, see ruins.py
    "camped": False,  # one campfire per journey, see campfire.py
    "camp": None,  # tonight's scene, until the player travels on
    "encounter": None,  # {"enemy", "toll"} and for named bandits "bandit", "name", "trait"
}

# What the player has done since arriving in this city, see activities.py.
# The texts stay readable until they leave.
DEFAULT_VISIT = {
    "rumour": None,
    "alms": False,
    "hammam": False,
    "library": None,
    "sharpened": False,
    "haggle": None,  # {"good", "won"}
    "warehouse": False,  # the fee is paid
    "toll": None,  # "won" or "lost"
    "tavern": None,
    "guide": None,  # the city the guide leads to
}

DEFAULT_PLAYER = {
    "id": None,  # the id of the save
    "name": "Traveler",
    "last_played": 0,  # unix seconds, 0 for saves from before this was kept
    "city": "baghdad",
    "gold": 100,  # in dirhams, see money.py
    "level": 1,
    "xp": 0,
    "trade_xp": 0,
    "campfires_seen": [],  # titles from campfire.toml, oldest first
    "paid": {},  # average dirhams paid per unit of each good, see caravan.py
    "artifacts_found": [],  # names from artifacts.toml, also of those sold since
    "pages_found": [],  # remedies learned from the Lost Herbal, see artifacts.py
    "swift_journey": False,  # the next journey is a day shorter, see rooms.py
    "visit_trade_rep": 0,  # standing earned by trading since arriving here
    "base_stats": DEFAULT_BASE_STATS,
    "trade_inventory": {good: 0 for good in GOODS},
    "materials": {material: 0 for material in MATERIALS},
    "herbs": {herb: 0 for herb in HERBS},
    "remedies": [],  # copies from recipes.toml, see herbs.py
    "owned_items": {},
    "inventory_ids": [],
    "equipment": {
        "weapon": None,
        "head": None,
        "chest": None,
        "ring_1": None,
        "ring_2": None,
        "artifact": None,
    },
    "caravan": {"camels": 0, "cargo": {}},
    "travel": DEFAULT_TRAVEL,
    "visit": DEFAULT_VISIT,
}


def create_new_player(player_id, name="Traveler"):
    return normalize_player({"id": player_id, "name": name})


def clean_name(name):
    """The name as it will be stored, or "" if there is nothing usable in it."""
    printable = "".join(c if c.isprintable() else " " for c in name or "")
    return " ".join(printable.split())[:MAX_NAME_LENGTH].strip()


def list_characters():
    """Every saved character for the start screen, last played first."""
    characters = []
    for save_id, data, latest_event in all_saves():
        player = normalize_player({**data, "id": save_id})
        travel = player["travel"]
        place = MAP[player["city"]]["name"]
        if travel["active"]:
            place = f"on the {travel['route_name']} to {MAP[travel['to']]['name']}"
        characters.append(
            {
                "id": save_id,
                "name": player["name"],
                "level": player["level"],
                "place": place,
                "played_at": player["last_played"] or latest_event or 0,
            }
        )
    characters.sort(key=lambda character: character["played_at"], reverse=True)
    for character in characters:
        played_at = character["played_at"]
        character["last_played"] = (
            time.strftime("%d %b %Y, %H:%M", time.localtime(played_at))
            if played_at
            else "never"
        )
    return characters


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
        if key in ("base_stats", "trade_inventory", "materials", "herbs", "equipment",
                   "caravan", "travel", "visit"):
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
