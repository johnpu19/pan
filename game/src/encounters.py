"""Robbers and worse on the road. The player chooses to fight, pay or flee."""

import random

from .artifacts import CARGO_FACTOR, TOLL_FACTOR, find_treasure, wears
from .bandits import (
    GREEDY_TOLL,
    WATCHFUL_FLEE,
    bandit_enemy,
    bandit_on,
    beat_bandit,
    is_at_large,
)
from .caravan import caravan_cargo_total, describe_goods, lose_cargo
from .combat import fight, fight_scene
from .contracts import bounty_done
from .data import ALL_GOODS
from .enemies import a_foe, foe_first, the_foe
from .money import format_money
from .roads import road_fight_result
from .stolen import bandit_takes, return_stolen_goods
from .utils import compute_total_stats
from .world import earn_rep, event_place, record_event, road_id

ESCORT_ENEMY_HEALTH = 0.5
BANDIT_SHARE = 1 / 3  # of the encounters on a named bandit's road


def encounter_chance(player, travel):
    """Percent per step. A loaded caravan attracts more attention."""
    return travel["danger"] * 4 + min(10, caravan_cargo_total(player) // 3)


def roll_encounter(player, travel):
    if random.randint(1, 100) > encounter_chance(player, travel):
        return None

    bandit = bandit_on(road_id(travel["from"], travel["to"]))
    if bandit and random.random() < BANDIT_SHARE:
        return _meet_bandit(player, bandit)

    enemies = ["Desert Bandit", "Ayyar"]
    if travel["danger"] >= 3:
        enemies.append("Ghul")
    enemy = random.choice(enemies)

    toll = None if enemy == "Ghul" else _toll(player)
    travel["encounter"] = {"enemy": enemy, "toll": toll}

    if enemy == "Ghul":
        return "A ghul rises from the sand and blocks the road. It cannot be bribed."
    if enemy == "Ayyar":
        return f"One of the ayyarun steps onto the road and demands {format_money(toll)}."
    return f"A desert bandit blocks the road and demands {format_money(toll)}."


def _toll(player):
    cargo = player["caravan"]["cargo"]
    cargo_value = sum(ALL_GOODS.get(good, 0) * qty for good, qty in cargo.items())
    toll = 10 + cargo_value // 5
    return round(toll * TOLL_FACTOR) if wears(player, "toll") else toll


def _meet_bandit(player, bandit):
    toll = _toll(player) * (GREEDY_TOLL if bandit["trait"] == "Greedy" else 1)
    player["travel"]["encounter"] = {
        "enemy": "Desert Bandit",
        "toll": toll,
        "bandit": bandit["id"],
        "name": bandit["name"],
        "trait": bandit["trait"],
    }
    return f"{bandit['name']} blocks the road and demands {format_money(toll)}."


def hunt(player):
    """Go looking for the bandit of this road instead of waiting for him."""
    travel = player["travel"]
    if not travel["active"]:
        return "You can only hunt a bandit on his road."
    if travel["hunted"]:
        return "You have already hunted on this journey."
    bandit = bandit_on(road_id(travel["from"], travel["to"]))
    if bandit is None:
        return "No named bandit lives on this road."

    travel["hunted"] = True
    return f"You follow the tracks of {bandit['name']}.\n{_meet_bandit(player, bandit)}"


def flee_chance(player):
    chance = min(85, 40 + compute_total_stats(player)["agility"] * 3)
    encounter = player["travel"]["encounter"] or {}
    if encounter.get("trait") == "Watchful":
        chance = max(5, chance - WATCHFUL_FLEE)
    return chance


def _record(player, kind, text, enemy, **data):
    """Write "<player> <text> on the <road>." to the road's history."""
    record_event(
        kind,
        f"{player['name']} {text} on the {player['travel']['route_name']}.",
        player_id=player["id"],
        **event_place(player),
        data={"enemy": enemy, **data},
    )


def _rob(player, fraction, bandit_id):
    """Take cargo from the camels. A named bandit keeps it. Returns a description."""
    if wears(player, "cargo"):
        fraction *= CARGO_FACTOR
    lost = lose_cargo(player, fraction)
    if bandit_id:
        bandit_takes(bandit_id, player["id"], lost)
    return describe_goods(lost)


def resolve_encounter(player, action):
    travel = player["travel"]
    encounter = travel["encounter"]

    if not encounter:
        return "Nobody is blocking your way."

    bandit_id = encounter.get("bandit")
    enemy = encounter.get("name") or encounter["enemy"]

    if bandit_id and not is_at_large(bandit_id):
        travel["encounter"] = None
        return f"Someone else has beaten {enemy} in the meantime. The road is clear."

    if action == "RoadPay":
        toll = encounter["toll"]
        if toll is None:
            return f"{foe_first(enemy)} has no use for money."
        if player["gold"] < toll:
            return f"You cannot pay {format_money(toll)}. Fight or flee!"
        player["gold"] -= toll
        travel["encounter"] = None
        _record(player, "encounter", f"paid off {a_foe(enemy)}", enemy,
                outcome="paid", toll=toll)
        return f"You pay {format_money(toll)} and {the_foe(enemy)} lets you pass."

    chance = flee_chance(player)  # his trait counts, so before he is cleared
    travel["encounter"] = None

    if action == "RoadFlee":
        if random.randint(1, 100) <= chance:
            _record(player, "encounter", f"escaped {a_foe(enemy)}", enemy,
                    outcome="escaped")
            return f"You escape {the_foe(enemy)}!"

        damage = max(1, player["current_health"] // 5)
        player["current_health"] = max(1, player["current_health"] - damage)
        message = f"You get away from {the_foe(enemy)}, but lose {damage} health."
        lost = _rob(player, 0.25, bandit_id)
        _record(player, "encounter",
                f"barely got away from {a_foe(enemy)}", enemy,
                outcome="hurt", cargo_lost=lost)
        if lost:
            message += f"\nCargo lost on the way: {lost}."
            message += f" {enemy} keeps it until he is beaten." if bandit_id else ""
        return message

    opening = f"You stand and fight {the_foe(enemy)} on the {travel['route_name']}."
    if travel["escort"]:
        opening = opening[:-1] + ", and your escort strikes first."
    result = fight(
        player,
        encounter["enemy"],
        ESCORT_ENEMY_HEALTH if travel["escort"] else 1,
        bandit_enemy(enemy, encounter["trait"]) if bandit_id else None,
    )

    if result.won:
        _record(player, "fight", f"drove off {a_foe(enemy)}", enemy, won=True)
        if bandit_id:
            beat_bandit(player, bandit_id, enemy)
        notes = []
        if bandit_id:
            notes += bounty_done(player, bandit_id)
            notes += return_stolen_goods(player, bandit_id)
            notes += find_treasure(player, "bandit")
        notes += road_fight_result(player, a_foe(enemy), won=True, tell=not bandit_id)
        for city_id in (travel["from"], travel["to"]):
            notes += earn_rep(player, city_id, 1)
        return fight_scene(player, result, opening, notes=notes)

    gold_lost = player["gold"] // 5
    player["gold"] -= gold_lost
    lost = _rob(player, 0.5, bandit_id)
    _record(player, "fight", f"was robbed by {a_foe(enemy)}", enemy,
            won=False, gold_lost=gold_lost, cargo_lost=lost)
    losses = [f"You lose {format_money(gold_lost)}."]
    if lost:
        losses.append(f"Cargo lost from your camels: {lost}.")
        if bandit_id:
            losses.append(f"{enemy} keeps it until he is beaten.")
    losses += road_fight_result(player, a_foe(enemy), won=False)
    return fight_scene(player, result, opening, losses=losses)
