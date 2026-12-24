from .caravan import goods_owned
from .data import CITIES, CRAFTED
from .items import SHARP_DAMAGE, get_template
from .prices import percent_from_normal, price_factor, price_trend
from .stats import merge_stats, derive_stats_from_base
from .world import get_rep

MAX_TRADE_BONUS = 0.30
HAGGLE_CITY = "aleppo"
HAGGLE_PERCENT = 10  # see activities.haggle_price


def equipped_weapon(player):
    """The weapon in the player's hand, or None."""
    return player["owned_items"].get(player["equipment"]["weapon"])


def get_equipment_bonus_stats(player):
    bonus = {}

    equipment = player.get("equipment", {})
    owned_items = player.get("owned_items", {})

    for instance_id in equipment.values():
        if not instance_id:
            continue

        item = owned_items.get(instance_id)
        if not item:
            continue

        template = get_template(item["template_id"])
        if not template:
            continue

        for source in [template.get("base_stats", {}), item.get("bonus_stats", {})]:
            bonus = merge_stats(bonus, source)
        if item.get("sharp"):
            bonus = merge_stats(
                bonus, {"damage_min": SHARP_DAMAGE, "damage_max": SHARP_DAMAGE}
            )

    return bonus


def compute_total_stats(player):
    # Equipment goes in first so vitality, agility and so on from gear count
    # towards max health, hit chance and dodge chance.
    total = merge_stats(player.get("base_stats", {}), get_equipment_bonus_stats(player))
    return merge_stats(total, derive_stats_from_base(total))


def get_trade_bonus(player):
    """Depends on the city: good standing there means better prices."""
    intellect = compute_total_stats(player).get("intellect", 0)
    standing = max(0, get_rep(player["id"], player["city"]))
    trade_xp = player.get("trade_xp", 0)

    intellect_bonus = intellect * 0.005          # 0.5% per point
    standing_bonus = standing * 0.003            # 0.3% per point
    trade_xp_bonus = (trade_xp // 10) * 0.002    # 0.2% per 10 XP

    return min(intellect_bonus + standing_bonus + trade_xp_bonus, MAX_TRADE_BONUS)


def normal_prices(player):
    """This player's prices here before trade has pushed them up or down."""
    bonus = get_trade_bonus(player)
    haggle = player["visit"]["haggle"] if player["city"] == HAGGLE_CITY else None
    prices = {}

    for good, base in CITIES[player["city"]].items():
        buy = max(2, round(base["buy"] * (1 - bonus)))
        sell = max(1, round(base["sell"] * (1 + bonus)))
        if haggle and haggle["won"] and haggle["good"] == good:
            sell = round(sell * (1 + HAGGLE_PERCENT / 100))
        # SELL_FACTOR keeps these apart. The min() guards against rounding and
        # haggling, so nobody can buy and resell here at a profit.
        prices[good] = {"buy": buy, "sell": min(sell, buy - 1)}

    for good, base in CRAFTED.items():
        prices[good] = {"buy": None, "sell": round(base * (1 + bonus))}

    return prices


def get_market(player):
    """Prices this player gets for one unit in their current city today.

    Crafted goods have no buy price and are only listed when the player has some.
    """
    city = player["city"]
    market = {}

    for good, normal in normal_prices(player).items():
        if normal["buy"] is None and not goods_owned(player, good):
            continue
        factor = price_factor(city, good)
        market[good] = {
            "buy": normal["buy"] and round(normal["buy"] * factor),
            "sell": round(normal["sell"] * factor),
            "percent": percent_from_normal(city, good),
            "trend": price_trend(city, good),
        }

    return market
