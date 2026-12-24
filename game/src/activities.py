"""Small things to do in a city: rumours, alms, the hammam and the library.

Each works once per visit. Arriving in a city starts a new visit, see travel.py.
Everything told here is read from the game as it is right now, never made up.
"""

import random

from .contracts import notice_board
from .data import GOODS, SPECIALTIES
from .map import MAP
from .money import format_money
from .prices import trade_total
from .rooms import unusual_prices_and_roads
from .stolen import goods_held_by_bandits
from .travel import get_available_destinations
from .utils import compute_total_stats, get_market, normal_prices
from .world import earn_rep, recent_events, record_event

ROUND_COST = 10
ROUND_UNITS = 10  # the best trade is worked out for this many units
ALMS_COST = 10
ALMS_STANDING = 1
HAMMAM_COST = 5
HAMMAM_HEALTH = 0.2
LIBRARY_CITY = "baghdad"

NEWS_KINDS = ("fight", "bandit", "contract", "rep_tier", "alms")

_dice = random.Random()  # its own dice, so listening never changes what else is rolled


def _in_city(player, city_id):
    """The same player standing in another city, to work out prices there."""
    return {**player, "city": city_id}


def _first_upper(text):
    return text[0].upper() + text[1:]


def rumours(player):
    """{kind: [lines]}: everything a guest could truthfully tell right now."""
    here = player["city"]
    others = [city_id for city_id in MAP if city_id != here]
    found = {
        "unusual": [f"{_first_upper(line)}." for line in unusual_prices_and_roads()],
        "loot": [
            f"{bandit['name']} is hiding {bandit['units']} stolen goods "
            f"on the road between {MAP[bandit['ends'][0]]['name']} "
            f"and {MAP[bandit['ends'][1]]['name']}."
            for bandit in goods_held_by_bandits()
        ],
        "news": [
            f"News from {MAP[city_id]['name']}: {event['summary']}"
            for city_id in others
            for event in recent_events(city_id)
            if event["kind"] in NEWS_KINDS and event["player_id"] != player["id"]
        ],
        "work": [
            f"On the notice board in {MAP[city_id]['name']}: "
            f"{offer['text']}, for {format_money(offer['reward'])}."
            for city_id in others
            for offer in notice_board(_in_city(player, city_id))
        ],
        "wanted": [],
    }
    for city_id in others:
        market = get_market(_in_city(player, city_id))
        found["wanted"] += [
            f"The souq in {MAP[city_id]['name']} pays you "
            f"{format_money(market[good]['sell'])} for {good} today."
            for good in SPECIALTIES[city_id]["wants"]
        ]
    return {kind: lines for kind, lines in found.items() if lines}


def best_trade(player):
    """(profit, good, city_id) for the best load to a city next door, today."""
    here = player["city"]
    prices = normal_prices(player)
    trades = []
    for city_id in get_available_destinations(player):
        there = normal_prices(_in_city(player, city_id))
        for good in GOODS:
            cost = trade_total(here, good, prices[good]["buy"], ROUND_UNITS)
            income = trade_total(city_id, good, there[good]["sell"], -ROUND_UNITS)
            trades.append((income - cost, good, city_id))
    return max(trades)


def listen(player):
    if player["visit"]["rumour"]:
        return "You have heard the talk of this visit."
    lines = _dice.choice(list(rumours(player).values()))
    player["visit"]["rumour"] = _dice.choice(lines)
    return "You sit down and listen."


def buy_round(player):
    if player["visit"]["rumour"]:
        return "You have heard the talk of this visit."
    if player["gold"] < ROUND_COST:
        return f"A round of coffee costs {format_money(ROUND_COST)}."

    player["gold"] -= ROUND_COST
    profit, good, city_id = best_trade(player)
    if profit > 0:
        rumour = (
            f"The best trade from here today: {ROUND_UNITS} {good} to "
            f"{MAP[city_id]['name']} bring you {format_money(profit)} profit."
        )
    else:
        rumour = "Nothing from this souq brings a profit next door today."
    player["visit"]["rumour"] = rumour
    return f"You buy a round for {format_money(ROUND_COST)}, and a merchant leans closer."


def give_alms(player):
    if player["visit"]["alms"]:
        return "You have already given alms on this visit."
    if player["gold"] < ALMS_COST:
        return f"You would like to give {format_money(ALMS_COST)}, but you do not have it."

    player["gold"] -= ALMS_COST
    player["visit"]["alms"] = True
    city_id = player["city"]
    record_event(
        "alms",
        f"{player['name']} gave alms in {MAP[city_id]['name']}.",
        player_id=player["id"],
        city_id=city_id,
    )
    return "\n".join(
        [f"You give {format_money(ALMS_COST)} to the poor at the gate."]
        + earn_rep(player, city_id, ALMS_STANDING)
    )


def visit_hammam(player):
    if player["visit"]["hammam"]:
        return "You have already been to the hammam on this visit."
    max_health = compute_total_stats(player)["max_health"]
    if player["current_health"] >= max_health:
        return "You are already at full health."
    if player["gold"] < HAMMAM_COST:
        return f"The hammam costs {format_money(HAMMAM_COST)}."

    player["gold"] -= HAMMAM_COST
    player["visit"]["hammam"] = True
    player["current_health"] = min(
        max_health, player["current_health"] + round(max_health * HAMMAM_HEALTH)
    )
    return (
        f"Steam, hot stone and clean clothes for {format_money(HAMMAM_COST)}. "
        f"Health: {player['current_health']} / {max_health}."
    )


def read_letters(player, city_id):
    """What another city's souq pays this player today."""
    if player["city"] != LIBRARY_CITY:
        return "Only Baghdad has a library."
    if player["visit"]["library"]:
        return "You have already read the letters on this visit."
    if city_id not in MAP or city_id == LIBRARY_CITY:
        return "The library has letters from the other three cities."

    market = get_market(_in_city(player, city_id))
    prices = ", ".join(f"{good} {format_money(market[good]['sell'])}" for good in GOODS)
    player["visit"]["library"] = f"The souq in {MAP[city_id]['name']} pays you: {prices}."
    return f"You read the merchants' letters from {MAP[city_id]['name']}."
