"""Caravanserais: one inn per player, halfway along a road they choose."""


def halfway(distance):
    """The step of a journey that ends at the road's halfway point."""
    return (distance + 1) // 2


def at_halfway(player):
    travel = player["travel"]
    return travel["active"] and travel["progress"] == halfway(travel["distance"])
