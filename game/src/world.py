"""What the world remembers: events, and each player's standing per city."""

import json
import time

from .map import MAP
from .storage import execute

MAX_REP = 100
HALF_GAINS_ABOVE = 50

TIERS = (
    (75, "Honoured"),
    (40, "Respected"),
    (15, "Known"),
    (-14, "Stranger"),
    (-49, "Distrusted"),
)


def road_id(city_a, city_b):
    return "-".join(sorted((city_a, city_b)))


def event_place(player):
    """Where the player is now, as arguments for record_event."""
    travel = player["travel"]
    if travel["active"]:
        return {"road_id": road_id(travel["from"], travel["to"])}
    return {"city_id": player["city"]}


def record_event(kind, summary, player_id=None, city_id=None, road_id=None, data=None):
    execute(
        "INSERT INTO events (ts, kind, player_id, city_id, road_id, summary, data) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            int(time.time()),
            kind,
            player_id,
            city_id,
            road_id,
            summary,
            None if data is None else json.dumps(data),
        ),
    )


def recent_events(city_id, limit=10):
    """Events in this city by any player, newest first."""
    return _newest_events("city_id", city_id, limit)


def recent_road_events(road, limit=10):
    """Events on this road (a road_id) by any player, newest first."""
    return _newest_events("road_id", road, limit)


def _newest_events(column, value, limit):
    assert column in ("city_id", "road_id")
    rows = execute(
        "SELECT ts, kind, player_id, summary, data FROM events "
        f"WHERE {column} = ? ORDER BY id DESC LIMIT ?",
        (value, limit),
    ).fetchall()
    return [
        {
            "ts": ts,
            "kind": kind,
            "player_id": player_id,
            "summary": summary,
            "data": json.loads(data) if data else None,
        }
        for ts, kind, player_id, summary, data in rows
    ]


def last_event(player_id, kind):
    """The player's latest event of this kind, or None."""
    row = execute(
        "SELECT city_id, data FROM events WHERE player_id = ? AND kind = ? "
        "ORDER BY id DESC LIMIT 1",
        (player_id, kind),
    ).fetchone()
    return {"city_id": row[0], "data": json.loads(row[1])} if row else None


def rep_tier(value):
    for minimum, tier in TIERS:
        if value >= minimum:
            return tier
    return "Notorious"


def _get_half_points(player_id, city_id):
    row = execute(
        "SELECT value, half_points FROM reputation WHERE player_id = ? AND city_id = ?",
        (player_id, city_id),
    ).fetchone()
    return row[0] * 2 + row[1] if row else 0


def get_rep(player_id, city_id):
    return _get_half_points(player_id, city_id) // 2


def earn_rep(player, city_id, amount):
    """Raise the player's standing and return the message lines about it."""
    before = get_rep(player["id"], city_id)
    after = change_rep(player["id"], city_id, amount, name=player["name"])
    if after == before:
        return []
    return [
        f"Your standing in {MAP[city_id]['name']} rises to {after} ({rep_tier(after)})."
    ]


def change_rep(player_id, city_id, delta, name="Traveler"):
    """Change a player's standing and return the new value.

    Counts in half points, so that gains above +50 can be worth half without
    small gains being rounded away.
    """
    before = _get_half_points(player_id, city_id)
    change = delta * 2

    if change > 0:
        at_full_value = min(change, max(0, HALF_GAINS_ABOVE * 2 - before))
        change = at_full_value + (change - at_full_value) // 2

    after = max(-MAX_REP * 2, min(MAX_REP * 2, before + change))
    value, half_points = divmod(after, 2)

    execute(
        "INSERT INTO reputation (player_id, city_id, value, half_points) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (player_id, city_id) DO UPDATE "
        "SET value = excluded.value, half_points = excluded.half_points",
        (player_id, city_id, value, half_points),
    )

    tier = rep_tier(value)
    if tier != rep_tier(before // 2):
        record_event(
            "rep_tier",
            f"{name} is now {tier} in {MAP[city_id]['name']}.",
            player_id=player_id,
            city_id=city_id,
            data={"tier": tier, "value": value},
        )

    return value
