"""Run from the game folder with: python -m unittest src.tests"""

import os
import tempfile
import unittest
from unittest.mock import patch

from .actions import handle_action
from .combat import fight
from .data import CITIES, SPECIALTIES
from .items import create_item_instance
from .levels import add_xp
from .map import MAP
from .money import format_money
from .player import create_new_player, normalize_player
from .storage import load_save, write_save
from .utils import compute_total_stats, get_market, get_trade_bonus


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


class StatsTests(unittest.TestCase):
    def test_gear_changes_derived_stats(self):
        player = create_new_player()
        before = compute_total_stats(player)
        player = give_and_equip(player, "leather_vest")
        player = give_and_equip(player, "leather_hood")
        after = compute_total_stats(player)
        self.assertEqual(after["max_health"], before["max_health"] + 10)
        self.assertEqual(after["hit_chance"], before["hit_chance"] + 4)
        self.assertGreater(after["dodge_chance"], before["dodge_chance"])

    def test_intellect_gear_raises_trade_bonus(self):
        player = create_new_player()
        before = get_trade_bonus(player)
        self.assertGreater(get_trade_bonus(give_and_equip(player, "silver_ring")), before)

    def test_unequip_clamps_health(self):
        player = give_and_equip(create_new_player(), "leather_vest")
        player["current_health"] = 110
        _, player = handle_action("Unequip", player, item_name="chest")
        self.assertEqual(player["current_health"], 100)

    def test_new_character_can_beat_mercenary(self):
        wins = sum(fight(create_new_player(), "Mercenary")[0] for _ in range(300))
        self.assertGreater(wins, 150)


class EconomyTests(unittest.TestCase):
    def test_no_profit_within_one_city_at_any_bonus(self):
        for city in CITIES:
            for reputation in range(0, 120):
                player = create_new_player()
                player.update(city=city, reputation=reputation)
                for prices in get_market(player).values():
                    self.assertLess(prices["sell"], prices["buy"])

    def test_every_road_pays_a_new_player(self):
        for city, data in MAP.items():
            for destination in data["connections"]:
                player = create_new_player()
                player["city"] = city
                buy = get_market(player)
                player["city"] = destination
                sell = get_market(player)
                self.assertTrue(any(sell[g]["sell"] > buy[g]["buy"] for g in buy),
                                f"{city} to {destination}")

    def test_specialties_cover_all_cities(self):
        self.assertEqual(set(SPECIALTIES), set(MAP))

    def test_pack_limit_and_camel_overflow(self):
        player = create_new_player()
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

    def test_training_and_rest_cost_money(self):
        player = create_new_player()
        player["current_health"] = 10
        _, player = handle_action("Train", player, "strength")
        self.assertEqual(player["gold"], 70)
        _, player = handle_action("Rest", player)
        self.assertEqual((player["gold"], player["current_health"]), (60, 60))

    def test_no_rest_on_the_road(self):
        player = on_the_road(create_new_player())
        player["travel"]["encounter"] = None
        player["current_health"] = 10
        _, player = handle_action("Rest", player)
        self.assertEqual((player["gold"], player["current_health"]), (100, 10))

    def test_broke_and_wounded_player_gets_help(self):
        player = create_new_player()
        player.update(gold=0, current_health=1)
        _, player = handle_action("Visit Healer", player)
        self.assertEqual((player["gold"], player["current_health"]), (0, 30))

    def test_money_format(self):
        self.assertEqual(format_money(0), "0 dirhams")
        self.assertEqual(format_money(21), "1 dinar 1 dirham")
        self.assertEqual(format_money(100), "5 dinars")


class RoadTests(unittest.TestCase):
    def setUp(self):
        self.player = on_the_road(create_new_player())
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
        with patch("src.encounters.fight", return_value=(False, [])):
            _, player = handle_action("RoadFight", self.player)
        self.assertEqual(player["gold"], 80)
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 4})
        self.assertEqual(player["trade_inventory"]["Silk"], 5)

    def test_failed_escape(self):
        with patch("src.encounters.random.randint", return_value=100):
            _, player = handle_action("RoadFlee", self.player)
        self.assertEqual(player["caravan"]["cargo"], {"Silk": 6})
        self.assertEqual(player["current_health"], 80)


class LevelTests(unittest.TestCase):
    def test_levels_unlock_camels_escorts_and_desert_track(self):
        player = create_new_player()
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


class SaveTests(unittest.TestCase):
    def test_old_save_is_upgraded(self):
        player = normalize_player({"city": "Damascus", "strength": 9, "gold": 5, "health": 40})
        self.assertEqual(player["city"], "damascus")
        self.assertEqual(player["base_stats"]["strength"], 9)
        self.assertEqual((player["gold"], player["current_health"]), (5, 40))

    def test_defaults_are_not_shared(self):
        create_new_player()["caravan"]["cargo"]["Silk"] = 1
        self.assertEqual(create_new_player()["caravan"]["cargo"], {})

    def test_large_save_round_trip(self):
        player = create_new_player()
        for _ in range(500):
            item = create_item_instance("copper_ring")
            player["owned_items"][item["instance_id"]] = item
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "game.db")
            write_save(path, "a", player, "hello")
            self.assertEqual(load_save(path, "a"), (player, "hello"))
            self.assertIsNone(load_save(path, "b"))


if __name__ == "__main__":
    unittest.main()
