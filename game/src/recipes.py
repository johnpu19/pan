"""Reading recipes.toml. Gear is made in crafting.py, remedies in herbs.py."""

import os

from .data import HERBS, MATERIALS
from .items import ITEM_TEMPLATES
from .map import MAP
from .text_files import is_text, load

RECIPES_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "recipes.toml")

MAX_INGREDIENTS = 3
MAX_OF_EACH = 50
WORKSHOPS = ("damascus", "aleppo")  # the bladesmith and the khan
MAX_HEAL = 60  # percent of full health

# What a remedy can do. All but healing work by themselves when they are needed.
REMEDY_EFFECTS = {
    "heal": "gives back {heals}% of your health",
    "scorpion": "saves you from one scorpion sting",
    "samum": "saves you from one samum",
    "dunes": "saves you from getting lost once",
}

CATEGORIES = {"weapon": "weapon", "chest": "armor", "head": "armor"}


def _limits(slot):
    """(best value of each stat, best total) among the loot for this slot.

    The total leaves out damage, which has its own two limits.
    """
    best, best_total = {}, 0
    for template in ITEM_TEMPLATES.values():
        if template["equip_slot"] != slot:
            continue
        stats = template["base_stats"]
        for stat, value in stats.items():
            best[stat] = max(best.get(stat, 0), value)
        best_total = max(best_total, _points(stats))
    return best, best_total


def _points(stats):
    return sum(v for stat, v in stats.items() if not stat.startswith("damage"))


def load_recipes():
    """Returns (recipes for gear, problems in the whole file)."""
    entries, problems = load(RECIPES_FILE, _check)
    return [entry for entry in entries if "slot" in entry], problems


def load_remedies():
    """Returns (remedies, problems in the whole file)."""
    entries, problems = load(RECIPES_FILE, _check)
    return [entry for entry in entries if "effect" in entry], problems


def _check(data):
    gear, wrong_gear = _check_kind(data, "recipe", _recipe_problem, _recipe)
    remedies, wrong_remedies = _check_kind(data, "remedy", _remedy_problem, _remedy)
    return gear + remedies, wrong_gear + wrong_remedies


def _check_kind(data, kind, find_problem, read):
    entries = data.get(kind, [])
    if not isinstance(entries, list):
        return [], [f"Write [[{kind}]] with two square brackets on each side."]

    found, problems = [], []
    for number, entry in enumerate(entries, 1):
        name = entry.get("name") if isinstance(entry, dict) else None
        name = name.strip() if is_text(name) else f"{kind.capitalize()} {number}"
        wrong = find_problem(entry)
        if not wrong and name in {other["name"] for other in found}:
            wrong = f"there are two with this name under [[{kind}]]."
        if wrong:
            problems.append(f"{name}: {wrong}")
        else:
            found.append(read(entry))
    return found, problems


def _is_count(value, highest):
    return type(value) is int and 1 <= value <= highest


def _recipe_problem(entry):
    if not isinstance(entry, dict):
        return "write it as [[recipe]]."
    for key in ("name", "made_in", "slot"):
        if not is_text(entry.get(key)):
            return f'it needs a {key}, written as {key} = "...".'
    if entry["made_in"].lower() not in WORKSHOPS:
        cities = " or ".join(MAP[city]["name"] for city in WORKSHOPS)
        return f"made_in must be {cities}."
    if entry["slot"] not in CATEGORIES:
        return f"the slot must be one of {', '.join(CATEGORIES)}."
    return _needs_problem(entry.get("needs"), list(MATERIALS)) or _stats_problem(entry)


def _needs_problem(needs, allowed):
    if not isinstance(needs, dict) or not needs:
        return f'it needs ingredients, written as needs = {{ "{allowed[0]}" = 2 }}.'
    if len(needs) > MAX_INGREDIENTS:
        return f"it can have at most {MAX_INGREDIENTS} ingredients."
    for ingredient, quantity in needs.items():
        if ingredient not in allowed:
            return f"{ingredient} is not one of {', '.join(allowed)}."
        if not _is_count(quantity, MAX_OF_EACH):
            return f"the number of {ingredient} must be from 1 to {MAX_OF_EACH}."
    return None


def _stats_problem(entry):
    slot, stats, damage = entry["slot"], entry.get("stats", {}), entry.get("damage")
    best, best_total = _limits(slot)

    if slot == "weapon":
        if (not isinstance(damage, list) or len(damage) != 2
                or not all(_is_count(number, 1000) for number in damage)
                or damage[0] > damage[1]):
            return "a weapon needs its damage, written as damage = [3, 5]."
        if damage[0] > best["damage_min"] or damage[1] > best["damage_max"]:
            return f"damage can be at most [{best['damage_min']}, {best['damage_max']}]."
    elif damage is not None:
        return "only weapons have damage."

    if not isinstance(stats, dict) or (slot != "weapon" and not stats):
        return "it needs stats, written as stats = { luck = 1 }."
    for stat, value in stats.items():
        highest = 0 if stat.startswith("damage") else best.get(stat, 0)
        if not highest:
            allowed = [s for s in best if not s.startswith("damage")]
            return f"{stat} is not possible here. For this slot: {', '.join(allowed)}."
        if not _is_count(value, highest):
            return f"{stat} must be from 1 to {highest} for this slot."
    if _points(stats) > best_total:
        return f"its stats can add up to at most {best_total} for this slot."
    return None


def _recipe(entry):
    stats = dict(entry.get("stats", {}))
    if entry["slot"] == "weapon":
        stats = {"damage_min": entry["damage"][0], "damage_max": entry["damage"][1], **stats}
    return {
        "name": entry["name"].strip(),
        "made_in": entry["made_in"].lower(),
        "slot": entry["slot"],
        "needs": entry["needs"],
        "base_stats": stats,
    }


# ── Remedies ──


def _remedy_problem(entry):
    if not isinstance(entry, dict):
        return "write it as [[remedy]]."
    for key in ("name", "effect"):
        if not is_text(entry.get(key)):
            return f'it needs a {key}, written as {key} = "...".'
    if entry["effect"] not in REMEDY_EFFECTS:
        return f"the effect must be one of {', '.join(REMEDY_EFFECTS)}."
    if entry["effect"] == "heal":
        if not _is_count(entry.get("heals"), MAX_HEAL):
            return f"it needs heals = 30, or another number from 1 to {MAX_HEAL}."
    elif "heals" in entry:
        return 'only effect = "heal" can have heals.'
    if type(entry.get("page", False)) is not bool:
        return "page must be true, or left out."
    return _needs_problem(entry.get("needs"), HERBS)


def _remedy(entry):
    heals = entry.get("heals", 0)
    return {
        "name": entry["name"].strip(),
        "effect": entry["effect"],
        "heals": heals,
        "text": REMEDY_EFFECTS[entry["effect"]].format(heals=heals),
        "needs": entry["needs"],
        "page": entry.get("page", False),  # learned from the Lost Herbal
    }
