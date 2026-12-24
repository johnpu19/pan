"""Robbers and worse on the road. The player chooses to fight, pay or flee."""

import random

from .caravan import caravan_cargo_total, lose_cargo
from .combat import fight, fight_scene
from .data import ALL_GOODS
from .enemies import with_article
from .money import format_money
from .roads import road_fight_result
from .utils import compute_total_stats
from .world import earn_rep, event_place, record_event

ESCORT_ENEMY_HEALTH = 0.5


def encounter_chance(player, travel):
    """Percent per step. A loaded caravan attracts more attention."""
    return travel["danger"] * 4 + min(10, caravan_cargo_total(player) // 3)


def roll_encounter(player, travel):
    if random.randint(1, 100) > encounter_chance(player, travel):
        return None

    enemies = ["Desert Bandit", "Ayyar"]
    if travel["danger"] >= 3:
        enemies.append("Ghul")
    enemy = random.choice(enemies)

    toll = None
    if enemy != "Ghul":
        cargo = player["caravan"]["cargo"]
        cargo_value = sum(ALL_GOODS.get(good, 0) * qty for good, qty in cargo.items())
        toll = 10 + cargo_value // 5

    travel["encounter"] = {"enemy": enemy, "toll": toll}

    if enemy == "Ghul":
        return "A ghul rises from the sand and blocks the road. It cannot be bribed."
    if enemy == "Ayyar":
        return f"One of the ayyarun steps onto the road and demands {format_money(toll)}."
    return f"A desert bandit blocks the road and demands {format_money(toll)}."


def flee_chance(player):
    return min(85, 40 + compute_total_stats(player)["agility"] * 3)


def _record(player, kind, text, enemy, **data):
    """Write "<player> <text> on the <road>." to the road's history."""
    record_event(
        kind,
        f"{player['name']} {text} on the {player['travel']['route_name']}.",
        player_id=player["id"],
        **event_place(player),
        data={"enemy": enemy, **data},
    )


def resolve_encounter(player, action):
    travel = player["travel"]
    encounter = travel["encounter"]

    if not encounter:
        return "Nobody is blocking your way."

    enemy = encounter["enemy"]

    if action == "RoadPay":
        toll = encounter["toll"]
        if toll is None:
            return f"The {enemy} has no use for money."
        if player["gold"] < toll:
            return f"You cannot pay {format_money(toll)}. Fight or flee!"
        player["gold"] -= toll
        travel["encounter"] = None
        _record(player, "encounter", f"paid off {with_article(enemy)}", enemy,
                outcome="paid", toll=toll)
        return f"You pay {format_money(toll)} and the {enemy} lets you pass."

    travel["encounter"] = None

    if action == "RoadFlee":
        if random.randint(1, 100) <= flee_chance(player):
            _record(player, "encounter", f"escaped {with_article(enemy)}", enemy,
                    outcome="escaped")
            return f"You escape the {enemy}!"

        damage = max(1, player["current_health"] // 5)
        player["current_health"] = max(1, player["current_health"] - damage)
        message = f"You get away from the {enemy}, but lose {damage} health."
        lost = lose_cargo(player, 0.25)
        _record(player, "encounter",
                f"barely got away from {with_article(enemy)}", enemy,
                outcome="hurt", cargo_lost=lost)
        return message + (f"\nCargo lost on the way: {lost}." if lost else "")

    opening = f"You stand and fight the {enemy} on the {travel['route_name']}."
    if travel["escort"]:
        opening = opening[:-1] + ", and your escort strikes first."
    result = fight(player, enemy, ESCORT_ENEMY_HEALTH if travel["escort"] else 1)

    if result.won:
        _record(player, "fight", f"drove off {with_article(enemy)}", enemy, won=True)
        notes = road_fight_result(player, with_article(enemy), won=True)
        for city_id in (travel["from"], travel["to"]):
            notes += earn_rep(player, city_id, 1)
        return fight_scene(player, result, opening, notes=notes)

    gold_lost = player["gold"] // 5
    player["gold"] -= gold_lost
    lost = lose_cargo(player, 0.5)
    _record(player, "fight", f"was robbed by {with_article(enemy)}", enemy,
            won=False, gold_lost=gold_lost, cargo_lost=lost)
    losses = [f"You lose {format_money(gold_lost)}."]
    if lost:
        losses.append(f"Cargo lost from your camels: {lost}.")
    losses += road_fight_result(player, with_article(enemy), won=False)
    return fight_scene(player, result, opening, losses=losses)
