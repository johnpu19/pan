"""Named bandits: a few at a time, shared by all players.

Each has a home road and one trait, and stays until someone beats him. A day
later a new one takes his place, worked out when bandits are read.
"""

import random
import time

from .enemies import Enemy
from .map import MAP
from .storage import execute
from .world import record_event, road_id

BANDIT_COUNT = 3
REPLACE_SECONDS = 24 * 60 * 60

NAMES = (
    "Zahir the Grey", "Harun One-Eye", "Salim the Fox", "Qasim of the Dunes",
    "Jabir Long-Knife", "Idris the Crow", "Rashid Red-Sash", "Nasir Half-Moon",
    "Tariq the Tall", "Faris Sandfoot", "Ghalib the Wolf", "Murad the Quiet",
    "Shahin the Hawk", "Kamil Nine-Fingers", "Luqman the Owl", "Wasim Black-Sash",
    "Hamdan the Jackal", "Sabir Dust-Cloak",
)

# Stronger than a desert bandit: without gear a new character wins about half
# the fights against a Tough one, and most against the others.
HEALTH = 60
DAMAGE = (6, 10)

TOUGH_HEALTH = 1.4
FIERCE_DAMAGE = 2
QUICK_DODGE = 25
GREEDY_TOLL = 2
WATCHFUL_FLEE = 25  # taken off the chance to flee, in percent

TRAITS = {
    "Tough": "40% more health",
    "Fierce": "hits harder",
    "Quick": "dodges more often",
    "Greedy": "asks double the toll",
    "Watchful": "harder to flee from",
}

# Its own dice, so new bandits never depend on what else is being rolled.
_dice = random.Random()


def all_roads():
    return sorted({road_id(a, b) for a, data in MAP.items() for b in data["connections"]})


def _read(where, parameters=()):
    rows = execute(
        f"SELECT id, name, road_id, trait FROM bandits WHERE {where} ORDER BY id",
        parameters,
    ).fetchall()
    return [
        {"id": id_, "name": name, "road_id": road, "trait": trait,
         "trait_text": TRAITS[trait]}
        for id_, name, road, trait in rows
    ]


def living_bandits():
    """Everyone still at large, after filling the places that are free again."""
    now = int(time.time())
    living = _read("beaten_at IS NULL")
    recent = _read("beaten_at > ?", (now - REPLACE_SECONDS,))
    free_places = BANDIT_COUNT - len(living) - len(recent)
    if free_places <= 0:
        return living

    roads = [r for r in all_roads() if r not in {b["road_id"] for b in living}]
    names = [n for n in NAMES if n not in {b["name"] for b in living + recent}]
    for road, name in zip(_dice.sample(roads, free_places), _dice.sample(names, free_places)):
        execute(
            "INSERT INTO bandits (name, road_id, trait, appeared_at) VALUES (?, ?, ?, ?)",
            (name, road, _dice.choice(list(TRAITS)), now),
        )
    return _read("beaten_at IS NULL")


def bandit_on(road):
    """The bandit whose home is this road, or None."""
    return next((b for b in living_bandits() if b["road_id"] == road), None)


def is_at_large(bandit_id):
    return bool(_read("id = ? AND beaten_at IS NULL", (bandit_id,)))


def bandit_enemy(name, trait):
    """The trait only changes his own fight. His loot is a desert bandit's."""
    enemy = Enemy(
        name=name,
        max_health=HEALTH,
        damage_min=DAMAGE[0],
        damage_max=DAMAGE[1],
        dodge_chance=8,
        gold_min=20,
        gold_max=50,
        xp=20,
    )
    enemy.kind = "Desert Bandit"
    if trait == "Tough":
        enemy.health = enemy.max_health = round(enemy.max_health * TOUGH_HEALTH)
    elif trait == "Fierce":
        enemy.damage_min += FIERCE_DAMAGE
        enemy.damage_max += FIERCE_DAMAGE
    elif trait == "Quick":
        enemy.dodge_chance = QUICK_DODGE
    return enemy


def beat_bandit(player, bandit_id, name):
    """He is gone, and both end cities hear about it."""
    execute(
        "UPDATE bandits SET beaten_at = ? WHERE id = ?", (int(time.time()), bandit_id)
    )
    travel = player["travel"]
    for city_id in (travel["from"], travel["to"]):
        record_event(
            "bandit",
            f"{player['name']} beat {name} on the {travel['route_name']}.",
            player_id=player["id"],
            city_id=city_id,
            data={"bandit_id": bandit_id, "road_id": road_id(travel["from"], travel["to"])},
        )
