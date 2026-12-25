from .items import ITEM_TEMPLATES, item_template
from .money import format_money

SWAP_REFUSED = "You cannot change your artifact while someone blocks the road."


def equip_item(player, instance_id):
    item = player["owned_items"].get(instance_id)
    if item is None:
        return False, "Item does not exist."

    if instance_id not in player["inventory_ids"]:
        return False, "Item is not in inventory."

    template = item_template(item)
    if template is None:
        return False, "Item template not found."

    equip_slot = template.get("equip_slot")
    if equip_slot is None:
        return False, "This item cannot be equipped."

    if equip_slot == "artifact" and player["travel"]["encounter"]:
        return False, SWAP_REFUSED

    # special handling for rings
    if equip_slot == "ring":
        if player["equipment"].get("ring_1") is None:
            target_slot = "ring_1"
        elif player["equipment"].get("ring_2") is None:
            target_slot = "ring_2"
        else:
            return False, "Both ring slots are full."
    else:
        target_slot = equip_slot

    if target_slot not in player["equipment"]:
        return False, f"Invalid equipment slot: {target_slot}"

    old_item_id = player["equipment"][target_slot]

    player["inventory_ids"].remove(instance_id)
    player["equipment"][target_slot] = instance_id

    if old_item_id is not None:
        player["inventory_ids"].append(old_item_id)

    return True, f"Equipped {template['name']} in slot: {target_slot}"

def unequip_item(player, slot):
    if slot not in player["equipment"]:
        return False, "Invalid slot."

    instance_id = player["equipment"][slot]
    if instance_id is None:
        return False, "Nothing equipped there."

    if slot == "artifact" and player["travel"]["encounter"]:
        return False, SWAP_REFUSED

    player["equipment"][slot] = None
    player["inventory_ids"].append(instance_id)

    item = player["owned_items"].get(instance_id)
    if item is None:
        return True, "Unequipped item."

    template = item_template(item)
    item_name = template["name"] if template else "Unknown Item"
    return True, f"Unequipped {item_name} from {slot}"

def find_item_location(player, instance_id):
    if instance_id in player["inventory_ids"]:
        return "inventory"

    for slot, equipped_id in player["equipment"].items():
        if equipped_id == instance_id:
            return slot

    return None


def item_price(template):
    """What a merchant pays for this item."""
    return max(1, template.get("value", 0) // 2)


def loot(player):
    """{instance id: price} of what "Sell all loot" sells.

    Equipped items, artifacts and gear the player made are kept.
    """
    equipped = set(player["equipment"].values())
    prices = {}
    for instance_id in player["inventory_ids"]:
        item = player["owned_items"].get(instance_id)
        template = item_template(item) if item else None
        if template and instance_id not in equipped and item["template_id"] in ITEM_TEMPLATES:
            prices[instance_id] = item_price(template)
    return prices


def sell_all_loot(player):
    prices = loot(player)
    if not prices:
        return "You have no loot to sell."

    for instance_id in prices:
        del player["owned_items"][instance_id]
    player["inventory_ids"] = [i for i in player["inventory_ids"] if i not in prices]
    total = sum(prices.values())
    player["gold"] += total
    return f"Sold {len(prices)} item(s) for {format_money(total)}."


def sell_item(player, instance_id):
    item = player["owned_items"].get(instance_id)
    if item is None:
        return False, "Item does not exist."

    template = item_template(item)
    if template is None:
        return False, "Item template not found."

    location = find_item_location(player, instance_id)
    if location is None:
        return False, "Item is not owned properly."

    if location == "inventory":
        player["inventory_ids"].remove(instance_id)
    else:
        player["equipment"][location] = None

    sell_price = item_price(template)
    player["gold"] += sell_price

    del player["owned_items"][instance_id]

    return True, f"Sold {template['name']} for {format_money(sell_price)}."


def drop_item(player, instance_id):
    item = player["owned_items"].get(instance_id)
    if item is None:
        return False, "Item does not exist."

    template = item_template(item)
    item_name = template["name"] if template else "Unknown Item"

    location = find_item_location(player, instance_id)
    if location is None:
        return False, "Item is not owned properly."

    if location == "inventory":
        player["inventory_ids"].remove(instance_id)
    else:
        player["equipment"][location] = None

    del player["owned_items"][instance_id]

    return True, f"Dropped {item_name}."
