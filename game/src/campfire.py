"""One optional night by the fire on long roads. The scenes are in campfire.toml.

Skipping it costs nothing and nothing is kept up by doing it. A scene comes back
only after the player has seen all the others.
"""

import os
import random

from .activities import rumours
from .artifacts import find_treasure, wears
from .bandits import bandit_on
from .caravanserai import at_halfway
from .herbs import give_herb
from .items import ITEM_TEMPLATES, create_item_instance
from .map import MAP
from .people import DANGEROUS, PRICE, fight_facts, price_facts
from .text_files import is_text, load, word_problem
from .world import earn_rep, record_event, road_id

SCENES_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "campfire.toml")

MIN_ROAD_DAYS = 4
KIND_WEIGHTS = {"story": 4, "stranger": 4, "quiet": 4, "strange": 1}
EFFECTS = ("rumour", "standing", "item", "herb")
CHOICES = (0, 2, 3)

ALWAYS = {"name", "road", "from", "to", "danger"}

# What a scene can depend on, and the extra words it can use then.
CONDITIONS = {
    "any": set(),
    "bandit on this road": {"bandit", "trait"},
    "road dangerous": set(),
    "price high": PRICE,
    "price low": PRICE,
    "you won": {"enemy"},
    "you lost": {"enemy"},
    "carrying goods": {"good", "quantity"},
}

ITEMS = {template["name"].lower(): id_ for id_, template in ITEM_TEMPLATES.items()}

_dice = random.Random()  # its own dice, so a night never changes what else is rolled


# ── Reading the file ──


def load_scenes():
    """Returns (scenes, problems)."""
    return load(SCENES_FILE, _check)


def _check(data):
    entries = data.get("scene", [])
    if not isinstance(entries, list):
        return [], ["Write [[scene]] with two square brackets on each side."]

    scenes, problems = [], []
    for number, entry in enumerate(entries, 1):
        title = entry.get("title") if isinstance(entry, dict) else None
        title = title if is_text(title) else f"Scene {number}"
        wrong = _scene_problem(entry)
        if not wrong and title in {scene["title"] for scene in scenes}:
            wrong = "there are two scenes with this title."
        if wrong:
            problems.append(f"{title}: {wrong}")
        else:
            scenes.append(entry)
    return scenes, problems


def _scene_problem(scene):
    if not isinstance(scene, dict):
        return "write it as [[scene]]."
    for key in ("title", "kind", "text", "journal"):
        if not is_text(scene.get(key)):
            return f'it needs a {key}, written as {key} = "...".'
    if scene["kind"] not in KIND_WEIGHTS:
        return f"the kind must be one of {', '.join(KIND_WEIGHTS)}."

    when = scene.get("when", "any")
    if not isinstance(when, str) or when not in CONDITIONS:
        return f'when = "{when}" is not known.'
    if when != "any" and not is_text(scene.get("otherwise")):
        return f'with when = "{when}" it also needs an otherwise = "...".'
    wrong = (
        word_problem(scene["text"], ALWAYS | CONDITIONS[when], when)
        or word_problem(scene.get("otherwise", ""), ALWAYS, "any")
        or word_problem(scene["journal"], ALWAYS, "any")
        or _effect_problem(scene)
    )
    if wrong:
        return wrong

    choices = scene.get("choice", [])
    if not isinstance(choices, list) or len(choices) not in CHOICES:
        return "it needs 2 or 3 choices, or none at all."
    if choices and "effect" in scene:
        return "with choices, write the effect under a choice."
    for choice in choices:
        for key in ("say", "result", "journal"):
            if not isinstance(choice, dict) or not is_text(choice.get(key)):
                return f'every choice needs a {key}, written as {key} = "...".'
            wrong = word_problem(choice[key], ALWAYS, "any")
            if wrong:
                return wrong
        wrong = _effect_problem(choice)
        if wrong:
            return wrong
    return None


def _effect_problem(part):
    effect = part.get("effect")
    if effect is None:
        return None
    if effect not in EFFECTS:
        return f"the effect must be one of {', '.join(EFFECTS)}, or left out."
    if effect == "item" and str(part.get("item")).lower() not in ITEMS:
        return f"there is no item called {part.get('item')}."
    return None


# ── The night ──


def missing_to_camp(player):
    """Why the player cannot stop for the night here, or None."""
    travel = player["travel"]
    if not travel["active"]:
        return "You can only make camp on the road."
    distance = MAP[travel["from"]]["connections"][travel["to"]]["distance"]
    if distance < MIN_ROAD_DAYS and not wears(player, "camp"):
        return "This road is too short to need a camp."
    if travel["camped"]:
        return "You have already camped on this journey."
    if not 0 < travel["progress"] < travel["distance"]:
        return "There is no good place for a fire here yet."
    if at_halfway(player):
        return "The halfway point is no place for a camp."
    return None


def can_camp(player):
    return missing_to_camp(player) is None and not player["travel"]["encounter"]


def _words(player):
    travel = player["travel"]
    return {
        "name": player["name"],
        "road": travel["route_name"],
        "from": MAP[travel["from"]]["name"],
        "to": MAP[travel["to"]]["name"],
        "danger": travel["danger"],
    }


def _facts(player):
    """{condition: extra words} for everything that is true tonight."""
    travel = player["travel"]
    facts = {"any": {}, **price_facts(), **fight_facts(player)}
    if travel["danger"] >= DANGEROUS:
        facts["road dangerous"] = {}
    bandit = bandit_on(road_id(travel["from"], travel["to"]))
    if bandit:
        facts["bandit on this road"] = {
            "bandit": bandit["name"], "trait": bandit["trait"],
        }
    cargo = player["caravan"]["cargo"]
    if cargo:
        good = max(cargo, key=cargo.get)
        facts["carrying goods"] = {"good": good, "quantity": cargo[good]}
    return facts


def _next_scene(player, scenes):
    """A scene the player has not seen. When all were seen, they start over."""
    seen = player["campfires_seen"]
    unseen = [scene for scene in scenes if scene["title"] not in seen]
    if not unseen:
        last = seen[-1]
        player["campfires_seen"] = seen = []
        unseen = [scene for scene in scenes if scene["title"] != last] or scenes
    weights = [KIND_WEIGHTS[scene["kind"]] for scene in unseen]
    scene = _dice.choices(unseen, weights)[0]
    seen.append(scene["title"])
    return scene


def make_camp(player):
    missing = missing_to_camp(player)
    if missing:
        return missing
    scenes, _ = load_scenes()
    if not scenes:
        return "There are no scenes in campfire.toml that the game can use."

    scene = _next_scene(player, scenes)
    words, facts = _words(player), _facts(player)
    when = scene.get("when", "any")
    text = scene["text"] if when in facts else scene["otherwise"]

    travel = player["travel"]
    travel["camped"] = True
    # A copy with the words filled in, so editing the file cannot change tonight.
    travel["camp"] = {
        "title": scene["title"],
        "kind": scene["kind"],
        "text": text.format(**{**words, **facts.get(when, {})}),
        "journal": scene["journal"].format(**words),
        "choices": [
            {
                **choice,
                "say": choice["say"].format(**words),
                "result": choice["result"].format(**words),
                "journal": choice["journal"].format(**words),
            }
            for choice in scene.get("choice", [])
        ],
        "result": None,
    }
    if not travel["camp"]["choices"]:
        _end_scene(player, travel["camp"]["journal"],
                   _apply(player, scene) + find_treasure(player, "campfire"))
    return ""  # the night speaks for itself, on its own page


def choose(player, number):
    camp = player["travel"]["camp"]
    if not camp or camp["result"] is not None or not camp["choices"]:
        return "There is nothing to decide here."
    options = {str(n): choice for n, choice in enumerate(camp["choices"])}
    choice = options.get(str(number))
    if choice is None:
        return "Choose one of the answers."

    lines = [choice["result"]] + _apply(player, choice)
    _end_scene(player, choice["journal"], lines + find_treasure(player, "campfire"))
    return ""


def leave_camp(player):
    """Traveling on. A stranger who got no answer is still remembered."""
    camp = player["travel"]["camp"]
    if camp and camp["result"] is None:
        _end_scene(player, camp["journal"], [])
    player["travel"]["camp"] = None


def _end_scene(player, journal, lines):
    travel = player["travel"]
    travel["camp"]["result"] = "\n".join(lines)
    record_event(
        "camp",
        f"{player['name']} camped for a night on the {travel['route_name']}.",
        player_id=player["id"],
        road_id=road_id(travel["from"], travel["to"]),
        data={"scene": travel["camp"]["title"], "did": journal},
    )


def _apply(player, part):
    """The small effect of a scene or a choice. Returns lines about it."""
    effect = part.get("effect")
    if effect == "rumour":
        return [_dice.choice(_dice.choice(list(rumours(player).values())))]
    if effect == "standing":
        return earn_rep(player, player["travel"]["to"], 1)
    if effect == "herb":
        return [give_herb(player)]
    if effect == "item":
        item = create_item_instance(ITEMS[part["item"].lower()])
        player["owned_items"][item["instance_id"]] = item
        player["inventory_ids"].append(item["instance_id"])
        return [f"You keep it: {ITEM_TEMPLATES[item['template_id']]['name']}."]
    return []
