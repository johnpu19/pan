"""Herbs from the road, and the remedies and perfume made of them.

Herbs are found by travelling, without searching for them. Remedies heal or
protect on the road, never in a fight, and never change a stat. A remedy in the
bag is a copy, so editing recipes.toml never changes it.
"""

import random

from .artifacts import wears
from .caravan import (
    add_goods,
    caravan_free_space,
    describe_goods,
    pack_free_space,
    remember_cost,
)
from .caravanserai import has_workshop
from .money import format_money
from .recipes import load_remedies
from .utils import compute_total_stats
from .world import road_id

HERB_CHANCE = 50  # percent per day on the road
MAX_HERBS_PER_JOURNEY = 2
MAX_REMEDIES = 3
HAKIM_CITY = "baghdad"
HAKIM_COST = 5  # for each remedy or bottle; free in your own Workshop
PERFUME_HERBS = {"Damask Rose": 2}

ROAD_HERBS = {
    "baghdad-mosul": "Black Seed",
    "aleppo-damascus": "Wild Thyme",
    "aleppo-mosul": "Liquorice",
    "damascus-mosul": "Wormwood",
}
# The long road between Baghdad and Damascus has one at each end.
LONG_ROAD = "baghdad-damascus"
LONG_ROAD_HERBS = {"baghdad": "Camomile", "damascus": "Damask Rose"}

_dice = random.Random()  # its own dice, so herbs never change what else is rolled


# ── Finding them ──


def herb_here(travel):
    """The herb that grows where the player is on the road."""
    road = road_id(travel["from"], travel["to"])
    if road != LONG_ROAD:
        return ROAD_HERBS[road]
    first_half = travel["progress"] * 2 <= travel["distance"]
    return LONG_ROAD_HERBS[travel["from"] if first_half else travel["to"]]


def give_herb(player):
    herb = herb_here(player["travel"])
    player["herbs"][herb] += 1
    return f"You pick a little {herb}."


def find_herb(player):
    """Sometimes one herb on a day of travel. Returns lines."""
    travel = player["travel"]
    if travel["herbs_found"] >= MAX_HERBS_PER_JOURNEY or _dice.randint(1, 100) > HERB_CHANCE:
        return []
    travel["herbs_found"] += 1
    return [give_herb(player)]


# ── Making remedies and perfume ──


def herb_cost(player):
    """What making one thing costs here, or None where it cannot be done."""
    if player["travel"]["active"]:
        return 0 if has_workshop(player) else None
    return HAKIM_COST if player["city"] == HAKIM_CITY else None


def remedies_here(player):
    """The remedies that can be made where the player is, with what is missing."""
    if herb_cost(player) is None:
        return []
    return [
        {**remedy, "missing": _missing(player, remedy["needs"])}
        for remedy in load_remedies()[0]
        if not remedy["page"]
        or (remedy["name"] in player["pages_found"] and wears(player, "herbal"))
    ]


def _missing(player, needs):
    return {
        herb: quantity - player["herbs"][herb]
        for herb, quantity in needs.items()
        if quantity > player["herbs"][herb]
    }


def _pay(player, needs, cost):
    for herb, quantity in needs.items():
        player["herbs"][herb] -= quantity
    player["gold"] -= cost


def make_remedy(player, name):
    remedy = next((r for r in remedies_here(player) if r["name"] == name), None)
    if remedy is None:
        return "You cannot make that here."
    if len(player["remedies"]) >= MAX_REMEDIES:
        return f"You already carry {MAX_REMEDIES} remedies. Use one or pour one away first."
    if remedy["missing"]:
        return f"You still need {describe_goods(remedy['missing'])}."
    cost = herb_cost(player)
    if player["gold"] < cost:
        return f"The hakim asks {format_money(cost)} for making it."

    _pay(player, remedy["needs"], cost)
    player["remedies"].append(
        {key: remedy[key] for key in ("name", "effect", "heals", "text")}
    )
    return f"You now carry {remedy['name']}. It {remedy['text']}."


def make_perfume(player, quantity):
    cost = herb_cost(player)
    if cost is None:
        return "Perfume is made with the hakim in Baghdad or in your own Workshop."
    needs = {herb: each * quantity for herb, each in PERFUME_HERBS.items()}
    missing = _missing(player, needs)
    if missing:
        return f"You still need {describe_goods(missing)}."
    space = pack_free_space(player) + caravan_free_space(player)
    if quantity > space:
        return f"You only have room for {space} more unit(s). Camels carry more."
    cost *= quantity
    if player["gold"] < cost:
        return f"The hakim asks {format_money(cost)} for that."

    _pay(player, needs, cost)
    remember_cost(player, "Perfume", quantity, cost)
    add_goods(player, "Perfume", quantity)
    return f"You make {quantity} Perfume. Every souq buys it."


# ── Using them ──


def _take(player, matches):
    """Remove the first remedy that matches from the bag and return it, or None."""
    for number, remedy in enumerate(player["remedies"]):
        if matches(remedy):
            return player["remedies"].pop(number)
    return None


def use_remedy(player, name):
    """Healing by hand. actions.py refuses it while someone blocks the road."""
    if not any(r["name"] == name for r in player["remedies"]):
        return "You carry no such remedy."
    max_health = compute_total_stats(player)["max_health"]
    if player["current_health"] >= max_health:
        return "You are already at full health."
    remedy = _take(player, lambda r: r["name"] == name and r["effect"] == "heal")
    if remedy is None:
        return f"{name} works by itself when you need it."

    healed = round(max_health * remedy["heals"] / 100)
    player["current_health"] = min(max_health, player["current_health"] + healed)
    return f"You take the {name}. Health: {player['current_health']} / {max_health}."


def discard_remedy(player, name):
    if _take(player, lambda remedy: remedy["name"] == name) is None:
        return "You carry no such remedy."
    return f"You pour away the {name}."


def use_protection(player, danger):
    """Use up a remedy against this danger. Returns its name, or None."""
    remedy = _take(player, lambda r: r["effect"] == danger)
    return remedy["name"] if remedy else None
