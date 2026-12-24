class Enemy:
    def __init__(
        self,
        name,
        max_health,
        damage_min,
        damage_max,
        armor=0,
        hit_chance=80,
        dodge_chance=5,
        gold_min=15,
        gold_max=40,
        xp=10,
    ):
        self.name = name
        self.kind = name  # decides the loot, also when a bandit has his own name
        self.max_health = max_health
        self.health = max_health
        self.damage_min = damage_min
        self.damage_max = damage_max
        self.armor = armor
        self.hit_chance = hit_chance
        self.dodge_chance = dodge_chance
        self.gold_min = gold_min
        self.gold_max = gold_max
        self.xp = xp


def generate_bandit():
    return Enemy(
        name="Desert Bandit",
        max_health=35,
        damage_min=3,
        damage_max=6,
        armor=0,
        hit_chance=78,
        dodge_chance=8,
        gold_min=10,
        gold_max=25,
    )


def generate_mercenary():
    return Enemy(
        name="Mercenary",
        xp=20,
        max_health=50,
        damage_min=5,
        damage_max=8,
        armor=2,
        hit_chance=82,
        dodge_chance=5,
        gold_min=20,
        gold_max=40,
    )


def generate_rival_trader():
    return Enemy(
        name="Rival Trader",
        max_health=30,
        damage_min=2,
        damage_max=5,
        armor=0,
        hit_chance=75,
        dodge_chance=4,
        gold_min=25,
        gold_max=50,
    )


def generate_nomad_warrior():
    return Enemy(
        name="Nomad Warrior",
        xp=15,
        max_health=45,
        damage_min=4,
        damage_max=7,
        armor=1,
        hit_chance=80,
        dodge_chance=7,
        gold_min=18,
        gold_max=35,
    )


def generate_ayyar():
    return Enemy(
        name="Ayyar",
        xp=15,
        max_health=28,
        damage_min=6,
        damage_max=10,
        armor=0,
        hit_chance=88,
        dodge_chance=15,
        gold_min=30,
        gold_max=60,
    )


def generate_ghul():
    return Enemy(
        name="Ghul",
        xp=25,
        max_health=50,
        damage_min=4,
        damage_max=8,
        armor=1,
        hit_chance=78,
        dodge_chance=5,
        gold_min=15,
        gold_max=45,
    )


ENEMY_GENERATORS = {
    "Desert Bandit": generate_bandit,
    "Mercenary": generate_mercenary,
    "Rival Trader": generate_rival_trader,
    "Nomad Warrior": generate_nomad_warrior,
    "Ayyar": generate_ayyar,
    "Ghul": generate_ghul,
}


def with_article(enemy_name):
    return ("an " if enemy_name[0] in "AEIOU" else "a ") + enemy_name


def a_foe(name):
    """"a Desert Bandit", but just "Zahir the Grey" for someone with a name."""
    return with_article(name) if name in ENEMY_GENERATORS else name


def the_foe(name):
    """"the Desert Bandit", but just "Zahir the Grey"."""
    return f"the {name}" if name in ENEMY_GENERATORS else name


def foe_first(name):
    """the_foe for the start of a sentence."""
    return f"The {name}" if name in ENEMY_GENERATORS else name


# The ghul is only met on the road.
CITY_ENEMIES = [name for name in ENEMY_GENERATORS if name != "Ghul"]

LOOT_TABLES = {
    "Ghul": ["guards_ring", "silver_ring", "steel_saber"],
    "Desert Bandit": ["rusty_dagger", "copper_ring", "leather_hood"],
    "Mercenary": ["iron_scimitar", "chain_shirt", "warriors_ring", "iron_helm"],
    "Rival Trader": ["silver_ring", "golden_ring", "merchants_coat"],
    "Nomad Warrior": ["nomad_spear", "leather_vest", "nomad_wrap"],
    "Ayyar": ["rusty_dagger", "leather_hood", "golden_ring", "nomad_wrap"],
}
