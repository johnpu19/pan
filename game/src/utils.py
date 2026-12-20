from .data import CITIES, price_trend
from .items import get_template
from .stats import merge_stats, derive_stats_from_base
from .world import get_rep

MAX_TRADE_BONUS = 0.30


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


def get_market(player):
    """Prices this player gets in their current city."""
    bonus = get_trade_bonus(player)
    market = {}

    for good, base in CITIES[player["city"]].items():
        buy = max(2, round(base["buy"] * (1 - bonus)))
        sell = max(1, round(base["sell"] * (1 + bonus)))
        # SELL_FACTOR keeps these apart; the min() only guards against rounding.
        market[good] = {
            "buy": buy,
            "sell": min(sell, buy - 1),
            "trend": price_trend(player["city"], good),
        }

    return market
