import os
import time
import uuid
from datetime import timedelta
from functools import wraps
from math import ceil

from flask import Flask, render_template, request, session, redirect, url_for

from src.actions import (
    MAX_TRADE_REP_PER_VISIT,
    TRAINABLE_SKILLS,
    UNITS_PER_REP,
    handle_action,
    healer_cost,
    rest_cost,
    training_cost,
)
from src.activities import (
    ALMS_COST,
    GUIDE_COST,
    HAMMAM_COST,
    HAMMAM_HEALTH,
    LIBRARY_CITY,
    ROUND_COST,
    SHARPEN_COST,
    TOLL_SHARE,
    haggle_chance,
)
from src.artifacts import load_artifacts, wears
from src.bandits import living_bandits
from src.camp_art import night_scene
from src.campfire import MIN_ROAD_DAYS, can_camp, load_scenes
from src.caravan import (
    CAMEL_BUY_PRICE,
    CAMEL_SELL_PRICE,
    CAMEL_CAPACITY,
    PACK_CAPACITY,
    caravan_capacity,
    caravan_cargo_total,
    caravan_free_space,
    describe_goods,
    goods_owned,
    pack_free_space,
    pack_total,
    sealed_in_pack,
    sealed_on_camels,
)
from src.caravanserai import inn_panel, inns_on_map, road_name
from src.city_art import PLACES, city_map, place_name
from src.contracts import (
    FAIL_STANDING,
    MAX_CONTRACTS,
    my_contracts,
    notice_board,
    settle,
    with_lines,
)
from src.crafting import BONUSES, breaks_into, recipes_here
from src.data import ALL_GOODS, GOODS, MATERIALS, SPECIALTIES
from src.encounters import flee_chance
from src.enemies import CITY_ENEMIES
from src.herbs import (
    MAX_REMEDIES,
    PERFUME_HERBS,
    herb_cost,
    remedies_here,
)
from src.inventory_service import loot
from src.items import (
    SHARP_DAMAGE,
    SHARP_FIGHTS,
    describe_stats,
    item_name,
    item_template,
)
from src.journal import MAX_NOTE_LENGTH, journal_page, write_note
from src.levels import ESCORT_LEVEL, MAX_LEVEL, max_camels, xp_needed
from src.map import MAP
from src.money import format_money
from src.people import file_problems, people_at
from src.player import (
    MAX_NAME_LENGTH,
    clean_name,
    create_new_player,
    list_characters,
    load_player,
)
from src.prices import MAX_PERCENT, RECOVERY_PERCENT_PER_DAY
from src.recipes import load_recipes
from src.roads import all_road_dangers
from src.rooms import player_title
from src.ruins import can_explore
from src.stolen import stolen_from, waiting_goods
from src.storage import (
    clear_message,
    data_folder,
    delete_save,
    load_secret_key,
    transaction,
    write_save,
)
from src.travel import escort_cost, get_available_destinations
from src.utils import (
    HAGGLE_PERCENT,
    compute_total_stats,
    equipped_weapon,
    get_market,
    get_trade_bonus,
)
from src.warehouse import WAREHOUSE_CAPACITY, WAREHOUSE_COST, warehouse_goods
from src.world import get_rep, recent_events, recent_road_events, rep_tier, road_id

PAGES = ("character", "world", "city", "caravan", "camp")

SPECIAL_TEXTS = {
    "baghdad": "Scholars, copyists and quiet. The right place to learn something.",
    "damascus": "Sparks, hammers and the best steel there is. The smiths also teach.",
    "aleppo": "Bales from everywhere, and merchants who have seen it all. Learn from them.",
    "mosul": "A bridge of boats over the Tigris. The bridge guards like a good practice bout.",
}

app = Flask(__name__)
app.secret_key = load_secret_key(data_folder())
app.config["DATABASE"] = os.path.join(data_folder(), "game.db")
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
app.jinja_env.filters["money"] = format_money

app.jinja_env.globals.update(
    describe_goods=describe_goods,
    describe_stats=describe_stats,
    item_name=item_name,
    item_template=item_template,
    wears=wears,
)

SLOT_EMOJI = {"weapon": "⚔️", "head": "🪖", "chest": "🧥", "ring": "💍", "artifact": "🏺"}


@app.template_global()
def item_icon(template):
    """The item's picture if the file exists, otherwise an emoji for its slot."""
    icon = template.get("icon")
    if icon and os.path.isfile(os.path.join(app.static_folder, icon)):
        return {"src": url_for("static", filename=icon)}
    return {"emoji": SLOT_EMOJI.get(template.get("equip_slot"), "📦")}


def in_transaction(view):
    """Run a whole page view or action as one database transaction."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        with transaction(app.config["DATABASE"]):
            return view(*args, **kwargs)

    return wrapper


def get_player():
    """Returns (player, message waiting to be shown), or None without a character."""
    save_id = session.get("save_id")
    return load_player(save_id) if save_id else None


def play(save_id):
    """Make this browser play the given character, and remember it for a year."""
    session.clear()
    session.permanent = True
    session["save_id"] = save_id
    return redirect(url_for("world"))


def city_strip(player, standing, available_destinations):
    """The one line under the tabs: where you are and what is going on."""
    travel = player["travel"]

    if travel["active"]:
        latest = recent_road_events(road_id(travel["from"], travel["to"]), limit=1)
        return {
            "place": travel["route_name"],
            "detail": (
                f"to {MAP[travel['to']]['name']}, day {travel['progress']} "
                f"of {travel['distance']}, danger {travel['danger']}"
            ),
            "gossip": latest[0]["summary"] if latest else "The road is quiet.",
            "roads": [],
        }

    latest = recent_events(player["city"], limit=1)
    return {
        "place": MAP[player["city"]]["name"],
        "detail": f"{rep_tier(standing)} ({standing})",
        "gossip": latest[0]["summary"] if latest else "Nothing worth telling yet.",
        "roads": [
            (MAP[city_id]["name"], route["danger"], route["danger_offset"])
            for city_id, route in available_destinations.items()
        ],
    }


@in_transaction
def render_page(page, **extra):
    save = get_player()
    if save is None:
        return redirect(url_for("start"))

    player, message = save
    message = with_lines(message, settle(player))
    if message:
        clear_message(session["save_id"])

    standing = get_rep(player["id"], player["city"])
    available_destinations = {}
    if not player["travel"]["active"]:
        available_destinations = get_available_destinations(player)

    return render_template(
        f"{page}.html",
        active_page=page,
        player=player,
        message=message,
        MAP=MAP,
        SPECIALTIES=SPECIALTIES,
        total_stats=compute_total_stats(player),
        standing=standing,
        title=player_title(player),
        strip=city_strip(player, standing, available_destinations),
        standing_tier=rep_tier(standing),
        trade_bonus=get_trade_bonus(player),
        available_destinations=available_destinations,
        last_form=session.get("last_form", {}).get(page, {}),
        xp_needed=xp_needed(player["level"]),
        MAX_LEVEL=MAX_LEVEL,
        flee_chance=flee_chance(player),
        pack_total=pack_total(player) + sealed_in_pack(player),
        sealed=(sealed_in_pack(player), sealed_on_camels(player)),
        PACK_CAPACITY=PACK_CAPACITY,
        caravan_capacity=caravan_capacity(player),
        caravan_cargo_total=caravan_cargo_total(player) + sealed_on_camels(player),
        max_camels=max_camels(player),
        **{name: make(player) for name, make in extra.items()},
    )


# The start screen is for local play only. It shows every character to anyone
# who opens it, with no password. Before the game goes online it needs real
# logins, and each account may then only see and play its own characters.
def start_screen(error=None):
    page = render_template(
        "start.html",
        saves=list_characters(),
        current=session.get("save_id"),
        error=error,
        MAX_NAME_LENGTH=MAX_NAME_LENGTH,
    )
    return page, 400 if error else 200


@app.route("/start")
@in_transaction
def start():
    return start_screen()


@app.route("/start/continue", methods=["POST"])
@in_transaction
def continue_game():
    save_id = request.form.get("save_id")
    save = load_player(save_id)
    if save is None:
        return start_screen("That character no longer exists.")

    player, message = save
    player["last_played"] = int(time.time())
    write_save(save_id, player, message)
    return play(save_id)


@app.route("/start/new", methods=["POST"])
@in_transaction
def new_character():
    name = clean_name(request.form.get("name"))
    if not name:
        return start_screen("Type a name for your character.")

    save_id = uuid.uuid4().hex
    player = create_new_player(save_id, name)
    player["last_played"] = int(time.time())
    write_save(save_id, player)
    return play(save_id)


@app.route("/start/rename", methods=["POST"])
@in_transaction
def rename_character():
    save_id = request.form.get("save_id")
    name = clean_name(request.form.get("name"))
    save = load_player(save_id)
    if save is None:
        return start_screen("That character no longer exists.")
    if not name:
        return start_screen("A character needs a name.")

    player, message = save
    player["name"] = name
    write_save(save_id, player, message)
    return redirect(url_for("start"))


@app.route("/start/delete", methods=["POST"])
@in_transaction
def delete_character():
    save_id = request.form.get("save_id")
    if load_player(save_id) is None:
        return start_screen("That character no longer exists.")

    delete_save(save_id)
    if session.get("save_id") == save_id:
        session.clear()
    return redirect(url_for("start"))


@app.route("/character")
def character():
    return render_page(
        "character",
        loot=loot,
        breaks_into=lambda player: breaks_into,
        artifact_problems=lambda player: load_artifacts()[1],
        MAX_REMEDIES=lambda player: MAX_REMEDIES,
    )


# What _crafting.html and _remedies.html need, in a city and in the player's own Workshop.
CRAFTING = {
    "recipes": recipes_here,
    "recipe_problems": lambda player: load_recipes()[1],
    "BONUSES": lambda player: BONUSES,
    "MAX_NAME_LENGTH": lambda player: MAX_NAME_LENGTH,
    "remedies": remedies_here,
    "herb_cost": herb_cost,
    "MAX_REMEDIES": lambda player: MAX_REMEDIES,
    "PERFUME_HERBS": lambda player: PERFUME_HERBS,
}


def waiting_here(player):
    """Goods waiting in the city the player is in, as text."""
    if player["travel"]["active"]:
        return ""
    return describe_goods(waiting_goods(player["id"]).get(player["city"], {}))


def waiting_elsewhere(player):
    here = None if player["travel"]["active"] else player["city"]
    return [
        (MAP[city_id]["name"], describe_goods(goods))
        for city_id, goods in waiting_goods(player["id"]).items()
        if city_id != here
    ]


@app.route("/")
@app.route("/world")
def world():
    """The home screen: the map, with the current city's main actions beside it."""
    return render_page(
        "world",
        can_hire_escort=lambda player: player["level"] >= ESCORT_LEVEL,
        escort_cost=lambda player: escort_cost,
        market=get_market,
        road_dangers=lambda player: all_road_dangers(),
        inns=lambda player: inns_on_map(player["id"]),
        inn_panel=inn_panel,
        **CRAFTING,
        can_camp=can_camp,
        can_explore=can_explore,
        bandits=lambda player: {b["road_id"]: b for b in living_bandits()},
        road_name=lambda player: road_name,
        my_contracts=my_contracts,
        MAX_CONTRACTS=lambda player: MAX_CONTRACTS,
        FAIL_COST=lambda player: -FAIL_STANDING,
        waiting_here=waiting_here,
        waiting_elsewhere=waiting_elsewhere,
        stolen=lambda player: [
            {
                "bandit": entry["bandit"],
                "road": road_name(entry["road_id"]),
                "goods": describe_goods(entry["goods"]),
            }
            for entry in stolen_from(player["id"])
        ],
    )


@app.route("/caravan")
def caravan():
    return render_page(
        "caravan",
        CAMEL_CAPACITY=lambda player: CAMEL_CAPACITY,
        caravan_free_space=caravan_free_space,
        pack_free_space=pack_free_space,
        warehouse=lambda player: describe_goods(warehouse_goods(player["id"])),
    )


@app.route("/camp")
def camp():
    """One night by the fire, see campfire.py."""
    return render_page(
        "camp",
        night=lambda player: night_scene((player["travel"]["camp"] or {}).get("kind")),
        scene_problems=lambda player: load_scenes()[1],
        MIN_ROAD_DAYS=lambda player: MIN_ROAD_DAYS,
    )


@app.route("/journal")
def journal():
    page = request.args.get("page", 1, type=int)
    return render_page(
        "journal",
        journal=lambda player: journal_page(player, page),
        MAX_NOTE_LENGTH=lambda player: MAX_NOTE_LENGTH,
    )


@app.route("/journal/note", methods=["POST"])
@in_transaction
def journal_note():
    save = get_player()
    if save is None:
        return redirect(url_for("start"))

    entry = request.form.get("entry", type=int)
    page = request.form.get("page", 1, type=int)
    if not write_note(save[0]["id"], entry, request.form.get("note", "")):
        return redirect(url_for("journal"))
    return redirect(url_for("journal", page=page, _anchor=f"entry-{entry}"))


@app.route("/city")
def city():
    """The city the player is in, with at most one place open beside the map."""
    place = request.args.get("place")
    if place not in PLACES:
        place = None

    return render_page(
        "city",
        place=lambda player: place,
        people=lambda player: people_at(player, place),
        people_problems=lambda player: file_problems(),
        city=lambda player: city_map(player["city"]),
        special=lambda player: {
            "name": place_name(player["city"], "special"),
            "text": SPECIAL_TEXTS[player["city"]],
        },
        events=lambda player: recent_events(player["city"]),
        notice_board=lambda player: (
            [] if player["travel"]["active"] else notice_board(player)
        ),
        market=get_market,
        enemies=lambda player: CITY_ENEMIES,
        price_days=lambda player: ceil(MAX_PERCENT / RECOVERY_PERCENT_PER_DAY),
        UNITS_PER_REP=lambda player: UNITS_PER_REP,
        MAX_TRADE_REP_PER_VISIT=lambda player: MAX_TRADE_REP_PER_VISIT,
        ROUND_COST=lambda player: ROUND_COST,
        ALMS_COST=lambda player: ALMS_COST,
        HAMMAM_COST=lambda player: HAMMAM_COST,
        hammam_percent=lambda player: round(HAMMAM_HEALTH * 100),
        letters_from=lambda player: (
            [(city_id, data["name"]) for city_id, data in MAP.items() if city_id != LIBRARY_CITY]
            if player["city"] == LIBRARY_CITY
            else []
        ),
        SHARPEN_COST=lambda player: SHARPEN_COST,
        SHARP_DAMAGE=lambda player: SHARP_DAMAGE,
        SHARP_FIGHTS=lambda player: SHARP_FIGHTS,
        weapon=equipped_weapon,
        GOODS=lambda player: list(GOODS),
        HAGGLE_PERCENT=lambda player: HAGGLE_PERCENT,
        haggle_chance=haggle_chance,
        warehouse=lambda player: warehouse_goods(player["id"]),
        carried=lambda player: {
            good: goods_owned(player, good) for good in ALL_GOODS if goods_owned(player, good)
        },
        WAREHOUSE_COST=lambda player: WAREHOUSE_COST,
        WAREHOUSE_CAPACITY=lambda player: WAREHOUSE_CAPACITY,
        TOLL_SHARE=lambda player: TOLL_SHARE,
        GUIDE_COST=lambda player: GUIDE_COST,
        bandits=lambda player: [(b["id"], b["name"]) for b in living_bandits()],
        MATERIALS=lambda player: list(MATERIALS),
        material_options=lambda player: [
            (material, f"{material}, {format_money(price)}")
            for material, price in MATERIALS.items()
        ],
        **CRAFTING,
        rest_cost=rest_cost,
        healer_cost=healer_cost,
        CAMEL_BUY_PRICE=lambda player: CAMEL_BUY_PRICE,
        CAMEL_SELL_PRICE=lambda player: CAMEL_SELL_PRICE,
        CAMEL_CAPACITY=lambda player: CAMEL_CAPACITY,
        can_hire_escort=lambda player: player["level"] >= ESCORT_LEVEL,
        escort_cost=lambda player: escort_cost,
        training_options=lambda player: [
            (skill, f"{skill.title()} ({format_money(training_cost(player, skill))})")
            for skill in TRAINABLE_SKILLS
        ],
    )


@app.route("/action", methods=["POST"])
@in_transaction
def action():
    save = get_player()
    if save is None:
        return redirect(url_for("start"))
    player, _ = save

    return_to = request.form.get("return_to")
    if return_to not in PAGES:
        return_to = "world"

    try:
        quantity = max(1, int(request.form.get("quantity", 1)))
    except ValueError:
        quantity = 1

    message, player = handle_action(
        request.form.get("action"),
        player,
        item_name=request.form.get("item_name"),
        quantity=quantity,
        destination=request.form.get("destination"),
        bonus=request.form.get("bonus"),
        gear_name=request.form.get("gear_name"),
    )
    player["last_played"] = int(time.time())
    write_save(session["save_id"], player, message)

    # Save all submitted form values so the page can restore dropdowns on reload.
    # Excludes internal fields that are not user-facing choices.
    last_form = session.get("last_form", {})
    last_form[return_to] = {
        k: v
        for k, v in request.form.items()
        if k not in ("action", "return_to", "destination", "place", "gear_name")
    }
    session["last_form"] = last_form

    if return_to == "city":
        return redirect(url_for("city", place=request.form.get("place") or None))
    return redirect(url_for(return_to))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
