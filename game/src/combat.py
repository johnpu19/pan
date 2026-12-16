import random

from .enemies import ENEMY_GENERATORS, LOOT_TABLES
from .items import create_item_instance, get_template
from .levels import add_xp
from .money import format_money
from .utils import compute_total_stats


def _attack(hit_chance, dodge_chance, damage_min, damage_max, armor):
    """Returns "miss", "dodge" or the damage done (always at least 1)."""
    if random.randint(1, 100) > hit_chance:
        return "miss"
    if random.randint(1, 100) <= dodge_chance:
        return "dodge"
    return max(random.randint(damage_min, damage_max) - armor, 1)


def _collect_rewards(player, enemy, luck):
    gold = random.randint(enemy.gold_min, enemy.gold_max)
    reputation = random.randint(enemy.rep_min, enemy.rep_max)

    player["gold"] += gold
    player["reputation"] += reputation

    log = [f"You earned {format_money(gold)} and {reputation} reputation."]
    log += add_xp(player, enemy.xp)

    if random.randint(1, 100) <= 25 + luck * 2:
        item = create_item_instance(random.choice(LOOT_TABLES[enemy.name]))
        player["owned_items"][item["instance_id"]] = item
        player["inventory_ids"].append(item["instance_id"])
        log.append(f"You found: {get_template(item['template_id'])['name']}!")
    else:
        log.append("No item dropped.")

    return log


def fight(player, enemy_name, enemy_health_factor=1):
    """Fight to the end. Returns (won, log lines). A loser is left at 1 health."""
    enemy = ENEMY_GENERATORS[enemy_name]()
    enemy.health = round(enemy.health * enemy_health_factor)

    stats = compute_total_stats(player)
    log = []

    while True:
        result = _attack(
            stats["hit_chance"],
            enemy.dodge_chance,
            stats["damage_min"] + stats["strength"],
            stats["damage_max"] + stats["strength"],
            enemy.armor,
        )
        if result == "miss":
            log.append(f"You miss the {enemy.name}!")
        elif result == "dodge":
            log.append(f"The {enemy.name} dodges your attack!")
        else:
            enemy.health -= result
            log.append(
                f"You hit the {enemy.name} for {result} damage! "
                f"(Enemy HP: {max(enemy.health, 0)})"
            )

        if enemy.health <= 0:
            log.append(f"You defeated the {enemy.name}!")
            log += _collect_rewards(player, enemy, stats["luck"])
            return True, log

        result = _attack(
            enemy.hit_chance,
            stats["dodge_chance"],
            enemy.damage_min,
            enemy.damage_max,
            stats["armor"],
        )
        if result == "miss":
            log.append(f"The {enemy.name} misses you!")
        elif result == "dodge":
            log.append(f"You dodge the {enemy.name}'s attack!")
        else:
            player["current_health"] -= result
            log.append(
                f"The {enemy.name} hits you for {result} damage! "
                f"(Your HP: {max(player['current_health'], 0)})"
            )

        if player["current_health"] <= 0:
            player["current_health"] = 1
            log.append(f"You were defeated by the {enemy.name}!")
            return False, log
