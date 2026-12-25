"""Run from the game folder with: python -m unittest src.tests"""

import os
import random
import tempfile
import time
import unittest
from email.utils import parsedate_to_datetime
from unittest.mock import patch
from xml.etree import ElementTree

# Tests must never touch the real saves in the home folder.
_test_data = tempfile.TemporaryDirectory()
os.environ["CARAVANS_DATA"] = _test_data.name

from .actions import handle_action, healer_cost
from .activities import best_trade, rumours
from .artifacts import CHANCES, EFFECTS, find_treasure, load_artifacts, wears
from .bandits import NAMES, TRAITS, bandit_enemy, bandit_on, living_bandits
from . import journal as journal_module
from .campfire import (
    CONDITIONS as CAMP_CONDITIONS,
    KIND_WEIGHTS,
    can_camp,
    load_scenes,
    missing_to_camp,
)
from .camp_art import night_scene
from .caravan import goods_owned, pack_free_space
from .caravanserai import at_halfway, get_inn
from .city_art import COLOURS, HEIGHT, PLACES, SPECIAL_NAMES, WIDTH, city_map
from .crafting import (
    BONUSES,
    LOOT_MATERIALS,
    breaks_into,
    material_worth,
    recipes_here,
)
from .contracts import (
    MAX_CONTRACTS,
    board,
    missing_to_take,
    open_contracts,
)
from .encounters import flee_chance, roll_encounter
from .combat import FightResult, _collect_rewards, fight, fight_scene
from .enemies import ENEMY_GENERATORS
from .data import CITIES, GOODS, HERBS, MATERIALS, SPECIALTIES
from .encounters import _toll
from .herbs import ROAD_HERBS, find_herb, herb_here, remedies_here
from .inventory_service import item_price
from .items import ITEM_TEMPLATES, create_item_instance, item_name, item_template
from .journal import SENTENCES, TIER_WORDS, journal, journal_page, write_note
from .levels import add_xp
from .map import MAP
from .money import format_money
from .prices import get_pressure, move_price, percent_from_normal, price_trend, trade_total
from .people import CONDITIONS, TIERS, load_people, talk, what_is_true
from .player import clean_name, create_new_player, load_player, normalize_player
from .recipes import load_recipes, load_remedies
from .rooms import ROOMS, get_rooms, true_rumour
from .ruins import can_explore
from .stolen import bandit_takes, stolen_from, waiting_goods
from .storage import data_folder, delete_save, execute, load_save, transaction, write_save
from .utils import compute_total_stats, get_market, get_trade_bonus
from .travel_events import event_lost_in_dunes, event_samum, event_scorpion_sting
from .roads import (
    MAX_OFFSET,
    change_danger_offset,
    effective_danger,
    get_danger_offset,
)
from .warehouse import warehouse_goods
from .world import change_rep, get_rep, recent_events, record_event, rep_tier, road_id


def new_player():
    return create_new_player("a", "Jan")


def give_and_equip(player, template_id):
    item = create_item_instance(template_id)
    player["owned_items"][item["instance_id"]] = item
    player["inventory_ids"].append(item["instance_id"])
    return handle_action("Equip", player, item_name=item["instance_id"])[1]


def on_the_road(player, enemy="Desert Bandit", toll=20):
    player["travel"].update(
        {"active": True, "from": "baghdad", "to": "mosul", "distance": 3, "danger": 2,
         "route_name": "Tigris road", "encounter": {"enemy": enemy, "toll": toll}}
    )
    return player


class GameTest(unittest.TestCase):
    def setUp(self):
        database = transaction(":memory:")
        database.__enter__()
        self.addCleanup(database.__exit__, None, None, None)
        # Artifacts are found by chance. Only the tests about them turn that on.
        no_finds = patch.dict("src.artifacts.CHANCES", campfire=0, ruins=0, bandit=0)
        no_finds.start()
        self.addCleanup(no_finds.stop)


class SceneTests(GameTest):
    def scenes(self, action, enemy="Mercenary", times=40, road=False):
        random.seed(1)
        for number in range(times):
            player = new_player()
            player["gold"] = 500
            if number % 2:
                player["current_health"] = 20  # wounded, so some fights are lost
            if road:
                player = on_the_road(player, enemy)
                player["caravan"] = {"camels": 1, "cargo": {"Silk": 6}}
            yield handle_action(action, player, enemy)[0]

    def test_city_fights_are_four_lines_with_the_full_log_kept(self):
        outcomes = set()
        for message in self.scenes("Fight"):
            lines = message["text"].split("\n")
            self.assertLessEqual(len(lines), 4)
            self.assertEqual(lines[0], "A Mercenary picks a fight with you.")
            self.assertGreater(len(message["details"]), 4)
            outcomes.add(lines[2].split(".")[0])
            if "You defeated" in lines[2]:
                self.assertTrue(lines[3].startswith("Rewards: "))
                self.assertIn("XP", lines[3])
        self.assertEqual(outcomes, {"You defeated the Mercenary", "The Mercenary beat you"})

    def test_road_fights_put_losses_and_road_news_in_the_scene(self):
        messages = list(self.scenes("RoadFight", "Ghul", times=60, road=True))
        texts = [m["text"] for m in messages]
        for text in texts:
            self.assertLessEqual(len(text.split("\n")), 4)
        self.assertTrue(any("Cargo lost from your camels" in t for t in texts))
        self.assertTrue(any("standing in Baghdad rises" in t for t in texts))

    def test_level_up_shows_in_the_rewards_line(self):
        player = new_player()
        player["xp"] = 49
        result = FightResult(True, gains=["10 XP"], notes=["You reached level 2!"])
        message = fight_scene(player, result, "Opening.")
        self.assertEqual(message["text"].split("\n")[3], "Rewards: 10 XP. You reached level 2!")

    def test_items_found_get_the_right_article(self):
        result = FightResult(True)
        with patch("src.combat.random.randint", return_value=1), \
                patch("src.combat.random.choice", return_value="iron_scimitar"):
            _collect_rewards(new_player(), ENEMY_GENERATORS["Mercenary"](), 0, result)
        self.assertIn("an Iron Scimitar", result.gains)

    def test_old_and_new_messages_load(self):
        execute("INSERT INTO saves (id, player, message) VALUES ('old', '{}', 'Bought 2 Dates.')")
        self.assertEqual(load_save("old")[1], "Bought 2 Dates.")
        write_save("new", {}, {"text": "A fight.", "details": ["Blow."]})
        self.assertEqual(load_save("new")[1], {"text": "A fight.", "details": ["Blow."]})
        write_save("plain", {}, "Sold 1 Silk.")
        self.assertEqual(load_save("plain")[1], "Sold 1 Silk.")


class StatsTests(GameTest):
    def test_gear_changes_derived_stats(self):
        player = new_player()
        before = compute_total_stats(player)
        player = give_and_equip(player, "leather_vest")
        player = give_and_equip(player, "leather_hood")
        after = compute_total_stats(player)
        self.assertEqual(after["max_health"], before["max_health"] + 10)
        self.assertEqual(after["hit_chance"], before["hit_chance"] + 4)
        self.assertGreater(after["dodge_chance"], before["dodge_chance"])

    def test_intellect_gear_raises_trade_bonus(self):
        player = new_player()
        before = get_trade_bonus(player)
        self.assertGreater(get_trade_bonus(give_and_equip(player, "silver_ring")), before)

    def test_unequip_clamps_health(self):
        player = give_and_equip(new_player(), "leather_vest")
        player["current_health"] = 110
        _, player = handle_action("Unequip", player, item_name="chest")
        self.assertEqual(player["current_health"], 100)

    def test_new_character_can_beat_mercenary(self):
        wins = sum(fight(new_player(), "Mercenary").won for _ in range(300))
        self.assertGreater(wins, 150)


def give(player, template_id):
    item = create_item_instance(template_id)
    player["owned_items"][item["instance_id"]] = item
    player["inventory_ids"].append(item["instance_id"])
    return item["instance_id"]


class LootTests(GameTest):
    def test_sells_everything_but_equipped_items(self):
        player = give_and_equip(new_player(), "steel_saber")
        player = give_and_equip(player, "copper_ring")
        give(player, "steel_saber")  # the same kind as the equipped one
        give(player, "copper_ring")
        give(player, "iron_helm")
        equipment = dict(player["equipment"])
        message, player = handle_action("SellLoot", player)
        self.assertEqual(player["gold"], 100 + 50 + 15 + 27)
        self.assertEqual(message, "Sold 3 item(s) for 4 dinars 12 dirhams.")
        self.assertEqual(player["equipment"], equipment)
        self.assertEqual(player["inventory_ids"], [])
        self.assertEqual(set(player["owned_items"]),
                         {item for item in equipment.values() if item})

    def test_an_equipped_item_listed_twice_is_still_kept(self):
        player = give_and_equip(new_player(), "steel_saber")
        saber = player["equipment"]["weapon"]
        player["inventory_ids"].append(saber)  # a damaged save
        message, player = handle_action("SellLoot", player)
        self.assertIn("no loot", message)
        self.assertIn(saber, player["owned_items"])

    def test_nothing_to_sell_and_unknown_items(self):
        player = new_player()
        self.assertIn("no loot", handle_action("SellLoot", player)[0])
        player["inventory_ids"].append("missing")
        self.assertIn("no loot", handle_action("SellLoot", player)[0])
        self.assertEqual(player["gold"], 100)

    def test_pays_the_same_as_selling_one_by_one(self):
        together, one_by_one = new_player(), new_player()
        for template_id in ITEM_TEMPLATES:
            give(together, template_id)
            handle_action("SellItem", one_by_one, give(one_by_one, template_id))
        _, together = handle_action("SellLoot", together)
        self.assertEqual(together["gold"], one_by_one["gold"])


class EconomyTests(GameTest):
    def test_no_profit_within_one_city_at_any_bonus(self):
        for city in CITIES:
            for step in range(0, 101):
                player = new_player()
                player.update(city=city, trade_xp=step * 20)
                for prices in get_market(player).values():
                    self.assertLess(prices["sell"], prices["buy"])

    def test_every_road_pays_a_new_player(self):
        for city, data in MAP.items():
            for destination in data["connections"]:
                player = new_player()
                player["city"] = city
                buy = get_market(player)
                player["city"] = destination
                sell = get_market(player)
                self.assertTrue(any(sell[g]["sell"] > buy[g]["buy"] for g in buy),
                                f"{city} to {destination}")

    def test_price_trends(self):
        # Silk buys for 30, 18, 45 and 45: the average is 34.5.
        self.assertEqual(price_trend("aleppo", "Silk"), "low")
        self.assertEqual(price_trend("baghdad", "Silk"), "low")
        self.assertEqual(price_trend("mosul", "Silk"), "high")
        # Spices: 7, 18, 12, 12, average 12.25.
        self.assertEqual(price_trend("aleppo", "Spices"), "average")
        for city in CITIES:
            for good in SPECIALTIES[city]["makes"]:
                self.assertEqual(price_trend(city, good), "low")
            for good in SPECIALTIES[city]["wants"]:
                self.assertEqual(price_trend(city, good), "high")

    def test_trend_ignores_the_trade_bonus(self):
        player = new_player()
        before = get_market(player)["Silk"]["trend"]
        change_rep("a", "baghdad", 100)
        self.assertEqual(get_market(player)["Silk"]["trend"], before)

    def test_specialties_cover_all_cities(self):
        self.assertEqual(set(SPECIALTIES), set(MAP))

    def test_pack_limit_and_camel_overflow(self):
        player = new_player()
        player["gold"] = 1000
        _, player = handle_action("Buy", player, "Dates", 11)
        self.assertEqual(player["gold"], 1000)
        _, player = handle_action("BuyCamel", player)
        _, player = handle_action("Buy", player, "Dates", 15)
        self.assertEqual(player["trade_inventory"]["Dates"], 10)
        self.assertEqual(player["caravan"]["cargo"], {"Dates": 5})
        _, player = handle_action("Sell", player, "Dates", 12)
        self.assertEqual(player["trade_inventory"]["Dates"], 3)
        self.assertEqual(player["caravan"]["cargo"], {})

    def test_trade_bonus_uses_positive_local_standing(self):
        player = new_player()
        before = get_trade_bonus(player)
        change_rep("a", "mosul", 20)
        self.assertEqual(get_trade_bonus(player), before)
        change_rep("a", "baghdad", -40)
        self.assertEqual(get_trade_bonus(player), before)
        player["city"] = "mosul"
        self.assertAlmostEqual(get_trade_bonus(player), before + 0.06)
        change_rep("a", "mosul", 200)
        self.assertEqual(get_trade_bonus(player), 0.30)

    def test_trading_standing_is_capped_per_visit(self):
        player = new_player()
        player["gold"] = 100000
        _, player = handle_action("Buy", player, "Dates", 9)
        self.assertEqual(get_rep("a", "baghdad"), 0)
        _, player = handle_action("Sell", player, "Dates", 9)
        for _ in range(10):
            _, player = handle_action("Buy", player, "Dates", 10)
            message, player = handle_action("Sell", player, "Dates", 10)
        self.assertEqual(get_rep("a", "baghdad"), 3)
        self.assertIn("next visit", message)

        player["travel"].update(
            {"active": True, "from": "mosul", "to": "baghdad", "progress": 2,
             "distance": 3, "danger": 2, "route_name": "Southern river road"}
        )
        with patch("src.travel.roll_travel_event", return_value=None):
            _, player = handle_action("Continue Travel", player)
        _, player = handle_action("Buy", player, "Dates", 10)
        self.assertEqual(get_rep("a", "baghdad"), 4)

    def test_buy_max_fills_pack_and_camels(self):
        player = new_player()
        player.update(gold=5000)
        player["caravan"] = {"camels": 2, "cargo": {"Silk": 5}}
        player["trade_inventory"]["Dates"] = 3
        _, player = handle_action("BuyMax", player, "Spices")
        self.assertEqual(player["trade_inventory"]["Spices"], 7)
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 5, "Spices": 15})
        gold = player["gold"]
        self.assertIn("full", handle_action("BuyMax", player, "Spices")[0])
        self.assertEqual(player["gold"], gold)

    def test_buy_max_stops_at_the_money(self):
        for good in CITIES["baghdad"]:
            for gold in (50, 333, 1000):
                execute("DELETE FROM price_state")
                execute("DELETE FROM reputation")
                player = new_player()
                player.update(gold=gold)
                player["caravan"]["camels"] = 30
                _, player = handle_action("BuyMax", player, good)
                self.assertGreater(goods_owned(player, good), 0)
                self.assertGreaterEqual(player["gold"], 0)
                # One more would cost more than what is left.
                if goods_owned(player, good) < 310:
                    execute("DELETE FROM price_state")
                    execute("DELETE FROM reputation")
                    again = new_player()
                    again.update(gold=gold)
                    again["caravan"]["camels"] = 30
                    message, _ = handle_action(
                        "Buy", again, good, goods_owned(player, good) + 1)
                    self.assertIn("You need", message)

    def test_buy_max_refusals(self):
        player = new_player()
        self.assertIn("Invalid item", handle_action("BuyMax", player, "junk")[0])
        self.assertIn("No souq sells", handle_action("BuyMax", player, "Robes")[0])
        player["gold"] = 1
        self.assertIn("You need", handle_action("BuyMax", player, "Silk")[0])
        self.assertEqual(player["gold"], 1)
        on_road = on_the_road(new_player())
        on_road["travel"]["encounter"] = None
        self.assertIn("while traveling", handle_action("BuyMax", on_road, "Silk")[0])

    def test_sell_all_empties_pack_and_camels(self):
        player = new_player()
        player["caravan"] = {"camels": 1, "cargo": {"Silk": 6, "Dates": 2}}
        player["trade_inventory"].update(Dates=3, Spices=1)
        message, player = handle_action("SellAll", player)
        self.assertEqual(sum(player["trade_inventory"].values()), 0)
        self.assertEqual(player["caravan"]["cargo"], {})
        # Six Silk at 15 would be 90, but selling them lowers the price a little.
        self.assertEqual(player["gold"], 100 + 1 * 4 + 89 + 5 * 2)
        self.assertEqual(len(message.split("\n")), 3)
        self.assertEqual(
            [e["summary"] for e in recent_events("baghdad")],
            ["Jan sold 5 Dates in Baghdad.", "Jan sold 6 Silk in Baghdad.",
             "Jan sold 1 Spices in Baghdad."],
        )

    def test_sell_all_with_nothing_or_on_the_road(self):
        self.assertEqual(handle_action("SellAll", new_player())[0], "You have no goods to sell.")
        player = on_the_road(new_player())
        player["travel"]["encounter"] = None
        player["trade_inventory"]["Silk"] = 2
        message, player = handle_action("SellAll", player)
        self.assertEqual(player["trade_inventory"]["Silk"], 2)
        self.assertIn("while traveling", message)

    def test_training_and_rest_cost_money(self):
        player = new_player()
        player["current_health"] = 10
        _, player = handle_action("Train", player, "strength")
        self.assertEqual(player["gold"], 70)
        _, player = handle_action("Rest", player)
        self.assertEqual((player["gold"], player["current_health"]), (60, 60))

    def test_no_rest_on_the_road(self):
        player = on_the_road(new_player())
        player["travel"]["encounter"] = None
        player["current_health"] = 10
        _, player = handle_action("Rest", player)
        self.assertEqual((player["gold"], player["current_health"]), (100, 10))

    def test_broke_and_wounded_player_gets_help(self):
        player = new_player()
        player.update(gold=0, current_health=1)
        _, player = handle_action("Visit Healer", player)
        self.assertEqual((player["gold"], player["current_health"]), (0, 30))

    def test_money_format(self):
        self.assertEqual(format_money(0), "0 dirhams")
        self.assertEqual(format_money(21), "1 dinar 1 dirham")
        self.assertEqual(format_money(100), "5 dinars")


class TradeXpTests(GameTest):
    def setUp(self):
        super().setUp()
        self.player = new_player()
        self.player["gold"] = 5000
        self.player["caravan"]["camels"] = 2

    def act(self, action, item_name, quantity=1):
        message, self.player = handle_action(action, self.player, item_name, quantity)
        return message

    def test_buying_earns_nothing(self):
        self.act("Buy", "Dates", 10)
        self.assertEqual(self.player["trade_xp"], 0)

    def test_buying_and_reselling_in_circles_earns_nothing(self):
        for good in ("Dates", "Incense"):  # Baghdad wants incense
            for _ in range(20):
                self.act("Buy", good, 10)
                self.assertNotIn("Profit", self.act("Sell", good, 10))
        self.assertEqual((self.player["trade_xp"], self.player["xp"]), (0, 0))

    def test_a_real_profit_earns_xp(self):
        before = self.player["gold"]
        self.act("Buy", "Dates", 10)
        self.player["city"] = "mosul"
        message = self.act("Sell", "Dates", 10)
        profit = self.player["gold"] - before
        self.assertGreater(profit, 0)
        self.assertIn(f"Profit: {format_money(profit)}.", message)
        self.assertIn("XP +10.", message)
        self.assertEqual(self.player["trade_xp"], 30)

    def test_cost_is_the_average_of_all_units_held(self):
        self.player["paid"] = {"Silk": 10}
        self.player["trade_inventory"]["Silk"] = 5
        gold = self.player["gold"]
        self.act("Buy", "Silk", 5)
        spent = gold - self.player["gold"]
        self.assertAlmostEqual(self.player["paid"]["Silk"], (50 + spent) / 10)
        cost = self.player["paid"]["Silk"]
        self.act("Sell", "Silk", 4)
        self.assertEqual(self.player["paid"]["Silk"], cost)

    def test_goods_from_old_saves_count_at_their_typical_price(self):
        self.player["trade_inventory"]["Dates"] = 5
        self.player["city"] = "mosul"  # sells dates for less than 8 dirhams
        self.assertNotIn("Profit", self.act("Sell", "Dates", 5))
        self.assertEqual(self.player["trade_xp"], 0)


class RoadTests(GameTest):
    def setUp(self):
        super().setUp()
        self.player = on_the_road(new_player())
        self.player["caravan"] = {"camels": 1, "cargo": {"Silk": 8}}
        self.player["trade_inventory"]["Silk"] = 5

    def test_encounter_blocks_travel(self):
        _, player = handle_action("Continue Travel", self.player)
        self.assertEqual(player["travel"]["progress"], 0)

    def test_pay(self):
        _, player = handle_action("RoadPay", self.player)
        self.assertEqual(player["gold"], 80)
        self.assertIsNone(player["travel"]["encounter"])

    def test_ghul_cannot_be_paid(self):
        self.player["travel"]["encounter"] = {"enemy": "Ghul", "toll": None}
        _, player = handle_action("RoadPay", self.player)
        self.assertIsNotNone(player["travel"]["encounter"])

    def test_defeat_costs_camel_cargo_but_not_the_pack(self):
        with patch("src.encounters.fight", return_value=FightResult(False)):
            _, player = handle_action("RoadFight", self.player)
        self.assertEqual(player["gold"], 80)
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 4})
        self.assertEqual(player["trade_inventory"]["Silk"], 5)

    def test_victory_raises_standing_at_both_ends(self):
        with patch("src.encounters.fight", return_value=FightResult(True)):
            handle_action("RoadFight", self.player)
        reps = [get_rep("a", city) for city in ("baghdad", "mosul", "aleppo")]
        self.assertEqual(reps, [1, 1, 0])

    def test_failed_escape(self):
        with patch("src.encounters.random.randint", return_value=100):
            _, player = handle_action("RoadFlee", self.player)
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 6})
        self.assertEqual(player["current_health"], 80)


class EventTests(GameTest):
    def road_events(self):
        return execute(
            "SELECT kind, summary, city_id FROM events WHERE road_id = ? ORDER BY id",
            ("baghdad-mosul",),
        ).fetchall()

    def test_trades(self):
        _, player = handle_action("Buy", new_player(), "Dates", 4)
        handle_action("Sell", player, "Dates", 3)
        handle_action("Buy", player, "Silk", 9999)  # refused, so no event
        events = recent_events("baghdad")
        self.assertEqual(
            [(e["kind"], e["summary"]) for e in events],
            [("trade", "Jan sold 3 Dates in Baghdad."),
             ("trade", "Jan bought 4 Dates in Baghdad.")],
        )
        self.assertEqual(events[1]["data"]["quantity"], 4)

    def test_departure_and_arrival(self):
        _, player = handle_action("Travel", new_player(), destination="mosul")
        player["travel"]["progress"] = 2
        with patch("src.travel.roll_travel_event", return_value=None):
            handle_action("Continue Travel", player)
        for city, kind, summary in (
            ("baghdad", "depart", "Jan left Baghdad for Mosul."),
            ("mosul", "arrive", "Jan arrived in Mosul from Baghdad."),
        ):
            event, = recent_events(city)
            self.assertEqual((event["kind"], event["summary"]), (kind, summary))

    def test_city_fights(self):
        for won, verb in ((True, "defeated"), (False, "was beaten by")):
            with patch("src.actions.fight", return_value=FightResult(won)):
                handle_action("Fight", new_player(), "Ayyar")
            event = recent_events("baghdad")[0]
            self.assertEqual(event["kind"], "fight")
            self.assertEqual(event["summary"], f"Jan {verb} an Ayyar in Baghdad.")

    def test_no_fights_of_your_own_while_traveling(self):
        player = on_the_road(new_player())
        player["travel"]["encounter"] = None
        with patch("src.actions.fight") as fight_mock:
            message, after = handle_action("Fight", player, "Ayyar")
        self.assertEqual(message, "You cannot look for a fight while traveling.")
        fight_mock.assert_not_called()
        self.assertEqual(after, normalize_player(player))

    def test_road_encounters(self):
        for won in (True, False):
            with patch("src.encounters.fight", return_value=FightResult(won)):
                handle_action("RoadFight", on_the_road(new_player()))
        for roll in (1, 100):
            with patch("src.encounters.random.randint", return_value=roll):
                handle_action("RoadFlee", on_the_road(new_player()))
        handle_action("RoadPay", on_the_road(new_player()))
        self.assertEqual(self.road_events(), [
            (kind, f"Jan {text} a Desert Bandit on the Tigris road.", None)
            for kind, text in (
                ("fight", "drove off"),
                ("fight", "was robbed by"),
                ("encounter", "escaped"),
                ("encounter", "barely got away from"),
                ("encounter", "paid off"),
            )
        ])


class RoadMemoryTests(GameTest):
    DAY = 24 * 60 * 60

    def setUp(self):
        super().setUp()
        self.now = 1_000_000
        clock = patch("src.roads.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def fight_on_tigris(self, won, times=1):
        for _ in range(times):
            with patch("src.encounters.fight", return_value=FightResult(won)):
                handle_action("RoadFight", on_the_road(new_player()))

    def test_offset_is_clamped(self):
        for _ in range(5):
            change_danger_offset("baghdad-mosul", 1)
        self.assertEqual(get_danger_offset("baghdad-mosul"), MAX_OFFSET)
        for _ in range(9):
            change_danger_offset("baghdad-mosul", -1)
        self.assertEqual(get_danger_offset("baghdad-mosul"), -1)
        self.assertEqual(get_danger_offset("aleppo-mosul"), 0)

    def test_effective_danger_stays_between_one_and_five(self):
        change_danger_offset("damascus-mosul", 2)  # desert track, base 4
        self.assertEqual(effective_danger("mosul", "damascus"), (5, 2))
        change_danger_offset("aleppo-damascus", -1)  # base 2
        self.assertEqual(effective_danger("damascus", "aleppo"), (1, -1))

    def test_offset_decays_one_step_per_day(self):
        change_danger_offset("baghdad-mosul", 2)
        self.now += self.DAY - 1
        self.assertEqual(get_danger_offset("baghdad-mosul"), 2)
        self.now += 1
        self.assertEqual(get_danger_offset("baghdad-mosul"), 1)
        self.now += self.DAY * 5
        self.assertEqual(get_danger_offset("baghdad-mosul"), 0)

        change_danger_offset("baghdad-mosul", -1)
        self.now += self.DAY
        self.assertEqual(get_danger_offset("baghdad-mosul"), 0)

    def test_clearing_a_road_many_times_counts_once(self):
        self.fight_on_tigris(won=True, times=100)
        self.assertEqual(effective_danger("baghdad", "mosul"), (1, -1))
        for city in ("baghdad", "mosul"):
            road_news = [e for e in recent_events(city, 50) if e["kind"] == "road"]
            self.assertEqual(len(road_news), 1)
        self.now += self.DAY
        self.assertEqual(effective_danger("baghdad", "mosul"), (2, 0))

    def test_robbery_raises_danger_and_both_cities_hear(self):
        self.fight_on_tigris(won=False)
        self.assertEqual(effective_danger("baghdad", "mosul"), (3, 1))
        for city in ("baghdad", "mosul"):
            self.assertEqual(
                recent_events(city, 1)[0]["summary"],
                "Robbers grow bolder on the Tigris road after Jan was robbed "
                "by a Desert Bandit.",
            )
        self.assertEqual(recent_events("aleppo"), [])

    def test_paying_and_fleeing_leave_the_road_alone(self):
        handle_action("RoadPay", on_the_road(new_player()))
        for roll in (1, 100):
            with patch("src.encounters.random.randint", return_value=roll):
                handle_action("RoadFlee", on_the_road(new_player()))
        self.assertEqual(get_danger_offset("baghdad-mosul"), 0)

    def test_trips_use_todays_danger(self):
        change_danger_offset("baghdad-mosul", 2)
        _, player = handle_action("Travel", new_player(), destination="mosul")
        self.assertEqual(player["travel"]["danger"], 4)
        change_danger_offset("baghdad-mosul", -1)
        self.assertEqual(player["travel"]["danger"], 4)  # fixed for this trip


def quiet_road():
    """No travel events."""
    return patch("src.travel.roll_travel_event", return_value=None)


class PriceTests(GameTest):
    DAY = 24 * 60 * 60

    def setUp(self):
        super().setUp()
        self.now = 1_000_000
        clock = patch("time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.player = new_player()
        self.player.update(gold=100_000)
        self.player["caravan"]["camels"] = 100

    def trade(self, action, good="Silk", quantity=1):
        """Returns the money gained (or spent, as a negative number)."""
        before = self.player["gold"]
        _, self.player = handle_action(action, self.player, good, quantity)
        return self.player["gold"] - before

    def test_trade_moves_the_price_for_everyone_here_only(self):
        self.trade("Buy", quantity=40)
        self.assertEqual(percent_from_normal("baghdad", "Silk"), 10)
        other = create_new_player("b", "Sara")
        self.assertEqual(get_market(other)["Silk"]["percent"], 10)
        self.assertEqual(percent_from_normal("mosul", "Silk"), 0)
        self.assertEqual(percent_from_normal("baghdad", "Dates"), 0)
        self.trade("Sell", quantity=40)
        self.assertEqual(percent_from_normal("baghdad", "Silk"), 0)

    def test_limits(self):
        self.trade("Buy", quantity=500)
        self.assertEqual(percent_from_normal("baghdad", "Silk"), 10)
        self.trade("Sell", quantity=500)
        self.assertEqual(percent_from_normal("baghdad", "Silk"), -10)

    def test_recovery_from_both_sides(self):
        for good, push in (("Silk", 40), ("Dates", -40)):
            move_price("baghdad", good, push)
        for percent in (10, 5, 0, 0):
            self.assertEqual(percent_from_normal("baghdad", "Silk"), percent)
            self.assertEqual(percent_from_normal("baghdad", "Dates"), -percent)
            self.now += self.DAY

    def test_big_trades_pay_the_average_price(self):
        normal = get_market(self.player)["Silk"]["buy"]
        self.assertEqual(-self.trade("Buy", quantity=40), round(normal * 40 * 1.05))
        # At the limit every further unit costs 10% more.
        expected = normal * 120 * 1.10
        self.assertEqual(-self.trade("Buy", quantity=120), round(expected))

    def test_a_refused_trade_moves_nothing(self):
        self.player["gold"] = 0
        self.trade("Buy", quantity=5)
        self.trade("Sell", quantity=5)
        self.assertEqual(get_pressure("baghdad", "Silk"), 0)

    def test_no_profit_from_going_back_and_forth_in_one_city(self):
        random.seed(3)
        for good in SPECIALTIES["baghdad"]["makes"] + ["Silk", "Carpets"]:
            for bonus in (0, 0.15, 0.30):
                for start in (-40, 0, 40):
                    with patch("src.utils.get_trade_bonus", return_value=bonus):
                        for sizes in ((1, 120), (120, 1), (1, 1), (120, 120), (7, 31)):
                            execute("DELETE FROM price_state")
                            move_price("baghdad", good, start)
                            self.player["gold"] = 100_000
                            total = 0
                            for action, size in zip(("Buy", "Sell"), sizes):
                                left = 120
                                while left:
                                    step = min(size, left)
                                    total += self.trade(action, good, step)
                                    left -= step
                            self.assertLess(total, 0, (good, bonus, start, sizes))

    def test_a_flooded_market_still_leaves_every_road_paying(self):
        """Someone dumped the best good at the destination just before you."""
        for city, data in MAP.items():
            for destination in data["connections"]:
                for flooded in CITIES[destination]:
                    execute("DELETE FROM price_state")
                    move_price(destination, flooded, -40)
                    profits = []
                    for good in CITIES[city]:
                        execute("DELETE FROM reputation")
                        self.player = new_player()
                        self.player.update(city=city, gold=1000)
                        profit = self.trade("Buy", good, 10)
                        self.player["city"] = destination
                        profits.append(profit + self.trade("Sell", good, 10))
                        move_price(city, good, -10)
                        move_price(destination, good, 10)
                    self.assertGreater(max(profits), 0, (city, destination, flooded))

    def test_arrow_follows_todays_price(self):
        self.assertEqual(price_trend("damascus", "Dates"), "average")
        move_price("damascus", "Dates", -40)
        self.assertEqual(price_trend("damascus", "Dates"), "low")

    def test_the_message_tells_the_new_price(self):
        message, _ = handle_action("Buy", self.player, "Silk", 40)
        self.assertIn("Silk is now 10% above its normal price here.", message)


class HalfwayTests(GameTest):
    def test_halfway_point_in_both_directions(self):
        for start, end, distance, step in (
            ("baghdad", "mosul", 3, 2),
            ("aleppo", "mosul", 4, 2),
            ("damascus", "baghdad", 5, 3),
        ):
            for city, destination in ((start, end), (end, start)):
                player = new_player()
                player["city"] = city
                _, player = handle_action("Travel", player, destination=destination)
                self.assertEqual(player["travel"]["distance"], distance)
                stops = []
                with quiet_road(), \
                        patch("src.travel.roll_encounter", return_value=None) as roll:
                    while player["travel"]["active"]:
                        _, player = handle_action("Continue Travel", player)
                        if at_halfway(player):
                            stops.append(player["travel"]["progress"])
                self.assertEqual(stops, [step])
                # Every step rolls except the halfway point and the arrival.
                self.assertEqual(roll.call_count, distance - 2)

    def test_getting_lost_is_counted_before_the_halfway_check(self):
        _, player = handle_action("Travel", new_player(), destination="mosul")
        player["travel"]["progress"] = 1

        def get_lost(player, travel):
            travel["progress"] -= 1
            return "Lost."

        with patch("src.travel.roll_travel_event", side_effect=get_lost):
            message, player = handle_action("Continue Travel", player)
        self.assertFalse(at_halfway(player))
        self.assertNotIn("halfway", message)


DAY = 24 * 60 * 60


def at_inn_site(player, start="baghdad", end="mosul"):
    """Put the player at the halfway point, able to build there."""
    route = MAP[start]["connections"][end]
    player.update(level=3, gold=1000)
    player["travel"].update(
        {"active": True, "from": start, "to": end, "distance": route["distance"],
         "progress": (route["distance"] + 1) // 2, "danger": route["danger"],
         "route_name": route["route_name"], "encounter": None, "inn_rested": False}
    )
    return player


class InnTest(GameTest):
    """A clock the test can move, and Jan with an inn on the Tigris road."""

    def setUp(self):
        super().setUp()
        self.now = 1_000_000
        clock = patch("time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        change_rep("a", "mosul", 15)
        self.player = at_inn_site(new_player())

    def act(self, action, item_name=None, quantity=1):
        message, self.player = handle_action(action, self.player, item_name, quantity)
        return message

    def arrive(self):
        """Walk the step that reaches the inn."""
        self.player["travel"]["progress"] -= 1
        with quiet_road():
            return self.act("Continue Travel")


class InnBuildTests(InnTest):
    def test_build(self):
        self.act("BuildInn")
        self.assertEqual(self.player["gold"], 200)
        self.assertEqual(get_inn("a")["road_id"], "baghdad-mosul")
        for city in ("baghdad", "mosul"):
            self.assertEqual(recent_events(city, 1)[0]["summary"],
                             "Jan opened a caravanserai on the Tigris road.")

    def refused(self, reason):
        gold = self.player["gold"]
        self.assertIn(reason, self.act("BuildInn"))
        self.assertIsNone(get_inn("a"))
        self.assertEqual(self.player["gold"], gold)

    def test_needs_level(self):
        self.player["level"] = 2
        self.refused("level 3")

    def test_needs_standing_at_one_end(self):
        change_rep("a", "mosul", -1)
        change_rep("a", "aleppo", 50)  # not on this road
        self.refused("Known standing (15) in Baghdad or Mosul")

    def test_needs_money(self):
        self.player["gold"] = 799
        self.refused("40 dinars")

    def test_needs_the_halfway_point(self):
        self.player["travel"]["progress"] = 1
        self.refused("halfway point")
        self.player["travel"] = new_player()["travel"]
        self.refused("halfway point")

    def test_one_per_player_but_many_per_road(self):
        self.act("BuildInn")
        self.player = at_inn_site(self.player, "aleppo", "mosul")
        self.assertIn("already own", self.act("BuildInn"))
        self.assertEqual(self.player["gold"], 1000)

        other = at_inn_site(create_new_player("b", "Sara"), "mosul", "baghdad")
        change_rep("b", "baghdad", 15)
        handle_action("BuildInn", other)
        self.assertEqual(get_inn("b")["road_id"], "baghdad-mosul")

    def test_close_refunds_half_and_allows_another_road(self):
        self.act("BuildInn")
        self.act("CloseInn")
        self.assertEqual(self.player["gold"], 600)
        self.assertIsNone(get_inn("a"))
        self.assertIn("Jan closed their caravanserai", recent_events("mosul", 1)[0]["summary"])
        self.player = at_inn_site(self.player, "aleppo", "mosul")
        self.act("BuildInn")
        self.assertEqual(get_inn("a")["road_id"], "aleppo-mosul")

    def test_close_is_refused_with_goods_inside(self):
        self.act("BuildInn")
        self.player["trade_inventory"]["Silk"] = 1
        self.act("InnStore", "Silk")
        self.assertIn("Empty the storage", self.act("CloseInn"))
        self.assertEqual(self.player["gold"], 200)
        self.assertIsNotNone(get_inn("a"))

    def test_resetting_the_save_removes_the_inn(self):
        self.act("BuildInn")
        delete_save("a")
        self.assertIsNone(get_inn("a"))


class InnOwnerTests(InnTest):
    def setUp(self):
        super().setUp()
        self.act("BuildInn")
        self.player["gold"] = 0

    def test_income_follows_danger_and_is_paid_once(self):
        self.now += 2 * DAY
        self.assertIn("earned 4 dinars", self.arrive())  # 2 days * 10 * (6 - 2)
        self.assertEqual(self.player["gold"], 80)
        self.arrive()
        self.assertEqual(self.player["gold"], 80)

        change_danger_offset("baghdad-mosul", 2)
        self.now += DAY - 1  # danger 4 until a whole day has passed
        self.arrive()
        self.assertEqual(self.player["gold"], 80)
        self.now += 1  # danger 3 by now
        self.arrive()
        self.assertEqual(self.player["gold"], 110)

    def test_part_of_a_day_carries_over(self):
        self.now += DAY * 3 // 2
        self.arrive()
        self.assertEqual(self.player["gold"], 40)
        self.now += DAY // 2
        self.arrive()
        self.assertEqual(self.player["gold"], 80)

    def test_income_stops_at_seven_days(self):
        self.now += 100 * DAY
        self.arrive()
        self.assertEqual(self.player["gold"], 280)
        self.now += DAY - 1
        self.arrive()
        self.assertEqual(self.player["gold"], 280)

    def test_closing_pays_what_is_owed(self):
        self.now += DAY
        self.act("CloseInn")
        self.assertEqual(self.player["gold"], 440)

    def test_no_income_at_someone_elses_inn(self):
        self.now += 3 * DAY
        self.player = at_inn_site(create_new_player("b", "Sara"))
        self.assertNotIn("earned", self.arrive())
        self.assertEqual(self.player["gold"], 1000)

    def test_rest_once_per_journey(self):
        self.player["current_health"] = 10
        self.act("InnRest")
        self.assertEqual(self.player["current_health"], 60)
        self.assertIn("already rested", self.act("InnRest"))
        self.arrive()  # got lost and came back
        self.assertIn("already rested", self.act("InnRest"))
        self.assertEqual(self.player["current_health"], 60)

        self.player["travel"] = new_player()["travel"]
        _, self.player = handle_action("Travel", self.player, destination="mosul")
        self.player["travel"]["progress"] = 2
        self.act("InnRest")
        self.assertEqual(self.player["current_health"], 100)

    def test_rest_at_full_health_is_not_used_up(self):
        self.act("InnRest")
        self.assertFalse(self.player["travel"]["inn_rested"])

    def test_storage_limits(self):
        self.player["caravan"] = {"camels": 3, "cargo": {"Silk": 30}}
        self.player["trade_inventory"]["Dates"] = 5
        self.assertIn("only have 30 Silk", self.act("InnStore", "Silk", 31))
        self.act("InnStore", "Silk", 28)
        self.assertIn("room for 2", self.act("InnStore", "Dates", 3))
        self.act("InnStore", "Dates", 2)
        self.assertEqual(get_inn("a")["storage"], {"Silk": 28, "Dates": 2})
        self.assertEqual(self.player["caravan"]["cargo"], {"Silk": 2})
        self.assertEqual(self.player["trade_inventory"]["Dates"], 3)

    def test_taking_respects_pack_and_camels(self):
        self.player["caravan"] = {"camels": 2, "cargo": {"Silk": 20}}
        self.act("InnStore", "Silk", 20)
        self.player["caravan"]["camels"] = 1
        self.assertIn("only holds 20", self.act("InnTake", "Silk", 21))
        self.player["trade_inventory"]["Dates"] = 4
        self.assertIn("room for 16", self.act("InnTake", "Silk", 17))
        self.act("InnTake", "Silk", 16)
        self.assertEqual(self.player["trade_inventory"]["Silk"], 6)
        self.assertEqual(self.player["caravan"]["cargo"], {"Silk": 10})
        self.assertEqual(get_inn("a")["storage"], {"Silk": 4})

    def test_unknown_goods_are_refused(self):
        for name in (None, "", "Gold"):
            self.act("InnStore", name)
            self.act("InnTake", name)
        self.assertEqual(get_inn("a")["storage"], {})

    def test_stored_goods_survive_a_robbery(self):
        self.player["caravan"] = {"camels": 2, "cargo": {"Silk": 20}}
        self.act("InnStore", "Silk", 10)
        self.player["travel"]["encounter"] = {"enemy": "Ghul", "toll": None}
        with patch("src.encounters.fight", return_value=FightResult(False)):
            self.act("RoadFight")
        self.assertEqual(self.player["caravan"]["cargo"], {"Silk": 5})
        self.assertEqual(get_inn("a")["storage"], {"Silk": 10})

    def test_inn_actions_only_work_at_the_inn(self):
        self.player["trade_inventory"]["Silk"] = 5
        self.act("InnStore", "Silk", 2)
        self.player["current_health"] = 10
        elsewhere = [
            lambda: self.player["travel"].update(progress=1),
            lambda: at_inn_site(self.player, "aleppo", "mosul"),
            lambda: self.player.update(travel=new_player()["travel"]),
        ]
        for move in elsewhere:
            move()
            gold = self.player["gold"]
            for action in ("HireGuards", "InnRest", "InnStore", "InnTake", "CloseInn"):
                self.assertIn("do not own", self.act(action, "Silk"))
            self.assertEqual(self.player["gold"], gold)
            self.assertEqual(self.player["current_health"], 10)
            self.assertEqual(get_inn("a")["storage"], {"Silk": 2})


class InnGuardTests(InnTest):
    def setUp(self):
        super().setUp()
        self.act("BuildInn")
        self.player["gold"] = 1000

    def danger(self):
        return effective_danger("baghdad", "mosul")[0]

    def test_guards_make_the_road_safer_for_another_player(self):
        self.act("HireGuards")
        self.assertEqual(self.player["gold"], 895)
        other = create_new_player("b", "Sara")
        _, other = handle_action("Travel", other, destination="mosul")
        self.assertEqual(other["travel"]["danger"], 1)
        self.assertEqual(effective_danger("aleppo", "mosul"), (3, 0))
        self.assertEqual(execute("SELECT COUNT(*) FROM road_state").fetchone()[0], 0)

    def test_both_cities_hear_about_guards(self):
        self.act("HireGuards")
        for city in ("baghdad", "mosul"):
            self.assertEqual(
                recent_events(city, 1)[0]["summary"],
                "Jan hired guards for the caravanserai on the Tigris road.")

    def test_two_guarded_inns_do_not_stack(self):
        change_danger_offset("baghdad-mosul", 2)
        self.act("HireGuards")
        other = at_inn_site(create_new_player("b", "Sara"))
        change_rep("b", "mosul", 15)
        _, other = handle_action("BuildInn", other)
        handle_action("HireGuards", other)
        self.assertGreater(get_inn("b")["guarded_until"], self.now)
        self.assertEqual(effective_danger("baghdad", "mosul"), (3, 1))

    def test_danger_stays_between_one_and_five(self):
        change_danger_offset("baghdad-mosul", -1)
        self.act("HireGuards")
        self.assertEqual(effective_danger("baghdad", "mosul"), (1, -1))

        # 4 + 2 is held at 5, and guards still take one off that.
        change_danger_offset("damascus-mosul", 2)
        execute("UPDATE caravanserais SET road_id = 'damascus-mosul'")
        self.assertEqual(effective_danger("damascus", "mosul")[0], 4)

    def test_at_most_fourteen_days(self):
        self.act("HireGuards")
        self.assertIn("14 days", self.act("HireGuards"))
        self.assertEqual(get_inn("a")["guarded_until"], self.now + 14 * DAY)
        self.assertIn("at most 14 days", self.act("HireGuards"))
        self.assertEqual(self.player["gold"], 790)
        self.now += 7 * DAY
        self.act("HireGuards")
        self.assertEqual(get_inn("a")["guarded_until"], self.now + 14 * DAY)

    def test_guards_leave_without_debt(self):
        self.act("HireGuards")
        self.now += 7 * DAY - 1
        self.assertEqual(self.danger(), 1)
        self.now += 1
        self.assertEqual(self.danger(), 2)
        self.now += 30 * DAY
        self.assertEqual(self.player["gold"], 895)
        self.act("HireGuards")  # starts from today, not from when they left
        self.assertEqual(get_inn("a")["guarded_until"], self.now + 7 * DAY)

    def test_guards_need_money(self):
        self.player["gold"] = 104
        self.assertIn("Guards cost", self.act("HireGuards"))
        self.assertEqual((self.player["gold"], self.danger()), (104, 2))

    def test_guards_raise_income(self):
        self.act("HireGuards")
        self.now += DAY
        self.assertIn("2 dinars 10 dirhams", self.arrive())  # 10 * (6 - 1)

    def test_guards_leave_when_the_inn_closes(self):
        self.act("HireGuards")
        self.act("CloseInn")
        self.assertEqual(self.danger(), 2)


class RoomTests(InnTest):
    def setUp(self):
        super().setUp()
        self.act("BuildInn")
        change_rep("a", "mosul", 85)  # 15 + 35 + half of 50: Honoured
        self.player.update(level=8, gold=10_000)

    def rooms(self):
        return get_rooms("a")

    def test_level_decides_how_many(self):
        for level, slots in ((3, 0), (4, 1), (5, 1), (6, 2), (7, 2), (8, 3), (10, 3)):
            execute("DELETE FROM caravanserai_rooms")
            self.player["level"] = level
            for room in ROOMS:
                self.act("BuildRoom", room)
            self.assertEqual(len(self.rooms()), slots)

    def test_standing_decides_which(self):
        self.player["level"] = 8
        for standing, allowed in (
            (15, {"Warehouse", "Stables"}),
            (39, {"Warehouse", "Stables"}),
            (40, {"Warehouse", "Stables", "Barracks", "Workshop"}),
            (74, {"Warehouse", "Stables", "Barracks", "Workshop"}),
            (75, set(ROOMS)),
        ):
            execute("UPDATE reputation SET value = ?, half_points = 0", (standing,))
            built = set()
            for room in ROOMS:
                self.player["gold"] = 1500
                execute("DELETE FROM caravanserai_rooms")
                self.act("BuildRoom", room)
                built |= set(self.rooms())
            self.assertEqual(built, allowed, standing)

    def test_cost_and_refusals(self):
        self.act("BuildRoom", "Barracks")
        self.assertEqual(self.player["gold"], 9200)
        self.assertIn("already have", self.act("BuildRoom", "Barracks"))
        self.assertIn("Unknown room", self.act("BuildRoom", "Casino"))
        self.player["gold"] = 399
        self.assertIn("costs 20 dinars", self.act("BuildRoom", "Stables"))
        self.assertEqual(self.rooms(), ["Barracks"])

    def test_rooms_stay_when_standing_drops(self):
        self.act("BuildRoom", "Garden")
        change_rep("a", "mosul", -100)
        self.arrive()
        self.assertEqual(self.rooms(), ["Garden"])

    def test_swapping_gives_no_money_back(self):
        self.player["level"] = 4
        self.act("BuildRoom", "Stables")
        self.assertIn("space for 1", self.act("BuildRoom", "Warehouse"))
        self.act("RemoveRoom", "Stables")
        self.assertEqual(self.player["gold"], 9600)
        self.act("BuildRoom", "Warehouse")
        self.assertEqual(self.rooms(), ["Warehouse"])
        self.assertIn("no such room", self.act("RemoveRoom", "Stables"))

    def test_warehouse(self):
        self.act("BuildRoom", "Warehouse")
        self.player["caravan"] = {"camels": 9, "cargo": {"Silk": 90}}
        self.assertIn("room for 80", self.act("InnStore", "Silk", 81))
        self.act("InnStore", "Silk", 80)
        self.assertIn("at most 30", self.act("RemoveRoom", "Warehouse"))
        self.act("InnTake", "Silk", 50)
        self.act("RemoveRoom", "Warehouse")
        self.assertEqual(self.rooms(), [])

    def test_stables_shorten_one_journey(self):
        self.act("BuildRoom", "Stables")
        self.player["travel"] = new_player()["travel"]
        for distance in (4, 5):  # only the first journey is shorter
            self.player["city"] = "damascus"
            self.player["travel"]["active"] = False
            _, self.player = handle_action("Travel", self.player, destination="baghdad")
            self.assertEqual(self.player["travel"]["distance"], distance)

    def test_a_shortened_short_road_still_has_a_halfway_point(self):
        self.act("BuildRoom", "Stables")
        self.player.update(city="baghdad", travel=new_player()["travel"])
        _, self.player = handle_action("Travel", self.player, destination="mosul")
        self.assertEqual(self.player["travel"]["distance"], 2)
        with quiet_road():
            self.assertIn("stop at your caravanserai", self.act("Continue Travel"))
            self.assertIn("arrive in Mosul", self.act("Continue Travel"))
        self.assertTrue(self.player["swift_journey"])

    def test_barracks_escort_from_here_only(self):
        self.act("BuildRoom", "Barracks")
        self.player["travel"]["escort"] = False
        self.assertIn("escort you", self.arrive())
        self.assertTrue(self.player["travel"]["escort"])
        self.player.update(city="baghdad", travel=new_player()["travel"])
        _, self.player = handle_action("Travel", self.player, destination="mosul")
        self.assertFalse(self.player["travel"]["escort"])

    def test_workshop(self):
        self.player["trade_inventory"]["Silk"] = 7
        self.assertIn("need your own Workshop", self.act("MakeRobes"))
        self.act("BuildRoom", "Workshop")
        self.assertIn("take 8 Silk", self.act("MakeRobes", quantity=4))
        self.player["paid"]["Silk"] = 20
        self.act("MakeRobes", quantity=3)
        self.assertEqual(self.player["paid"]["Robes"], 40)
        self.assertEqual(self.player["trade_inventory"]["Silk"], 1)
        self.assertEqual(self.player["trade_inventory"]["Robes"], 3)

    def test_robes_can_be_sold_everywhere_but_not_bought(self):
        for city in MAP:
            trader = new_player()
            trader.update(id="t", city=city)
            self.assertNotIn("Robes", get_market(trader))
            _, trader = handle_action("Buy", trader, "Robes")
            self.assertEqual(trader["gold"], 100)
            trader["trade_inventory"]["Robes"] = 1
            self.assertIsNone(get_market(trader)["Robes"]["buy"])
            price = get_market(trader)["Robes"]["sell"]
            _, trader = handle_action("Sell", trader, "Robes")
            self.assertEqual(trader["gold"], 100 + price)
            self.assertIn(price, (55, 56, 57))  # 55 and a small trade bonus

    def test_majlis_rumours_are_true(self):
        self.assertIn("as usual", true_rumour())
        move_price("aleppo", "Silk", -40)
        self.assertIn("Silk sells 10% below normal in Aleppo", true_rumour())
        self.now += 2 * DAY
        change_danger_offset("baghdad-mosul", 1)
        self.act("BuildRoom", "Majlis")
        self.assertIn("between Baghdad and Mosul is more dangerous", self.arrive())

    def test_hosting_guests(self):
        self.assertIn("need your own Majlis", self.act("HostGuests"))
        self.act("BuildRoom", "Majlis")
        gold = self.player["gold"]
        self.act("HostGuests")
        self.assertIn("already hosted", self.act("HostGuests"))
        self.assertEqual(self.player["gold"], gold - 60)
        self.assertEqual(get_rep("a", "baghdad"), 1)
        self.player["travel"]["inn_hosted"] = False
        self.player["gold"] = 59
        self.assertIn("costs 3 dinars", self.act("HostGuests"))

    def test_closing_or_resetting_removes_rooms(self):
        self.act("BuildRoom", "Garden")
        self.act("CloseInn")
        self.assertEqual(self.rooms(), [])
        self.player["gold"] = 5000
        self.act("BuildInn")
        self.act("BuildRoom", "Garden")
        delete_save("a")
        self.assertEqual(self.rooms(), [])

    def test_rooms_only_work_at_the_inn_and_add_no_stats(self):
        stats = compute_total_stats(self.player)
        for room in ("Warehouse", "Workshop", "Majlis"):
            self.act("BuildRoom", room)
        self.assertEqual(compute_total_stats(self.player), stats)
        self.player["travel"]["progress"] = 1
        self.player["trade_inventory"]["Silk"] = 5
        gold = self.player["gold"]
        for action in ("BuildRoom", "RemoveRoom", "MakeRobes", "HostGuests"):
            self.act(action, "Workshop")
        self.assertEqual(self.player["gold"], gold)
        self.assertEqual(self.player["trade_inventory"]["Silk"], 5)
        self.assertEqual(len(self.rooms()), 3)


RECIPE = """
[[recipe]]
name = "{name}"
made_in = "Damascus"
slot = "{slot}"
needs = {needs}
{more}
"""


def recipe_text(name="Good", slot="head", needs="{ Iron = 1 }", more="stats = { luck = 1 }"):
    return RECIPE.format(name=name, slot=slot, needs=needs, more=more)


class CraftingFileTests(GameTest):
    def file(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "recipes.toml")
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        patcher = patch("src.recipes.RECIPES_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_shipped_recipes(self):
        recipes, problems = load_recipes()
        self.assertEqual(problems, [])
        self.assertEqual(len(recipes), 10)
        self.assertEqual({r["made_in"] for r in recipes}, {"damascus", "aleppo"})

    def test_mistakes_are_explained_and_the_rest_still_works(self):
        for bad, problem in (
            ({"slot": "ring"}, "slot must be one of"),
            ({"needs": "{}"}, "needs ingredients"),
            ({"needs": "{ Gold = 1 }"}, "Gold is not one of"),
            ({"needs": "{ Iron = 0 }"}, "from 1 to"),
            ({"needs": "{ Iron = true }"}, "from 1 to"),
            ({"needs": "{ Iron = 1, Leather = 1, Cloth = 1, Silk = 1 }"}, "at most 3"),
            ({"more": ""}, "needs stats"),
            ({"more": "stats = { strength = 1 }"}, "strength is not possible"),
            ({"more": "stats = { damage_max = 9 }"}, "damage_max is not possible"),
            ({"more": "stats = { armor = 3 }"}, "armor must be from 1 to 2"),
            ({"more": "stats = { armor = 2, agility = 2 }"}, "add up to at most 3"),
            ({"more": "damage = [1, 2]"}, "only weapons"),
            ({"slot": "weapon", "more": ""}, "needs its damage"),
            ({"slot": "weapon", "more": "damage = [5, 9]"}, "at most [5, 8]"),
            ({"slot": "weapon", "more": "damage = [6, 2]"}, "needs its damage"),
        ):
            self.file(recipe_text() + recipe_text("Bad", **bad))
            recipes, problems = load_recipes()
            self.assertEqual([r["name"] for r in recipes], ["Good"], bad)
            self.assertIn(problem, " ".join(problems))
        self.file(recipe_text() + recipe_text())
        self.assertIn("two with this name", load_recipes()[1][0])
        self.file("[[recipe]")
        self.assertEqual(load_recipes()[0], [])

    def test_recipes_are_never_better_than_the_best_loot(self):
        for recipe in load_recipes()[0]:
            loot = [t["base_stats"] for t in ITEM_TEMPLATES.values()
                    if t["equip_slot"] == recipe["slot"]]
            for stat, value in recipe["base_stats"].items():
                self.assertLessEqual(value, max(s.get(stat, 0) for s in loot))


class CraftingTests(InnTest):
    def setUp(self):
        super().setUp()
        self.crafter = new_player()
        self.crafter.update(city="damascus", gold=1000)
        self.crafter["materials"] = {material: 50 for material in MATERIALS}

    def do(self, action, item_name=None, **more):
        message, self.crafter = handle_action(action, self.crafter, item_name, **more)
        return message

    def craft(self, recipe="Damascus Blade", bonus="luck", name=None):
        before = set(self.crafter["owned_items"])
        message = self.do("Craft", recipe, bonus=bonus, gear_name=name)
        made = set(self.crafter["owned_items"]) - before
        return message, self.crafter["owned_items"][made.pop()] if made else None

    def test_buying_materials(self):
        self.assertEqual(self.do("BuyMaterial", "Iron", quantity=3), "Bought 3 Iron for 2 dinars 2 dirhams.")
        self.assertEqual((self.crafter["gold"], self.crafter["materials"]["Iron"]), (958, 53))
        self.assertIn("no such material", self.do("BuyMaterial", "Silk"))
        self.assertIn("You need", self.do("BuyMaterial", "Iron", quantity=10_000))
        self.crafter = on_the_road(self.crafter)
        self.crafter["travel"]["encounter"] = None
        self.assertIn("while traveling", self.do("BuyMaterial", "Iron"))

    def test_loot_breaks_down_into_less_than_it_is_worth(self):
        self.assertEqual(set(LOOT_MATERIALS), set(ITEM_TEMPLATES))
        for template_id, template in ITEM_TEMPLATES.items():
            worth = material_worth(LOOT_MATERIALS[template_id])
            self.assertTrue(0 < worth <= template["value"], template_id)

    def test_breaking_down(self):
        item_id = give(self.crafter, "steel_saber")
        self.assertIn("into 5 Iron, 1 Leather", self.do("BreakDown", item_id))
        self.assertNotIn(item_id, self.crafter["owned_items"])
        self.assertNotIn(item_id, self.crafter["inventory_ids"])
        self.assertEqual(self.crafter["materials"], {"Iron": 55, "Leather": 51, "Cloth": 50})
        self.assertIn("does not exist", self.do("BreakDown", item_id))
        self.crafter = give_and_equip(self.crafter, "steel_saber")
        self.assertIn("Take it off", self.do("BreakDown", self.crafter["equipment"]["weapon"]))

    def test_making_a_named_blade(self):
        message, item = self.craft(bonus="strength", name="  Falcon\n ")
        self.assertIn("You made Falcon: 5-8 damage, +3 strength.", message)
        self.assertEqual(item_name(item), "Falcon, made by Jan")
        self.assertEqual(self.crafter["materials"], {"Iron": 38, "Leather": 48, "Cloth": 50})
        before = compute_total_stats(self.crafter)
        self.do("Equip", item["instance_id"])
        after = compute_total_stats(self.crafter)
        self.assertEqual(after["strength"], before["strength"] + 3)
        self.assertEqual(after["damage_max"], before["damage_max"] + 8)
        self.assertEqual(recent_events("damascus")[0]["summary"],
                         "Jan made a Damascus Blade in Damascus.")

    def test_a_name_is_optional_and_short(self):
        self.assertEqual(item_name(self.craft()[1]), "Damascus Blade, made by Jan")
        self.assertEqual(len(item_template(self.craft(name="x" * 99)[1])["name"]), 30)

    def test_refusals_cost_nothing(self):
        before = dict(self.crafter["materials"])
        self.assertIn("cannot make that here", self.craft("Weaver's Turban")[0])
        self.assertIn("Choose one of the bonuses", self.craft(bonus="armor")[0])
        self.assertIn("Choose one of the bonuses", self.craft(bonus=None)[0])
        self.assertEqual(self.crafter["materials"], before)
        self.crafter["materials"]["Iron"] = 5
        self.assertIn("still need 7 Iron.", self.craft()[0])
        self.assertEqual(self.crafter["owned_items"], {})

    def test_where_things_are_made(self):
        for city, count in (("damascus", 6), ("aleppo", 4), ("baghdad", 0), ("mosul", 0)):
            self.crafter["city"] = city
            self.assertEqual(len(recipes_here(self.crafter)), count)

    def test_the_workshop_makes_everything(self):
        self.assertEqual(recipes_here(self.player), [])
        self.act("BuildInn")
        change_rep("a", "mosul", 85)
        self.player.update(level=8, gold=10_000)
        self.assertEqual(recipes_here(self.player), [])
        self.act("BuildRoom", "Workshop")
        self.assertEqual(len(recipes_here(self.player)), 10)
        self.player["materials"]["Cloth"] = 9
        message, self.player = handle_action(
            "Craft", self.player, "Weaver's Turban", bonus="luck")
        self.assertIn("You made", message)

    def test_crafting_never_makes_a_profit(self):
        """Buy the materials, make it, sell it or break it down: always a loss."""
        for recipe in load_recipes()[0]:
            for bonus, _ in BONUSES:
                self.crafter = new_player()
                self.crafter.update(city=recipe["made_in"], gold=1000)
                change_rep("a", recipe["made_in"], 200)  # the best prices there are
                for material, quantity in recipe["needs"].items():
                    self.do("BuyMaterial", material, quantity=quantity)
                _, item = self.craft(recipe["name"], bonus)
                self.assertLess(material_worth(breaks_into(item)),
                                material_worth(recipe["needs"]))
                self.do("SellItem", item["instance_id"])
                self.assertLess(self.crafter["gold"], 1000, recipe["name"])

    def test_loot_is_never_worth_more_as_crafted_gear(self):
        """Gear sells for half its materials, so breaking loot down first never pays."""
        for template_id, materials in LOOT_MATERIALS.items():
            self.assertLessEqual(material_worth(materials) // 2,
                                 item_price(ITEM_TEMPLATES[template_id]))

    def test_sell_all_loot_keeps_crafted_gear(self):
        _, item = self.craft()
        give(self.crafter, "rusty_dagger")
        self.assertIn("Sold 1 item(s)", self.do("SellLoot"))
        self.assertIn(item["instance_id"], self.crafter["inventory_ids"])

    def test_gear_outlives_its_recipe(self):
        _, item = self.craft()
        with patch("src.crafting.load_recipes", return_value=([], [])):
            self.do("Equip", item["instance_id"])
            self.assertEqual(self.crafter["equipment"]["weapon"], item["instance_id"])
            write_save("a", self.crafter)
            self.assertEqual(load_player("a")[0], self.crafter)

    def test_old_saves_get_empty_materials(self):
        self.assertEqual(normalize_player({"gold": 5})["materials"],
                         {"Iron": 0, "Leather": 0, "Cloth": 0})


REMEDY = """
[[remedy]]
name = "{name}"
needs = {needs}
effect = "{effect}"
{more}
"""


def remedy_text(name="Good", needs='{ Camomile = 1 }', effect="samum", more=""):
    return REMEDY.format(name=name, needs=needs, effect=effect, more=more)


class RemedyFileTests(CraftingFileTests):
    def test_the_shipped_recipes(self):
        everything, problems = load_remedies()
        self.assertEqual(problems, [])
        self.assertEqual(sum(remedy["page"] for remedy in everything), 3)
        remedies = [remedy for remedy in everything if not remedy["page"]]
        self.assertEqual(len(remedies), 5)
        self.assertEqual({r["effect"] for r in remedies}, {"heal", "scorpion", "samum", "dunes"})
        used = {herb for remedy in remedies for herb in remedy["needs"]}
        self.assertEqual(used | {"Damask Rose"}, set(HERBS))  # roses are for perfume

    def test_mistakes_are_explained_and_the_rest_still_works(self):
        for bad, problem in (
            ({"needs": "{ Iron = 1 }"}, "Iron is not one of"),
            ({"effect": "strength"}, "effect must be one of"),
            ({"effect": "heal"}, "needs heals"),
            ({"effect": "heal", "more": "heals = 61"}, "from 1 to 60"),
            ({"more": "heals = 5"}, "can have heals"),
            ({"more": "page = 1"}, "page must be true"),
        ):
            self.file(remedy_text() + remedy_text("Bad", **bad) + recipe_text())
            remedies, problems = load_remedies()
            self.assertEqual([r["name"] for r in remedies], ["Good"], bad)
            self.assertIn(problem, " ".join(problems))
            self.assertEqual([r["name"] for r in load_recipes()[0]], ["Good"])


class HerbTests(InnTest):
    def setUp(self):
        super().setUp()
        self.healer = new_player()
        self.healer["herbs"] = {herb: 20 for herb in HERBS}

    def do(self, action, item_name=None, **more):
        message, self.healer = handle_action(action, self.healer, item_name, **more)
        return message

    def travelling(self, start="baghdad", end="mosul", progress=1):
        self.healer = on_the_road(self.healer)
        self.healer["travel"].update(
            {"from": start, "to": end, "progress": progress, "encounter": None,
             "distance": MAP[start]["connections"][end]["distance"]})
        return self.healer["travel"]

    def test_every_herb_has_its_own_place(self):
        found = {}
        for start, data in MAP.items():
            for end, route in data["connections"].items():
                for day in range(1, route["distance"]):
                    herb = herb_here(self.travelling(start, end, day))
                    found.setdefault(herb, set()).add(road_id(start, end))
        self.assertEqual(set(found), set(HERBS))
        self.assertTrue(all(len(roads) == 1 for roads in found.values()))
        self.assertEqual(len(ROAD_HERBS), 4)
        for start, end in (("baghdad", "damascus"), ("damascus", "baghdad")):
            herbs = [herb_here(self.travelling(start, end, day)) for day in (1, 4)]
            self.assertEqual(set(herbs), {"Camomile", "Damask Rose"})
            self.assertEqual(herbs[0] == "Camomile", start == "baghdad")

    def test_at_most_two_per_journey(self):
        self.travelling()
        with patch("src.herbs._dice.randint", return_value=1):
            lines = [find_herb(self.healer) for _ in range(5)]
        self.assertEqual([len(found) for found in lines], [1, 1, 0, 0, 0])
        self.assertEqual(self.healer["herbs"]["Black Seed"], 22)

    def test_found_while_travelling_but_not_on_arrival(self):
        self.healer["city"] = "baghdad"
        self.do("Travel", destination="mosul")
        with quiet_road(), patch("src.travel.roll_encounter", return_value=None), \
                patch("src.herbs._dice.randint", return_value=1):
            messages = [self.do("Continue Travel") for _ in range(3)]
        self.assertEqual(["Black Seed" in m for m in messages], [True, True, False])
        self.assertEqual(self.healer["travel"]["herbs_found"], 0)

    def test_making_remedies_with_the_hakim(self):
        self.assertIn("You now carry Black Seed Syrup", self.do("MakeRemedy", "Black Seed Syrup"))
        self.assertEqual((self.healer["gold"], self.healer["herbs"]["Black Seed"]), (95, 18))
        self.do("MakeRemedy", "Scorpion Salve")
        self.do("MakeRemedy", "Cooling Veil")
        before = (self.healer["gold"], dict(self.healer["herbs"]))
        self.assertIn("already carry 3", self.do("MakeRemedy", "Cooling Veil"))
        self.assertEqual((self.healer["gold"], self.healer["herbs"]), before)
        self.assertIn("pour away", self.do("DiscardRemedy", "Cooling Veil"))
        self.assertEqual(len(self.healer["remedies"]), 2)
        self.healer["gold"] = 4
        self.assertIn("hakim asks 5 dirhams", self.do("MakeRemedy", "Cooling Veil"))
        self.healer["herbs"]["Camomile"] = 0
        self.assertIn("still need 1 Camomile", self.do("MakeRemedy", "Cooling Veil"))

    def test_where_remedies_are_made(self):
        for city in MAP:
            self.healer["city"] = city
            self.assertEqual(bool(remedies_here(self.healer)), city == "baghdad")
        self.assertIn("cannot make that here", self.do("MakeRemedy", "Cooling Veil"))
        self.assertIn("hakim in Baghdad", self.do("MakePerfume"))

    def test_the_workshop_makes_them_for_free(self):
        self.act("BuildInn")
        change_rep("a", "mosul", 85)
        self.player.update(level=8, gold=10_000)
        self.act("BuildRoom", "Workshop")
        self.player["herbs"]["Black Seed"] = 2
        gold = self.player["gold"]
        self.assertIn("You now carry", self.act("MakeRemedy", "Black Seed Syrup"))
        self.assertEqual(self.player["gold"], gold)

    def test_healing_by_hand(self):
        self.do("MakeRemedy", "Black Seed Syrup")
        self.assertIn("full health", self.do("UseRemedy", "Black Seed Syrup"))
        self.healer["current_health"] = 10
        stats = compute_total_stats(self.healer)
        self.assertIn("Health: 40 / 100", self.do("UseRemedy", "Black Seed Syrup"))
        self.assertEqual(compute_total_stats(self.healer), stats)
        self.assertEqual(self.healer["remedies"], [])
        self.assertIn("no such remedy", self.do("UseRemedy", "Black Seed Syrup"))

    def test_nothing_is_used_while_someone_blocks_the_road(self):
        self.do("MakeRemedy", "Black Seed Syrup")
        self.healer["current_health"] = 10
        self.healer = on_the_road(self.healer)
        self.assertIn("Deal with them first", self.do("UseRemedy", "Black Seed Syrup"))
        self.assertEqual((self.healer["current_health"], len(self.healer["remedies"])), (10, 1))

    def test_protection_works_once_and_by_itself(self):
        for name, event in (("Scorpion Salve", event_scorpion_sting),
                            ("Cooling Veil", event_samum),
                            ("Clear-Eye Drops", event_lost_in_dunes)):
            self.healer["travel"]["active"] = False
            self.do("MakeRemedy", name)
            self.healer["current_health"] = 50
            self.assertIn("by itself", self.do("UseRemedy", name))
            travel = self.travelling(progress=2)
            self.assertIn(name, event(self.healer, travel))
            self.assertEqual((self.healer["current_health"], travel["progress"]), (50, 2))
            self.assertEqual(self.healer["remedies"], [])
            event(self.healer, travel)
            self.assertNotEqual((self.healer["current_health"], travel["progress"]), (50, 2))

    def test_a_remedy_outlives_its_recipe(self):
        self.do("MakeRemedy", "Black Seed Syrup")
        self.healer["current_health"] = 10
        with patch("src.herbs.load_remedies", return_value=([], [])):
            self.assertIn("Health: 40", self.do("UseRemedy", "Black Seed Syrup"))

    def test_perfume_is_a_trade_good_no_souq_sells(self):
        self.assertIn("make 3 Perfume", self.do("MakePerfume", quantity=3))
        self.assertEqual((self.healer["gold"], self.healer["herbs"]["Damask Rose"]), (85, 14))
        self.assertIn("No souq sells Perfume", self.do("Buy", "Perfume"))
        self.assertIn("Sold 3 Perfume", self.do("Sell", "Perfume", quantity=3))
        self.assertIn("still need", self.do("MakePerfume", quantity=8))
        self.healer["trade_inventory"]["Dates"] = 9
        self.assertIn("room for 1", self.do("MakePerfume", quantity=2))

    def test_old_saves_get_an_empty_bag(self):
        player = normalize_player({"travel": {"active": True, "from": "baghdad", "to": "mosul"}})
        self.assertEqual((sum(player["herbs"].values()), player["remedies"]), (0, []))
        self.assertEqual(player["travel"]["herbs_found"], 0)


def put_bandit(road="baghdad-mosul", trait="Tough", name="Zahir the Grey"):
    """Make him the only bandit at large. The other places stay empty."""
    execute("DELETE FROM bandits")
    for filler in ("Filler One", "Filler Two"):
        execute("INSERT INTO bandits (name, road_id, trait, appeared_at, beaten_at) "
                "VALUES (?, 'x', 'Tough', 0, 9999999999)", (filler,))
    execute("INSERT INTO bandits (name, road_id, trait, appeared_at) VALUES (?, ?, ?, 0)",
            (name, road, trait))
    return bandit_on(road)


class BanditTest(GameTest):
    def setUp(self):
        super().setUp()
        self.now = 1_000_000
        clock = patch("time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def on_tigris(self, player=None, progress=1):
        player = on_the_road(player or new_player())
        player["travel"].update(progress=progress, encounter=None, hunted=False)
        return player

    def meet(self, player, won=None, action="RoadFight"):
        """Hunt the bandit of the Tigris road, then act. won decides the fight."""
        _, player = handle_action("Hunt", player)
        self.assertIsNotNone(player["travel"]["encounter"])
        if won is None:
            return handle_action(action, player)
        result = FightResult(won, enemy=player["travel"]["encounter"]["name"])
        with patch("src.encounters.fight", return_value=result):
            return handle_action(action, player)


class BanditTests(BanditTest):
    def test_three_on_different_roads_and_the_same_for_everyone(self):
        bandits = living_bandits()
        self.assertEqual(len(bandits), 3)
        self.assertEqual(len({b["road_id"] for b in bandits}), 3)
        self.assertEqual(len({b["name"] for b in bandits}), 3)
        self.now += 100 * DAY  # they stay until someone beats them
        self.assertEqual(living_bandits(), bandits)

    def test_a_new_one_comes_a_day_after_one_is_beaten(self):
        first = living_bandits()
        execute("UPDATE bandits SET beaten_at = ? WHERE id = ?", (self.now, first[0]["id"]))
        self.now += DAY - 1
        self.assertEqual(living_bandits(), first[1:])
        self.now += 1
        after = living_bandits()
        self.assertEqual(after[:2], first[1:])
        self.assertEqual(len(after), 3)
        self.assertEqual(len({b["road_id"] for b in after}), 3)

    def test_traits_change_only_his_own_fight(self):
        plain = bandit_enemy("Z", "Greedy")
        self.assertEqual((plain.health, bandit_enemy("Z", "Tough").health), (60, 84))
        self.assertEqual(bandit_enemy("Z", "Fierce").damage_max, plain.damage_max + 2)
        self.assertEqual(bandit_enemy("Z", "Quick").dodge_chance, 25)
        player = self.on_tigris()
        usual, stats = flee_chance(player), compute_total_stats(player)
        tolls = {}
        for trait in TRAITS:
            put_bandit(trait=trait)
            _, met = handle_action("Hunt", self.on_tigris())
            tolls[trait] = met["travel"]["encounter"]["toll"]
            self.assertEqual(flee_chance(met), usual - 25 * (trait == "Watchful"))
            self.assertEqual(compute_total_stats(met), stats)
        self.assertEqual(tolls, {t: 20 if t == "Greedy" else 10 for t in TRAITS})

    def test_a_new_character_has_a_fair_chance(self):
        random.seed(5)
        for trait in TRAITS:
            wins = sum(
                fight(new_player(), "Desert Bandit", enemy=bandit_enemy("Z", trait)).won
                for _ in range(300))
            self.assertGreater(wins, 120, trait)
            if trait == "Tough":  # and he is worth being afraid of
                self.assertLess(wins, 220)

    def test_hunt_rules(self):
        self.assertIn("only hunt", handle_action("Hunt", new_player())[0])
        put_bandit(road="aleppo-mosul")
        self.assertIn("No named bandit", handle_action("Hunt", self.on_tigris())[0])
        put_bandit()
        _, player = self.meet(self.on_tigris(), action="RoadPay")
        self.assertEqual(player["gold"], 90)
        self.assertIn("already hunted", handle_action("Hunt", player)[0])
        player["travel"] = new_player()["travel"]
        _, player = handle_action("Travel", player, destination="mosul")
        self.assertIn("Zahir the Grey blocks", handle_action("Hunt", player)[0])

    def test_he_shows_up_by_himself_on_his_road_only(self):
        put_bandit()
        for road, expected in ((("baghdad", "mosul"), True), (("baghdad", "damascus"), False)):
            random.seed(2)
            names = set()
            for _ in range(60):
                player = self.on_tigris()
                player["travel"].update({"from": road[0], "to": road[1], "danger": 25})
                roll_encounter(player, player["travel"])
                names.add(player["travel"]["encounter"].get("name"))
            self.assertIn(None, names)
            self.assertEqual("Zahir the Grey" in names, expected)

    def test_beating_him_is_news_in_both_cities_once(self):
        put_bandit()
        message, _ = self.meet(self.on_tigris(), won=True)
        self.assertIn("You defeated Zahir the Grey.", message["text"])
        for city in ("baghdad", "mosul"):
            self.assertEqual([e["summary"] for e in recent_events(city)],
                             ["Jan beat Zahir the Grey on the Tigris road."])
        self.assertIsNone(bandit_on("baghdad-mosul"))
        self.assertEqual(effective_danger("baghdad", "mosul"), (1, -1))

    def test_a_lost_fight_leaves_him_at_large(self):
        put_bandit()
        message, _ = self.meet(self.on_tigris(), won=False)
        self.assertIn("Zahir the Grey beat you.", message["text"])
        self.assertIsNotNone(bandit_on("baghdad-mosul"))

    def test_someone_else_beat_him_while_he_blocked_your_way(self):
        put_bandit()
        _, player = handle_action("Hunt", self.on_tigris())
        self.meet(self.on_tigris(create_new_player("b", "Sara")), won=True)
        message, player = handle_action("RoadFight", player)
        self.assertIn("Someone else has beaten Zahir", message)
        self.assertIsNone(player["travel"]["encounter"])

    def test_a_watchful_bandit_is_harder_to_flee_from(self):
        for trait, outcome in (("Tough", "You escape"), ("Watchful", "You get away from")):
            put_bandit(trait=trait)
            with patch("src.encounters.random.randint", return_value=50):
                message, _ = self.meet(self.on_tigris(), action="RoadFlee")
            self.assertIn(outcome, message)

    def test_a_real_fight_uses_his_name_and_bandit_loot(self):
        random.seed(1)
        put_bandit()
        for _ in range(30):
            result = fight(new_player(), "Desert Bandit", enemy=bandit_enemy("Zahir the Grey", "Quick"))
            self.assertNotIn("the Zahir", " ".join(result.log))
        self.assertEqual(len(set(NAMES)), len(NAMES))


class StolenGoodsTests(BanditTest):
    def setUp(self):
        super().setUp()
        put_bandit()

    def loaded(self, player_id="a", name="Jan", progress=1):
        player = self.on_tigris(create_new_player(player_id, name), progress)
        player["caravan"] = {"camels": 2, "cargo": {"Silk": 10, "Dates": 5}}
        return player

    def test_he_keeps_what_he_takes_and_you_get_it_back(self):
        message, player = self.meet(self.loaded(), won=False)
        self.assertIn("Zahir the Grey keeps it until he is beaten", message["text"])
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 5, "Dates": 2})
        self.assertEqual(stolen_from("a"), [
            {"bandit": "Zahir the Grey", "road_id": "baghdad-mosul",
             "goods": {"Dates": 3, "Silk": 5}}])

        self.now += 60 * DAY
        self.on_tigris(player)
        gold = player["gold"]
        message, player = self.meet(player, won=True)
        self.assertIn("You get back 3 Dates, 5 Silk.", message["text"])
        self.assertEqual(goods_owned(player, "Silk"), 10)
        self.assertEqual(goods_owned(player, "Dates"), 5)
        self.assertEqual(player["gold"], gold)  # no finder's reward for your own
        self.assertEqual((stolen_from("a"), waiting_goods("a")), ([], {}))

    def test_a_failed_escape_counts_too(self):
        with patch("src.encounters.random.randint", return_value=100):
            message, _ = self.meet(self.loaded(), action="RoadFlee")
        self.assertIn("keeps it until he is beaten", message)
        self.assertEqual(stolen_from("a")[0]["goods"], {"Dates": 2, "Silk": 3})

    def test_ordinary_robbers_keep_nothing(self):
        player = on_the_road(self.loaded())
        with patch("src.encounters.fight", return_value=FightResult(False)):
            handle_action("RoadFight", player)
        self.assertEqual(stolen_from("a"), [])

    def test_someone_else_beats_him(self):
        self.meet(self.loaded(), won=False)  # Silk 5 * 30 + Dates 3 * 8 = 174
        _, sara = self.meet(self.on_tigris(create_new_player("b", "Sara")), won=True)
        self.assertEqual(sara["gold"], 135)
        self.assertEqual(goods_owned(sara, "Silk"), 0)
        self.assertEqual(waiting_goods("a"), {"baghdad": {"Dates": 3, "Silk": 5}})
        self.assertEqual(waiting_goods("b"), {})

    def test_the_reward_is_capped(self):
        player = self.loaded()
        player["caravan"] = {"camels": 20, "cargo": {"Silk": 200}}
        self.meet(player, won=False)
        _, sara = self.meet(self.on_tigris(create_new_player("b", "Sara")), won=True)
        self.assertEqual(sara["gold"], 200)

    def test_goods_wait_in_the_nearer_city(self):
        for progress, city in ((1, "baghdad"), (2, "mosul")):
            put_bandit()
            execute("DELETE FROM waiting_goods")
            self.meet(self.loaded(), won=False)
            self.meet(self.on_tigris(create_new_player("b", "Sara"), progress), won=True)
            self.assertEqual(list(waiting_goods("a")), [city])

    def test_what_does_not_fit_waits_too(self):
        _, player = self.meet(self.loaded(), won=False)
        player["caravan"] = {"camels": 0, "cargo": {}}
        player["trade_inventory"]["Spices"] = 6
        self.on_tigris(player)
        message, player = self.meet(player, won=True)
        self.assertEqual(goods_owned(player, "Dates") + goods_owned(player, "Silk"), 4)
        self.assertEqual(waiting_goods("a"), {"baghdad": {"Silk": 4}})
        self.assertIn("No room for 4 Silk: it waits for you in Baghdad", message["text"])

    def test_picked_up_on_arrival_and_by_button(self):
        execute("INSERT INTO waiting_goods VALUES ('mosul', 'a', 'Silk', 14)")
        player = self.on_tigris(progress=2)
        self.now += 300 * DAY
        self.assertIn("while traveling", handle_action("PickUp", player)[0])
        with quiet_road():
            message, player = handle_action("Continue Travel", player)
        self.assertIn("You pick up your goods: 10 Silk.", message)
        self.assertEqual(waiting_goods("a"), {"mosul": {"Silk": 4}})
        self.assertIn("No room", handle_action("PickUp", player)[0])
        _, player = handle_action("Sell", player, "Silk", 10)
        _, player = handle_action("PickUp", player)
        self.assertEqual(goods_owned(player, "Silk"), 4)
        self.assertEqual(waiting_goods("a"), {})
        self.assertIn("Nothing is waiting", handle_action("PickUp", player)[0])

    def test_deleting_a_character_clears_their_goods(self):
        self.meet(self.loaded(), won=False)
        execute("INSERT INTO waiting_goods VALUES ('mosul', 'a', 'Silk', 14)")
        delete_save("a")
        self.assertEqual((stolen_from("a"), waiting_goods("a")), ([], {}))


class ContractTest(BanditTest):
    def setUp(self):
        super().setUp()
        put_bandit(road="aleppo-damascus")
        self.player = new_player()

    def act(self, action, item_name=None, quantity=1):
        message, self.player = handle_action(action, self.player, item_name, quantity)
        return message

    def offer(self, kind, to_city=None):
        """Wait until the Baghdad board shows such an offer."""
        for _ in range(500):
            for offer in board(self.player["city"]):
                if offer["kind"] == kind and to_city in (None, offer["to_city"]):
                    return offer
            self.now += 3600
        self.fail(f"no {kind} offer")

    def take(self, kind, to_city=None):
        offer = self.offer(kind, to_city)
        self.assertIn("You agree", self.act("TakeContract", offer["offer_id"]))
        return offer

    def walk_to(self, city):
        with quiet_road(), patch("src.travel.roll_encounter", return_value=None):
            message, self.player = handle_action("Travel", self.player, destination=city)
            while self.player["travel"]["active"]:
                message = self.act("Continue Travel")
        return message


class ContractTests(ContractTest):
    def test_the_board_is_the_same_for_everyone_and_changes_hourly(self):
        self.now -= self.now % 3600
        before = board("mosul")
        self.now += 3599
        self.assertEqual(board("mosul"), before)
        self.now += 1
        self.assertNotEqual(board("mosul"), before)
        self.assertNotEqual(board("aleppo"), board("mosul"))

    def test_offers_make_sense(self):
        for city in MAP:
            for hour in range(200):
                offers = board(city, hour)
                self.assertEqual(len(offers), 4)
                self.assertEqual({o["kind"] for o in offers[:2]}, {"deliver", "supply"})
                for offer in offers:
                    if offer["kind"] == "deliver":
                        self.assertIn(offer["to_city"], MAP[city]["connections"])
                        self.assertIn(offer["quantity"], range(5, 11))
                    elif offer["kind"] == "supply":
                        self.assertNotIn(offer["good"], SPECIALTIES[city]["makes"])
                        self.assertIn(offer["quantity"], range(5, 16))

    def test_deliver(self):
        offer = self.take("deliver", "mosul")
        self.assertEqual(offer["reward"], 34)  # 3 days * 8 + danger 2 * 5
        self.assertEqual(pack_free_space(self.player), 10 - offer["quantity"])
        self.assertIn("You earn 1 dinar 14 dirhams", self.walk_to("mosul"))
        self.assertEqual(self.player["gold"], 134)
        self.assertEqual(get_rep("a", "mosul"), 2)
        self.assertEqual(open_contracts("a"), [])
        self.assertEqual(pack_free_space(self.player), 10)

    def test_two_players_can_take_the_same_offer(self):
        offer = self.take("deliver", "mosul")
        message, _ = handle_action(
            "TakeContract", create_new_player("b", "Sara"), offer["offer_id"])
        self.assertIn("You agree", message)

    def test_sealed_goods_cannot_be_turned_into_money(self):
        offer = self.take("deliver", "mosul")
        good = offer["good"]
        for action in ("Sell", "LoadCargo", "UnloadCargo", "InnStore"):
            self.act(action, good, 1)
        self.act("SellAll")
        self.assertEqual(self.player["gold"], 100)
        self.assertEqual(goods_owned(self.player, good), 0)

        at_inn_site(self.player)
        change_rep("a", "mosul", 85)
        self.player.update(level=8, gold=5000)
        self.act("BuildInn")
        self.act("BuildRoom", "Workshop")
        execute("UPDATE contracts SET good = 'Silk'")
        self.assertIn("only have 0", self.act("InnStore", "Silk"))
        self.assertIn("You have 0", self.act("MakeRobes"))

    def test_robbers_leave_sealed_goods_alone(self):
        self.take("deliver", "mosul")
        self.player["caravan"] = {"camels": 1, "cargo": {"Silk": 2}}
        on_the_road(self.player)
        with patch("src.encounters.fight", return_value=FightResult(False)):
            self.act("RoadFight")
        self.assertEqual(self.player["caravan"]["cargo"], {"Silk": 1})
        self.assertEqual(len(open_contracts("a")), 1)

    def test_sealed_goods_take_up_room(self):
        self.player.update(gold=5000)
        self.player["caravan"]["camels"] = 1
        quantity = self.take("deliver", "mosul")["quantity"]
        self.act("BuyMax", "Dates")
        self.assertEqual(goods_owned(self.player, "Dates"), 20 - quantity)
        self.assertIn("full", self.act("BuyMax", "Dates"))
        self.act("SellCamel")
        self.assertEqual(self.player["caravan"]["camels"], 1)
        self.act("SellAll")
        self.assertIn("You sold 1 camel", self.act("SellCamel"))
        self.assertIn("full" if quantity == 10 else "Bought", self.act("BuyMax", "Dates"))
        self.assertEqual(goods_owned(self.player, "Dates"), 10 - quantity)

    def test_deliver_needs_room_and_the_right_level(self):
        offer = self.offer("deliver", "mosul")
        self.player["trade_inventory"]["Dates"] = 8
        self.assertIn("You need room", self.act("TakeContract", offer["offer_id"]))
        self.player["trade_inventory"]["Dates"] = 0
        self.player["city"] = "damascus"
        offer = self.offer("deliver", "mosul")
        self.assertIn("needs level 3", self.act("TakeContract", offer["offer_id"]))
        self.player["level"] = 3
        self.assertIsNone(missing_to_take(self.player, offer))

    def test_at_most_three_and_each_only_once(self):
        self.player["caravan"]["camels"] = 20
        first = self.take("supply")
        self.assertIn("already taken", self.act("TakeContract", first["offer_id"]))
        while len(open_contracts("a")) < MAX_CONTRACTS:
            self.now += 3600
            self.take("supply")
        self.now += 3600
        self.assertIn("already have 3",
                      self.act("TakeContract", self.offer("supply")["offer_id"]))
        self.act("GiveUp", first["offer_id"])
        self.assertIn("no longer", self.act("TakeContract", "baghdad-1-0"))

    def test_an_offer_can_still_be_taken_just_after_the_hour(self):
        offer = self.offer("supply")
        self.now += 3600
        self.assertIn("You agree", self.act("TakeContract", offer["offer_id"]))
        late = self.offer("supply")
        self.now += 7200
        self.assertIn("no longer", self.act("TakeContract", late["offer_id"]))

    def test_supply(self):
        offer = self.take("supply")
        good, quantity = offer["good"], offer["quantity"]
        self.assertEqual(
            offer["reward"], round(CITIES["baghdad"][good]["sell"] * 1.25 * quantity))
        self.assertIn("You need", self.act("HandOver", offer["offer_id"]))
        self.player["caravan"] = {"camels": 2, "cargo": {good: quantity + 1}}
        self.act("HandOver", offer["offer_id"])
        self.assertEqual(self.player["gold"], 100 + offer["reward"])
        self.assertEqual(goods_owned(self.player, good), 1)
        self.assertEqual(get_rep("a", "baghdad"), 2)
        self.assertEqual(get_pressure("baghdad", good), 0)
        self.assertIn("no such contract", self.act("HandOver", offer["offer_id"]))

    def test_supply_is_paid_in_its_own_city(self):
        offer = self.take("supply")
        self.player["city"] = "mosul"
        self.assertIn("wanted in Baghdad", self.act("HandOver", offer["offer_id"]))

    def test_supply_never_pays_less_than_the_souq(self):
        for bonus in (0, 0.15, 0.30):
            with patch("src.utils.get_trade_bonus", return_value=bonus):
                execute("DELETE FROM contracts")
                offer = self.take("supply")
                self.player["trade_inventory"] = {offer["good"]: offer["quantity"]}
                self.player["gold"] = 0
                souq = trade_total("baghdad", offer["good"],
                                   get_market(self.player)[offer["good"]]["sell"],
                                   -offer["quantity"])
                self.act("HandOver", offer["offer_id"])
                self.assertGreaterEqual(self.player["gold"], souq)
                self.assertGreaterEqual(self.player["gold"], offer["reward"])
                self.now += 3600

    def test_no_real_money_in_supplying_goods_bought_on_the_spot(self):
        for city in MAP:
            for hour in range(100):
                for offer in board(city, hour):
                    if offer["kind"] != "supply":
                        continue
                    normal = CITIES[city][offer["good"]]["buy"]
                    for bonus in (0, 0.15, 0.30):
                        price = max(2, round(normal * (1 - bonus)))
                        cost = price * 0.9 * offer["quantity"]  # at its very lowest
                        self.assertLess(offer["reward"] - cost, 10)

    def test_running_out_costs_standing_only(self):
        self.take("deliver", "mosul")
        self.player["trade_inventory"]["Dates"] = 1
        self.now += 5 * DAY - 1
        self.act("Rest")
        self.assertEqual(get_rep("a", "baghdad"), 0)
        self.now += 1
        message = self.act("Rest")
        self.assertIn("A contract ran out", message)
        self.assertIn("standing in Baghdad falls to -2", message)
        self.assertEqual(self.player["gold"], 100)
        self.assertEqual(goods_owned(self.player, "Dates"), 1)
        self.assertEqual(pack_free_space(self.player), 9)
        self.assertNotIn("ran out", self.act("Rest"))
        self.assertEqual(get_rep("a", "baghdad"), -2)

    def test_too_late_on_arrival_does_not_pay(self):
        self.take("deliver", "mosul")
        self.now += 5 * DAY
        self.walk_to("mosul")
        self.assertEqual((self.player["gold"], get_rep("a", "mosul")), (100, 0))

    def test_giving_up_works_on_the_road(self):
        offer = self.take("deliver", "mosul")
        _, self.player = handle_action("Travel", self.player, destination="mosul")
        self.assertIn("You give up", self.act("GiveUp", offer["offer_id"]))
        self.assertEqual(self.player["gold"], 100)
        self.assertEqual(get_rep("a", "baghdad"), -2)
        self.assertIn("no such contract", self.act("GiveUp", offer["offer_id"]))

    def test_deleting_a_character_clears_their_contracts(self):
        self.take("supply")
        delete_save("a")
        self.assertEqual(open_contracts("a"), [])


class BountyTests(ContractTest):
    def setUp(self):
        super().setUp()
        put_bandit()

    def bounties(self, city):
        return [o for o in board(city) if o["kind"] == "bounty"]

    def test_both_ends_offer_the_same_bounty(self):
        (here,), (there,) = self.bounties("baghdad"), self.bounties("mosul")
        self.assertEqual(here["offer_id"], there["offer_id"])
        self.assertEqual(here["reward"], 120)  # 60 + 30 * danger 2
        self.assertEqual(self.bounties("aleppo"), [])
        self.act("TakeContract", here["offer_id"])
        self.player["city"] = "mosul"
        self.assertIn("already taken", self.act("TakeContract", here["offer_id"]))

    def test_the_board_never_grows_past_four(self):
        execute("DELETE FROM bandits")
        for road in ("aleppo-mosul", "baghdad-mosul", "damascus-mosul"):
            execute("INSERT INTO bandits (name, road_id, trait, appeared_at) "
                    "VALUES (?, ?, 'Tough', 0)", (road, road))
        self.assertEqual(len(self.bounties("mosul")), 2)
        self.assertEqual(len(board("mosul")), 4)

    def test_beating_him_pays(self):
        self.take("bounty")
        self.on_tigris(self.player)
        message, player = self.meet(self.player, won=True)
        self.assertIn("Contract done: beat Zahir the Grey on the Tigris road.", message["text"])
        self.assertEqual(player["gold"], 220)
        # +2 for the contract and +1 for any road fight, at both ends
        self.assertEqual([get_rep("a", c) for c in ("baghdad", "mosul")], [3, 3])
        self.assertEqual(len(recent_events("baghdad")), 1)
        self.assertEqual(open_contracts("a"), [])

    def test_no_contract_no_bounty(self):
        _, player = self.meet(self.on_tigris(), won=True)
        self.assertEqual(player["gold"], 100)

    def test_someone_else_beating_him_costs_nothing(self):
        self.take("bounty")
        self.meet(self.on_tigris(create_new_player("b", "Sara")), won=True)
        self.now += 30 * DAY  # even when the player only comes back much later
        message = self.act("Rest")
        self.assertIn("Someone else has beaten Zahir the Grey", message)
        self.assertEqual((get_rep("a", "baghdad"), open_contracts("a")), (0, []))

    def test_a_bounty_runs_out_after_a_week(self):
        self.take("bounty")
        self.now += 7 * DAY
        self.assertIn("A contract ran out", self.act("Rest"))
        self.assertEqual(get_rep("a", "baghdad"), -2)

    def test_a_bounty_on_a_closed_road_needs_the_level(self):
        put_bandit(road="damascus-mosul")
        self.player["city"] = "damascus"
        (offer,) = self.bounties("damascus")
        self.assertIn("needs level 3", self.act("TakeContract", offer["offer_id"]))


class ActivityTests(ContractTest):
    def setUp(self):
        super().setUp()
        self.player["gold"] = 500

    def all_rumours(self):
        return [line for lines in rumours(self.player).values() for line in lines]

    def test_each_works_once_per_visit_and_again_after_a_journey(self):
        for city in ("mosul", "baghdad"):
            for action, extra in (
                ("Listen", None), ("GiveAlms", None), ("Hammam", None),
                ("ReadLetters", "mosul"),
            ):
                if action == "ReadLetters" and self.player["city"] != "baghdad":
                    continue
                self.player["current_health"] = 30
                self.assertNotIn("have", self.act(action, extra))
                before = normalize_player(self.player)
                self.assertRegex(self.act(action, extra), "already|have heard")
                self.assertEqual(self.player, before)
            self.walk_to(city)

    def test_one_rumour_per_visit_free_or_paid(self):
        self.act("Listen")
        heard, gold = self.player["visit"]["rumour"], self.player["gold"]
        self.assertIn("have heard", self.act("BuyRound"))
        self.assertEqual((self.player["visit"]["rumour"], self.player["gold"]), (heard, gold))

    def test_listening_is_free_and_tells_something_true(self):
        told = set()
        for _ in range(60):
            self.player["visit"]["rumour"] = None
            self.act("Listen")
            told.add(self.player["visit"]["rumour"])
        self.assertLessEqual(told, set(self.all_rumours()))
        self.assertGreater(len(told), 5)
        self.assertEqual(self.player["gold"], 500)

    def test_rumours_follow_the_game(self):
        def told(text):
            return any(text in line for line in self.all_rumours())

        self.assertEqual(set(rumours(self.player)), {"work", "wanted"})
        move_price("mosul", "Silk", 32)
        self.assertTrue(told("Silk sells 8% above normal in Mosul."))
        change_danger_offset("baghdad-mosul", 1)
        self.assertTrue(told("The road between Baghdad and Mosul is more dangerous than usual."))
        bandit = living_bandits()[0]
        bandit_takes(bandit["id"], "b", {"Silk": 3, "Dates": 4})
        self.assertTrue(told(f"{bandit['name']} is hiding 7 stolen goods"))
        record_event("fight", "Sara defeated an Ayyar in Mosul.", player_id="b", city_id="mosul")
        self.assertTrue(told("News from Mosul: Sara defeated an Ayyar in Mosul."))
        record_event("fight", "Jan defeated an Ayyar in Aleppo.", player_id="a", city_id="aleppo")
        self.assertFalse(told("Jan defeated"))  # you know that yourself
        self.now += 3 * DAY
        self.assertFalse(told("above normal"))
        self.assertFalse(told("more dangerous"))

    def test_rumoured_work_and_prices_are_what_you_find_there(self):
        for city in ("damascus", "aleppo", "mosul"):
            there = {**self.player, "city": city}
            for offer in board(city):
                line = f"for {format_money(offer['reward'])}."
                self.assertTrue(any(
                    f"notice board in {MAP[city]['name']}" in r and r.endswith(line)
                    for r in self.all_rumours()))
            for good in SPECIALTIES[city]["wants"]:
                price = format_money(get_market(there)[good]["sell"])
                self.assertIn(
                    f"The souq in {MAP[city]['name']} pays you {price} for {good} today.",
                    self.all_rumours())

    def test_the_best_trade_really_brings_that_profit(self):
        for city in MAP:
            self.player = new_player()
            self.player.update(gold=2000, city=city, level=3)
            self.act("BuyRound")
            self.assertEqual(self.player["gold"], 1990)
            rumour = self.player["visit"]["rumour"]
            profit, good, there = best_trade(self.player)
            self.assertIn(f"10 {good} to {MAP[there]['name']}", rumour)
            self.act("Buy", good, 10)
            self.player["city"] = there
            message = self.act("Sell", good, 10)
            self.assertEqual(self.player["gold"], 1990 + profit)
            self.assertIn(f"Profit: {format_money(profit)}.", message)
            self.assertIn(f"{format_money(profit)} profit", rumour)
            self.now += 5 * DAY

    def test_the_best_trade_only_uses_open_roads_and_admits_when_there_is_none(self):
        self.player["city"] = "damascus"
        self.assertNotEqual(best_trade(self.player)[2], "mosul")  # needs level 3
        with patch("src.activities.best_trade", return_value=(0, "Silk", "aleppo")):
            self.act("BuyRound")
        self.assertIn("Nothing from this souq", self.player["visit"]["rumour"])

    def test_alms(self):
        message = self.act("GiveAlms")
        self.assertIn("rises to 1", message)
        self.assertEqual(self.player["gold"], 490)
        self.assertEqual(get_rep("a", "baghdad"), 1)
        self.assertEqual(recent_events("baghdad")[0]["summary"], "Jan gave alms in Baghdad.")

    def test_hammam_heals_a_little_and_costs_less_than_the_hakim(self):
        self.assertIn("already at full health", self.act("Hammam"))
        self.assertFalse(self.player["visit"]["hammam"])
        self.player["current_health"] = 50
        self.assertGreater(healer_cost(self.player), 5)
        self.act("Hammam")
        self.assertEqual((self.player["current_health"], self.player["gold"]), (70, 495))
        self.player["visit"]["hammam"] = False
        self.player["current_health"] = 95
        self.act("Hammam")
        self.assertEqual(self.player["current_health"], 100)

    def test_library_letters_give_the_real_prices(self):
        move_price("aleppo", "Silk", -40)
        self.act("ReadLetters", "aleppo")
        market = get_market({**self.player, "city": "aleppo"})
        for good in GOODS:
            self.assertIn(f"{good} {format_money(market[good]['sell'])}",
                          self.player["visit"]["library"])

    def test_library_mistakes_do_not_use_up_the_visit(self):
        for city in ("baghdad", "cairo", None):
            self.assertIn("other three cities", self.act("ReadLetters", city))
        self.player["city"] = "mosul"
        self.assertIn("Only Baghdad", self.act("ReadLetters", "aleppo"))
        self.assertIsNone(self.player["visit"]["library"])

    def test_without_money_nothing_is_used_up(self):
        self.player.update(gold=4, current_health=50)
        for action in ("BuyRound", "GiveAlms", "Hammam"):
            before = normalize_player(self.player)
            self.act(action)
            self.assertEqual(self.player, before)

    def test_not_while_traveling(self):
        self.player = on_the_road(self.player)
        self.player["travel"]["encounter"] = None
        for action in ("Listen", "BuyRound", "GiveAlms", "Hammam", "ReadLetters"):
            self.assertIn("while traveling", self.act(action, "mosul"))


class CityActivityTests(ContractTest):
    """What only Damascus, Aleppo and Mosul offer."""

    def setUp(self):
        super().setUp()
        self.player.update(gold=500, level=3)

    def go(self, city):
        self.player["city"] = city

    def dice(self, roll):
        return patch("src.activities._dice.randint", return_value=roll)

    def test_only_in_their_own_city_and_never_while_traveling(self):
        homes = {"Sharpen": "damascus", "Haggle": "aleppo", "WarehouseStore": "aleppo",
                 "WarehouseTake": "aleppo", "BridgeToll": "mosul", "AskBandit": "mosul",
                 "HireGuide": "mosul"}
        for action, home in homes.items():
            for city in set(MAP) - {home}:
                self.go(city)
                before = normalize_player(self.player)
                self.assertIn(MAP[home]["name"], self.act(action, "Silk"))
                self.assertEqual(self.player, before)
            traveler = on_the_road(new_player())
            traveler["travel"]["encounter"] = None
            self.assertIn("while traveling", handle_action(action, traveler, "Silk")[0])

    # Damascus

    def test_a_sharp_weapon_lasts_three_fights(self):
        self.go("damascus")
        self.assertIn("Equip a weapon first", self.act("Sharpen"))
        self.player = give_and_equip(self.player, "iron_scimitar")
        dull = compute_total_stats(self.player)
        self.assertIn("next 3 fights", self.act("Sharpen"))
        self.assertEqual(self.player["gold"], 480)
        self.assertIn("already been", self.act("Sharpen"))
        for _ in range(3):
            sharp = compute_total_stats(self.player)
            self.assertEqual(sharp["damage_min"], dull["damage_min"] + 2)
            self.assertEqual(sharp["damage_max"], dull["damage_max"] + 2)
            self.player["current_health"] = 100
            self.act("Fight", "Ayyar")
        self.assertEqual(compute_total_stats(self.player), dull)

    def test_sharpness_counts_in_the_fight_itself_and_on_the_road(self):
        player = give_and_equip(self.player, "iron_scimitar")
        weapon = player["owned_items"][player["equipment"]["weapon"]]
        best = {}
        for sharp in (0, 1):
            weapon["sharp"] = sharp
            with patch("src.combat.random.randint", side_effect=lambda low, high: high if high < 50 else 50):
                result = fight(on_the_road(normalize_player(player)), "Desert Bandit")
            best[sharp] = result.best_hit
        self.assertEqual(best[1], best[0] + 2)

    def test_sharpening_belongs_to_the_weapon_and_does_not_stack(self):
        self.go("damascus")
        self.player = give_and_equip(self.player, "iron_scimitar")
        first = self.player["equipment"]["weapon"]
        self.act("Sharpen")
        self.player["visit"]["sharpened"] = False
        self.assertIn("as sharp as it gets", self.act("Sharpen"))
        self.player["owned_items"][first]["sharp"] = 1
        self.act("Sharpen")
        self.assertEqual(self.player["owned_items"][first]["sharp"], 3)
        self.player = give_and_equip(self.player, "rusty_dagger")
        with patch("src.combat.random.randint", return_value=50):
            self.act("Fight", "Ayyar")
        self.assertEqual(self.player["owned_items"][first]["sharp"], 3)

    # Aleppo

    def test_haggling_raises_one_selling_price_for_this_visit(self):
        self.go("aleppo")
        before = get_market(self.player)
        with self.dice(60):
            self.assertIn("10% more", self.act("Haggle", "Incense"))
        after = get_market(self.player)
        self.assertEqual(after["Incense"]["sell"], round(before["Incense"]["sell"] * 1.1))
        for good in GOODS:
            self.assertEqual(after[good]["buy"], before[good]["buy"])
            if good != "Incense":
                self.assertEqual(after[good], before[good])
        self.assertEqual(get_market({**self.player, "city": "mosul"}),
                         get_market({**new_player(), "city": "mosul"}))
        self.assertIn("already haggled", self.act("Haggle", "Silk"))
        self.walk_to("mosul")
        self.assertIsNone(self.player["visit"]["haggle"])

    def test_haggling_can_fail_and_costs_only_the_try(self):
        self.go("aleppo")
        before = get_market(self.player)
        self.assertIn("Choose a good", self.act("Haggle", "Robes"))
        with self.dice(61):
            self.assertIn("only laugh", self.act("Haggle", "Incense"))
        self.assertEqual(get_market(self.player), before)
        self.assertEqual(self.player["gold"], 500)

    def test_haggling_never_makes_reselling_here_pay(self):
        for step in range(0, 101, 20):
            for good in GOODS:
                self.player = new_player()
                self.player.update(city="aleppo", gold=5000, trade_xp=step * 20)
                self.player["caravan"]["camels"] = 2
                normal = get_market(self.player)[good]["sell"]
                self.player["visit"]["haggle"] = {"good": good, "won": True}
                self.assertGreaterEqual(get_market(self.player)[good]["sell"], normal)
                self.act("Buy", good, 20)
                self.act("Sell", good, 20)
                self.assertLess(self.player["gold"], 5000)
                self.now += 30 * DAY

    def test_warehouse(self):
        self.go("aleppo")
        self.player["trade_inventory"]["Silk"] = 9
        self.assertIn("for 10 dirhams", self.act("WarehouseStore", "Silk", 4))
        self.act("WarehouseStore", "Silk", 3)  # the fee is once per visit
        self.assertEqual(self.player["gold"], 490)
        self.assertEqual(warehouse_goods("a"), {"Silk": 7})
        self.assertEqual(warehouse_goods("b"), {})
        self.assertEqual(goods_owned(self.player, "Silk"), 2)
        self.assertIn("only have 2 Silk", self.act("WarehouseStore", "Silk", 3))
        self.now += 400 * DAY
        self.assertIn("only have 7 Silk", self.act("WarehouseTake", "Silk", 8))
        self.act("WarehouseTake", "Silk", 7)
        self.assertEqual((goods_owned(self.player, "Silk"), warehouse_goods("a")), (9, {}))
        self.assertEqual(self.player["gold"], 490)

    def test_warehouse_limits(self):
        self.go("aleppo")
        self.player["caravan"] = {"camels": 3, "cargo": {"Dates": 25}}
        self.assertIn("room for 20 more", self.act("WarehouseStore", "Dates", 21))
        self.player["gold"] = 9
        self.assertIn("costs 10 dirhams", self.act("WarehouseStore", "Dates", 20))
        self.player["gold"] = 10
        self.act("WarehouseStore", "Dates", 20)
        self.player["trade_inventory"]["Spices"] = 10
        self.player["caravan"]["cargo"] = {"Dates": 30}
        self.assertIn("room for 0 more", self.act("WarehouseTake", "Dates", 1))
        delete_save("a")
        self.assertEqual(warehouse_goods("a"), {})

    # Mosul

    def test_the_tavern_tells_the_truth_about_a_bandit(self):
        self.go("mosul")
        for trait in TRAITS:
            put_bandit(road="baghdad-mosul", trait=trait)
            bandit = living_bandits()[0]
            self.player["visit"]["tavern"] = None
            self.act("AskBandit", str(bandit["id"]))
            told = self.player["visit"]["tavern"]
            enemy = bandit_enemy(bandit["name"], trait)
            for text in ("between Baghdad and Mosul", trait, f"take {enemy.max_health} damage",
                         f"{enemy.damage_min} to {enemy.damage_max}", "no stolen goods"):
                self.assertIn(text, told)
        self.assertIn("already asked", self.act("AskBandit", str(bandit["id"])))
        bandit_takes(bandit["id"], "b", {"Silk": 6})
        self.player["visit"]["tavern"] = None
        self.assertIn("Nobody here knows", self.act("AskBandit", "999"))
        self.act("AskBandit", str(bandit["id"]))
        self.assertIn("hiding 6 stolen goods", self.player["visit"]["tavern"])

    def test_a_guide_makes_only_the_next_journey_safer(self):
        self.go("mosul")
        before = effective_danger("mosul", "aleppo")
        self.assertIn("instead of 3", self.act("HireGuide", "aleppo"))
        self.assertEqual(self.player["gold"], 485)
        self.assertIn("already hired", self.act("HireGuide", "baghdad"))
        self.assertEqual(effective_danger("mosul", "aleppo"), before)  # others see no change
        _, elsewhere = handle_action("Travel", normalize_player(self.player), destination="baghdad")
        self.assertEqual(elsewhere["travel"]["danger"], 2)
        _, guided = handle_action("Travel", normalize_player(self.player), destination="aleppo")
        self.assertEqual(guided["travel"]["danger"], 2)
        self.walk_to("aleppo")
        self.assertIsNone(self.player["visit"]["guide"])

    def test_no_guide_where_none_is_needed_or_the_road_is_closed(self):
        self.go("mosul")
        change_danger_offset("baghdad-mosul", -1)
        self.assertIn("as safe as it gets", self.act("HireGuide", "baghdad"))
        self.player["level"] = 1
        self.assertIn("No guide knows", self.act("HireGuide", "damascus"))
        self.player["gold"] = 14
        self.assertIn("costs 15", self.act("HireGuide", "aleppo"))
        self.assertIsNone(self.player["visit"]["guide"])

    def test_bridge_toll(self):
        for roll, gold in ((60, 510), (61, 500)):
            self.player = new_player()
            self.player.update(gold=500, city="mosul")
            with self.dice(roll):
                self.act("BridgeToll")
                self.assertIn("already haggled", self.act("BridgeToll"))
            self.assertEqual(self.player["gold"], gold)


class LevelTests(GameTest):
    def test_levels_unlock_camels_escorts_and_desert_track(self):
        player = new_player()
        player.update(gold=1000, city="damascus")
        _, player = handle_action("BuyCamel", player, quantity=3)
        self.assertEqual(player["caravan"]["camels"], 0)
        for action, destination in (("Travel With Escort", "baghdad"), ("Travel", "mosul")):
            _, player = handle_action(action, player, destination=destination)
            self.assertFalse(player["travel"]["active"])

        add_xp(player, 150)
        self.assertEqual((player["level"], player["xp"]), (3, 0))
        _, player = handle_action("BuyCamel", player, quantity=6)
        _, player = handle_action("Travel With Escort", player, destination="mosul")
        self.assertEqual(player["caravan"]["camels"], 6)
        self.assertTrue(player["travel"]["escort"])


class WebTest(unittest.TestCase):
    """Flask's test client, playing a new character in its own database."""

    def setUp(self):
        import app as web

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.web = web
        self.database = os.path.join(folder.name, "game.db")
        patcher = patch.dict(web.app.config, DATABASE=self.database)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = web.app.test_client()
        self.save_id = self.new_character("Traveler")

    def new_character(self, name):
        self.client.post("/start/new", data={"name": name})
        with self.client.session_transaction() as session:
            return session["save_id"]

    def change(self, update):
        """Edit the saved player, or the world, directly in the database."""
        with transaction(self.database):
            player, _ = load_player(self.save_id)
            update(player)
            write_save(self.save_id, player)

    def page(self, path="/"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)


PERSON = """
[[person]]
name = "Zaynab"
city = "baghdad"
place = "library"
personality = "Test."
likes = "Dates"
"""
ANY_LINE = '[[person.line]]\nwhen = "any"\nsay = "Hello {name}."\n'


class PeopleTest(BanditTest):
    def setUp(self):
        super().setUp()
        put_bandit(road="aleppo-damascus")
        self.player = new_player()

    def file(self, text):
        """Use this text as people.toml."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "people.toml")
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        patcher = patch("src.people.PEOPLE_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)
        return path

    def lines(self, *lines):
        self.file(PERSON + ANY_LINE + "".join(
            f'[[person.line]]\nwhen = "{when}"\nsay = "{say}"\n' for when, say in lines))

    def said(self, times=40):
        """Everything Zaynab says when asked many times."""
        said = set()
        for _ in range(times):
            message, self.player = handle_action("Talk", self.player, "Zaynab")
            said.add(message["text"])
        return said


class PeopleFileTests(PeopleTest):
    def test_the_shipped_file(self):
        people, problems = load_people()
        self.assertEqual(problems, [])
        for city in MAP:
            self.assertEqual(len([p for p in people if p["city"] == city]), 2)
        for person in people:
            self.assertGreaterEqual(len(person["lines"]), 8)
            whens = {line["when"] for line in person["lines"]}
            self.assertLessEqual({"any", "first meeting", "gift now", "after gift"}, whens)
            for line in person["lines"]:
                self.assertLessEqual(len(line["say"]), 110, line["say"])
        used = {line["when"] for p in people for line in p["lines"]}
        self.assertEqual(used, set(CONDITIONS))

    def test_every_shipped_line_can_be_filled_in(self):
        for person in load_people()[0]:
            for line in person["lines"]:
                words = dict.fromkeys(CONDITIONS[line["when"]] | {"name", "city"}, "X")
                self.assertNotIn("{", line["say"].format(**words))

    def test_the_file_explains_every_condition_and_word(self):
        with open("people.toml", encoding="utf-8") as file:
            help_text = "".join(line for line in file if line.startswith("#"))
        for when, words in CONDITIONS.items():
            self.assertIn(f"#   {when} ", help_text)
            for word in words:
                self.assertIn("{" + word + "}", help_text)

    def test_mistakes_are_explained_and_the_rest_still_works(self):
        good = PERSON + ANY_LINE
        for text, problem in (
            ('[[person]\n', "cannot be read"),
            (good.replace('"baghdad"', '"Cairo"'), "no city called Cairo"),
            (good.replace('"library"', '"khan"'), "Baghdad has no place called khan"),
            (good.replace('"Dates"', '"Gold"'), "Gold is not one of the goods"),
            (good.replace('personality = "Test."', ""), "Zaynab needs a personality"),
            (PERSON, 'needs at least one line with when = "any"'),
            (good + good, "two people called Zaynab"),
            ('person = "x"', "Write [[person]]"),
        ):
            self.file(text)
            _, problems = load_people()
            self.assertIn(problem, " ".join(problems))
        for line, problem in (
            ('when = "full moon"\nsay = "x"', "full moon"),
            ('when = "any"\nsay = "{good}"', "{good} cannot be used"),
            ('when = "any"\nsay = "{name.__class__}"', "cannot be used"),
            ('when = "any"\nsay = "{name!r}"', "cannot be used"),
            ('when = "any"\nsay = "{name"', "braces do not match"),
            ('when = "any"', "needs say"),
        ):
            self.file(good + "[[person.line]]\n" + line)
            people, problems = load_people()
            self.assertIn(problem, " ".join(problems))
            self.assertEqual(len(people[0]["lines"]), 1)

    def test_changes_are_picked_up_without_a_restart(self):
        path = self.file(PERSON + ANY_LINE)
        self.assertEqual(self.said(3), {"Hello Jan."})
        with open(path, "w", encoding="utf-8") as file:
            file.write(PERSON + ANY_LINE.replace("Hello", "Good evening"))
        os.utime(path, ns=(1, 1))
        self.assertEqual(self.said(3), {"Good evening Jan."})


class TalkTests(PeopleTest):
    def test_first_meeting_only_once(self):
        self.lines(("first meeting", "Who are you?"))
        self.assertEqual(self.said(1), {"Who are you?"})
        self.assertEqual(self.said(), {"Hello Jan."})
        other, _ = handle_action("Talk", create_new_player("b", "Sara"), "Zaynab")
        self.assertEqual(other["text"], "Who are you?")

    def test_standing(self):
        self.lines(*((tier, tier) for tier in set(TIERS.values())))
        for value, tier in ((0, "stranger"), (15, "known"), (40, "respected"),
                            (75, "honoured"), (-20, "distrusted"), (-60, "distrusted")):
            execute("DELETE FROM reputation")
            execute("INSERT INTO reputation (player_id, city_id, value) "
                    "VALUES ('a', 'baghdad', ?)", (value,))
            self.assertEqual(self.said(), {"Hello Jan.", tier})

    def test_last_trade(self):
        self.lines(("you bought", "Bought {quantity} {good} in {trade_city}"),
                   ("you sold", "Sold {quantity} {good} in {trade_city}"))
        self.assertEqual(self.said(), {"Hello Jan."})
        _, self.player = handle_action("Buy", self.player, "Dates", 4)
        self.assertIn("Bought 4 Dates in Baghdad", self.said())
        _, self.player = handle_action("Sell", self.player, "Dates", 3)
        self.assertEqual(self.said(), {"Hello Jan.", "Sold 3 Dates in Baghdad"})

    def test_last_fight(self):
        self.lines(("you won", "Beat {enemy}"), ("you lost", "Lost to {enemy}"))
        for won, text in ((True, "Beat a Mercenary"), (False, "Lost to a Mercenary")):
            with patch("src.actions.fight", return_value=FightResult(won, enemy="Mercenary")):
                handle_action("Fight", self.player, "Mercenary")
            self.assertEqual(self.said(), {"Hello Jan.", text})
        put_bandit()
        self.meet(self.on_tigris(), won=True)
        self.assertIn("Beat Zahir the Grey", self.said())

    def test_prices_are_real(self):
        self.lines(("price high", "{good} +{percent} {price_city}"),
                   ("price low", "{good} -{percent} {price_city}"))
        self.assertEqual(self.said(), {"Hello Jan."})
        move_price("mosul", "Silk", 32)
        move_price("aleppo", "Dates", -40)
        self.assertEqual(self.said(), {"Hello Jan.", "Silk +8 Mosul", "Dates -10 Aleppo"})
        self.now += 2 * DAY
        self.assertEqual(self.said(), {"Hello Jan."})

    def test_trade_tips_make_money(self):
        for city in MAP:
            player = new_player()
            player["city"] = city
            tip = what_is_true(player)["trade tip"]
            there = next(c for c in MAP if MAP[c]["name"] == tip["price_city"])
            self.assertIn(there, MAP[city]["connections"])
            self.assertGreater(CITIES[there][tip["good"]]["sell"],
                               CITIES[city][tip["good"]]["buy"])

    def test_roads_and_bandits_are_real(self):
        self.lines(("road dangerous", "{road} {danger} bad"), ("road quiet", "{road} {danger} good"),
                   ("bandit nearby", "{bandit} towards {road_city}"))
        self.assertEqual(self.said(), {"Hello Jan."})
        change_danger_offset("baghdad-mosul", 1)
        put_bandit(road="baghdad-damascus")
        self.assertEqual(self.said(), {
            "Hello Jan.", "Tigris road 3 bad", "Zahir the Grey towards Damascus"})
        change_danger_offset("baghdad-mosul", -2)
        self.assertIn("Tigris road 1 good", self.said())

    def test_no_line_twice_in_a_row(self):
        self.lines(("any", "Two"), ("any", "Three"))
        last = None
        for _ in range(50):
            message, self.player = handle_action("Talk", self.player, "Zaynab")
            self.assertNotEqual(message["text"], last)
            last = message["text"]

    def test_gifts_are_remembered_and_give_nothing_back(self):
        self.lines(("gift now", "Thanks for {good}"), ("after gift", "{gifts} gifts"))
        self.assertIn("no Dates", handle_action("Gift", self.player, "Zaynab")[0])
        self.player["trade_inventory"]["Dates"] = 3
        for _ in range(2):
            message, self.player = handle_action("Gift", self.player, "Zaynab")
            self.assertEqual(message["text"], "Thanks for Dates")
        self.assertEqual(goods_owned(self.player, "Dates"), 1)
        self.assertEqual((self.player["gold"], self.player["xp"]), (100, 0))
        self.assertEqual([get_rep("a", city) for city in MAP], [0] * 4)
        self.assertEqual(get_pressure("baghdad", "Dates"), 0)
        self.assertEqual(self.said(), {"Hello Jan.", "2 gifts"})

    def test_talking_changes_nothing_else(self):
        before = normalize_player(self.player)
        for person in load_people()[0]:
            self.player["city"] = person["city"]
            for _ in range(10):
                message, self.player = handle_action("Talk", self.player, person["name"])
                self.assertEqual(message["speaker"], person["name"])
        self.player["city"] = before["city"]
        self.assertEqual(self.player, before)
        self.assertEqual(execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def test_only_with_people_who_are_here(self):
        for name in ("Salma the Dyer", "Nobody", None):
            self.assertIn("Nobody by that name", handle_action("Talk", self.player, name)[0])
            self.assertIn("Nobody by that name", handle_action("Gift", self.player, name)[0])
        self.assertIn("while traveling", handle_action("Talk", self.on_tigris(), "Yusuf Half-Cup")[0])

    def test_deleting_a_character_makes_them_a_stranger(self):
        self.lines(("first meeting", "Who are you?"))
        self.said()
        delete_save("a")
        self.assertEqual(talk(self.player, "Zaynab")["text"], "Who are you?")


def scene_text(title, extra="", kind="quiet", text="Calm."):
    return (f'[[scene]]\ntitle = "{title}"\nkind = "{kind}"\ntext = "{text}"\n'
            f'journal = "slept"\n{extra}\n')


CHOICE = '[[scene.choice]]\nsay = "Yes"\nresult = "Done."\njournal = "said yes"\n'


class CampTest(BanditTest):
    def setUp(self):
        super().setUp()
        put_bandit(road="aleppo-damascus")
        self.player = new_player()
        self.player.update(level=3, gold=500)

    def file(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "campfire.toml")
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        patcher = patch("src.campfire.SCENES_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def act(self, action, item_name=None, destination=None):
        message, self.player = handle_action(
            action, self.player, item_name, destination=destination)
        return message

    def step(self, days=1):
        with quiet_road(), patch("src.travel.roll_encounter", return_value=None):
            for _ in range(days):
                self.act("Continue Travel")

    def on_day(self, day, start="mosul", end="aleppo"):
        self.player["city"] = start
        self.player["travel"] = normalize_player({})["travel"]
        self.act("Travel", destination=end)
        self.step(day)

    def camp(self):
        """Stop on a fresh journey and return tonight's scene."""
        self.on_day(1)
        self.assertEqual(self.act("MakeCamp"), "")
        return self.player["travel"]["camp"]


class CampfireFileTests(CampTest):
    def test_the_shipped_scenes(self):
        scenes, problems = load_scenes()
        self.assertEqual(problems, [])
        self.assertEqual(len(scenes), 17)
        self.assertEqual({s["kind"] for s in scenes}, set(KIND_WEIGHTS))
        for scene in scenes:
            self.assertEqual(len(scene.get("choice", [])) in (2, 3), scene["kind"] == "stranger")
            for text in [scene["text"], scene.get("otherwise", "")]:
                self.assertLessEqual(len(text), 260)

    def test_every_scene_plays_with_and_without_its_condition(self):
        everything = {when: dict.fromkeys(words, "X") for when, words in CAMP_CONDITIONS.items()}
        for facts in (everything, {"any": {}}):
            self.player["campfires_seen"] = []
            for _ in range(17):
                with patch("src.campfire._facts", return_value=facts):
                    camp = self.camp()
                for text in [camp["text"], camp["journal"]] + [
                    c[k] for c in camp["choices"] for k in ("say", "result", "journal")
                ]:
                    self.assertNotIn("{", text)

    def test_the_file_explains_every_condition_and_word(self):
        with open("campfire.toml", encoding="utf-8") as file:
            help_text = "".join(line for line in file if line.startswith("#"))
        for when, words in CAMP_CONDITIONS.items():
            self.assertIn(f"#   {when} ", help_text)
            for word in words | {"name", "road", "from", "to", "danger"}:
                self.assertIn("{" + word + "}", help_text)

    def test_mistakes_are_explained_and_the_rest_still_works(self):
        for extra, problem in (
            ('when = "full moon"', "full moon"),
            ('when = "you won"', "otherwise"),
            ('when = "you won"\notherwise = "{enemy}"', "{enemy} cannot be used"),
            ('effect = "gold"', "effect must be one of"),
            ('effect = "item"\nitem = "Magic Sword"', "no item called Magic Sword"),
            (CHOICE, "2 or 3 choices"),
            (CHOICE * 4, "2 or 3 choices"),
            ('effect = "rumour"\n' + CHOICE * 2, "under a choice"),
            (CHOICE + '[[scene.choice]]\nsay = "No"', "needs a result"),
        ):
            self.file(scene_text("Good") + scene_text("Bad", extra))
            scenes, problems = load_scenes()
            self.assertEqual([s["title"] for s in scenes], ["Good"])
            self.assertIn(problem, " ".join(problems))
            self.assertTrue(problems[0].startswith("Bad: "))
        self.file(scene_text("A") + scene_text("A") + scene_text("B", kind="funny"))
        self.assertEqual(len(load_scenes()[0]), 1)
        self.assertEqual(len(load_scenes()[1]), 2)

    def test_a_broken_file_costs_nothing(self):
        self.file("[[scene]")
        self.on_day(1)
        self.assertIn("no scenes", self.act("MakeCamp"))
        self.assertFalse(self.player["travel"]["camped"])


class CampfireTests(CampTest):
    def test_where_a_camp_is_possible(self):
        for start, end in (("mosul", "aleppo"), ("baghdad", "damascus"), ("baghdad", "mosul")):
            distance = MAP[start]["connections"][end]["distance"]
            for day in range(distance):
                self.on_day(day, start, end)
                expected = distance >= 4 and day > 0 and not at_halfway(self.player)
                self.assertEqual(can_camp(self.player), expected, (start, end, day))
        self.assertIn("halfway", self.halfway_refusal())
        self.assertIn("only make camp on the road", handle_action("MakeCamp", new_player())[0])

    def halfway_refusal(self):
        self.on_day(2)
        return self.act("MakeCamp")

    def test_only_once_per_journey(self):
        self.camp()
        self.step()
        self.assertIsNone(self.player["travel"]["camp"])
        self.step()
        self.assertIn("already camped", self.act("MakeCamp"))
        self.step()
        self.assertFalse(self.player["travel"]["camped"])
        self.on_day(1, "aleppo", "mosul")
        self.assertTrue(can_camp(self.player))

    def test_not_while_someone_blocks_the_road(self):
        self.on_day(1)
        self.player["travel"]["encounter"] = {"enemy": "Ayyar", "toll": 5}
        self.assertFalse(can_camp(self.player))
        self.assertIn("blocking", self.act("MakeCamp"))

    def test_stopping_takes_no_time_and_skipping_costs_nothing(self):
        self.on_day(1)
        before = normalize_player(self.player)
        self.file(scene_text("Calm"))
        self.act("MakeCamp")
        after = normalize_player(self.player)
        self.assertEqual(after["travel"]["progress"], 1)
        for key in set(before) - {"travel", "campfires_seen"}:
            self.assertEqual(after[key], before[key])
        self.assertEqual(self.player["travel"]["camp"]["result"], "")

    def test_no_scene_comes_back_before_all_others_were_seen(self):
        titles = {scene["title"] for scene in load_scenes()[0]}
        last = None
        for _ in range(4):
            nights = [self.camp()["title"] for _ in titles]
            self.assertEqual(set(nights), titles)
            self.assertNotEqual(nights[0], last)
            last = nights[-1]

    def test_new_scenes_come_before_old_ones(self):
        self.file(scene_text("Old"))
        self.assertEqual([self.camp()["title"] for _ in range(2)], ["Old", "Old"])
        self.file(scene_text("Old") + scene_text("New"))
        self.assertEqual(self.camp()["title"], "New")

    def test_scenes_use_the_real_game(self):
        def night(when, text):
            self.file(scene_text("S", f'when = "{when}"\notherwise = "No."', text=text))
            return self.camp()["text"]

        self.assertEqual(night("bandit on this road", "{bandit}"), "No.")
        put_bandit(road="aleppo-mosul", trait="Quick")
        self.assertEqual(night("bandit on this road", "{bandit} {trait}"), "Zahir the Grey Quick")
        self.assertEqual(night("price high", "{good}"), "No.")
        move_price("mosul", "Silk", 32)
        self.assertEqual(night("price high", "{good} {percent} {price_city}"), "Silk 8 Mosul")
        self.assertEqual(night("road dangerous", "{danger}"), "No.")
        change_danger_offset("aleppo-mosul", 1)
        self.assertEqual(night("road dangerous", "{danger} {road}"), "4 Syrian road")
        self.assertEqual(night("carrying goods", "{good}"), "No.")
        self.player["caravan"] = {"camels": 1, "cargo": {"Silk": 2, "Dates": 5}}
        self.assertEqual(night("carrying goods", "{quantity} {good}"), "5 Dates")

    def choice_scene(self, effect):
        self.file(scene_text("S", CHOICE + effect + "\n" + CHOICE.replace("Yes", "No"),
                             kind="stranger"))
        return self.camp()

    def test_choices_and_their_small_effects(self):
        self.choice_scene('effect = "standing"')
        self.assertIn("Choose one", self.act("CampChoice", "7"))
        self.act("CampChoice", "0")
        self.assertEqual((get_rep("a", "aleppo"), get_rep("a", "mosul")), (1, 0))
        self.assertIn("nothing to decide", self.act("CampChoice", "0"))

        self.choice_scene('effect = "item"\nitem = "Copper Ring"')
        self.act("CampChoice", "0")
        self.assertEqual([i["template_id"] for i in self.player["owned_items"].values()],
                         ["copper_ring"])

        self.choice_scene('effect = "rumour"')
        true = [line for lines in rumours(self.player).values() for line in lines]
        self.act("CampChoice", "0")
        self.assertIn(self.player["travel"]["camp"]["result"].split("\n")[1], true)

        before = normalize_player(self.player)
        self.choice_scene('effect = "standing"')
        self.act("CampChoice", "1")  # this one has no effect
        self.assertEqual(self.player["travel"]["camp"]["result"], "Done.")
        self.assertEqual(self.player["gold"], before["gold"])
        self.assertEqual(get_rep("a", "aleppo"), 1)

    def test_an_unanswered_stranger_is_remembered(self):
        self.choice_scene("")
        self.assertEqual(execute("SELECT COUNT(*) FROM events WHERE kind = 'camp'").fetchone()[0], 0)
        self.step()
        self.assertIn("slept", journal(self.player)[0]["text"])

    def test_old_saves_get_the_new_fields(self):
        old = normalize_player({"travel": {"active": True, "from": "mosul", "to": "aleppo",
                                           "distance": 4, "progress": 1, "danger": 3,
                                           "route_name": "Syrian road"}})
        self.assertIsNone(missing_to_camp(old))
        self.assertEqual(old["campfires_seen"], [])

    def test_the_drawing_is_valid_for_every_kind(self):
        for kind in KIND_WEIGHTS:
            ElementTree.fromstring(f"<svg>{night_scene(kind)}</svg>")
        self.assertEqual(len({night_scene(kind) for kind in KIND_WEIGHTS}), 3)


class JournalTests(CampTest):
    def text(self, number=0):
        return journal(self.player)[number]["text"]

    def walk(self, start, end):
        self.on_day(MAP[start]["connections"][end]["distance"], start, end)

    def test_one_paragraph_per_journey_newest_first(self):
        self.act("Buy", "Dates")
        self.walk("baghdad", "mosul")
        self.act("Sell", "Dates")
        self.walk("mosul", "aleppo")
        self.assertEqual([e["title"] for e in journal(self.player)], [
            "Journey 2: Mosul to Aleppo", "Journey 1: Baghdad to Mosul",
            "Before the first journey"])
        self.assertNotIn("\n", self.text())
        self.assertIn("1 Dates", self.text(1))
        self.assertIn("The story of Jan begins in Baghdad.", self.text(2))

    def test_it_is_empty_at_first(self):
        self.assertEqual(journal_page(self.player, 1), {"entries": [], "page": 1, "pages": 1})

    def test_what_happens_on_the_road_is_told(self):
        for won, word in ((True, "driven off"), (False, "100 dirhams|5 dinars")):
            self.player["gold"] = 500
            self.on_day(1)
            self.player["travel"]["encounter"] = {"enemy": "Ayyar", "toll": 5}
            with patch("src.encounters.fight", return_value=FightResult(won, enemy="Ayyar")):
                self.act("RoadFight")
            self.assertRegex(self.text(), word)
            self.assertIn("yyar", self.text())
        self.on_day(1)
        self.player["travel"]["encounter"] = {"enemy": "Ayyar", "toll": 5}
        self.act("RoadPay")
        self.assertIn("5 dirhams", self.text())

    def test_campfire_choices_are_told(self):
        self.file(scene_text("S", CHOICE + CHOICE.replace("said yes", "said no"), kind="stranger"))
        self.camp()
        self.act("CampChoice", "1")
        self.assertIn("said no", self.text())
        self.assertNotIn("slept", self.text())

    def test_a_stay_in_a_city_is_summed_up(self):
        self.walk("baghdad", "mosul")
        self.player["gold"] = 5000
        for _ in range(3):
            self.act("Buy", "Carpets")
        self.act("GiveAlms")
        with patch("src.actions.fight", return_value=FightResult(True, enemy="Ayyar")):
            self.act("Fight", "Ayyar")
            self.act("Fight", "Ayyar")
        text = self.text()
        for part in ("3 Carpets", "poor", "2 fights"):
            self.assertIn(part, text)
        self.assertEqual(text.count("Carpets"), 1)

    def test_an_inn_is_told_once(self):
        self.on_day(2)
        for city in ("aleppo", "mosul"):
            record_event("caravanserai", "Jan opened a caravanserai on the Syrian road.",
                         player_id="a", city_id=city, data={"road_id": "aleppo-mosul"})
        self.assertEqual(self.text().count("Halfway along the Syrian road"), 1)

    def test_every_sentence_can_be_told(self):
        words = {w: "X" for w in ("from", "to", "road", "did", "foe", "loss", "toll", "city",
                                  "goods", "total", "count", "fights", "tier", "artifact")}
        teller = journal_module._Teller("Jan")
        for kind, sentences in SENTENCES.items():
            told = [teller.tell(kind, **words) for _ in sentences]
            self.assertEqual(len(set(told)), len(sentences))
            for text in told:
                self.assertRegex(text, r"^[A-Z].*[.]$")
        self.assertEqual(set(TIER_WORDS), {rep_tier(v) for v in range(-100, 101)})

    def test_finished_pages_never_change(self):
        for start, end in (("baghdad", "mosul"), ("mosul", "aleppo"), ("aleppo", "mosul")):
            self.walk(start, end)
        before = [(e["id"], e["title"], e["text"]) for e in journal(self.player)]
        self.assertEqual(before, [(e["id"], e["title"], e["text"]) for e in journal(self.player)])
        self.on_day(1, "mosul", "baghdad")
        after = [(e["id"], e["title"], e["text"]) for e in journal(self.player)]
        self.assertEqual(after[1:], before)
        self.assertNotEqual(after[1][2], after[3][2])

    def test_only_your_own_events(self):
        record_event("alms", "Sara gave alms.", player_id="b", city_id="baghdad")
        self.assertEqual(journal(self.player), [])

    def test_notes(self):
        self.walk("baghdad", "mosul")
        entry = journal(self.player)[0]["id"]
        self.assertTrue(write_note("a", entry, "  My first!\r\nReally. "))
        self.assertEqual(journal(self.player)[0]["note"], "My first!\nReally.")
        write_note("a", entry, "x" * 900)
        self.assertEqual(len(journal(self.player)[0]["note"]), 500)
        self.assertFalse(write_note("b", entry, "Not mine"))
        self.assertFalse(write_note("a", 9999, "Nowhere"))
        self.assertFalse(write_note("a", None, "Nowhere"))
        write_note("a", entry, " ")
        self.assertEqual(execute("SELECT COUNT(*) FROM journal_notes").fetchone()[0], 0)
        write_note("a", entry, "Again")
        delete_save("a")
        self.assertEqual(execute("SELECT COUNT(*) FROM journal_notes").fetchone()[0], 0)

    def test_pages(self):
        for _ in range(6):
            self.walk("baghdad", "mosul")
            self.walk("mosul", "baghdad")
        self.assertEqual(len(journal_page(self.player, 1)["entries"]), 10)
        last = journal_page(self.player, 99)
        self.assertEqual((last["page"], last["pages"], len(last["entries"])), (2, 2, 2))


class ArtifactTests(CampTest):
    def setUp(self):
        super().setUp()
        patcher = patch.dict("src.artifacts.CHANCES", campfire=100, ruins=100, bandit=100)
        patcher.start()
        self.addCleanup(patcher.stop)

    def find(self, times=1):
        return [find_treasure(self.player, "ruins") for _ in range(times)]

    def wear(self, effect):
        """Put on the artifact with this effect, finding it first if needed."""
        while True:
            for item_id, item in self.player["owned_items"].items():
                if item["artifact"]["effect"] == effect:
                    if self.player["equipment"]["artifact"] != item_id:
                        self.act("Equip", item_id)
                    return item_id
            self.find()

    def broken_file(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "artifacts.toml")
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        patcher = patch("src.artifacts.ARTIFACTS_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_shipped_artifacts(self):
        artifacts, problems = load_artifacts()
        self.assertEqual((len(artifacts), problems), (8, []))
        self.assertEqual({a["effect"] for a in artifacts}, set(EFFECTS))
        with open("artifacts.toml", encoding="utf-8") as file:
            help_text = "".join(line for line in file if line.startswith("#"))
        for effect in EFFECTS:
            self.assertIn(f"#   {effect} ", help_text)

    def test_mistakes_are_explained_and_the_rest_still_works(self):
        entry = '[[artifact]]\nname = "{}"\nstory = "Old."\neffect = "{}"\n'
        self.broken_file(entry.format("Good", "toll") + entry.format("Bad", "strength")
                         + entry.format("Good", "toll") + '[[artifact]]\nname = "Mute"\n')
        artifacts, problems = load_artifacts()
        self.assertEqual([a["name"] for a in artifacts], ["Good"])
        for problem in ("Bad: the effect must be", "two artifacts", "Mute: it needs a story"):
            self.assertIn(problem, " ".join(problems))
        self.broken_file("[[artifact]")
        self.assertEqual(self.find(), [[]])  # nothing to find, and nothing breaks

    def test_none_twice_before_all_are_found(self):
        self.on_day(1)
        for _ in range(20):
            self.player.update(artifacts_found=[], pages_found=[], owned_items={}, inventory_ids=[])
            self.find(10)  # seven artifacts, and three pages with the book
            names = [i["artifact"]["name"] for i in self.player["owned_items"].values()]
            self.assertEqual(len(names), 8)
            self.assertEqual(set(names), {a["name"] for a in load_artifacts()[0]})
            self.assertEqual(len(set(self.player["pages_found"])), 3)
        self.find()
        self.assertEqual(len(self.player["owned_items"]), 9)

    def test_a_sold_artifact_still_counts_as_found(self):
        self.on_day(1)
        self.find(5)
        found = list(self.player["artifacts_found"])
        for item_id in list(self.player["owned_items"]):
            self.act("SellItem", item_id)
        self.assertEqual(self.player["gold"], 500 + 80 * len(found))
        self.find(5)
        self.assertEqual(len(self.player["artifacts_found"]), 8)
        self.assertEqual(len(self.player["owned_items"]), 8 - len(found))

    def test_never_sold_with_all_loot_and_never_broken_down(self):
        self.on_day(1)
        self.find(3)
        artifacts = list(self.player["inventory_ids"])
        give(self.player, "rusty_dagger")
        self.assertIn("Sold 1 item(s)", self.act("SellLoot"))
        self.assertIn("Nothing useful", self.act("BreakDown", artifacts[0]))
        self.assertEqual(self.player["inventory_ids"], artifacts)

    def test_one_at_a_time_and_no_combat_stats(self):
        self.on_day(1)
        stats = compute_total_stats(self.player)
        self.find(10)
        for effect in EFFECTS:
            self.wear(effect)
            self.assertEqual([e for e in EFFECTS if wears(self.player, e)], [effect])
            self.assertEqual(compute_total_stats(self.player), stats)

    def test_no_change_while_someone_blocks_the_road(self):
        self.on_day(1)
        worn = self.wear("toll")
        other = next((i for i in self.player["inventory_ids"]), None) or self.find()
        self.player["travel"]["encounter"] = {"enemy": "Desert Bandit", "toll": 10}
        self.assertIn("cannot change your artifact", self.act("Unequip", "artifact"))
        if isinstance(other, str):
            self.assertIn("cannot change your artifact", self.act("Equip", other))
        self.assertEqual(self.player["equipment"]["artifact"], worn)

    def test_where_they_are_found(self):
        self.camp()
        if self.player["travel"]["camp"]["choices"]:
            self.act("CampChoice", "0")
        self.assertEqual(len(self.player["artifacts_found"]), 1)
        self.act("Explore")
        self.assertEqual(
            len(self.player["artifacts_found"]) + max(0, len(self.player["pages_found"]) - 1), 2)
        put_bandit()
        self.player = self.on_tigris()
        _, self.player = self.meet(self.player, won=False)
        self.assertEqual(self.player["artifacts_found"], [])
        put_bandit()
        self.player = self.on_tigris()
        _, self.player = self.meet(self.player, won=True)
        self.assertEqual(len(self.player["artifacts_found"]), 1)

    def test_finds_are_rare(self):
        import src.artifacts as module
        self.assertEqual(set(CHANCES), {"campfire", "ruins", "bandit"})
        with patch.dict(module.CHANCES, ruins=15):
            for roll, finds in ((15, 1), (16, 0)):
                with patch("src.artifacts._dice.randint", return_value=roll):
                    self.player["artifacts_found"] = []
                    self.on_day(1)
                    self.find()
                    self.assertEqual(len(self.player["artifacts_found"]), finds)

    def test_road_effects(self):
        self.on_day(2, "baghdad", "damascus")
        travel = self.player["travel"]
        self.wear("dunes")
        event_lost_in_dunes(self.player, travel)
        self.assertEqual(travel["progress"], 2)
        self.wear("samum")
        event_samum(self.player, travel)
        self.assertEqual(self.player["current_health"], 100)
        event_lost_in_dunes(self.player, travel)
        self.assertEqual(travel["progress"], 1)

    def test_an_artifact_saves_the_remedy(self):
        self.on_day(1)
        self.wear("samum")
        self.player["remedies"] = [{"name": "Veil", "effect": "samum", "heals": 0, "text": ""}]
        event_samum(self.player, self.player["travel"])
        self.assertEqual(len(self.player["remedies"]), 1)

    def test_robbers_take_less(self):
        self.on_day(1)
        self.player["caravan"] = {"camels": 2, "cargo": {"Silk": 20}}
        self.assertEqual(_toll(self.player), 130)
        self.wear("toll")
        self.assertEqual(_toll(self.player), 65)
        for effect, left in (("toll", 10), ("cargo", 15)):
            self.wear(effect)
            self.player["caravan"]["cargo"] = {"Silk": 20}
            self.player["travel"]["encounter"] = {"enemy": "Desert Bandit", "toll": 1}
            with patch("src.encounters.fight", return_value=FightResult(False)):
                self.act("RoadFight")
            self.assertEqual(self.player["caravan"]["cargo"], {"Silk": left})

    def test_camping_on_short_roads(self):
        self.on_day(1, "baghdad", "mosul")
        self.assertFalse(can_camp(self.player))
        self.wear("camp")
        self.assertTrue(can_camp(self.player))

    def test_alms_and_the_arrival_rumour(self):
        self.on_day(1)
        self.wear("alms")
        self.player["travel"]["active"] = False
        self.act("GiveAlms")
        self.assertEqual(get_rep("a", self.player["city"]), 2)
        self.on_day(2, "baghdad", "mosul")
        self.wear("rumour")
        with quiet_road():
            self.assertIn("Your beads click", self.act("Continue Travel"))

    def test_the_lost_herbal_teaches_only_while_worn(self):
        self.on_day(1)
        self.wear("herbal")
        self.assertGreaterEqual(len(self.player["pages_found"]), 1)
        while len(self.player["pages_found"]) < 3:
            self.find()
        self.player["travel"]["active"] = False
        self.player["city"] = "baghdad"
        self.player["herbs"] = {herb: 5 for herb in HERBS}
        self.assertEqual(len(remedies_here(self.player)), 8)
        self.assertIn("You now carry Rose Cordial", self.act("MakeRemedy", "Rose Cordial"))
        self.act("Unequip", "artifact")
        self.assertEqual(len(remedies_here(self.player)), 5)
        self.assertIn("cannot make that here", self.act("MakeRemedy", "Rose Cordial"))

    def test_the_first_page_brings_the_book(self):
        self.on_day(1)
        page = next(r for r in load_remedies()[0] if r["page"])
        with patch("src.artifacts._dice.choice", return_value=("page", page)):
            lines = self.find()[0]
        self.assertIn("The Lost Herbal", lines[0])
        self.assertIn(page["name"], lines[1])
        self.assertEqual(self.player["artifacts_found"], ["The Lost Herbal"])

    def test_the_journal_tells_of_it(self):
        self.on_day(1)
        self.act("Explore")
        text = journal(self.player)[0]["text"]
        self.assertIn("ruins", text)
        self.assertIn(self.player["artifacts_found"][0], text)

    def test_old_saves_have_the_slot(self):
        player = normalize_player({"equipment": {"weapon": None}, "gold": 3})
        self.assertIsNone(player["equipment"]["artifact"])
        self.assertEqual((player["artifacts_found"], player["pages_found"]), ([], []))
        self.assertFalse(player["travel"]["explored"])


class RuinTests(CampTest):
    def test_where_ruins_are(self):
        self.assertIn("only found on the road", self.act("Explore"))
        for start, end in (("baghdad", "mosul"), ("mosul", "aleppo"), ("baghdad", "damascus")):
            for day in range(MAP[start]["connections"][end]["distance"]):
                self.on_day(day, start, end)
                self.assertEqual(can_explore(self.player), day > 0 and not at_halfway(self.player))

    def test_once_per_journey(self):
        self.on_day(1)
        self.act("Explore")
        self.player["travel"]["encounter"] = None
        self.assertIn("already searched", self.act("Explore"))
        self.on_day(1)
        self.assertTrue(can_explore(self.player))

    def test_small_finds(self):
        for find in ("materials", "herb", "nothing"):
            self.on_day(1)
            before = (sum(self.player["materials"].values()), sum(self.player["herbs"].values()))
            with patch("src.ruins._dice.choices", return_value=[find]), \
                    patch("src.ruins.roll_encounter", return_value=None):
                self.act("Explore")
            self.assertEqual(sum(self.player["materials"].values()) > before[0], find == "materials")
            self.assertEqual(sum(self.player["herbs"].values()) > before[1], find == "herb")

    def test_robbers_get_one_more_chance(self):
        self.on_day(1)
        with patch("src.encounters.random.randint", return_value=1):
            self.act("Explore")
        self.assertIsNotNone(self.player["travel"]["encounter"])
        self.assertIn("Deal with them first", self.act("Explore"))


class CityArtTests(unittest.TestCase):
    def test_places_never_cover_each_other(self):
        for city in MAP:
            boxes = []
            for place in city_map(city)["places"]:
                x, y, half = place["x"], place["y"], place["tag_width"] / 2
                boxes += [(place["id"], x - 60, y - 42, x + 60, y + 33),
                          (place["id"], x - half, y + 34, x + half, y + 65)]
            for i, (one, *a) in enumerate(boxes):
                self.assertTrue(0 <= a[0] and a[2] <= WIDTH and 0 <= a[1] and a[3] <= HEIGHT,
                                (city, one))
                for other, *b in boxes[i + 1:]:
                    apart = (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
                    self.assertTrue(one == other or apart, (city, one, other))

    def test_drawings_are_valid_and_different(self):
        for city in MAP:
            art = city_map(city)
            for svg in [art["background"]] + [p["art"] for p in art["places"]]:
                ElementTree.fromstring(f"<svg>{svg}</svg>")
        self.assertEqual(len({c["land"] for c in COLOURS.values()}), 4)
        self.assertEqual(len({c["accent"] for c in COLOURS.values()}), 4)
        self.assertEqual(len({city_map(c)["background"] for c in MAP}), 4)


class PageTests(WebTest):
    def test_home_is_the_map_with_the_city_panel(self):
        html = self.page("/")
        self.assertIn('id="game-map"', html)
        self.assertIn('class="panel city-panel"', html)
        for action in ("Buy", "Sell", "BuyMax", "SellAll"):
            self.assertIn(f'value="{action}"', html)
        self.assertEqual(self.page("/world"), html)

    def test_city_panel_actions_return_home(self):
        response = self.client.post(
            "/action",
            data={"action": "Buy", "item_name": "Dates", "quantity": "2",
                  "return_to": "world"},
        )
        self.assertEqual(response.headers["Location"], "/world")
        self.assertIn("Bought 2 Dates", self.page("/"))

    def test_strip_in_a_city(self):
        def setup(player):
            change_rep(self.save_id, "baghdad", 20)
            record_event("trade", "Jan sold 3 Dates in Baghdad.", city_id="baghdad")
            record_event("trade", "Someone in Mosul.", city_id="mosul")

        self.change(setup)
        for path in ("/", "/character", "/city?place=souq", "/caravan"):
            strip = self.strip(self.page(path))
            for text in ("Baghdad", "Known (20)", "Jan sold 3 Dates in Baghdad.",
                         "Damascus danger 3", "Mosul danger 2"):
                self.assertIn(text, strip)
            self.assertNotIn("Someone in Mosul", strip)

    def test_strip_on_a_quiet_road_and_a_busy_one(self):
        def leave(player):
            player["travel"].update(
                {"active": True, "from": "baghdad", "to": "mosul", "progress": 1,
                 "distance": 3, "danger": 2, "route_name": "Tigris road"}
            )

        self.change(leave)
        strip = self.strip(self.page("/"))
        for text in ("Tigris road", "to Mosul, day 1 of 3, danger 2", "The road is quiet."):
            self.assertIn(text, strip)
        self.assertIn('value="Continue Travel"', self.page("/"))

        self.change(lambda player: record_event(
            "fight", "Jan drove off an Ayyar on the Tigris road.", road_id="baghdad-mosul"))
        self.assertIn("Jan drove off an Ayyar", self.strip(self.page("/")))

    def test_locked_roads_are_not_listed(self):
        self.change(lambda player: player.update(city="damascus"))
        self.assertNotIn("Mosul danger", self.strip(self.page("/")))
        self.change(lambda player: player.update(level=3))
        self.assertIn("Mosul danger 4", self.strip(self.page("/")))

    def test_map_and_strip_show_road_danger(self):
        self.change(lambda player: change_danger_offset("baghdad-mosul", 1))
        html = self.page("/")
        self.assertIn("Mosul danger 3 (+1)", self.strip(html))
        self.assertIn("Damascus danger 3,", self.strip(html))
        self.assertIn("3d · danger 3 (+1)", html)
        self.assertIn("<title>Danger 3</title>", html)

    def test_caravan_display(self):
        def load_up(player):
            player.update(level=2)
            player["caravan"] = {"camels": 1, "cargo": {"Silk": 4, "Dates": 1}}
            player["trade_inventory"]["Spices"] = 10

        self.change(load_up)
        for path in ("/", "/caravan"):
            html = self.page(path)
            self.assertEqual(html.count('class="camel owned"'), 1)
            self.assertEqual(html.count('class="camel spare"'), 3)
            self.assertIn("Camels: <strong>5 / 10</strong>", html)
            self.assertIn("Pack: <strong>10 / 10</strong>", html)
            for piece in ("Silk 4", "Dates 1", "Spices 10"):
                self.assertIn(f'title="{piece}"', html)
                self.assertIn(f"</i>{piece}</span>", html)
            self.assertIn("width: 40.0%", html)

    def test_caravan_display_without_camels(self):
        html = self.page("/caravan")
        self.assertIn("0 of 2 camels", html)
        self.assertNotIn('aria-label="Camels', html)
        self.assertIn("<span>Empty</span>", html)

    def test_price_arrows_on_both_pages(self):
        for path in ("/", "/city?place=souq"):
            html = self.page(path)
            self.assertIn('<span class="trend trend-low">▼ low</span>', html)
            self.assertIn('<span class="trend trend-high">▲ high</span>', html)
            self.assertEqual(html.count('class="trend trend-'), 5)

    def give_items(self, *template_ids):
        def give(player):
            for template_id in template_ids:
                item = create_item_instance(template_id)
                player["owned_items"][item["instance_id"]] = item
                player["inventory_ids"].append(item["instance_id"])

        self.change(give)

    def test_rooms_on_the_page(self):
        def ready(player):
            at_inn_site(player).update(level=6, gold=10_000)
            change_rep(player["id"], "mosul", 100)

        self.change(ready)

        def post(action, item_name=""):
            self.client.post("/action", data={
                "action": action, "item_name": item_name, "return_to": "world"})

        post("BuildInn")
        html = self.page("/")
        self.assertIn("Rooms 0/2", html)
        self.assertEqual(html.count('value="BuildRoom"'), 6)
        post("BuildRoom", "Garden")
        post("BuildRoom", "Workshop")
        html = self.page("/")
        self.assertIn("Rooms 2/2", html)
        self.assertIn("Traveler, Keeper of the Garden", html)
        self.assertIn("🌴", html)
        self.assertIn('value="MakeRobes"', html)
        self.assertNotIn('value="BuildRoom"', html)

        self.change(lambda player: (player["trade_inventory"].update(Robes=2),
                                    player["travel"].update(active=False)))
        for path in ("/", "/city?place=souq"):
            self.assertIn("<td>–</td>", self.page(path))
        self.page("/caravan")

    def test_moved_prices_are_shown_on_both_pages(self):
        self.change(lambda player: move_price("baghdad", "Silk", -32))
        for path in ("/", "/city?place=souq"):
            html = self.page(path)
            self.assertEqual(html.count("8% below normal"), 1)
            self.assertNotIn("above normal", html)

    def test_items_without_a_picture_get_an_emoji(self):
        self.give_items("iron_scimitar", "copper_ring", "leather_vest", "iron_helm")
        html = self.page("/character")
        self.assertNotIn("<img", html)
        for emoji in ("⚔️", "💍", "🧥", "🪖"):
            self.assertIn(f'<span class="item-icon" aria-hidden="true">{emoji}</span>', html)

    def test_items_with_a_picture_use_it(self):
        self.give_items("iron_scimitar")
        with tempfile.TemporaryDirectory() as static:
            os.makedirs(os.path.join(static, "icons"))
            open(os.path.join(static, "icons", "iron_scimitar.png"), "wb").close()
            original = self.web.app.static_folder
            self.web.app.static_folder = static
            try:
                html = self.page("/character")
            finally:
                self.web.app.static_folder = original
        self.assertIn('<img class="item-icon" src="/static/icons/iron_scimitar.png"', html)

    def test_fight_message_shows_a_short_scene_and_a_collapsed_log(self):
        self.client.post("/action", data={"action": "Fight", "item_name": "Ayyar",
                                          "return_to": "world"})
        html = self.page("/")
        message = html[html.index('<div class="message">'):html.index("</details>")]
        self.assertIn("An Ayyar picks a fight with you.", message)
        self.assertIn("<summary>Full fight</summary>", message)
        self.assertNotIn("<details>", self.page("/"))  # shown once

    def test_the_world_map_keeps_only_quick_trading(self):
        html = self.page("/")
        for action in ("Rest", "Visit Healer", "Fight", "Train", "TakeContract"):
            self.assertNotIn(f'value="{action}"', html)
        self.assertIn('<a href="/city" aria-label="Walk into Baghdad">', html)

    def test_every_city_action_has_one_place(self):
        homes = {
            "souq": ("Buy", "BuyMax", "Sell", "SellAll"),
            "coffee": ("TakeContract", "Listen", "BuyRound"),
            "inn": ("Rest", "Visit Healer", "Hammam", "BuyCamel", "SellCamel"),
            "special": ("Train", "ReadLetters"),
            "gate": ("Travel", "Fight", "GiveAlms"),
        }
        self.assertEqual(set(homes), set(PLACES))
        self.change(lambda player: player["caravan"].update(camels=2))
        pages = {place: self.page(f"/city?place={place}") for place in PLACES}
        for home, actions in homes.items():
            for action in actions:
                for place, html in pages.items():
                    self.assertEqual(
                        f'value="{action}"' in html, place == home, (action, place))
        self.assertIn('<option value="Mercenary"', pages["gate"])
        self.assertNotIn('<option value="Ghul"', pages["gate"])

    def test_every_city_has_its_five_places(self):
        for city, special in SPECIAL_NAMES.items():
            self.change(lambda player: player.update(city=city))
            html = self.page("/city")
            self.assertEqual(html.count('class="place"'), 5)
            self.assertIn(f">{special}</text>", html)
            self.assertIn("Click a place on the map", html)
            for place in PLACES:
                html = self.page(f"/city?place={place}")
                self.assertEqual(html.count('class="place open"'), 1)
                self.assertEqual(html.count("place-panel\">"), 1)

    def test_talking_on_the_page(self):
        def post(action, name):
            response = self.client.post("/action", data={
                "action": action, "item_name": name, "return_to": "city", "place": "coffee"})
            self.assertEqual(response.headers["Location"], "/city?place=coffee")
            return self.page("/city?place=coffee")

        html = self.page("/city?place=coffee")
        self.assertIn("Yusuf Half-Cup", html)
        self.assertNotIn("Maryam", html)
        self.assertNotIn('value="Gift"', html)
        self.assertNotIn("<blockquote", html)
        html = post("Talk", "Yusuf Half-Cup")
        self.assertEqual(html.count("The cup is half full"), 1)  # beside him, not on top
        self.assertNotIn('<div class="message">', html)
        self.assertNotIn("<blockquote", self.page("/city?place=coffee"))

        self.change(lambda player: player["trade_inventory"].update(Dates=1))
        self.assertIn("Give 1 Dates", self.page("/city?place=coffee"))
        self.assertIn("I will have to fill your cup", post("Gift", "Yusuf Half-Cup"))

    def test_other_news_is_not_put_in_someones_mouth(self):
        with transaction(self.database):
            offer = board("baghdad")[1]
        self.client.post("/action", data={"action": "TakeContract", "item_name": offer["offer_id"]})
        self.change(lambda player: execute("UPDATE contracts SET deadline = 1"))
        self.client.post("/action", data={
            "action": "Talk", "item_name": "Yusuf Half-Cup", "return_to": "city", "place": "coffee"})
        html = self.page("/city?place=coffee")
        self.assertIn("A contract ran out", html[html.index('<div class="message">'):][:200])
        self.assertNotIn("ran out", html[html.index("<blockquote"):])

    def test_a_broken_people_file_is_explained_on_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "people.toml")
            with open(path, "w") as file:
                file.write("[[person]\n")
            with patch("src.people.PEOPLE_FILE", path):
                html = self.page("/city?place=coffee")
        self.assertIn("Something in people.toml needs fixing", html)
        self.assertIn("Notice board", html)

    def test_every_page_is_set_up_for_phones(self):
        for path in ("/", "/city", "/character", "/caravan", "/start", "/camp", "/journal"):
            self.assertIn('name="viewport"', self.page(path), path)

    def test_what_you_learned_stays_until_you_leave(self):
        def post(action, place, name=""):
            self.client.post("/action", data={
                "action": action, "item_name": name, "return_to": "city", "place": place})

        post("BuyRound", "coffee")
        post("ReadLetters", "special", "aleppo")
        post("GiveAlms", "gate")
        for _ in range(2):
            html = self.page("/city?place=coffee")
            self.assertIn("The best trade from here today", html)
            self.assertNotIn('value="Listen"', html)
            html = self.page("/city?place=special")
            self.assertIn("The souq in Aleppo pays you", html)
            self.assertNotIn('value="ReadLetters"', html)
            self.assertNotIn('value="GiveAlms"', self.page("/city?place=gate"))

    def test_each_city_shows_only_its_own_activities(self):
        homes = {
            "baghdad": ("ReadLetters",),
            "damascus": ("Sharpen",),
            "aleppo": ("Haggle", "WarehouseStore", "WarehouseTake"),
            "mosul": ("AskBandit", "HireGuide", "BridgeToll"),
        }
        self.change(lambda player: player.update(give_and_equip(player, "iron_scimitar")))
        self.change(lambda player: player["trade_inventory"].update(Silk=2))
        with transaction(self.database):
            save_id = execute("SELECT id FROM saves").fetchone()[0]
            execute("INSERT INTO warehouse_goods VALUES (?, 'Dates', 3)", (save_id,))
        for city in homes:
            self.change(lambda player: player.update(city=city))
            html = self.page("/city?place=special")
            for home, actions in homes.items():
                for action in actions:
                    self.assertEqual(f'value="{action}"' in html, home == city, (city, action))
        self.assertIn("In the warehouse in Aleppo: 3 Dates.", self.page("/caravan"))

    def test_a_sharp_weapon_shows_on_the_character_page(self):
        self.change(lambda player: player.update(give_and_equip(player, "iron_scimitar")))
        self.assertNotIn("sharp for", self.page("/character"))
        self.change(lambda player: player["owned_items"][player["equipment"]["weapon"]].update(sharp=1))
        self.assertIn("(sharp for 1 more fight)", self.page("/character"))

    def test_a_night_by_the_fire(self):
        def set_day(day):
            self.change(lambda player: player["travel"].update({
                "active": True, "from": "mosul", "to": "aleppo", "distance": 4,
                "progress": day, "danger": 3, "route_name": "Syrian road"}))

        set_day(2)
        self.assertNotIn('value="MakeCamp"', self.page("/"))
        self.assertIn("No fire tonight", self.page("/camp"))
        set_day(1)
        self.assertIn('value="MakeCamp"', self.page("/"))
        seen = [s["title"] for s in load_scenes()[0] if s["title"] != "The ring seller"]
        self.change(lambda player: player.update(campfires_seen=seen))
        response = self.client.post("/action", data={"action": "MakeCamp", "return_to": "camp"})
        self.assertEqual(response.headers["Location"], "/camp")
        html = self.page("/camp")
        self.assertIn("The ring seller", html)
        self.assertEqual(html.count('name="item_name"'), 2)
        self.assertNotIn('<div class="message">', html)
        self.assertIn("Back to the campfire", self.page("/"))
        self.client.post("/action", data={
            "action": "CampChoice", "item_name": "0", "return_to": "camp"})
        html = self.page("/camp")
        self.assertIn("You keep it: Copper Ring.", html)
        self.assertNotIn('value="CampChoice"', html)
        self.assertIn("was given a copper ring", self.page("/journal"))

    def test_notes_on_the_journal_page(self):
        self.assertIn("pages are still empty", self.page("/journal"))
        self.client.post("/action", data={"action": "GiveAlms"})
        html = self.page("/journal")
        entry = html.split('id="entry-')[1].split('"')[0]
        response = self.client.post("/journal/note", data={
            "entry": entry, "page": 1, "note": "<b>Good</b> day"})
        self.assertTrue(response.headers["Location"].endswith(f"#entry-{entry}"))
        html = self.page("/journal")
        self.assertIn("<blockquote>&lt;b&gt;Good&lt;/b&gt; day</blockquote>", html)
        self.assertIn("Change note", html)
        for data in ({"entry": "x", "note": "y"}, {}):
            self.assertEqual(self.client.post("/journal/note", data=data).status_code, 302)
        self.page("/journal?page=nonsense")

    def test_a_broken_campfire_file_is_explained(self):
        with patch("src.campfire.SCENES_FILE", "/nowhere/campfire.toml"):
            self.assertIn("Something in campfire.toml needs fixing", self.page("/camp"))

    def test_only_baghdad_has_a_reading_room(self):
        self.assertIn("Reading room", self.page("/city?place=special"))
        self.change(lambda player: player.update(city="aleppo"))
        self.assertNotIn("Reading room", self.page("/city?place=special"))

    def test_unknown_places_just_show_the_map(self):
        for path in ("/city?place=palace", "/city?place="):
            self.assertIn("Click a place on the map", self.page(path))

    def test_actions_come_back_to_the_same_place(self):
        response = self.client.post("/action", data={
            "action": "Rest", "return_to": "city", "place": "inn"})
        self.assertEqual(response.headers["Location"], "/city?place=inn")
        response = self.client.post("/action", data={
            "action": "Travel", "destination": "mosul", "return_to": "world"})
        self.assertEqual(response.headers["Location"], "/world")
        html = self.page("/city?place=souq")
        self.assertIn("once you arrive in Mosul", html)
        self.assertNotIn('value="Buy"', html)

    def test_fight_from_the_map_returns_to_the_map(self):
        response = self.client.post("/action", data={
            "action": "Fight", "item_name": "Rival Trader", "return_to": "world"})
        self.assertEqual(response.headers["Location"], "/world")
        self.assertIn("A Rival Trader picks a fight with you.", self.page("/"))

    def test_pages_remember_the_scroll_position(self):
        for path in ("/", "/city?place=souq", "/caravan", "/character"):
            self.assertIn('sessionStorage.setItem("scroll"', self.page(path))

    def test_inn_panel_and_map_icon(self):
        self.change(lambda player: at_inn_site(player).update(level=1))
        html = self.page("/")
        self.assertIn("You still need level 3, Known standing (15)", html)
        self.assertNotIn('value="BuildInn"', html)
        self.assertNotIn('class="inn-icon"', html)

        self.change(lambda player: (at_inn_site(player),
                                    change_rep(player["id"], "mosul", 15)))
        self.assertIn('value="BuildInn"', self.page("/"))
        response = self.client.post(
            "/action", data={"action": "BuildInn", "return_to": "world"})
        self.assertEqual(response.headers["Location"], "/world")
        html = self.page("/")
        self.assertIn("<title>Your caravanserai</title>", html)
        for action in ("InnRest", "HireGuards", "CloseInn"):
            self.assertIn(f'value="{action}"', html)

        self.change(lambda player: player["trade_inventory"].update(Silk=5))
        self.client.post("/action", data={
            "action": "InnStore", "item_name": "Silk", "quantity": "3", "return_to": "world"})
        html = self.page("/")
        self.assertIn("Storage 3/30", html)
        self.assertIn('value="InnTake"', html)
        self.assertNotIn('value="CloseInn"', html)

        # Back in the city: no panel, but the icon stays on the map.
        self.change(lambda player: player["travel"].update(active=False))
        html = self.page("/")
        self.assertNotIn('value="InnRest"', html)
        self.assertIn("<title>Your caravanserai</title>", html)

        # Another player sees the inn too, but not as their own.
        self.new_character("Sara")
        with transaction(self.database):
            execute("INSERT INTO caravanserais (player_id, road_id, built_at, income_at) "
                    "VALUES ('b', 'aleppo-mosul', 0, 0)")
        self.assertIn("<title>A caravanserai</title>", self.page("/"))

    def test_sell_all_loot_shows_the_total_first(self):
        self.assertNotIn("SellLoot", self.page("/character"))
        self.change(lambda player: (give(player, "steel_saber"), give(player, "iron_helm")))
        html = self.page("/character")
        self.assertIn("Sell all loot (2 item(s), 3 dinars 17 dirhams)", html)
        self.assertIn("confirm('Sell 2 item(s) for 3 dinars 17 dirhams?", html)
        response = self.client.post(
            "/action", data={"action": "SellLoot", "return_to": "character"})
        self.assertEqual(response.headers["Location"], "/character")
        self.assertIn("Sold 2 item(s) for 3 dinars 17 dirhams.", self.page("/character"))

    def test_opening_reset_no_longer_deletes_the_character(self):
        self.assertEqual(self.client.get("/reset").status_code, 404)
        with transaction(self.database):
            self.assertIsNotNone(load_save(self.save_id))

    @staticmethod
    def strip(html):
        start = html.index('<div class="strip">')
        return html[start:html.index("</div>", start)]


    def test_crafting_pages(self):
        def prepare(player):
            player["city"] = "damascus"
            player["materials"].update(Iron=20, Leather=5)
        self.change(prepare)
        self.assertIn("Materials", self.page("/city?place=souq"))
        self.assertIn("Damascus Blade", self.page("/city?place=special"))
        self.client.post("/action", data={
            "action": "Craft", "item_name": "Damascus Blade", "bonus": "luck",
            "gear_name": "<b>Falcon</b>", "return_to": "city", "place": "special"})
        page = self.page("/character")
        self.assertIn("&lt;b&gt;Falcon&lt;/b&gt;, made by Traveler", page)
        self.assertIn("5-8 damage, +2 strength, +1 luck", page)
        self.assertIn("Break down (6 Iron, 1 Leather)", page)


    def test_remedy_pages(self):
        self.change(lambda player: player["herbs"].update({"Black Seed": 4}))
        self.assertIn("Black Seed Syrup", self.page("/city?place=inn"))
        self.client.post("/action", data={"action": "MakeRemedy", "return_to": "city",
                                          "item_name": "Black Seed Syrup", "place": "inn"})
        self.assertIn("Take it", self.page("/character"))
        self.client.post("/action", data={"action": "Travel", "destination": "mosul"})
        self.assertIn("Take it", self.page("/"))


    def test_artifact_pages(self):
        def prepare(player):
            player["travel"] = on_the_road(new_player())["travel"]
            player["travel"].update(progress=1, encounter=None)
            with patch.dict("src.artifacts.CHANCES", ruins=100):
                for _ in range(10):
                    find_treasure(player, "ruins")
        self.change(prepare)
        self.assertIn("Search old ruins", self.page("/"))
        page = self.page("/character")
        for text in ("The Night Lantern", "you can camp on short roads too", "Pages of the Lost",
                     "Sell this artifact?"):
            self.assertIn(text, page)
        self.assertNotIn("Sell all loot", page)
        self.assertNotIn("Break down", page)


class StartScreenTests(WebTest):
    def saves(self):
        with transaction(self.database):
            return execute("SELECT COUNT(*) FROM saves").fetchone()[0]

    def test_without_a_character_every_page_leads_to_the_start_screen(self):
        visitor = self.web.app.test_client()
        for path in ("/", "/world", "/city?place=souq", "/caravan", "/character"):
            self.assertEqual(visitor.get(path).headers["Location"], "/start")
        response = visitor.post("/action", data={"action": "Rest"})
        self.assertEqual(response.headers["Location"], "/start")
        self.assertEqual(self.saves(), 1)  # looking around creates nothing

    def test_lists_characters_last_played_first(self):
        def put(save_id, **data):
            with transaction(self.database):
                write_save(save_id, data)

        with transaction(self.database):
            delete_save(self.save_id)
        put("old", name="Omar", level=6, city="mosul")
        with transaction(self.database):
            execute("INSERT INTO events (ts, kind, player_id, summary) "
                    "VALUES (1000000, 'trade', 'old', 'x')")
        put("new", name="Sara", level=2, city="aleppo", last_played=2_000_000)
        put("idle", name="Zayd")
        html = self.page("/start")
        names = [html.index(f"<strong>{name}</strong>") for name in ("Sara", "Omar", "Zayd")]
        self.assertEqual(names, sorted(names))
        for text in ("Level 6, Mosul", "Level 2, Aleppo", "Last played: never"):
            self.assertIn(text, html)
        self.assertEqual(html.count("1970"), 2)

    def post(self, action, item_name=""):
        return self.client.post("/action", data={
            "action": action, "item_name": item_name, "return_to": "world"})

    def test_notice_board_and_contracts_on_the_page(self):
        self.change(lambda player: put_bandit())
        html = self.page("/city?place=coffee")
        self.assertEqual(html.count('value="TakeContract"') + html.count("<em>You need room"), 4)
        self.assertIn("Beat Zahir the Grey on the Tigris road: 6 dinars, 7 days.", html)
        with transaction(self.database):
            offers = board("baghdad")
        for offer in (offers[0], offers[1], offers[-1]):  # deliver, supply, bounty
            self.post("TakeContract", offer["offer_id"])
        self.assertIn("You already have 3 contracts.", self.page("/city?place=coffee"))
        html = self.page("/")
        self.assertIn("Your contracts 3/3", html)
        self.assertIn("Sealed goods", html)
        self.assertNotIn('value="HandOver"', html)
        self.change(lambda player: player["caravan"].update(
            camels=2, cargo={offers[1]["good"]: offers[1]["quantity"]}))
        self.assertIn('value="HandOver"', self.page("/"))
        self.post("HandOver", offers[1]["offer_id"])
        self.assertIn("Contract done: bring", self.page("/"))
        self.page("/caravan")

    def test_an_ended_contract_is_told_when_the_page_opens(self):
        with transaction(self.database):
            offer = board("baghdad")[1]
        self.post("TakeContract", offer["offer_id"])
        self.page("/")
        self.change(lambda player: execute("UPDATE contracts SET deadline = 1"))
        self.assertIn("A contract ran out", self.page("/city?place=souq"))
        self.assertNotIn("A contract ran out", self.page("/"))

    def test_bandits_hunting_and_stolen_goods_on_the_page(self):
        self.change(lambda player: (put_bandit(), at_inn_site(player)))
        html = self.page("/")
        self.assertIn("Zahir the Grey, Tough (40% more health):", html)
        self.assertEqual(html.count('class="bandit-icon"'), 1)
        self.assertIn("Hunt Zahir the Grey (Tough)", html)
        self.post("Hunt")
        html = self.page("/")
        self.assertIn("<h3>Zahir the Grey on the road!</h3>", html)
        self.assertNotIn('value="Hunt"', html)

        def robbed(player):
            player["travel"].update(encounter=None)
            bandit = bandit_on("baghdad-mosul")
            execute("INSERT INTO stolen_goods VALUES (?, ?, 'Silk', 4)",
                    (bandit["id"], player["id"]))
            execute("INSERT INTO waiting_goods VALUES ('baghdad', ?, 'Dates', 2)",
                    (player["id"],))

        self.change(robbed)
        html = self.page("/")
        self.assertIn("Zahir the Grey has your 4 Silk", html)
        self.assertIn("Waiting for you in Baghdad: 2 Dates", html)
        self.assertNotIn('value="PickUp"', html)
        self.change(lambda player: player["travel"].update(active=False))
        self.assertIn('value="PickUp"', self.page("/"))
        self.post("PickUp")
        self.assertNotIn('value="PickUp"', self.page("/"))

    def test_buy_max_is_on_both_souqs(self):
        for path in ("/", "/city?place=souq"):
            self.assertIn('value="BuyMax"', self.page(path))

    def test_a_traveling_character_shows_the_road(self):
        self.change(lambda player: at_inn_site(player))
        self.assertIn("Level 3, on the Tigris road to Mosul", self.page("/start"))

    def test_continue_switches_character(self):
        other = self.new_character("Sara")
        self.assertIn("Sara", self.page("/"))
        response = self.client.post("/start/continue", data={"save_id": self.save_id})
        self.assertEqual(response.headers["Location"], "/world")
        self.assertIn('topbar-name">Traveler<', self.page("/"))
        self.assertNotEqual(other, self.save_id)
        self.assertEqual(self.saves(), 2)

    def test_continue_with_an_unknown_save(self):
        for data in ({}, {"save_id": "nobody"}):
            response = self.client.post("/start/continue", data=data)
            self.assertEqual(response.status_code, 400)
            self.assertIn("no longer exists", response.get_data(as_text=True))

    def test_playing_updates_last_played(self):
        later = int(time.time()) + 1000
        with patch("app.time.time", return_value=later):
            self.client.post("/action", data={"action": "Rest"})
        with transaction(self.database):
            self.assertEqual(load_player(self.save_id)[0]["last_played"], later)

    def test_new_character_needs_a_name(self):
        for name in ("", "   ", "\n"):
            response = self.client.post("/start/new", data={"name": name})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.saves(), 1)

    def test_names_are_cleaned_and_escaped(self):
        self.assertEqual(clean_name("  Ibn \t Battuta\n"), "Ibn Battuta")
        self.assertEqual(len(clean_name("x" * 99)), 30)
        self.new_character("<b>Jan</b>")
        for path in ("/start", "/"):
            html = self.page(path)
            self.assertIn("&lt;b&gt;Jan&lt;/b&gt;", html)
            self.assertNotIn("<b>Jan", html)

    def test_rename(self):
        self.change(lambda player: player.update(gold=77))
        self.client.post("/start/rename", data={"save_id": self.save_id, "name": "Jan"})
        with transaction(self.database):
            player, _ = load_player(self.save_id)
        self.assertEqual((player["name"], player["gold"]), ("Jan", 77))
        response = self.client.post(
            "/start/rename", data={"save_id": self.save_id, "name": " "})
        self.assertEqual(response.status_code, 400)

    def test_delete_asks_first_and_removes_only_that_character(self):
        other = self.new_character("Sara")
        html = self.page("/start")
        self.assertIn("Yes, delete Sara", html)
        self.assertIn("This cannot be undone.", html)
        self.assertEqual(self.client.get("/start/delete").status_code, 405)

        self.client.post("/start/delete", data={"save_id": self.save_id})
        with transaction(self.database):
            self.assertIsNone(load_save(self.save_id))
            self.assertIsNotNone(load_save(other))
        self.assertIn("Sara", self.page("/"))  # still playing

    def test_deleting_the_character_in_play_leads_to_the_start_screen(self):
        self.change(lambda player: (change_rep(player["id"], "mosul", 15),
                                    at_inn_site(player)))
        self.client.post("/action", data={"action": "BuildInn"})
        response = self.client.post("/start/delete", data={"save_id": self.save_id})
        self.assertEqual(response.headers["Location"], "/start")
        self.assertEqual(self.client.get("/").headers["Location"], "/start")
        with transaction(self.database):
            self.assertIsNone(get_inn(self.save_id))
        self.assertEqual(self.saves(), 0)

    def test_delete_with_an_unknown_save(self):
        for data in ({}, {"save_id": "nobody"}):
            response = self.client.post("/start/delete", data=data)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.saves(), 1)

    def test_the_cookie_lasts_a_year(self):
        response = self.client.post("/start/new", data={"name": "Jan"})
        expires = parsedate_to_datetime(
            response.headers["Set-Cookie"].split("Expires=")[1].split(";")[0])
        days = (expires.timestamp() - time.time()) / DAY
        self.assertAlmostEqual(days, 365, delta=0.1)


class DataFolderTests(unittest.TestCase):
    def test_one_folder_in_the_home_directory(self):
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, HOME=home):
            del os.environ["CARAVANS_DATA"]
            folder = data_folder()
            self.assertEqual(folder, os.path.join(home, ".caravans-of-baghdad"))
            self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)

    def test_the_folder_can_be_chosen(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, CARAVANS_DATA=folder):
            self.assertEqual(data_folder(), folder)

    def test_the_app_uses_it(self):
        import app as web
        self.assertEqual(web.app.config["DATABASE"], os.path.join(_test_data.name, "game.db"))
        self.assertTrue(os.path.isfile(os.path.join(_test_data.name, "secret_key")))


class SaveTests(GameTest):
    def test_old_save_is_upgraded(self):
        player = normalize_player({"city": "Damascus", "strength": 9, "gold": 5, "health": 40})
        self.assertEqual(player["city"], "damascus")
        self.assertEqual(player["base_stats"]["strength"], 9)
        self.assertEqual((player["gold"], player["current_health"]), (5, 40))

    def test_old_reputation_becomes_local_standing_once(self):
        write_save("a", {"city": "Damascus", "reputation": 80})
        for _ in range(2):
            player, _ = load_player("a")
            self.assertNotIn("reputation", player)
            self.assertEqual(get_rep("a", "damascus"), 39)
        self.assertEqual(get_rep("a", "baghdad"), 0)

    def test_defaults_are_not_shared(self):
        new_player()["caravan"]["cargo"]["Silk"] = 1
        self.assertEqual(new_player()["caravan"]["cargo"], {})

    def test_large_save_round_trip(self):
        player = new_player()
        for _ in range(500):
            item = create_item_instance("copper_ring")
            player["owned_items"][item["instance_id"]] = item
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "game.db")
            with transaction(path):
                write_save("a", player, "hello")
            with transaction(path):
                self.assertEqual(load_save("a"), (player, "hello"))
                self.assertIsNone(load_save("b"))

    def test_failed_transaction_saves_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "game.db")
            with self.assertRaises(ZeroDivisionError), transaction(path):
                write_save("a", new_player())
                record_event("trade", "Jan bought 1 Silk.", "a", "baghdad")
                1 / 0
            with transaction(path):
                self.assertIsNone(load_save("a"))
                self.assertEqual(recent_events("baghdad"), [])


class WorldTests(GameTest):
    def test_standing_is_clamped(self):
        self.assertEqual(change_rep("a", "baghdad", -500), -100)
        self.assertEqual(change_rep("a", "baghdad", 900), 100)
        self.assertEqual(get_rep("a", "mosul"), 0)
        self.assertEqual(get_rep("b", "baghdad"), 0)

    def test_tier_boundaries(self):
        for low, high, tier in (
            (-100, -50, "Notorious"), (-49, -15, "Distrusted"), (-14, 14, "Stranger"),
            (15, 39, "Known"), (40, 74, "Respected"), (75, 100, "Honoured"),
        ):
            self.assertEqual((rep_tier(low), rep_tier(high)), (tier, tier))

    def test_gains_count_half_above_fifty(self):
        self.assertEqual(change_rep("a", "baghdad", 49), 49)
        self.assertEqual(change_rep("a", "baghdad", 3), 51)
        self.assertEqual(change_rep("a", "baghdad", 1), 51)
        self.assertEqual(change_rep("a", "baghdad", 1), 52)
        self.assertEqual(change_rep("a", "baghdad", -2), 50)

    def test_crossing_a_tier_writes_an_event(self):
        change_rep("a", "baghdad", 14, name="Jan")
        self.assertEqual(recent_events("baghdad"), [])
        change_rep("a", "baghdad", 1, name="Jan")
        change_rep("a", "baghdad", 1, name="Jan")
        events = recent_events("baghdad")
        self.assertEqual([e["summary"] for e in events], ["Jan is now Known in Baghdad."])
        self.assertEqual(events[0]["kind"], "rep_tier")

    def test_recent_events_limit_order_and_city(self):
        for number in range(12):
            record_event("trade", f"Event {number}", city_id="baghdad", data={"n": number})
        record_event("trade", "Elsewhere", city_id="mosul")
        record_event("fight", "On the road", road_id=road_id("mosul", "baghdad"))
        events = recent_events("baghdad")
        self.assertEqual([e["data"]["n"] for e in events], list(range(11, 1, -1)))
        self.assertEqual(len(recent_events("baghdad", limit=3)), 3)


if __name__ == "__main__":
    unittest.main()
