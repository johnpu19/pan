"""Goods that named bandits took, and goods waiting for their owner in a city.

A bandit keeps what he robs until someone beats him. Nothing here expires.
"""

from .caravan import add_goods, caravan_free_space, describe_goods, pack_free_space
from .data import ALL_GOODS
from .map import MAP
from .money import format_money
from .storage import execute

FINDER_SHARE = 0.2  # of the normal value of other players' goods
MAX_FINDER_REWARD = 100


def _add(table, key, key_value, player_id, goods):
    for good, quantity in goods.items():
        execute(
            f"INSERT INTO {table} ({key}, player_id, good, quantity) VALUES (?, ?, ?, ?) "
            f"ON CONFLICT ({key}, player_id, good) DO UPDATE "
            f"SET quantity = {table}.quantity + excluded.quantity",
            (key_value, player_id, good, quantity),
        )


def bandit_takes(bandit_id, player_id, goods):
    _add("stolen_goods", "bandit_id", bandit_id, player_id, goods)


def leave_in_city(city_id, player_id, goods):
    _add("waiting_goods", "city_id", city_id, player_id, goods)


def stolen_from(player_id):
    """[{"bandit", "road_id", "goods"}] for every bandit holding this player's goods."""
    rows = execute(
        "SELECT b.name, b.road_id, s.good, s.quantity FROM stolen_goods s "
        "JOIN bandits b ON b.id = s.bandit_id WHERE s.player_id = ? ORDER BY b.id, s.good",
        (player_id,),
    ).fetchall()
    held = {}
    for name, road, good, quantity in rows:
        entry = held.setdefault(name, {"bandit": name, "road_id": road, "goods": {}})
        entry["goods"][good] = quantity
    return list(held.values())


def goods_held_by_bandits():
    """[{"name", "ends", "units"}]: what each bandit took, from all players together."""
    rows = execute(
        "SELECT b.name, b.road_id, SUM(s.quantity) FROM stolen_goods s "
        "JOIN bandits b ON b.id = s.bandit_id GROUP BY b.id, b.name, b.road_id ORDER BY b.id"
    ).fetchall()
    return [
        {"name": name, "ends": road.split("-"), "units": units}
        for name, road, units in rows
    ]


def waiting_goods(player_id):
    """{city_id: {good: quantity}}"""
    rows = execute(
        "SELECT city_id, good, quantity FROM waiting_goods WHERE player_id = ? "
        "ORDER BY city_id, good",
        (player_id,),
    ).fetchall()
    waiting = {}
    for city_id, good, quantity in rows:
        waiting.setdefault(city_id, {})[good] = quantity
    return waiting


def _nearest_city(travel):
    """The end of the road that is closer to where the player is now."""
    return travel["from"] if travel["progress"] * 2 <= travel["distance"] else travel["to"]


def _add_what_fits(player, goods):
    """Returns (goods that fit and were added, goods that did not)."""
    taken, left = {}, {}
    for good, quantity in goods.items():
        fits = min(quantity, pack_free_space(player) + caravan_free_space(player))
        if fits:
            add_goods(player, good, fits)
            taken[good] = fits
        if quantity > fits:
            left[good] = quantity - fits
    return taken, left


def return_stolen_goods(player, bandit_id):
    """Everything a beaten bandit held goes back to its owners."""
    rows = execute(
        "SELECT player_id, good, quantity FROM stolen_goods WHERE bandit_id = ? ORDER BY good",
        (bandit_id,),
    ).fetchall()
    execute("DELETE FROM stolen_goods WHERE bandit_id = ?", (bandit_id,))

    owners = {}
    for owner, good, quantity in rows:
        owners.setdefault(owner, {})[good] = quantity

    lines = []
    city_id = _nearest_city(player["travel"])
    city = MAP[city_id]["name"]

    own_goods = owners.pop(player["id"], None)
    if own_goods:
        taken, left = _add_what_fits(player, own_goods)
        if taken:
            lines.append(f"You get back {describe_goods(taken)}.")
        if left:
            leave_in_city(city_id, player["id"], left)
            lines.append(f"No room for {describe_goods(left)}: it waits for you in {city}.")

    value = 0
    for owner, goods in owners.items():
        leave_in_city(city_id, owner, goods)
        value += sum(ALL_GOODS.get(good, 0) * quantity for good, quantity in goods.items())
    if value:
        reward = min(MAX_FINDER_REWARD, max(1, round(value * FINDER_SHARE)))
        player["gold"] += reward
        lines.append(
            f"You send others their stolen goods and get {format_money(reward)} for it."
        )
    return lines


def pick_up_goods(player):
    """Take whatever waits in this city and fits. Returns lines."""
    if player["travel"]["active"]:
        return []
    city_id = player["city"]
    goods = waiting_goods(player["id"]).get(city_id)
    if not goods:
        return []

    taken, left = _add_what_fits(player, goods)
    if taken:
        execute(
            "DELETE FROM waiting_goods WHERE player_id = ? AND city_id = ?",
            (player["id"], city_id),
        )
        leave_in_city(city_id, player["id"], left)

    lines = [f"You pick up your goods: {describe_goods(taken)}."] if taken else []
    if left:
        lines.append(f"No room for {describe_goods(left)}: it keeps waiting for you here.")
    return lines
