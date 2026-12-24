"""The public warehouse in Aleppo: safe storage that never runs out of time.

Storing costs a small fee once per visit. Taking goods out is always free.
"""

from .caravan import (
    add_goods,
    caravan_free_space,
    goods_owned,
    pack_free_space,
    remove_goods,
)
from .money import format_money
from .storage import execute

WAREHOUSE_CITY = "aleppo"
WAREHOUSE_CAPACITY = 20
WAREHOUSE_COST = 10


def warehouse_goods(player_id):
    """{good: quantity} this player keeps in the warehouse."""
    rows = execute(
        "SELECT good, quantity FROM warehouse_goods WHERE player_id = ? ORDER BY good",
        (player_id,),
    ).fetchall()
    return dict(rows)


def _set_stored(player_id, good, quantity):
    execute(
        "DELETE FROM warehouse_goods WHERE player_id = ? AND good = ?", (player_id, good)
    )
    if quantity:
        execute(
            "INSERT INTO warehouse_goods (player_id, good, quantity) VALUES (?, ?, ?)",
            (player_id, good, quantity),
        )


def warehouse_store(player, good, quantity):
    if player["city"] != WAREHOUSE_CITY:
        return "The warehouse is in Aleppo."
    owned = goods_owned(player, good)
    if owned < quantity:
        return f"You only have {owned} {good} with you."

    stored = warehouse_goods(player["id"])
    free = WAREHOUSE_CAPACITY - sum(stored.values())
    if free < quantity:
        return f"The warehouse only has room for {free} more unit(s) of yours."

    fee = 0 if player["visit"]["warehouse"] else WAREHOUSE_COST
    if player["gold"] < fee:
        return f"Storing goods costs {format_money(fee)} per visit."

    player["gold"] -= fee
    player["visit"]["warehouse"] = True
    remove_goods(player, good, quantity)
    _set_stored(player["id"], good, stored.get(good, 0) + quantity)
    paid = f" for {format_money(fee)}" if fee else ""
    return f"Stored {quantity} {good} in the warehouse{paid}."


def warehouse_take(player, good, quantity):
    if player["city"] != WAREHOUSE_CITY:
        return "The warehouse is in Aleppo."
    stored = warehouse_goods(player["id"]).get(good, 0)
    if stored < quantity:
        return f"You only have {stored} {good} in the warehouse."

    space = pack_free_space(player) + caravan_free_space(player)
    if space < quantity:
        return f"You only have room for {space} more unit(s). Camels carry more."

    _set_stored(player["id"], good, stored - quantity)
    add_goods(player, good, quantity)
    return f"Took {quantity} {good} from the warehouse."
