"""Small things to do in a city, from rumours to a guide for the road.

Each works once per visit. Arriving in a city starts a new visit, see travel.py.
Everything told here is read from the game as it is right now, never made up.
"""

import random

from .artifacts import ALMS_FACTOR, wears
from .bandits import bandit_enemy, living_bandits
from .contracts import notice_board
from .data import GOODS, SPECIALTIES
from .items import SHARP_DAMAGE, SHARP_FIGHTS, item_template
from .map import MAP
from .money import format_money
from .prices import trade_total
from .roads import MIN_DANGER
from .rooms import unusual_prices_and_roads
from .stolen import goods_held_by_bandits
from .travel import get_available_destinations
from .utils import (
    HAGGLE_CITY,
    HAGGLE_PERCENT,
    compute_total_stats,
    equipped_weapon,
    get_market,
    normal_prices,
)
from .world import earn_rep, recent_events, record_event

ROUND_COST = 10
ROUND_UNITS = 10  # the best trade is worked out for this many units
ALMS_COST = 10
ALMS_STANDING = 1
HAMMAM_COST = 5
HAMMAM_HEALTH = 0.2
LIBRARY_CITY = "baghdad"
BLADESMITH_CITY = "damascus"
SHARPEN_COST = 20
BRIDGE_CITY = "mosul"
TOLL_SHARE = 10
GUIDE_COST = 15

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

    standing = ALMS_STANDING * (ALMS_FACTOR if wears(player, "alms") else 1)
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
        + earn_rep(player, city_id, standing)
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


# ── Damascus: the bladesmith ──


def sharpen(player):
    """A sharp weapon hits harder for its next fights, see items.py."""
    if player["city"] != BLADESMITH_CITY:
        return "Only the bladesmiths of Damascus do that."
    if player["visit"]["sharpened"]:
        return "You have already been at the grindstone on this visit."
    weapon = equipped_weapon(player)
    if weapon is None:
        return "Equip a weapon first, then the smith can sharpen it."
    if weapon.get("sharp", 0) >= SHARP_FIGHTS:
        return "Your weapon is already as sharp as it gets."
    if player["gold"] < SHARPEN_COST:
        return f"Sharpening costs {format_money(SHARPEN_COST)}."

    player["gold"] -= SHARPEN_COST
    player["visit"]["sharpened"] = True
    weapon["sharp"] = SHARP_FIGHTS
    name = item_template(weapon)["name"]
    return (
        f"Your {name} is sharp again for {format_money(SHARPEN_COST)}: "
        f"+{SHARP_DAMAGE} damage in its next {SHARP_FIGHTS} fights."
    )


# ── Aleppo and Mosul: haggling ──


def haggle_chance(player):
    """Percent. A clear head helps, but nobody wins every time."""
    return min(90, 40 + compute_total_stats(player)["intellect"] * 4)


def _haggle(player):
    return _dice.randint(1, 100) <= haggle_chance(player)


def haggle_price(player, good):
    """A better selling price for one good during this visit, see utils.normal_prices."""
    if player["city"] != HAGGLE_CITY:
        return "Only the merchants of Aleppo's khan enjoy that."
    if player["visit"]["haggle"]:
        return "You have already haggled on this visit."
    if good not in GOODS:
        return "Choose a good to haggle over."

    won = _haggle(player)
    player["visit"]["haggle"] = {"good": good, "won": won}
    if won:
        return f"They laugh, groan and give in: {good} sells for {HAGGLE_PERCENT}% more on this visit."
    return f"They only laugh. The price of {good} stays as it is."


def haggle_toll(player):
    """Speak for the merchants waiting at the bridge and share what they save."""
    if player["city"] != BRIDGE_CITY:
        return "The toll bridge is in Mosul."
    if player["visit"]["toll"]:
        return "You have already haggled over the toll on this visit."

    if _haggle(player):
        player["visit"]["toll"] = "won"
        player["gold"] += TOLL_SHARE
        return f"The toll comes down, and the merchants give you {format_money(TOLL_SHARE)}."
    player["visit"]["toll"] = "lost"
    return "The toll stays as it is. The merchants thank you for trying."


# ── Mosul: the frontier tavern ──


def ask_about_bandit(player, bandit_id):
    """What the tavern knows about one named bandit, all of it true."""
    if player["city"] != BRIDGE_CITY:
        return "The frontier tavern is in Mosul."
    if player["visit"]["tavern"]:
        return "You have already asked around on this visit."
    bandit = next((b for b in living_bandits() if str(b["id"]) == str(bandit_id)), None)
    if bandit is None:
        return "Nobody here knows a bandit like that."

    enemy = bandit_enemy(bandit["name"], bandit["trait"])
    held = {b["name"]: b["units"] for b in goods_held_by_bandits()}.get(bandit["name"], 0)
    start, end = bandit["road_id"].split("-")
    player["visit"]["tavern"] = (
        f"{bandit['name']} lives on the road between {MAP[start]['name']} and "
        f"{MAP[end]['name']}. {bandit['trait']}: {bandit['trait_text']}. "
        f"Can take {enemy.max_health} damage and strikes for "
        f"{enemy.damage_min} to {enemy.damage_max}. "
        + (f"Is hiding {held} stolen goods." if held else "Has no stolen goods hidden.")
    )
    return f"You ask around about {bandit['name']}."


def hire_guide(player, destination):
    """One step less danger on the next journey, see travel.get_available_destinations."""
    if player["city"] != BRIDGE_CITY:
        return "Guides wait in the frontier tavern in Mosul."
    if player["visit"]["guide"]:
        return "You have already hired a guide on this visit."
    route = get_available_destinations(player).get(destination)
    if route is None:
        return "No guide knows a way there from here."
    if route["danger"] <= MIN_DANGER:
        return f"The {route['route_name']} is as safe as it gets. You need no guide."
    if player["gold"] < GUIDE_COST:
        return f"A guide costs {format_money(GUIDE_COST)}."

    player["gold"] -= GUIDE_COST
    player["visit"]["guide"] = destination
    return (
        f"A guide for {format_money(GUIDE_COST)} will take you along the "
        f"{route['route_name']}: danger {route['danger'] - 1} instead of {route['danger']}."
    )
