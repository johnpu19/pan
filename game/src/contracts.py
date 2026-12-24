"""Contracts from the notice board. Only standing is at stake, never money or goods.

Offers are worked out from the city and the hour, so every player sees the same
board and nothing is stored until someone accepts. Several players can take the
same offer.
"""

import random
import time

from .caravan import caravan_free_space, goods_owned, pack_free_space, remove_goods
from .data import CITIES, GOODS, SPECIALTIES
from .map import MAP
from .money import format_money
from .prices import trade_total
from .storage import execute
from .utils import normal_prices
from .world import change_rep, earn_rep, record_event, rep_tier

BOARD_SIZE = 4
BOARD_SECONDS = 60 * 60
MAX_CONTRACTS = 3
DAY = 24 * 60 * 60

FAIL_STANDING = -2
REWARD_STANDING = 2

DELIVER_DAYS = 5
DELIVER_UNITS = (5, 10)
DELIVER_PER_DAY = 8  # dirhams per day of road
DELIVER_PER_DANGER = 5

SUPPLY_DAYS = 5
SUPPLY_UNITS = (5, 15)
SUPPLY_FACTOR = 1.25  # of the normal selling price

COLUMNS = (
    "offer_id", "kind", "city_id", "to_city", "good", "quantity", "reward", "days",
)


def _offer(offer_id, kind, city_id, days, reward, to_city=None, good=None, quantity=0):
    return {
        "offer_id": offer_id, "kind": kind, "city_id": city_id, "to_city": to_city,
        "good": good, "quantity": quantity, "reward": reward, "days": days,
    }


def _deliver_offer(offer_id, city_id, dice):
    to_city = dice.choice(sorted(MAP[city_id]["connections"]))
    route = MAP[city_id]["connections"][to_city]
    reward = route["distance"] * DELIVER_PER_DAY + route["danger"] * DELIVER_PER_DANGER
    return _offer(
        offer_id, "deliver", city_id, DELIVER_DAYS, reward,
        to_city=to_city,
        good=dice.choice(sorted(GOODS)),
        quantity=dice.randint(*DELIVER_UNITS),
    )


def _supply_offer(offer_id, city_id, dice):
    made_here = SPECIALTIES[city_id]["makes"]
    good = dice.choice([g for g in sorted(GOODS) if g not in made_here])
    quantity = dice.randint(*SUPPLY_UNITS)
    reward = round(CITIES[city_id][good]["sell"] * SUPPLY_FACTOR * quantity)
    return _offer(
        offer_id, "supply", city_id, SUPPLY_DAYS, reward,
        to_city=city_id, good=good, quantity=quantity,
    )


def board(city_id, hour=None):
    """The offers in this city this hour. The same for every player."""
    if hour is None:
        hour = int(time.time()) // BOARD_SECONDS
    dice = random.Random(f"{city_id}-{hour}")
    makers = [_deliver_offer, _supply_offer]
    makers += [dice.choice(makers) for _ in range(BOARD_SIZE - 2)]
    return [
        make(f"{city_id}-{hour}-{slot}", city_id, dice)
        for slot, make in enumerate(makers)
    ]


def _find_offer(city_id, offer_id):
    """Also looks at the last hour, in case the board changed while reading it."""
    hour = int(time.time()) // BOARD_SECONDS
    offers = board(city_id, hour) + board(city_id, hour - 1)
    return next((o for o in offers if o["offer_id"] == offer_id), None)


def describe(contract):
    """The task as part of a sentence: "carry 6 sealed Silk to Mosul"."""
    if contract["kind"] == "deliver":
        return (
            f"carry {contract['quantity']} sealed {contract['good']} "
            f"to {MAP[contract['to_city']]['name']}"
        )
    return (
        f"bring {contract['quantity']} {contract['good']} "
        f"to {MAP[contract['to_city']]['name']}"
    )


def _read(where, parameters):
    rows = execute(
        f"SELECT {', '.join(COLUMNS)}, deadline FROM contracts WHERE {where} "
        "ORDER BY deadline, offer_id",
        parameters,
    ).fetchall()
    return [dict(zip(COLUMNS + ("deadline",), row)) for row in rows]


def open_contracts(player_id):
    return _read("player_id = ? AND status = 'accepted'", (player_id,))


def _taken(player_id):
    """Every offer this player ever accepted. Each can be taken only once."""
    rows = execute("SELECT offer_id FROM contracts WHERE player_id = ?", (player_id,))
    return {offer_id for (offer_id,) in rows.fetchall()}


def _find_open(player, offer_id):
    return next(
        (c for c in open_contracts(player["id"]) if c["offer_id"] == offer_id), None
    )


def _close(player, contract, status):
    execute(
        "UPDATE contracts SET status = ? WHERE player_id = ? AND offer_id = ?",
        (status, player["id"], contract["offer_id"]),
    )


def missing_to_take(player, offer):
    """Why the player cannot take this offer right now, or None."""
    route = MAP[offer["city_id"]]["connections"].get(offer["to_city"], {})
    if player["level"] < route.get("min_level", 1):
        return f"The road there needs level {route['min_level']}."
    if len(open_contracts(player["id"])) >= MAX_CONTRACTS:
        return f"You already have {MAX_CONTRACTS} contracts."
    if offer["kind"] == "deliver":
        space = pack_free_space(player) + caravan_free_space(player)
        if space < offer["quantity"]:
            return f"You need room for {offer['quantity']} units and have {space}."
    return None


def take_contract(player, offer_id):
    offer = _find_offer(player["city"], offer_id)
    if offer is None:
        return "That offer is no longer on the board."
    if offer_id in _taken(player["id"]):
        return "You have already taken that contract."
    missing = missing_to_take(player, offer)
    if missing:
        return missing

    now = int(time.time())
    execute(
        f"INSERT INTO contracts ({', '.join(COLUMNS)}, player_id, accepted_at, "
        f"deadline, status) VALUES ({', '.join('?' * len(COLUMNS))}, ?, ?, ?, 'accepted')",
        tuple(offer[c] for c in COLUMNS)
        + (player["id"], now, now + offer["days"] * DAY),
    )
    return f"You agree to {describe(offer)} within {offer['days']} days."


def _complete(player, contract, reward, cities):
    _close(player, contract, "done")
    player["gold"] += reward
    lines = [f"Contract done: {describe(contract)}. You earn {format_money(reward)}."]
    for city_id in cities:
        lines += earn_rep(player, city_id, REWARD_STANDING)
    record_event(
        "contract",
        f"{player['name']} kept a contract in {MAP[cities[0]]['name']}.",
        player_id=player["id"],
        city_id=cities[0],
        data={"kind": contract["kind"], "reward": reward},
    )
    return lines


def deliver_here(player):
    """Hand over every delivery for this city. Called on arrival."""
    lines = []
    for contract in open_contracts(player["id"]):
        if contract["kind"] == "deliver" and contract["to_city"] == player["city"]:
            lines += _complete(player, contract, contract["reward"], [player["city"]])
    return lines


def supply_reward(player, contract):
    """At least what the souq would pay this player for the same goods today."""
    good, quantity = contract["good"], contract["quantity"]
    own_price = normal_prices(player)[good]["sell"]
    return max(
        contract["reward"], trade_total(player["city"], good, own_price, -quantity)
    )


def hand_over(player, offer_id):
    contract = _find_open(player, offer_id)
    if contract is None or contract["kind"] != "supply":
        return "You have no such contract."
    if contract["to_city"] != player["city"]:
        return f"These goods are wanted in {MAP[contract['to_city']]['name']}."
    owned = goods_owned(player, contract["good"])
    if owned < contract["quantity"]:
        return f"You need {contract['quantity']} {contract['good']} and have {owned}."

    reward = supply_reward(player, contract)
    remove_goods(player, contract["good"], contract["quantity"])
    return "\n".join(_complete(player, contract, reward, [player["city"]]))


def _fail(player, contract, reason):
    """Costs a little standing where the contract was given, and nothing else."""
    _close(player, contract, "failed")
    standing = change_rep(
        player["id"], contract["city_id"], FAIL_STANDING, name=player["name"]
    )
    return (
        f"{reason}: {describe(contract)}. Your standing in "
        f"{MAP[contract['city_id']]['name']} falls to {standing} ({rep_tier(standing)})."
    )


def give_up(player, offer_id):
    contract = _find_open(player, offer_id)
    if contract is None:
        return "You have no such contract."
    return _fail(player, contract, "You give up a contract")


def settle(player):
    """Close contracts whose time ran out while nobody was looking. Returns lines."""
    now = int(time.time())
    return [
        _fail(player, contract, "A contract ran out")
        for contract in open_contracts(player["id"])
        if contract["deadline"] <= now
    ]


def time_left(deadline):
    seconds = max(0, deadline - int(time.time()))
    if seconds >= DAY:
        days = seconds // DAY
        return f"{days} day{'s' if days != 1 else ''}"
    hours = max(1, seconds // 3600)
    return f"{hours} hour{'s' if hours != 1 else ''}"


def with_lines(message, lines):
    """Add lines above a message, which is text, a fight scene or None."""
    if not lines:
        return message
    text = "\n".join(lines)
    if isinstance(message, dict):
        return {**message, "text": f"{text}\n{message['text']}"}
    return f"{text}\n{message}" if message else text
