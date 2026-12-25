"""Old ruins beside the road: one optional stop per journey.

Searching can bring materials, a herb or rarely something better, and it gives
robbers one more chance to find the player.
"""

import random

from .artifacts import find_treasure
from .caravan import describe_goods
from .caravanserai import at_halfway
from .data import MATERIALS
from .encounters import roll_encounter
from .herbs import give_herb
from .world import event_place, record_event

FINDS = {"materials": 45, "herb": 30, "nothing": 25}
MAX_MATERIALS = 3

_dice = random.Random()  # its own dice, so ruins never change what else is rolled


def missing_to_explore(player):
    """Why the player cannot search ruins here, or None."""
    travel = player["travel"]
    if not travel["active"]:
        return "Ruins are only found on the road."
    if travel["explored"]:
        return "You have already searched the ruins on this journey."
    if not 0 < travel["progress"] < travel["distance"] or at_halfway(player):
        return "There are no ruins here."
    return None


def can_explore(player):
    return missing_to_explore(player) is None and not player["travel"]["encounter"]


def explore(player):
    missing = missing_to_explore(player)
    if missing:
        return missing

    travel = player["travel"]
    travel["explored"] = True
    record_event(
        "ruins",
        f"{player['name']} searched old ruins on the {travel['route_name']}.",
        player_id=player["id"],
        **event_place(player),
    )
    lines = ["You climb over fallen walls and look around."]
    lines += find_treasure(player, "ruins") or [_small_find(player)]

    robbers = roll_encounter(player, travel)
    return "\n".join(lines + ([robbers] if robbers else []))


def _small_find(player):
    find = _dice.choices(list(FINDS), list(FINDS.values()))[0]
    if find == "materials":
        found = {_dice.choice(list(MATERIALS)): _dice.randint(1, MAX_MATERIALS)}
        for material, quantity in found.items():
            player["materials"][material] += quantity
        return f"Under the dust lies something useful: {describe_goods(found)}."
    if find == "herb":
        return f"Something grows between the stones. {give_herb(player)}"
    return "Only lizards and old stones. The view is good, though."
