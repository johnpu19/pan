"""Artifacts: rare finds with a story and one effect that is never about combat.

They are in artifacts.toml. A player wears one at a time, and finds none twice
before they have found them all. The pages of the Lost Herbal are found the same
way; the first page comes with the book. An owned artifact is a copy, so editing
the file never changes it.
"""

import os
import random

from .items import ARTIFACT_ID, create_item_instance
from .recipes import load_remedies
from .rooms import unusual_prices_and_roads
from .text_files import is_text, load
from .world import event_place, record_event

ARTIFACTS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "artifacts.toml")

VALUE = 160  # it sells for half
CHANCES = {"campfire": 8, "ruins": 15, "bandit": 20}  # percent
TOLL_FACTOR = 0.5
CARGO_FACTOR = 0.5
ALMS_FACTOR = 2

EFFECTS = {
    "dunes": "you never get lost on the road",
    "samum": "the samum does you no harm",
    "toll": "robbers ask for half the toll",
    "cargo": "robbers take half as much cargo",
    "camp": "you can camp on short roads too",
    "rumour": "you hear a true rumour whenever you arrive in a city",
    "alms": "giving alms earns twice the standing",
    "herbal": "you can make the remedies on the pages you have found",
}

_dice = random.Random()  # its own dice, so finds never change what else is rolled


# ── Reading the file ──


def load_artifacts():
    """Returns (artifacts, problems)."""
    return load(ARTIFACTS_FILE, _check)


def _check(data):
    entries = data.get("artifact", [])
    if not isinstance(entries, list):
        return [], ["Write [[artifact]] with two square brackets on each side."]

    artifacts, problems = [], []
    for number, entry in enumerate(entries, 1):
        name = entry.get("name") if isinstance(entry, dict) else None
        name = name.strip() if is_text(name) else f"Artifact {number}"
        wrong = _problem(entry)
        if not wrong and name in {artifact["name"] for artifact in artifacts}:
            wrong = "there are two artifacts with this name."
        if wrong:
            problems.append(f"{name}: {wrong}")
        else:
            artifacts.append(
                {"name": name, "story": entry["story"].strip(), "effect": entry["effect"]}
            )
    return artifacts, problems


def _problem(entry):
    if not isinstance(entry, dict):
        return "write it as [[artifact]]."
    for key in ("name", "story", "effect"):
        if not is_text(entry.get(key)):
            return f'it needs a {key}, written as {key} = "...".'
    if entry["effect"] not in EFFECTS:
        return f"the effect must be one of {', '.join(EFFECTS)}."
    return None


# ── Wearing one ──


def wears(player, effect):
    """True while the player wears an artifact with this effect."""
    item = player["owned_items"].get(player["equipment"]["artifact"])
    return bool(item) and item.get("artifact", {}).get("effect") == effect


def arrival_rumour(player):
    """What the Storyteller's beads remember on arrival. Returns lines."""
    if not wears(player, "rumour"):
        return []
    rumours = unusual_prices_and_roads()
    if not rumours:
        return ["Your beads click: prices and roads are all as usual."]
    return [f"Your beads click, and you remember what someone said: {_dice.choice(rumours)}."]


# ── Finding them ──


def find_treasure(player, where):
    """Rarely an artifact or a page of the Lost Herbal. Returns lines."""
    if _dice.randint(1, 100) > CHANCES[where]:
        return []

    artifacts = load_artifacts()[0]
    book = next((a for a in artifacts if a["effect"] == "herbal"), None)
    found = player["artifacts_found"]
    # The book itself is not on the list: it comes with its first page.
    choices = [("artifact", a) for a in artifacts if a["name"] not in found and a is not book]
    if book:
        choices += [
            ("page", remedy) for remedy in load_remedies()[0]
            if remedy["page"] and remedy["name"] not in player["pages_found"]
        ]
    if not choices:  # all found, so from now on they can come again
        choices = [("artifact", artifact) for artifact in artifacts]
    if not choices:
        return []

    kind, find = _dice.choice(choices)
    if kind == "artifact":
        return [_give(player, find)]

    lines = [] if book["name"] in found else [_give(player, book)]
    player["pages_found"].append(find["name"])
    return lines + [f"A page of {book['name']} tells how to make {find['name']}."]


def _give(player, artifact):
    item = create_item_instance(ARTIFACT_ID)
    item["artifact"] = {
        **artifact,
        "text": EFFECTS[artifact["effect"]],
        "category": "artifact",
        "equip_slot": "artifact",
        "value": VALUE,
        "base_stats": {},
    }
    player["owned_items"][item["instance_id"]] = item
    player["inventory_ids"].append(item["instance_id"])
    if artifact["name"] not in player["artifacts_found"]:
        player["artifacts_found"].append(artifact["name"])
    record_event(
        "artifact",
        f"{player['name']} found an artifact: {artifact['name']}.",
        player_id=player["id"],
        **event_place(player),
        data={"artifact": artifact["name"]},
    )
    return f"You found an artifact: {artifact['name']}! Wear it on the Character page."
