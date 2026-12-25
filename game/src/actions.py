import random

from .activities import (
    ask_about_bandit,
    buy_round,
    give_alms,
    haggle_price,
    haggle_toll,
    hire_guide,
    listen,
    read_letters,
    sharpen,
    visit_hammam,
)
from .campfire import choose, leave_camp, make_camp
from .caravan import (
    add_goods,
    buy_camel,
    caravan_free_space,
    goods_owned,
    load_cargo,
    pack_free_space,
    paid_per_unit,
    remember_cost,
    remove_goods,
    sell_camel,
    unload_cargo,
)
from .caravanserai import (
    build_inn,
    build_room,
    close_inn,
    hire_guards,
    host_guests,
    make_robes,
    remove_inn_room,
    rest_at_inn,
    store_goods,
    take_goods,
)
from .combat import fight, fight_scene
from .contracts import give_up, hand_over, settle, take_contract, with_lines
from .crafting import break_down, buy_material, craft
from .data import SPECIALTIES
from .encounters import hunt, resolve_encounter
from .enemies import CITY_ENEMIES, with_article
from .herbs import discard_remedy, make_perfume, make_remedy, use_remedy
from .inventory_service import (
    drop_item,
    equip_item,
    sell_all_loot,
    sell_item,
    unequip_item,
)
from .levels import add_xp
from .map import MAP
from .money import format_money
from .people import give_gift, talk
from .player import normalize_player
from .prices import move_price, percent_from_normal, trade_total
from .ruins import explore
from .stolen import pick_up_goods
from .travel import continue_travel, start_travel
from .utils import compute_total_stats, normal_prices
from .warehouse import warehouse_store, warehouse_take
from .world import earn_rep, record_event

TRAINABLE_SKILLS = ["strength", "agility", "vitality", "intellect"]
TRAINING_COST_STEP = 30
TRADE_XP_PER_UNIT = 3  # for goods sold at a profit
UNITS_PER_REP = 10
MAX_TRADE_REP_PER_VISIT = 3  # so nobody gets famous without traveling
MIN_HEALTH_TO_FIGHT = 0.2
CHARITY_HEALTH = 0.3

CITY_ONLY_ACTIONS = {
    "Buy": "trade",
    "BuyMax": "trade",
    "Sell": "trade",
    "SellAll": "trade",
    "BuyMaterial": "buy materials",
    "Talk": "talk to people in the city",
    "Gift": "give gifts",
    "Listen": "listen to rumours",
    "BuyRound": "buy a round of coffee",
    "GiveAlms": "give alms",
    "Hammam": "visit a hammam",
    "ReadLetters": "read in the library",
    "Sharpen": "visit a bladesmith",
    "Haggle": "haggle in a khan",
    "WarehouseStore": "use a warehouse",
    "WarehouseTake": "use a warehouse",
    "BridgeToll": "haggle over the bridge toll",
    "AskBandit": "ask around in a tavern",
    "HireGuide": "hire a guide",
    "TakeContract": "take a contract",
    "HandOver": "hand over goods",
    "PickUp": "pick up goods",
    "Rest": "rest at a caravanserai",
    "Visit Healer": "visit a hakim",
    "Train": "train",
    "Fight": "look for a fight",
    "BuyCamel": "buy camels",
    "SellCamel": "sell camels",
}

ROAD_ACTIONS = ("RoadFight", "RoadPay", "RoadFlee")


def training_cost(player, skill):
    """Each point costs more than the last: 30, 60, 90... from the starting 5."""
    return TRAINING_COST_STEP * max(1, player["base_stats"][skill] - 4)


def rest_cost(player):
    return 5 + 5 * player["level"]


def healer_cost(player):
    missing = compute_total_stats(player)["max_health"] - player["current_health"]
    return max(10, missing) if missing > 0 else 0


def earn_trade_rep(player, quantity):
    """+1 standing per 10 units in one trade, up to a limit per visit."""
    earned = quantity // UNITS_PER_REP
    left = max(0, MAX_TRADE_REP_PER_VISIT - player["visit_trade_rep"])
    gain = min(earned, left)

    if gain:
        player["visit_trade_rep"] += gain
        return earn_rep(player, player["city"], gain)
    if earned:
        return ["More trade will not raise your standing here until your next visit."]
    return []


def record_trade(player, action, item_name, quantity, total_price):
    city = player["city"]
    verb = "bought" if action == "buy" else "sold"
    record_event(
        "trade",
        f"{player['name']} {verb} {quantity} {item_name} in {MAP[city]['name']}.",
        player_id=player["id"],
        city_id=city,
        data={
            "action": action,
            "good": item_name,
            "quantity": quantity,
            "total": total_price,
        },
    )


def each(total_price, quantity):
    about = "about " if total_price % quantity else ""
    return f"{about}{format_money(round(total_price / quantity))} each"


def push_price(player, item_name, change):
    """Move the local price and say so when it is no longer normal."""
    city = player["city"]
    before = percent_from_normal(city, item_name)
    move_price(city, item_name, change)
    after = percent_from_normal(city, item_name)
    if after == before:
        return ""
    if after == 0:
        return f" {item_name} is back at its normal price here."
    side = "above" if after > 0 else "below"
    return f" {item_name} is now {abs(after)}% {side} its normal price here."


def buy_goods(player, item_name, quantity):
    prices = normal_prices(player)
    if item_name not in prices:
        return "Invalid item to buy."

    space = pack_free_space(player) + caravan_free_space(player)
    if quantity > space:
        return f"You only have room for {space} more unit(s). Camels carry more."

    if prices[item_name]["buy"] is None:
        return f"No souq sells {item_name}. It is made by hand."

    total_price = trade_total(
        player["city"], item_name, prices[item_name]["buy"], quantity
    )
    if player["gold"] < total_price:
        return f"You need {format_money(total_price)} to buy that."

    player["gold"] -= total_price
    remember_cost(player, item_name, quantity, total_price)
    add_goods(player, item_name, quantity)
    record_trade(player, "buy", item_name, quantity, total_price)

    lines = [
        f"Bought {quantity} {item_name} for {format_money(total_price)} "
        f"({each(total_price, quantity)})."
    ]
    lines[0] += push_price(player, item_name, quantity)
    return "\n".join(lines + earn_trade_rep(player, quantity))


def buy_max(player, item_name):
    """Buy as much as there is room and money for."""
    price = normal_prices(player).get(item_name, {}).get("buy")
    if price is None:
        return buy_goods(player, item_name, 1)  # explains why it cannot be bought

    space = pack_free_space(player) + caravan_free_space(player)
    if space == 0:
        return "Your pack and camels are full."

    # The price rises while buying, so look for the largest total that fits.
    quantity, too_many = 0, space + 1
    while too_many - quantity > 1:
        middle = (quantity + too_many) // 2
        if trade_total(player["city"], item_name, price, middle) <= player["gold"]:
            quantity = middle
        else:
            too_many = middle

    # With no money for even one, buy_goods says what one costs.
    return buy_goods(player, item_name, max(1, quantity))


def sell_goods(player, item_name, quantity):
    prices = normal_prices(player)
    if item_name not in prices:
        return "Invalid item to sell here."

    if goods_owned(player, item_name) < quantity:
        return "You don't have enough items to sell."

    total_price = trade_total(
        player["city"], item_name, prices[item_name]["sell"], -quantity
    )

    remove_goods(player, item_name, quantity)
    player["gold"] += total_price
    record_trade(player, "sell", item_name, quantity, total_price)

    lines = [
        f"Sold {quantity} {item_name} for {format_money(total_price)} "
        f"({each(total_price, quantity)})."
    ]
    lines[0] += push_price(player, item_name, -quantity)

    # Only a real profit teaches anything, so buying and reselling in circles
    # earns no experience of either kind.
    profit = total_price - round(paid_per_unit(player, item_name) * quantity)
    if profit > 0:
        lines.append(f"Profit: {format_money(profit)}.")
        player["trade_xp"] += quantity * TRADE_XP_PER_UNIT
        if item_name in SPECIALTIES[player["city"]]["wants"]:
            lines += add_xp(player, quantity)

    return "\n".join(lines + earn_trade_rep(player, quantity))


def sell_all_goods(player):
    """Sell every good in the pack and on the camels, one trade per good."""
    lines = []
    for item_name in normal_prices(player):
        quantity = goods_owned(player, item_name)
        if quantity:
            lines.append(sell_goods(player, item_name, quantity))
    return "\n".join(lines) if lines else "You have no goods to sell."


def city_fight(player, enemy_name):
    max_health = compute_total_stats(player)["max_health"]
    if player["current_health"] < max_health * MIN_HEALTH_TO_FIGHT:
        return "You are too badly wounded to look for a fight."

    if enemy_name not in CITY_ENEMIES:
        enemy_name = random.choice(CITY_ENEMIES)

    result = fight(player, enemy_name)
    won = result.won
    verb = "defeated" if won else "was beaten by"
    record_event(
        "fight",
        f"{player['name']} {verb} {with_article(enemy_name)} "
        f"in {MAP[player['city']]['name']}.",
        player_id=player["id"],
        city_id=player["city"],
        data={"enemy": enemy_name, "won": won},
    )
    return fight_scene(player, result, f"{with_article(enemy_name)[0].upper()}{with_article(enemy_name)[1:]} picks a fight with you.")


def rest(player):
    max_health = compute_total_stats(player)["max_health"]
    if player["current_health"] >= max_health:
        return "You are already at full health."

    cost = rest_cost(player)
    if player["gold"] < cost:
        return f"A night at the caravanserai costs {format_money(cost)}."

    player["gold"] -= cost
    player["current_health"] = min(
        max_health, player["current_health"] + max_health // 2
    )
    return (
        f"You rest at the caravanserai for {format_money(cost)}. "
        f"Health: {player['current_health']} / {max_health}."
    )


def visit_healer(player):
    max_health = compute_total_stats(player)["max_health"]
    cost = healer_cost(player)
    if cost == 0:
        return "You are already at full health."

    if player["gold"] >= cost:
        player["gold"] -= cost
        player["current_health"] = max_health
        return (
            f"The hakim treats your wounds for {format_money(cost)}. "
            f"You are back at full health."
        )

    # Free care for the poor, so a broke and wounded player is never stuck.
    charity_health = int(max_health * CHARITY_HEALTH)
    if player["current_health"] < charity_health:
        player["current_health"] = charity_health
        return (
            "You cannot pay, but the bimaristan turns nobody away.\n"
            f"Health: {charity_health} / {max_health}."
        )

    return f"The hakim asks {format_money(cost)} for the treatment."


def train(player, skill):
    if skill not in TRAINABLE_SKILLS:
        return "Unknown skill."

    cost = training_cost(player, skill)
    if player["gold"] < cost:
        return f"Training {skill} costs {format_money(cost)}."

    player["gold"] -= cost
    player["base_stats"][skill] += 1
    return f"You improved your {skill} for {format_money(cost)}!"


def _perform(action, player, item_name, quantity, destination, bonus, gear_name):
    if action in ROAD_ACTIONS:
        return resolve_encounter(player, action)

    if player["travel"]["encounter"] and action not in ("Equip", "Unequip"):
        return "Someone is blocking the road. Deal with them first."

    if action in CITY_ONLY_ACTIONS and player["travel"]["active"]:
        return f"You cannot {CITY_ONLY_ACTIONS[action]} while traveling."

    if action == "Buy":
        return buy_goods(player, item_name, quantity)
    if action == "BuyMax":
        return buy_max(player, item_name)
    if action == "Sell":
        return sell_goods(player, item_name, quantity)
    if action == "SellAll":
        return sell_all_goods(player)

    if action == "Travel":
        return start_travel(player, destination)
    if action == "Travel With Escort":
        return start_travel(player, destination, escort=True)
    if action == "Continue Travel":
        leave_camp(player)
        return continue_travel(player)
    if action == "Explore":
        return explore(player)
    if action == "MakeCamp":
        return make_camp(player)
    if action == "CampChoice":
        return choose(player, item_name)

    if action == "Talk":
        return talk(player, item_name)
    if action == "Gift":
        return give_gift(player, item_name)
    if action == "Listen":
        return listen(player)
    if action == "BuyRound":
        return buy_round(player)
    if action == "GiveAlms":
        return give_alms(player)
    if action == "Hammam":
        return visit_hammam(player)
    if action == "ReadLetters":
        return read_letters(player, item_name)
    if action == "Sharpen":
        return sharpen(player)
    if action == "Haggle":
        return haggle_price(player, item_name)
    if action == "WarehouseStore":
        return warehouse_store(player, item_name, quantity)
    if action == "WarehouseTake":
        return warehouse_take(player, item_name, quantity)
    if action == "BridgeToll":
        return haggle_toll(player)
    if action == "AskBandit":
        return ask_about_bandit(player, item_name)
    if action == "HireGuide":
        return hire_guide(player, item_name)
    if action == "TakeContract":
        return take_contract(player, item_name)
    if action == "HandOver":
        return hand_over(player, item_name)
    if action == "GiveUp":
        return give_up(player, item_name)
    if action == "PickUp":
        return "\n".join(pick_up_goods(player)) or "Nothing is waiting for you here."
    if action == "Hunt":
        return hunt(player)
    if action == "Fight":
        return city_fight(player, item_name)
    if action == "Rest":
        return rest(player)
    if action == "Visit Healer":
        return visit_healer(player)
    if action == "Train":
        return train(player, item_name)

    if action == "Equip":
        return equip_item(player, item_name)[1]
    if action == "Unequip":
        return unequip_item(player, item_name)[1]
    if action == "SellItem":
        return sell_item(player, item_name)[1]
    if action == "SellLoot":
        return sell_all_loot(player)
    if action == "DropItem":
        return drop_item(player, item_name)[1]

    if action == "BuyMaterial":
        return buy_material(player, item_name, quantity)
    if action == "Craft":
        return craft(player, item_name, bonus, gear_name)
    if action == "MakeRemedy":
        return make_remedy(player, item_name)
    if action == "MakePerfume":
        return make_perfume(player, quantity)
    if action == "UseRemedy":
        return use_remedy(player, item_name)
    if action == "DiscardRemedy":
        return discard_remedy(player, item_name)
    if action == "BreakDown":
        return break_down(player, item_name)

    if action == "BuyCamel":
        return buy_camel(player, quantity)
    if action == "SellCamel":
        return sell_camel(player, quantity)
    if action == "LoadCargo":
        return load_cargo(player, item_name, quantity)
    if action == "UnloadCargo":
        return unload_cargo(player, item_name, quantity)

    if action == "BuildInn":
        return build_inn(player)
    if action == "CloseInn":
        return close_inn(player)
    if action == "InnRest":
        return rest_at_inn(player)
    if action == "HireGuards":
        return hire_guards(player)
    if action == "BuildRoom":
        return build_room(player, item_name)
    if action == "RemoveRoom":
        return remove_inn_room(player, item_name)
    if action == "MakeRobes":
        return make_robes(player, quantity)
    if action == "HostGuests":
        return host_guests(player)
    if action == "InnStore":
        return store_goods(player, item_name, quantity)
    if action == "InnTake":
        return take_goods(player, item_name, quantity)

    return "Unknown action."


def handle_action(action, player, item_name=None, quantity=1, destination=None,
                  bonus=None, gear_name=None):
    """Returns (message, updated player). bonus and gear_name are for Craft."""
    ran_out = settle(player)
    message = with_lines(
        _perform(action, player, item_name, quantity, destination, bonus, gear_name),
        ran_out,
    )
    # Taking off vitality gear can leave health above the new maximum.
    return message, normalize_player(player)
