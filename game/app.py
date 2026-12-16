import os
import uuid

from flask import Flask, render_template, request, session, redirect, url_for

from src.actions import TRAINABLE_SKILLS, handle_action, healer_cost, rest_cost, training_cost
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
from src.data import SPECIALTIES
from src.encounters import flee_chance
from src.enemies import CITY_ENEMIES
from src.items import ITEM_TEMPLATES
from src.levels import ESCORT_LEVEL, MAX_LEVEL, max_camels, xp_needed
from src.map import MAP
from src.money import format_money
from src.player import create_new_player, normalize_player
from src.storage import clear_message, delete_save, load_save, load_secret_key, write_save
from src.travel import escort_cost, get_available_destinations
from src.utils import compute_total_stats, get_market, get_trade_bonus

PAGES = ("character", "world", "market", "caravan")

app = Flask(__name__)
os.makedirs(app.instance_path, exist_ok=True)
app.secret_key = load_secret_key(app.instance_path)
app.config["DATABASE"] = os.path.join(app.instance_path, "game.db")
app.jinja_env.filters["money"] = format_money


def get_player():
    """Returns (player, message waiting to be shown)."""
    save_id = session.get("save_id")
    save = load_save(app.config["DATABASE"], save_id) if save_id else None

    if save is None:
        session["save_id"] = uuid.uuid4().hex
        player = create_new_player()
        write_save(app.config["DATABASE"], session["save_id"], player)
        return player, None

    player, message = save
    return normalize_player(player), message


def render_page(page, **extra):
    player, message = get_player()
    if message:
        clear_message(app.config["DATABASE"], session["save_id"])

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
        **{name: make(player) for name, make in extra.items()},
    )


@app.route("/")
def index():
    return redirect(url_for("character"))


@app.route("/character")
def character():
    return render_page("character")


@app.route("/world")
def world():
    return render_page(
        "world",
        can_hire_escort=lambda player: player["level"] >= ESCORT_LEVEL,
        escort_cost=lambda player: escort_cost,
    )


@app.route("/caravan")
def caravan():
    return render_page(
        "caravan",
        CAMEL_BUY_PRICE=lambda player: CAMEL_BUY_PRICE,
        CAMEL_SELL_PRICE=lambda player: CAMEL_SELL_PRICE,
        CAMEL_CAPACITY=lambda player: CAMEL_CAPACITY,
        max_camels=max_camels,
        caravan_free_space=caravan_free_space,
        pack_free_space=pack_free_space,
    )


@app.route("/market")
def market():
    return render_page(
        "market",
        market=get_market,
        enemies=lambda player: CITY_ENEMIES,
        rest_cost=rest_cost,
        healer_cost=healer_cost,
        training_options=lambda player: [
            (skill, f"{skill.title()} ({format_money(training_cost(player, skill))})")
            for skill in TRAINABLE_SKILLS
        ],
    )


@app.route("/action", methods=["POST"])
def action():
    player, _ = get_player()

    return_to = request.form.get("return_to")
    if return_to not in PAGES:
        return_to = "character"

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
    write_save(app.config["DATABASE"], session["save_id"], player, message)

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
def reset():
    if "save_id" in session:
        delete_save(app.config["DATABASE"], session["save_id"])
    session.clear()
    return redirect(url_for("character"))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
