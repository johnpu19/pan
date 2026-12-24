from math import ceil

from .data import ALL_GOODS
from .levels import max_camels
from .money import format_money
from .storage import execute

CAMEL_BUY_PRICE = 50
CAMEL_SELL_PRICE = 30
CAMEL_CAPACITY = 10  # units of cargo per camel
PACK_CAPACITY = 10  # units the player can carry without camels


def caravan_capacity(player):
    return player["caravan"]["camels"] * CAMEL_CAPACITY


def caravan_cargo_total(player):
    return sum(player["caravan"]["cargo"].values())


def sealed_units(player):
    """Units of contract goods. They take up room but are not the player's own."""
    row = execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM contracts "
        "WHERE player_id = ? AND kind = 'deliver' AND status = 'accepted'",
        (player["id"],),
    ).fetchone()
    return row[0]


def sealed_on_camels(player):
    """Sealed goods go on the camels as far as there is room, the rest in the pack."""
    room = max(0, caravan_capacity(player) - caravan_cargo_total(player))
    return min(sealed_units(player), room)


def sealed_in_pack(player):
    return sealed_units(player) - sealed_on_camels(player)


def caravan_free_space(player):
    return max(
        0,
        caravan_capacity(player)
        - caravan_cargo_total(player)
        - sealed_on_camels(player),
    )


def pack_total(player):
    return sum(player["trade_inventory"].values())


def pack_free_space(player):
    return max(0, PACK_CAPACITY - pack_total(player) - sealed_in_pack(player))


def goods_owned(player, item_name):
    return player["trade_inventory"].get(item_name, 0) + player["caravan"]["cargo"].get(
        item_name, 0
    )


def _change_cargo(player, item_name, amount):
    cargo = player["caravan"]["cargo"]
    cargo[item_name] = cargo.get(item_name, 0) + amount
    if cargo[item_name] <= 0:
        del cargo[item_name]


def add_goods(player, item_name, quantity):
    """Fill the pack first, then the camels. The caller checks the space."""
    to_pack = min(quantity, pack_free_space(player))
    player["trade_inventory"][item_name] = (
        player["trade_inventory"].get(item_name, 0) + to_pack
    )
    if quantity > to_pack:
        _change_cargo(player, item_name, quantity - to_pack)


def remove_goods(player, item_name, quantity):
    """Take from the camels first: that is the part robbers can steal."""
    from_camels = min(quantity, player["caravan"]["cargo"].get(item_name, 0))
    if from_camels:
        _change_cargo(player, item_name, -from_camels)
    if quantity > from_camels:
        player["trade_inventory"][item_name] -= quantity - from_camels


def paid_per_unit(player, item_name):
    """What the player's goods cost them on average.

    Goods from saves older than this count at their typical price.
    """
    return player["paid"].get(item_name, ALL_GOODS[item_name])


def remember_cost(player, item_name, quantity, total):
    """Mix the cost of new goods into the average. Call before adding them."""
    owned = goods_owned(player, item_name)
    before = owned * paid_per_unit(player, item_name)
    player["paid"][item_name] = (before + total) / (owned + quantity)


def describe_goods(goods):
    """{"Silk": 3} becomes "3 Silk"."""
    return ", ".join(f"{quantity} {good}" for good, quantity in goods.items())


def lose_cargo(player, fraction):
    """Lose part of every good on the camels. Returns {good: amount lost}."""
    lost = {}

    for item_name, quantity in list(player["caravan"]["cargo"].items()):
        amount = ceil(quantity * fraction)
        _change_cargo(player, item_name, -amount)
        lost[item_name] = amount

    return lost


def buy_camel(player, quantity=1):
    limit = max_camels(player)

    if player["caravan"]["camels"] + quantity > limit:
        return f"At level {player['level']} you can lead at most {limit} camels."

    total_cost = CAMEL_BUY_PRICE * quantity

    if player["gold"] < total_cost:
        return f"You need {format_money(total_cost)} to buy {quantity} camel(s)."

    player["gold"] -= total_cost
    player["caravan"]["camels"] += quantity

    return f"You bought {quantity} camel(s) for {format_money(total_cost)}."


def sell_camel(player, quantity=1):
    caravan = player["caravan"]

    if caravan["camels"] < quantity:
        return f"You don't have {quantity} camel(s) to sell."

    # Check if selling would leave cargo without capacity
    capacity_after = (caravan["camels"] - quantity) * CAMEL_CAPACITY
    cargo_total = caravan_cargo_total(player)

    if cargo_total > capacity_after:
        return (
            f"Cannot sell {quantity} camel(s) — your cargo ({cargo_total} units) "
            f"would exceed the remaining capacity ({capacity_after} units). "
            f"Unload or sell some goods first."
        )

    room_after = capacity_after + PACK_CAPACITY - cargo_total - pack_total(player)
    if sealed_units(player) > room_after:
        return "You need your camels for the sealed goods of your contracts."

    total_earned = CAMEL_SELL_PRICE * quantity
    caravan["camels"] -= quantity
    player["gold"] += total_earned

    return f"You sold {quantity} camel(s) for {format_money(total_earned)}."


def load_cargo(player, item_name, quantity=1):
    """Move goods from the pack onto the camels."""
    in_pack = player["trade_inventory"].get(item_name, 0)

    if in_pack < quantity:
        return f"You only have {in_pack} {item_name} in your pack."

    free = caravan_free_space(player)

    if free < quantity:
        return f"Your camels only have room for {free} more unit(s)."

    player["trade_inventory"][item_name] -= quantity
    _change_cargo(player, item_name, quantity)

    return f"Loaded {quantity} {item_name} onto the caravan."


def unload_cargo(player, item_name, quantity=1):
    """Move goods from the camels into the pack."""
    on_caravan = player["caravan"]["cargo"].get(item_name, 0)

    if on_caravan < quantity:
        return f"The caravan only has {on_caravan} {item_name} loaded."

    free = pack_free_space(player)

    if free < quantity:
        return f"Your pack only has room for {free} more unit(s)."

    _change_cargo(player, item_name, -quantity)
    player["trade_inventory"][item_name] = (
        player["trade_inventory"].get(item_name, 0) + quantity
    )

    return f"Unloaded {quantity} {item_name} from the caravan."
