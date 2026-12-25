"""The journal: the player's own saved events, told as one paragraph per journey.

Nothing here is made up or stored except the notes. The sentences take turns, in
an order that depends only on the events, so an old page never changes.
"""

import json
import time

from .caravan import describe_goods
from .enemies import a_foe
from .map import MAP
from .money import format_money
from .storage import execute

MAX_NOTE_LENGTH = 500
PAGE_SIZE = 10

SENTENCES = {
    "depart": (
        "{name} left {from} on the {road}, bound for {to}.",
        "The {road} lay ahead when {name} set out from {from} for {to}.",
        "From {from}, {name} took the {road} towards {to}.",
        "Early in the morning {name} packed up in {from} and headed for {to} on the {road}.",
        "{name} said goodbye to {from}. The {road} leads to {to}, and so did this journey.",
    ),
    "escort": (
        "An escort rode along.",
        "Hired guards kept watch on both sides.",
        "This time there were guards.",
    ),
    "camp": (
        "One night, by the fire, {name} {did}.",
        "{name} made camp under the stars and {did}.",
        "When darkness came, {name} stopped for the night and {did}.",
        "There was a campfire on the way, where {name} {did}.",
    ),
    "ruins": (
        "{name} stopped to search some old ruins.",
        "There were ruins beside the road, and {name} went to look.",
        "Fallen walls stood near the road. {name} climbed over them.",
    ),
    "artifact": (
        "That was the journey on which {name} found an artifact: {artifact}.",
        "{name} found something rare: {artifact}.",
    ),
    "won": (
        "{foe} blocked the way and was driven off.",
        "{name} met {foe} on the road, fought and won.",
        "{foe} wanted the cargo and got a beating instead.",
        "There was a fight with {foe}, and {name} was the one left standing.",
    ),
    "lost": (
        "{foe} was stronger. {name} lost {loss}.",
        "{name} fought {foe} and lost: the fight, and {loss}.",
        "It went badly with {foe}, who took {loss}.",
    ),
    "paid": (
        "{foe} asked for {toll}, and {name} paid.",
        "{name} paid {foe} {toll} to pass in peace.",
        "It cost {toll} to get past {foe}.",
    ),
    "escaped": (
        "{foe} appeared, but {name} was faster.",
        "{name} got away from {foe} without a scratch.",
        "{foe} was left behind in the dust.",
    ),
    "hurt": (
        "{name} barely got away from {foe}.",
        "Escaping from {foe} left a few bruises.",
        "{foe} came close, too close, but {name} got through.",
    ),
    "quiet": (
        "Nothing happened on the way, which is the best thing a road can do.",
        "The road was quiet.",
        "Wind, sand, and nobody else for miles.",
        "The days went by without trouble.",
    ),
    "arrive": (
        "At last the gates of {to} came into view.",
        "{name} reached {to}.",
        "Then the walls of {to} rose out of the dust.",
        "{to} smelled of bread and camels when {name} arrived.",
    ),
    "unfinished": (
        "The journey is not over yet.",
        "How it ends is still open.",
    ),
    "sold": (
        "In {city}, {name} sold {goods} for {total}.",
        "The souq of {city} paid {total} for {goods}.",
        "{goods} went for {total} in {city}.",
    ),
    "bought": (
        "{name} bought {goods} in {city} for {total}.",
        "{total} went on {goods}, bought in {city}.",
        "The camels in {city} were loaded with {goods}, for {total}.",
    ),
    "contract": (
        "A promise was kept: {count} done in {city}.",
        "{name} finished {count} in {city}.",
    ),
    "alms": (
        "At the gate of {city}, {name} gave to the poor.",
        "{name} did not forget the poor of {city}.",
    ),
    "city_won": (
        "Outside the walls, {name} won {fights}.",
        "{name} went looking for trouble near {city} and won {fights}.",
    ),
    "city_lost": (
        "Outside the walls, {name} lost {fights}.",
        "Near {city}, {name} lost {fights} and limped back.",
    ),
    "tier": (
        "Word went round in {city}: {name} is {tier} there now.",
        "From then on, {name} was {tier} in {city}.",
    ),
    "opened": ("Halfway along the {road}, {name} opened a caravanserai.",),
    "closed": ("{name} closed the caravanserai on the {road}.",),
    "guards": (
        "{name} paid guards to watch over the road.",
        "New guards took their post at the caravanserai.",
    ),
    "prologue": (
        "The story of {name} begins in {city}.",
    ),
}

TIER_WORDS = {
    "Stranger": "a stranger",
    "Known": "a known face",
    "Respected": "respected",
    "Honoured": "honoured",
    "Distrusted": "distrusted",
    "Notorious": "notorious",
}

# From the summaries, see caravanserai._tell_both_cities.
INN_WORDS = {"opened": "opened", "closed": "closed", "hired guards": "guards"}


class _Teller:
    """Picks the sentences in turn, so that the same one never comes twice in a row."""

    def __init__(self, name):
        self.name = name
        self.used = {}

    def tell(self, kind, **words):
        turn = self.used.get(kind, 0)
        self.used[kind] = turn + 1
        sentence = SENTENCES[kind][turn % len(SENTENCES[kind])]
        text = sentence.format(name=self.name, **words)
        return text[0].upper() + text[1:]


def _read_events(player_id):
    rows = execute(
        "SELECT id, ts, kind, city_id, road_id, summary, data FROM events "
        "WHERE player_id = ? ORDER BY id",
        (player_id,),
    ).fetchall()
    return [
        {"id": id_, "ts": ts, "kind": kind, "city": city, "road": road,
         "summary": summary, "data": json.loads(data) if data else {}}
        for id_, ts, kind, city, road, summary, data in rows
    ]


def _journeys(events):
    """Each journey runs from leaving a city to leaving the next one."""
    journeys = []
    for event in events:
        if event["kind"] == "depart" or not journeys:
            journeys.append([])
        journeys[-1].append(event)
    return journeys


def _route_name(start, end):
    return MAP[start]["connections"][end]["route_name"]


def _tell_road(teller, events):
    lines = []
    for event in events:
        data, kind = event["data"], event["kind"]
        if kind == "camp":
            lines.append(teller.tell("camp", did=data["did"]))
        elif kind == "ruins":
            lines.append(teller.tell("ruins"))
        elif kind == "artifact":
            lines.append(teller.tell("artifact", artifact=data["artifact"]))
        elif kind == "fight":
            foe = a_foe(data["enemy"])
            if data["won"]:
                lines.append(teller.tell("won", foe=foe))
            else:
                losses = [format_money(data["gold_lost"])] if data.get("gold_lost") else []
                losses += [data["cargo_lost"]] if data.get("cargo_lost") else []
                loss = " and ".join(losses) or "a little pride"
                lines.append(teller.tell("lost", foe=foe, loss=loss))
        elif kind == "encounter":
            toll = format_money(data.get("toll") or 0)
            lines.append(teller.tell(data["outcome"], foe=a_foe(data["enemy"]), toll=toll))
        elif kind == "caravanserai" and data["road_id"].split("-")[0] == event["city"]:
            # Both cities hear about it, but it happened once.
            words = next((w for text, w in INN_WORDS.items() if text in event["summary"]), None)
            if words:
                road = event["summary"].rsplit(" on the ", 1)[-1].rstrip(".")
                lines.append(teller.tell(words, road=road))
    return lines


def _tell_trades(teller, trades, action, kind, city):
    goods, total = {}, 0
    for trade in trades:
        if trade["action"] == action:
            goods[trade["good"]] = goods.get(trade["good"], 0) + trade["quantity"]
            total += trade["total"]
    if not goods:
        return []
    return [teller.tell(kind, goods=describe_goods(goods), total=format_money(total), city=city)]


def _tell_fights(teller, fights, kind, city):
    if not fights:
        return []
    text = f"{len(fights)} fights"
    if len(fights) == 1:
        text = f"a fight against {a_foe(fights[0]['enemy'])}"
    return [teller.tell(kind, fights=text, city=city)]


def _tell_city(teller, events, city):
    """A whole stay in a city, summed up."""
    trades = [e["data"] for e in events if e["kind"] == "trade"]
    fights = [e["data"] for e in events if e["kind"] == "fight"]
    contracts = sum(e["kind"] == "contract" for e in events)

    lines = _tell_trades(teller, trades, "sell", "sold", city)
    if contracts:
        count = "a contract" if contracts == 1 else f"{contracts} contracts"
        lines.append(teller.tell("contract", count=count, city=city))
    if any(e["kind"] == "alms" for e in events):
        lines.append(teller.tell("alms", city=city))
    lines += _tell_fights(teller, [f for f in fights if f["won"]], "city_won", city)
    lines += _tell_fights(teller, [f for f in fights if not f["won"]], "city_lost", city)
    lines += _tell_trades(teller, trades, "buy", "bought", city)
    return lines


def _tell_standing(teller, events):
    """Only where the player's name ended up, not every step on the way."""
    tiers = {e["city"]: e["data"]["tier"] for e in events if e["kind"] == "rep_tier"}
    return [
        teller.tell("tier", city=MAP[city]["name"], tier=TIER_WORDS[tier])
        for city, tier in tiers.items()
    ]


def _tell_journey(teller, events, number):
    first = events[0]
    if first["kind"] != "depart":
        # A first page without a journey. Events on a road have no city.
        city_id = next((e["city"] for e in events if e["city"]), None)
        city = MAP[city_id]["name"] if city_id else "Baghdad"
        lines = [teller.tell("prologue", city=city)]
        lines += _tell_road(teller, [e for e in events if e["road"]])
        lines += _tell_city(teller, [e for e in events if e["city"]], city)
        return "Before the first journey", lines + _tell_standing(teller, events)

    start, end = first["city"], first["data"]["to"]
    names = {"from": MAP[start]["name"], "to": MAP[end]["name"],
             "road": _route_name(start, end)}
    lines = [teller.tell("depart", **names)]
    if first["data"].get("escort"):
        lines.append(teller.tell("escort"))

    arrival = next((n for n, e in enumerate(events) if e["kind"] == "arrive"), None)
    on_the_road = _tell_road(teller, events[1:arrival])
    lines += on_the_road
    if arrival is None:
        lines.append(teller.tell("unfinished"))
    else:
        if not on_the_road:
            lines.append(teller.tell("quiet"))
        lines.append(teller.tell("arrive", **names))
        lines += _tell_city(teller, events[arrival + 1:], names["to"])
    lines += _tell_standing(teller, events)
    return f"Journey {number}: {names['from']} to {names['to']}", lines


def _notes(player_id):
    rows = execute(
        "SELECT event_id, note FROM journal_notes WHERE player_id = ?", (player_id,)
    ).fetchall()
    return dict(rows)


def journal(player):
    """Every entry, the newest first. An entry's id is the id of its first event."""
    teller = _Teller(player["name"])
    notes = _notes(player["id"])
    entries, number = [], 0
    for events in _journeys(_read_events(player["id"])):
        number += events[0]["kind"] == "depart"
        title, lines = _tell_journey(teller, events, number)
        entries.append(
            {
                "id": events[0]["id"],
                "title": title,
                "date": time.strftime("%d %b %Y", time.localtime(events[0]["ts"])),
                "text": " ".join(lines),
                "note": notes.get(events[0]["id"], ""),
            }
        )
    return entries[::-1]


def journal_page(player, page):
    """One page of the journal: {"entries", "page", "pages"}. Page 1 is the newest."""
    entries = journal(player)
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(1, min(page, pages))
    first = (page - 1) * PAGE_SIZE
    return {"entries": entries[first:first + PAGE_SIZE], "page": page, "pages": pages}


def write_note(player_id, event_id, note):
    """Save, change or (with an empty text) remove the note. False if not their entry."""
    starts = {events[0]["id"] for events in _journeys(_read_events(player_id))}
    if event_id not in starts:
        return False

    execute(
        "DELETE FROM journal_notes WHERE player_id = ? AND event_id = ?",
        (player_id, event_id),
    )
    note = note.replace("\r\n", "\n").strip()[:MAX_NOTE_LENGTH]
    if note:
        execute(
            "INSERT INTO journal_notes (player_id, event_id, note, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (player_id, event_id, note, int(time.time())),
        )
    return True
