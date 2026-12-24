"""Levels unlock options instead of adding stats, so veterans stay beatable."""

MAX_LEVEL = 10
ESCORT_LEVEL = 2
DESERT_TRACK_LEVEL = 3  # used in map.py
ROOM_LEVELS = (4, 6, 8)  # one more room in your caravanserai at each

UNLOCKS = {
    ESCORT_LEVEL: "You can now hire an escort for your journeys.",
    DESERT_TRACK_LEVEL: "Guides now show you the desert track between Damascus and Mosul.",
    **{level: "Your caravanserai can now have one more room." for level in ROOM_LEVELS},
}


def xp_needed(level):
    """XP to get from this level to the next one."""
    return 50 * level


def max_camels(player):
    return 2 * player["level"]


def add_xp(player, amount):
    """Give XP and return the message lines about it."""
    if player["level"] >= MAX_LEVEL or amount <= 0:
        return []

    player["xp"] += amount
    lines = [f"XP +{amount}."]

    while player["level"] < MAX_LEVEL and player["xp"] >= xp_needed(player["level"]):
        player["xp"] -= xp_needed(player["level"])
        player["level"] += 1
        lines.append(
            f"You reached level {player['level']}! "
            f"You can now lead {max_camels(player)} camels."
        )
        if player["level"] in UNLOCKS:
            lines.append(UNLOCKS[player["level"]])

    if player["level"] >= MAX_LEVEL:
        player["xp"] = 0

    return lines
