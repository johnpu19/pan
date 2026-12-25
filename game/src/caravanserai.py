"""Caravanserais: one inn per player, halfway along a road they choose.

Income is worked out from a timestamp when the owner arrives; nothing ticks.
"""

import json
import time
from math import ceil

from .caravan import (
    add_goods,
    caravan_free_space,
    goods_owned,
    pack_free_space,
    paid_per_unit,
    remember_cost,
    remove_goods,
)
from .data import ALL_GOODS
from .levels import ROOM_LEVELS
from .map import MAP
from .money import format_money
from .roads import effective_danger
from .rooms import (
    HOST_COST,
    HOST_STANDING,
    ROOMS,
    SILK_PER_ROBE,
    WAREHOUSE_SPACE,
    add_room,
    get_rooms,
    remove_room,
    room_slots,
    stop_effects,
    true_rumour,
)
from .storage import execute
from .utils import compute_total_stats
from .world import earn_rep, get_rep, record_event, rep_tier, road_id

BUILD_COST = 800
BUILD_LEVEL = 3
BUILD_STANDING = 15  # Known, in at least one of the road's two end cities
CLOSE_REFUND = BUILD_COST // 2
STORAGE_CAPACITY = 30
REST_HEALTH = 0.5
INCOME_PER_STEP = 10  # dirhams per day for each step of danger below INCOME_BASE
INCOME_BASE = 6
MAX_INCOME_DAYS = 7
GUARD_COST = 105
GUARD_DAYS = 7
MAX_GUARD_DAYS = 14
DAY = 24 * 60 * 60


def halfway(distance):
    """The step of a journey that ends at the road's halfway point."""
    return (distance + 1) // 2


def at_halfway(player):
    travel = player["travel"]
    return travel["active"] and travel["progress"] == halfway(travel["distance"])


def get_inn(player_id):
    """The player's inn, or None."""
    row = execute(
        "SELECT road_id, income_at, guarded_until, storage "
        "FROM caravanserais WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "road_id": row[0],
        "income_at": row[1],
        "guarded_until": row[2],
        "storage": json.loads(row[3]),
        "rooms": get_rooms(player_id),
    }


def inn_here(player):
    """The player's own inn if they are standing at it, otherwise None."""
    if not at_halfway(player):
        return None
    inn = get_inn(player["id"])
    return inn if inn and inn["road_id"] == _current_road(player) else None


def has_workshop(player):
    """True while the player stands in their own Workshop."""
    inn = inn_here(player)
    return inn is not None and "Workshop" in inn["rooms"]


def inns_on_map(player_id):
    """{road_id: {"count", "mine", "guarded", "garden"}} for every road with an inn."""
    rows = execute(
        "SELECT road_id, COUNT(*), "
        "MAX(CASE WHEN player_id = ? THEN 1 ELSE 0 END), MAX(guarded_until), "
        "MAX(CASE WHEN player_id IN (SELECT player_id FROM caravanserai_rooms "
        "WHERE room = 'Garden') THEN 1 ELSE 0 END) "
        "FROM caravanserais GROUP BY road_id",
        (player_id,),
    ).fetchall()
    now = int(time.time())
    return {
        road: {
            "count": count,
            "mine": bool(mine),
            "guarded": guarded_until > now,
            "garden": bool(garden),
        }
        for road, count, mine, guarded_until, garden in rows
    }


def inn_panel(player):
    """What the map page shows at a halfway point, or None anywhere else."""
    if not at_halfway(player) or player["travel"]["encounter"]:
        return None

    inn = get_inn(player["id"])
    panel = {
        "build_cost": BUILD_COST,
        "mine": inn_here(player) is not None,
        "elsewhere": None,
        "missing": [],
    }
    if inn is None:
        panel["missing"] = missing_to_build(player)
    elif not panel["mine"]:
        panel["elsewhere"] = road_name(inn["road_id"])
    else:
        panel.update(
            storage=inn["storage"],
            stored=storage_total(inn),
            capacity=storage_capacity(inn),
            rooms={room: ROOMS[room]["text"] for room in inn["rooms"]},
            slots=room_slots(player),
            first_room_level=ROOM_LEVELS[0],
            room_choices=_room_choices(player, inn),
            hosted=player["travel"]["inn_hosted"],
            host_cost=HOST_COST,
            silk_per_robe=SILK_PER_ROBE,
            carried={
                good: goods_owned(player, good)
                for good in ALL_GOODS
                if goods_owned(player, good)
            },
            income=income_per_day(player),
            max_income_days=MAX_INCOME_DAYS,
            rested=player["travel"]["inn_rested"],
            guard_days=guard_days_left(inn["guarded_until"]),
            guard_cost=GUARD_COST,
            guard_term=GUARD_DAYS,
            refund=CLOSE_REFUND,
        )
    return panel


def storage_total(inn):
    return sum(inn["storage"].values())


def storage_capacity(inn):
    return STORAGE_CAPACITY + (WAREHOUSE_SPACE if "Warehouse" in inn["rooms"] else 0)


def best_standing(player):
    """The owner's best standing in the two end cities of the current road."""
    travel = player["travel"]
    return max(get_rep(player["id"], city) for city in (travel["from"], travel["to"]))


def road_name(road):
    city_a, city_b = road.split("-")
    return MAP[city_a]["connections"][city_b]["route_name"]


def _current_road(player):
    return road_id(player["travel"]["from"], player["travel"]["to"])


def _tell_both_cities(player, action):
    """Write "<player> <action> on the <road>." to both end cities."""
    travel = player["travel"]
    for city_id in (travel["from"], travel["to"]):
        record_event(
            "caravanserai",
            f"{player['name']} {action} on the {travel['route_name']}.",
            player_id=player["id"],
            city_id=city_id,
            data={"road_id": _current_road(player)},
        )


def missing_to_build(player):
    """What the player still needs before they can build on this road."""
    travel = player["travel"]
    missing = []
    if player["level"] < BUILD_LEVEL:
        missing.append(f"level {BUILD_LEVEL}")
    ends = (travel["from"], travel["to"])
    if best_standing(player) < BUILD_STANDING:
        cities = " or ".join(MAP[city]["name"] for city in ends)
        missing.append(
            f"{rep_tier(BUILD_STANDING)} standing ({BUILD_STANDING}) in {cities}"
        )
    if player["gold"] < BUILD_COST:
        missing.append(format_money(BUILD_COST))
    return missing


def build_inn(player):
    if not at_halfway(player):
        return "You can only build at the halfway point of a road."

    inn = get_inn(player["id"])
    if inn:
        return f"You already own a caravanserai on the {road_name(inn['road_id'])}."

    missing = missing_to_build(player)
    if missing:
        return f"To build a caravanserai here you need {', '.join(missing)}."

    player["gold"] -= BUILD_COST
    now = int(time.time())
    execute(
        "INSERT INTO caravanserais (player_id, road_id, built_at, income_at) "
        "VALUES (?, ?, ?, ?)",
        (player["id"], _current_road(player), now, now),
    )
    _tell_both_cities(player, "opened a caravanserai")
    return (
        f"You open a caravanserai on the {player['travel']['route_name']} "
        f"for {format_money(BUILD_COST)}."
    )


def close_inn(player):
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."
    if storage_total(inn):
        return "Empty the storage before you close your caravanserai."

    lines = _pay_income(player, inn)
    for room in inn["rooms"]:
        remove_room(player["id"], room)
    execute("DELETE FROM caravanserais WHERE player_id = ?", (player["id"],))
    player["gold"] += CLOSE_REFUND
    _tell_both_cities(player, "closed their caravanserai")
    return "\n".join(
        lines + [f"You close your caravanserai and get {format_money(CLOSE_REFUND)} back."]
    )


def income_per_day(player):
    """What an inn on the current road earns at today's danger."""
    travel = player["travel"]
    danger, _ = effective_danger(travel["from"], travel["to"])
    return INCOME_PER_STEP * (INCOME_BASE - danger)


def _pay_income(player, inn):
    """Pay for the whole days since the last payment. Part of a day carries over."""
    now = int(time.time())
    days = max(0, now - inn["income_at"]) // DAY
    if days == 0:
        return []

    if days >= MAX_INCOME_DAYS:
        days = MAX_INCOME_DAYS
        paid_until = now
    else:
        paid_until = inn["income_at"] + days * DAY

    income = days * income_per_day(player)
    player["gold"] += income
    execute(
        "UPDATE caravanserais SET income_at = ? WHERE player_id = ?",
        (paid_until, player["id"]),
    )
    return [f"Your caravanserai earned {format_money(income)}."]


def stop_at_halfway(player):
    """The message lines for reaching the halfway point. Pays the owner."""
    inn = inn_here(player)
    if inn is None:
        return ["You reach the halfway point of the road."]
    lines = ["You stop at your caravanserai."] + _pay_income(player, inn)
    lines += stop_effects(player, inn["rooms"])
    if "Majlis" in inn["rooms"]:
        lines.append(true_rumour())
    return lines


def rest_at_inn(player):
    if inn_here(player) is None:
        return "You do not own a caravanserai here."
    if player["travel"]["inn_rested"]:
        return "You have already rested here on this journey."

    max_health = compute_total_stats(player)["max_health"]
    if player["current_health"] >= max_health:
        return "You are already at full health."

    player["travel"]["inn_rested"] = True
    player["current_health"] = min(
        max_health, player["current_health"] + int(max_health * REST_HEALTH)
    )
    return (
        "You rest at your own caravanserai. "
        f"Health: {player['current_health']} / {max_health}."
    )


def hire_guards(player):
    """Guards make the road safer for everyone, see roads.effective_danger."""
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."

    now = int(time.time())
    guarded_until = max(now, inn["guarded_until"]) + GUARD_DAYS * DAY
    if guarded_until > now + MAX_GUARD_DAYS * DAY:
        return f"Guards can be paid for at most {MAX_GUARD_DAYS} days ahead."
    if player["gold"] < GUARD_COST:
        return f"Guards cost {format_money(GUARD_COST)} for {GUARD_DAYS} days."

    player["gold"] -= GUARD_COST
    execute(
        "UPDATE caravanserais SET guarded_until = ? WHERE player_id = ?",
        (guarded_until, player["id"]),
    )
    _tell_both_cities(player, "hired guards for the caravanserai")
    return (
        f"You pay the guards {format_money(GUARD_COST)}. They watch the road "
        f"for {guard_days_left(guarded_until)} days."
    )


def guard_days_left(guarded_until):
    """Days of guarding left, counting a started day as a whole one."""
    return ceil(max(0, guarded_until - int(time.time())) / DAY)


def _change_storage(player, inn, item_name, amount):
    storage = inn["storage"]
    storage[item_name] = storage.get(item_name, 0) + amount
    if storage[item_name] <= 0:
        del storage[item_name]
    execute(
        "UPDATE caravanserais SET storage = ? WHERE player_id = ?",
        (json.dumps(storage), player["id"]),
    )


def store_goods(player, item_name, quantity):
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."

    owned = goods_owned(player, item_name)
    if owned < quantity:
        return f"You only have {owned} {item_name} with you."

    free = storage_capacity(inn) - storage_total(inn)
    if free < quantity:
        return f"Your storage only has room for {free} more unit(s)."

    remove_goods(player, item_name, quantity)
    _change_storage(player, inn, item_name, quantity)
    return f"Stored {quantity} {item_name} in your caravanserai."


def take_goods(player, item_name, quantity):
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."

    stored = inn["storage"].get(item_name, 0)
    if stored < quantity:
        return f"Your storage only holds {stored} {item_name}."

    space = pack_free_space(player) + caravan_free_space(player)
    if space < quantity:
        return f"You only have room for {space} more unit(s). Camels carry more."

    _change_storage(player, inn, item_name, -quantity)
    add_goods(player, item_name, quantity)
    return f"Took {quantity} {item_name} from your caravanserai."


def _room_choices(player, inn):
    """Rooms the owner does not have yet, with what still stands in the way."""
    standing = best_standing(player)
    return [
        {
            "name": room,
            "text": details["text"],
            "cost": details["cost"],
            "needs": (
                None
                if standing >= details["standing"]
                else f"{rep_tier(details['standing'])} ({details['standing']})"
            ),
        }
        for room, details in ROOMS.items()
        if room not in inn["rooms"]
    ]


def build_room(player, room):
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."
    if room not in ROOMS:
        return "Unknown room."
    if room in inn["rooms"]:
        return f"You already have the {room}."

    slots = room_slots(player)
    if len(inn["rooms"]) >= slots:
        return (
            f"At level {player['level']} your caravanserai has space for {slots} "
            "room(s). Remove one or gain levels."
        )

    needed = ROOMS[room]["standing"]
    if best_standing(player) < needed:
        return (
            f"The {room} needs {rep_tier(needed)} standing ({needed}) "
            "at one end of this road."
        )

    cost = ROOMS[room]["cost"]
    if player["gold"] < cost:
        return f"The {room} costs {format_money(cost)}."

    player["gold"] -= cost
    add_room(player["id"], room)
    lines = [f"You add the {room} to your caravanserai for {format_money(cost)}."]
    return "\n".join(lines + stop_effects(player, [room]))


def remove_inn_room(player, room):
    inn = inn_here(player)
    if inn is None:
        return "You do not own a caravanserai here."
    if room not in inn["rooms"]:
        return "Your caravanserai has no such room."
    if room == "Warehouse" and storage_total(inn) > STORAGE_CAPACITY:
        return f"Take goods out until at most {STORAGE_CAPACITY} units are left."

    remove_room(player["id"], room)
    return f"You clear out the {room}. There is space for another room."


def make_robes(player, quantity):
    if not has_workshop(player):
        return "You need your own Workshop to make robes."

    silk = quantity * SILK_PER_ROBE
    owned = goods_owned(player, "Silk")
    if owned < silk:
        return f"{quantity} Robes take {silk} Silk. You have {owned} with you."

    silk_cost = silk * paid_per_unit(player, "Silk")
    remove_goods(player, "Silk", silk)
    remember_cost(player, "Robes", quantity, silk_cost)
    add_goods(player, "Robes", quantity)
    return f"Your workshop turns {silk} Silk into {quantity} Robes."


def host_guests(player):
    inn = inn_here(player)
    if inn is None or "Majlis" not in inn["rooms"]:
        return "You need your own Majlis to host guests."

    travel = player["travel"]
    if travel["inn_hosted"]:
        return "You have already hosted guests on this journey."
    if player["gold"] < HOST_COST:
        return f"Hosting guests costs {format_money(HOST_COST)}."

    player["gold"] -= HOST_COST
    travel["inn_hosted"] = True
    lines = [f"You host travellers in your majlis for {format_money(HOST_COST)}."]
    for city_id in (travel["from"], travel["to"]):
        lines += earn_rep(player, city_id, HOST_STANDING)
    return "\n".join(lines)
