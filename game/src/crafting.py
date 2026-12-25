"""Making gear from iron, leather and cloth. The recipes are in recipes.toml.

Nothing here can earn money by itself: gear sells for half of what its materials
cost, and breaking it down gives back half of them at most.
"""

from .caravan import describe_goods
from .caravanserai import inn_here
from .data import MATERIALS
from .enemies import with_article
from .items import (
    CRAFTED_ID,
    create_item_instance,
    describe_stats,
    item_template,
)
from .map import MAP
from .money import format_money
from .player import clean_name
from .recipes import CATEGORIES, load_recipes
from .world import event_place, record_event

# The player adds one point of one of these to everything they make.
BONUSES = [(stat, f"+1 {stat}") for stat in
           ("strength", "agility", "vitality", "intellect", "luck")]

# What loot turns into. It is never worth more than the item itself.
LOOT_MATERIALS = {
    "rusty_dagger": {"Iron": 1},
    "iron_scimitar": {"Iron": 3, "Leather": 1},
    "nomad_spear": {"Iron": 3, "Leather": 1},
    "steel_saber": {"Iron": 5, "Leather": 1},
    "leather_vest": {"Leather": 4},
    "chain_shirt": {"Iron": 4, "Cloth": 1},
    "cloth_robe": {"Cloth": 3},
    "merchants_coat": {"Leather": 2, "Cloth": 5},
    "leather_hood": {"Leather": 3},
    "iron_helm": {"Iron": 3},
    "nomad_wrap": {"Cloth": 5},
    "scholar_turban": {"Cloth": 6},
    "copper_ring": {"Iron": 1},
    "silver_ring": {"Iron": 1},
    "golden_ring": {"Iron": 1},
    "warriors_ring": {"Iron": 1},
    "guards_ring": {"Iron": 1},
}


# ── Materials ──


def material_worth(materials):
    return sum(MATERIALS[material] * quantity for material, quantity in materials.items())


def buy_material(player, material, quantity):
    if material not in MATERIALS:
        return "The souq has no such material."
    cost = MATERIALS[material] * quantity
    if player["gold"] < cost:
        return f"You need {format_money(cost)} to buy that."

    player["gold"] -= cost
    player["materials"][material] += quantity
    return f"Bought {quantity} {material} for {format_money(cost)}."


def breaks_into(item):
    """{material: quantity} from breaking this item down."""
    if item.get("crafted"):
        half = {m: q // 2 for m, q in item["crafted"]["needs"].items() if m in MATERIALS}
        return {material: quantity for material, quantity in half.items() if quantity}
    return LOOT_MATERIALS.get(item["template_id"], {})


def break_down(player, instance_id):
    item = player["owned_items"].get(instance_id)
    if item is None:
        return "Item does not exist."
    if instance_id in player["equipment"].values():
        return "Take it off before you break it down."
    materials = breaks_into(item)
    if not materials:
        return "Nothing useful would be left of it."

    player["inventory_ids"] = [i for i in player["inventory_ids"] if i != instance_id]
    del player["owned_items"][instance_id]
    for material, quantity in materials.items():
        player["materials"][material] += quantity
    return f"You break down the {item_template(item)['name']} into {describe_goods(materials)}."


# ── Making things ──


def _in_workshop(player):
    inn = inn_here(player)
    return inn is not None and "Workshop" in inn["rooms"]


def recipes_here(player):
    """The recipes that can be made where the player is, with what is missing."""
    if player["travel"]["active"]:
        recipes = load_recipes()[0] if _in_workshop(player) else []
    else:
        recipes = [r for r in load_recipes()[0] if r["made_in"] == player["city"]]
    return [{**recipe, "missing": _missing(player, recipe)} for recipe in recipes]


def _missing(player, recipe):
    return {
        ingredient: quantity - player["materials"][ingredient]
        for ingredient, quantity in recipe["needs"].items()
        if quantity > player["materials"][ingredient]
    }


def craft(player, recipe_name, bonus, gear_name):
    recipe = next((r for r in recipes_here(player) if r["name"] == recipe_name), None)
    if recipe is None:
        return "You cannot make that here."
    if bonus not in dict(BONUSES):
        return "Choose one of the bonuses."
    if recipe["missing"]:
        return f"You still need {describe_goods(recipe['missing'])}."

    for ingredient, quantity in recipe["needs"].items():
        player["materials"][ingredient] -= quantity

    name = clean_name(gear_name) or recipe["name"]
    item = create_item_instance(CRAFTED_ID)
    item["maker"] = player["name"]
    item["bonus_stats"] = {bonus: 1}
    item["crafted"] = {
        "name": name,
        "category": CATEGORIES[recipe["slot"]],
        "equip_slot": recipe["slot"],
        "value": material_worth(recipe["needs"]),
        "base_stats": recipe["base_stats"],
        "needs": recipe["needs"],
    }
    player["owned_items"][item["instance_id"]] = item
    player["inventory_ids"].append(item["instance_id"])

    place = event_place(player)
    where = (f"in {MAP[place['city_id']]['name']}" if "city_id" in place
             else f"on the {player['travel']['route_name']}")
    record_event("craft", f"{player['name']} made {with_article(recipe['name'])} {where}.",
                 player_id=player["id"], **place, data={"recipe": recipe["name"]})
    return (
        f"You made {name}: {describe_stats(recipe['base_stats'], item['bonus_stats'])}. "
        "Equip it on the Character page."
    )
