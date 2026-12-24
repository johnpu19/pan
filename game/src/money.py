"""Money is stored as a whole number of dirhams (the player's "gold" field)."""

DIRHAMS_PER_DINAR = 20


def format_money(amount):
    dinars, dirhams = divmod(int(amount), DIRHAMS_PER_DINAR)
    parts = []

    if dinars:
        parts.append(f"{dinars} dinar{'s' if dinars != 1 else ''}")
    if dirhams or not dinars:
        parts.append(f"{dirhams} dirham{'s' if dirhams != 1 else ''}")

    return " ".join(parts)
