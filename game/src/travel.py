from .artifacts import arrival_rumour
from .caravanserai import at_halfway, stop_at_halfway
from .contracts import deliver_here
from .encounters import roll_encounter
from .herbs import find_herb
from .levels import ESCORT_LEVEL, add_xp
from .map import MAP
from .money import format_money
from .player import DEFAULT_TRAVEL, DEFAULT_VISIT
from .roads import MIN_DANGER, effective_danger
from .rooms import SWIFT_DAYS
from .stolen import pick_up_goods
from .travel_events import roll_travel_event
from .world import record_event

ESCORT_COST_PER_DAY = 8
XP_PER_DAY = 3


def get_available_destinations(player):
    """Roads open to this player, with today's danger on each."""
    destinations = {}
    for city_id, route in MAP[player["city"]]["connections"].items():
        if player["level"] < route.get("min_level", 1):
            continue
        danger, offset = effective_danger(player["city"], city_id)
        if player["visit"]["guide"] == city_id and danger > MIN_DANGER:
            danger, offset = danger - 1, offset - 1
        distance = route["distance"]
        if player["swift_journey"]:
            distance = max(1, distance - SWIFT_DAYS)
        destinations[city_id] = {
            **route,
            "distance": distance,
            "danger": danger,
            "danger_offset": offset,
        }
    return destinations


def escort_cost(route):
    return route["distance"] * ESCORT_COST_PER_DAY


def start_travel(player, destination_id, escort=False):
    if player["travel"]["active"]:
        return "You are already traveling."

    if not destination_id:
        return "No destination selected."

    route = get_available_destinations(player).get(destination_id)
    if route is None:
        return "You cannot travel there from here."

    if escort:
        if player["level"] < ESCORT_LEVEL:
            return f"Escorts only work for merchants of level {ESCORT_LEVEL} or higher."
        cost = escort_cost(route)
        if player["gold"] < cost:
            return f"You need {format_money(cost)} to hire an escort."
        player["gold"] -= cost

    with_escort = " with an escort" if escort else ""
    record_event(
        "depart",
        f"{player['name']} left {MAP[player['city']]['name']} "
        f"for {MAP[destination_id]['name']}{with_escort}.",
        player_id=player["id"],
        city_id=player["city"],
        data={"to": destination_id, "escort": escort},
    )

    player["travel"] = {
        **DEFAULT_TRAVEL,
        "active": True,
        "from": player["city"],
        "to": destination_id,
        "distance": route["distance"],
        "danger": route["danger"],
        "route_name": route["route_name"],
        "escort": escort,
    }
    player["swift_journey"] = False

    return (
        f"You leave {MAP[player['city']]['name']} "
        f"for {MAP[destination_id]['name']}{with_escort}."
    )


def continue_travel(player):
    travel = player["travel"]

    if not travel["active"]:
        return "You are not currently traveling."

    travel["progress"] += 1
    messages = [f"You continue along the {travel['route_name']}."]

    event_message = roll_travel_event(player, travel)
    if event_message:
        messages.append(event_message)

    if travel["progress"] >= travel["distance"]:
        player["city"] = travel["to"]
        player["travel"] = dict(DEFAULT_TRAVEL)
        player["visit_trade_rep"] = 0
        player["visit"] = dict(DEFAULT_VISIT)
        record_event(
            "arrive",
            f"{player['name']} arrived in {MAP[player['city']]['name']} "
            f"from {MAP[travel['from']]['name']}.",
            player_id=player["id"],
            city_id=player["city"],
            data={"from": travel["from"]},
        )
        messages.append(f"You arrive in {MAP[player['city']]['name']}.")
        messages += add_xp(player, travel["distance"] * XP_PER_DAY)
        messages += deliver_here(player)  # first, because it makes room
        messages += pick_up_goods(player)
        messages += arrival_rumour(player)
    elif at_halfway(player):
        messages += stop_at_halfway(player)
    elif not event_message:
        encounter_message = roll_encounter(player, travel)
        if encounter_message:
            messages.append(encounter_message)

    if player["travel"]["active"] and not travel["encounter"]:
        messages += find_herb(player)

    return "\n".join(messages)
