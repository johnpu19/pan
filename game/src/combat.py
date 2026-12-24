import random
from dataclasses import dataclass, field

from .enemies import ENEMY_GENERATORS, LOOT_TABLES, foe_first, the_foe, with_article
from .items import create_item_instance, get_template
from .levels import add_xp
from .money import format_money
from .utils import compute_total_stats, equipped_weapon


@dataclass
class FightResult:
    won: bool
    enemy: str = "Desert Bandit"
    rounds: int = 0
    best_hit: int = 0  # your hardest blow
    worst_blow: int = 0  # the enemy's hardest blow
    gains: list = field(default_factory=list)  # short words: "10 XP"
    notes: list = field(default_factory=list)  # sentences worth seeing: level-ups
    log: list = field(default_factory=list)  # every blow, for the full log


def _attack(hit_chance, dodge_chance, damage_min, damage_max, armor):
    """Returns "miss", "dodge" or the damage done (always at least 1)."""
    if random.randint(1, 100) > hit_chance:
        return "miss"
    if random.randint(1, 100) <= dodge_chance:
        return "dodge"
    return max(random.randint(damage_min, damage_max) - armor, 1)


def _collect_rewards(player, enemy, luck, result):
    gold = random.randint(enemy.gold_min, enemy.gold_max)
    player["gold"] += gold
    result.gains.append(format_money(gold))
    result.log.append(f"You earned {format_money(gold)}.")

    xp_lines = add_xp(player, enemy.xp)
    if xp_lines:
        result.gains.append(f"{enemy.xp} XP")
        result.notes += xp_lines[1:]  # level-ups and what they unlock
        result.log += xp_lines

    if random.randint(1, 100) <= 25 + luck * 2:
        item = create_item_instance(random.choice(LOOT_TABLES[enemy.kind]))
        player["owned_items"][item["instance_id"]] = item
        player["inventory_ids"].append(item["instance_id"])
        name = get_template(item["template_id"])["name"]
        result.gains.append(with_article(name))
        result.log.append(f"You found: {name}!")
    else:
        result.log.append("No item dropped.")


def fight(player, enemy_name, enemy_health_factor=1, enemy=None):
    """Fight to the end. A loser is left at 1 health.

    enemy is only given for someone special, like a named bandit.
    """
    enemy = enemy or ENEMY_GENERATORS[enemy_name]()
    enemy.health = round(enemy.health * enemy_health_factor)

    stats = compute_total_stats(player)
    weapon = equipped_weapon(player)
    if weapon and weapon.get("sharp"):
        weapon["sharp"] -= 1  # after the stats, so this fight still counts
    result = FightResult(won=False, enemy=enemy.name)
    log = result.log
    foe = the_foe(enemy.name)
    foe_starts = foe_first(enemy.name)

    while True:
        result.rounds += 1
        hit = _attack(
            stats["hit_chance"],
            enemy.dodge_chance,
            stats["damage_min"] + stats["strength"],
            stats["damage_max"] + stats["strength"],
            enemy.armor,
        )
        if hit == "miss":
            log.append(f"You miss {foe}!")
        elif hit == "dodge":
            log.append(f"{foe_starts} dodges your attack!")
        else:
            enemy.health -= hit
            result.best_hit = max(result.best_hit, hit)
            log.append(
                f"You hit {foe} for {hit} damage! "
                f"(Enemy HP: {max(enemy.health, 0)})"
            )

        if enemy.health <= 0:
            log.append(f"You defeated {foe}!")
            result.won = True
            _collect_rewards(player, enemy, stats["luck"], result)
            return result

        hit = _attack(
            enemy.hit_chance,
            stats["dodge_chance"],
            enemy.damage_min,
            enemy.damage_max,
            stats["armor"],
        )
        if hit == "miss":
            log.append(f"{foe_starts} misses you!")
        elif hit == "dodge":
            log.append(f"You dodge {foe}'s attack!")
        else:
            player["current_health"] -= hit
            result.worst_blow = max(result.worst_blow, hit)
            log.append(
                f"{foe_starts} hits you for {hit} damage! "
                f"(Your HP: {max(player['current_health'], 0)})"
            )

        if player["current_health"] <= 0:
            player["current_health"] = 1
            log.append(f"You were defeated by {foe}!")
            return result


def fight_scene(player, result, opening, losses=(), notes=()):
    """At most four lines: opening, key moment, result, rewards.

    Returns a message with the full blow-by-blow log kept underneath.
    """
    foe = the_foe(result.enemy)
    exchanges = f"After {result.rounds} exchange{'s' if result.rounds != 1 else ''}"

    if result.won:
        moment = f"{exchanges}, your best blow struck for {result.best_hit}."
        max_health = compute_total_stats(player)["max_health"]
        outcome = (
            f"You defeated {foe}. "
            f"Health {player['current_health']} / {max_health}."
        )
    else:
        moment = f"{exchanges}, {foe}'s hardest blow took {result.worst_blow} health."
        outcome = " ".join([f"{foe_first(result.enemy)} beat you."] + list(losses))

    lines = [opening, moment, outcome]
    sentences = list(result.notes) + list(notes)
    if result.won:
        rewards = f"Rewards: {', '.join(result.gains)}." if result.gains else ""
        lines.append(" ".join([rewards] + sentences).strip())
    elif sentences:
        lines.append(" ".join(sentences))

    return {"text": "\n".join(line for line in lines if line), "details": result.log}
