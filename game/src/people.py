"""The people in the cities. Who they are and what they say is in people.toml.

Lines are picked by what is true in the game right now. Talking is free, and
gifts change nothing but how someone speaks to you.
"""

import os
import random
import string
import time
import tomllib

from .bandits import living_bandits
from .caravan import goods_owned, remove_goods
from .city_art import PLACES, place_name
from .data import ALL_GOODS, CITIES
from .enemies import a_foe
from .map import MAP
from .prices import percent_from_normal, price_factor
from .roads import effective_danger
from .storage import execute
from .world import get_rep, last_event, rep_tier, road_id

PEOPLE_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "people.toml")

TIERS = {
    "Stranger": "stranger",
    "Known": "known",
    "Respected": "respected",
    "Honoured": "honoured",
    "Distrusted": "distrusted",
    "Notorious": "distrusted",
}

ALWAYS = {"name", "city"}
TRADE = {"good", "quantity", "trade_city"}
PRICE = {"good", "price_city", "percent"}
ROAD = {"road", "road_city", "danger"}

# When a line may be said, and the extra words it can use.
CONDITIONS = {
    "any": set(),
    "first meeting": set(),
    **{tier: set() for tier in TIERS.values()},
    "you bought": TRADE,
    "you sold": TRADE,
    "you won": {"enemy"},
    "you lost": {"enemy"},
    "trade tip": {"good", "price_city"},
    "price high": PRICE,
    "price low": PRICE,
    "road dangerous": ROAD,
    "road quiet": ROAD,
    "bandit nearby": {"bandit", "road", "road_city"},
    "gift now": {"good", "gifts"},
    "after gift": {"gifts"},
}

DANGEROUS = 4
QUIET = 1

_dice = random.Random()  # its own dice, so talking never changes what else is rolled
_cache = {}


# ── Reading the file ──


def load_people(path=None):
    """Returns (people, problems). Read again only when the file has changed."""
    path = path or PEOPLE_FILE
    try:
        stamp = os.stat(path).st_mtime_ns
        if _cache.get(path, (None,))[0] != stamp:
            with open(path, "rb") as file:
                _cache[path] = (stamp, _check(tomllib.load(file)))
        return _cache[path][1]
    except FileNotFoundError:
        return [], ["The file is missing."]
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return [], [f"The file cannot be read: {error}."]


def _check(data):
    """Keep everything that is right, and say what is wrong with the rest."""
    people, problems = [], []
    entries = data.get("person", [])
    if not isinstance(entries, list):
        return [], ["Write [[person]] with two square brackets on each side."]

    for number, entry in enumerate(entries, 1):
        person, wrong = _check_person(entry, number)
        if person and person["name"] in {p["name"] for p in people}:
            person, wrong = None, wrong + [f"There are two people called {person['name']}."]
        if person:
            people.append(person)
        problems += wrong
    return people, problems


def _check_person(entry, number):
    who = entry.get("name") if isinstance(entry, dict) else None
    who = who if isinstance(who, str) and who.strip() else f"Person {number}"
    if not isinstance(entry, dict):
        return None, [f"{who} is not written as [[person]]."]

    for key in ("name", "city", "place", "personality", "likes"):
        if not isinstance(entry.get(key), str) or not entry[key].strip():
            return None, [f'{who} needs a {key}, written as {key} = "...".']

    city = entry["city"].strip().lower()
    if city not in MAP:
        return None, [f"{who}: there is no city called {entry['city']}."]
    places = {place_name(city, place).lower(): place for place in PLACES}
    places["gate"] = "gate"
    place = places.get(entry["place"].strip().lower())
    if place is None:
        return None, [
            f"{who}: {MAP[city]['name']} has no place called {entry['place']}. "
            f"It has: {', '.join(places)}."
        ]
    if entry["likes"] not in ALL_GOODS:
        return None, [f"{who}: {entry['likes']} is not one of the goods."]

    lines, problems = [], []
    written = entry.get("line", [])
    for line in written if isinstance(written, list) else []:
        wrong = _line_problem(line)
        if wrong:
            problems.append(f"{who}: {wrong}")
        else:
            lines.append({"when": line.get("when", "any"), "say": line["say"]})
    if not any(line["when"] == "any" for line in lines):
        return None, problems + [f'{who} needs at least one line with when = "any".']

    person = {
        "name": who, "city": city, "place": place, "likes": entry["likes"],
        "personality": entry["personality"], "lines": lines,
    }
    return person, problems


def _line_problem(line):
    if not isinstance(line, dict):
        return "write each line as [[person.line]]."
    say, when = line.get("say"), line.get("when", "any")
    if not isinstance(say, str) or not say.strip():
        return 'every line needs say = "...".'
    if not isinstance(when, str) or when not in CONDITIONS:
        return f'when = "{when}" is not known (in "{say}").'
    try:
        parts = list(string.Formatter().parse(say))
    except ValueError:
        return f'the braces do not match in "{say}".'
    for _, word, spec, conversion in parts:
        if word is None:
            continue
        if word not in CONDITIONS[when] | ALWAYS or spec or conversion:
            return f'{{{word}}} cannot be used with when = "{when}" (in "{say}").'
    return None


# ── What is true right now ──


def _trade_facts(player):
    trade = last_event(player["id"], "trade")
    if not trade:
        return {}
    data = trade["data"]
    when = "you bought" if data["action"] == "buy" else "you sold"
    return {when: {"good": data["good"], "quantity": data["quantity"],
                   "trade_city": MAP[trade["city_id"]]["name"]}}


def _fight_facts(player):
    fight = last_event(player["id"], "fight")
    if not fight:
        return {}
    return {"you won" if fight["data"]["won"] else "you lost":
            {"enemy": a_foe(fight["data"]["enemy"])}}


def _price_facts(city_id):
    facts = {}
    moved = [
        (percent_from_normal(city, good), good, MAP[city]["name"])
        for city, prices in CITIES.items() for good in prices
    ]
    for when, (percent, good, city) in (("price high", max(moved)), ("price low", min(moved))):
        if percent and (percent > 0) == (when == "price high"):
            facts[when] = {"good": good, "price_city": city, "percent": abs(percent)}

    def profit(other, good):
        buy = CITIES[city_id][good]["buy"] * price_factor(city_id, good)
        return CITIES[other][good]["sell"] * price_factor(other, good) - buy

    most, good, other = max(
        (profit(other, good), good, other)
        for other in MAP[city_id]["connections"] for good in CITIES[city_id]
    )
    if most > 0:
        facts["trade tip"] = {"good": good, "price_city": MAP[other]["name"]}
    return facts


def _road_facts(city_id):
    facts = {}
    roads = []
    for other, route in MAP[city_id]["connections"].items():
        danger, _ = effective_danger(city_id, other)
        roads.append((danger, danger - route["danger"], other))
    worst = [r for r in roads if r[0] >= DANGEROUS or r[1] > 0]
    best = [r for r in roads if r[0] <= QUIET or r[1] < 0]
    for when, found in (("road dangerous", worst and max(worst)), ("road quiet", best and min(best))):
        if found:
            facts[when] = {**_road_words(city_id, found[2]), "danger": found[0]}

    for bandit in living_bandits():
        for other in MAP[city_id]["connections"]:
            if bandit["road_id"] == road_id(city_id, other):
                facts["bandit nearby"] = {**_road_words(city_id, other), "bandit": bandit["name"]}
    return facts


def _road_words(city_id, other):
    return {
        "road": MAP[city_id]["connections"][other]["route_name"],
        "road_city": MAP[other]["name"],
    }


def what_is_true(player, gifts=0):
    """{condition: extra words} for everything that fits right now."""
    city_id = player["city"]
    facts = {"any": {}, TIERS[rep_tier(get_rep(player["id"], city_id))]: {}}
    facts.update(_trade_facts(player))
    facts.update(_fight_facts(player))
    facts.update(_price_facts(city_id))
    facts.update(_road_facts(city_id))
    if gifts:
        facts["after gift"] = {"gifts": gifts}
    return facts


# ── Talking and giving ──


def _memory(player_id, name):
    """What this person remembers of the player, or None if they never met."""
    row = execute(
        "SELECT gifts, last_line FROM people_met WHERE player_id = ? AND person = ?",
        (player_id, name),
    ).fetchone()
    return {"gifts": row[0], "last_line": row[1]} if row else None


def _remember(player_id, name, gifts, line):
    execute(
        "INSERT INTO people_met (player_id, person, met_at, gifts, last_line) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT (player_id, person) DO UPDATE "
        "SET gifts = excluded.gifts, last_line = excluded.last_line",
        (player_id, name, int(time.time()), gifts, line),
    )


def _find(player, name):
    people, _ = load_people()
    return next(
        (p for p in people if p["name"] == name and p["city"] == player["city"]), None
    )


def _say(player, person, facts, gifts, last_line=None):
    """Pick a fitting line, not the same as last time if there is another."""
    fitting = [line for line in person["lines"] if line["when"] in facts]
    fresh = [line for line in fitting if line["say"] != last_line]
    line = _dice.choice(fresh or fitting)
    _remember(player["id"], person["name"], gifts, line["say"])
    words = {
        "name": player["name"], "city": MAP[player["city"]]["name"], **facts[line["when"]],
    }
    return {"speaker": person["name"], "text": line["say"].format(**words)}


def talk(player, name):
    person = _find(player, name)
    if person is None:
        return "Nobody by that name is here."

    memory = _memory(player["id"], name)
    if memory is None and any(l["when"] == "first meeting" for l in person["lines"]):
        return _say(player, person, {"first meeting": {}}, 0)
    memory = memory or {"gifts": 0, "last_line": None}
    facts = what_is_true(player, memory["gifts"])
    return _say(player, person, facts, memory["gifts"], memory["last_line"])


def give_gift(player, name):
    person = _find(player, name)
    if person is None:
        return "Nobody by that name is here."
    good = person["likes"]
    if not goods_owned(player, good):
        return f"You have no {good} to give."

    remove_goods(player, good, 1)
    memory = _memory(player["id"], name)
    gifts = (memory["gifts"] if memory else 0) + 1
    facts = {"gift now": {"good": good, "gifts": gifts}}
    if not any(line["when"] == "gift now" for line in person["lines"]):
        facts = {"any": {}}
    return _say(player, person, facts, gifts)


def people_at(player, place):
    """Who is at this place in the player's city, for the city page."""
    people, _ = load_people()
    return [
        {
            "name": person["name"],
            "personality": person["personality"],
            "likes": person["likes"],
            "can_give": goods_owned(player, person["likes"]) > 0,
        }
        for person in people
        if person["city"] == player["city"] and person["place"] == place
    ]


def file_problems():
    return load_people()[1]
