import os
import uuid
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
from src.caravan import (
    CAMEL_BUY_PRICE,
    CAMEL_SELL_PRICE,
    CAMEL_CAPACITY,
    PACK_CAPACITY,
    caravan_capacity,
    caravan_cargo_total,
    caravan_free_space,
    pack_free_space,
    pack_total,
)
from src.caravanserai import inn_panel, inns_on_map
from src.data import SPECIALTIES
from src.encounters import flee_chance
from src.enemies import CITY_ENEMIES
from src.items import ITEM_TEMPLATES
from src.levels import ESCORT_LEVEL, MAX_LEVEL, max_camels, xp_needed
from src.map import MAP
from src.money import format_money
from src.player import create_new_player, load_player
from src.prices import MAX_PERCENT, RECOVERY_PERCENT_PER_DAY
from src.roads import all_road_dangers
from src.rooms import player_title
from src.storage import (
    clear_message,
    delete_save,
    load_secret_key,
    transaction,
    write_save,
)
from src.travel import escort_cost, get_available_destinations
from src.utils import compute_total_stats, get_market, get_trade_bonus
from src.world import get_rep, recent_events, recent_road_events, rep_tier, road_id

PAGES = ("character", "world", "market", "caravan")

app = Flask(__name__)
os.makedirs(app.instance_path, exist_ok=True)
app.secret_key = load_secret_key(app.instance_path)
app.config["DATABASE"] = os.path.join(app.instance_path, "game.db")
app.jinja_env.filters["money"] = format_money

SLOT_EMOJI = {"weapon": "⚔️", "head": "🪖", "chest": "🧥", "ring": "💍"}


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
    """Returns (player, message waiting to be shown)."""
    save_id = session.get("save_id")
    save = load_player(save_id) if save_id else None

    if save is None:
        session["save_id"] = uuid.uuid4().hex
        player = create_new_player(session["save_id"])
        write_save(session["save_id"], player)
        return player, None

    return save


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
    player, message = get_player()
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
        ITEM_TEMPLATES=ITEM_TEMPLATES,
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
        pack_total=pack_total(player),
        PACK_CAPACITY=PACK_CAPACITY,
        caravan_capacity=caravan_capacity(player),
        caravan_cargo_total=caravan_cargo_total(player),
        max_camels=max_camels(player),
        **{name: make(player) for name, make in extra.items()},
    )


@app.route("/character")
def character():
    return render_page("character")


@app.route("/")
@app.route("/world")
def world():
    """The home screen: the map, with the current city's main actions beside it."""
    return render_page(
        "world",
        can_hire_escort=lambda player: player["level"] >= ESCORT_LEVEL,
        escort_cost=lambda player: escort_cost,
        market=get_market,
        rest_cost=rest_cost,
        healer_cost=healer_cost,
        road_dangers=lambda player: all_road_dangers(),
        enemies=lambda player: CITY_ENEMIES,
        inns=lambda player: inns_on_map(player["id"]),
        inn_panel=inn_panel,
    )


@app.route("/caravan")
def caravan():
    return render_page(
        "caravan",
        CAMEL_BUY_PRICE=lambda player: CAMEL_BUY_PRICE,
        CAMEL_SELL_PRICE=lambda player: CAMEL_SELL_PRICE,
        CAMEL_CAPACITY=lambda player: CAMEL_CAPACITY,
        caravan_free_space=caravan_free_space,
        pack_free_space=pack_free_space,
    )


@app.route("/market")
def market():
    return render_page(
        "market",
        events=lambda player: recent_events(player["city"]),
        market=get_market,
        enemies=lambda player: CITY_ENEMIES,
        price_days=lambda player: ceil(MAX_PERCENT / RECOVERY_PERCENT_PER_DAY),
        UNITS_PER_REP=lambda player: UNITS_PER_REP,
        MAX_TRADE_REP_PER_VISIT=lambda player: MAX_TRADE_REP_PER_VISIT,
        rest_cost=rest_cost,
        healer_cost=healer_cost,
        training_options=lambda player: [
            (skill, f"{skill.title()} ({format_money(training_cost(player, skill))})")
            for skill in TRAINABLE_SKILLS
        ],
    )


@app.route("/action", methods=["POST"])
@in_transaction
def action():
    player, _ = get_player()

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
    )
    write_save(session["save_id"], player, message)

    # Save all submitted form values so the page can restore dropdowns on reload.
    # Excludes internal fields that are not user-facing choices.
    last_form = session.get("last_form", {})
    last_form[return_to] = {
        k: v
        for k, v in request.form.items()
        if k not in ("action", "return_to", "destination")
    }
    session["last_form"] = last_form

    return redirect(url_for(return_to))


@app.route("/reset")
@in_transaction
def reset():
    if "save_id" in session:
        delete_save(session["save_id"])
    session.clear()
    return redirect(url_for("world"))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
