"""The city maps: what is where, and simple drawings seen from above.

Everything is drawn in a box of 640 by 520. Each city has its own colours and
outline. The buildings share their shapes, so the places are easy to recognise.
"""

from functools import lru_cache
from math import cos, degrees, pi, sin

WIDTH, HEIGHT = 640, 520

PLACES = ("souq", "coffee", "inn", "special", "gate")
PLACE_NAMES = {
    "souq": "Souq",
    "coffee": "Coffee house",
    "inn": "Caravanserai",
    "gate": "City gate",
}
SPECIAL_NAMES = {
    "baghdad": "Library",
    "damascus": "Bladesmith",
    "aleppo": "Khan",
    "mosul": "Bridge",
}

SPOTS = {
    "baghdad": {"special": (300, 112), "souq": (172, 205), "coffee": (424, 205),
                "inn": (300, 332), "gate": (300, 446)},
    "damascus": {"special": (490, 160), "souq": (310, 160), "coffee": (150, 160),
                 "inn": (200, 330), "gate": (430, 436)},
    "aleppo": {"special": (320, 98), "souq": (150, 225), "coffee": (486, 225),
               "inn": (320, 345), "gate": (320, 453)},
    "mosul": {"special": (512, 235), "souq": (122, 140), "coffee": (290, 140),
              "inn": (225, 295), "gate": (225, 438)},
}

COLOURS = {
    "baghdad": {"land": "#ecd6a0", "ground": "#e6cc92", "shadow": "#bd9d5f",
                "wall": "#a9763c", "tower": "#c8965a", "edge": "#8a5d2c",
                "roofs": ("#f4e3b8", "#efd9a4", "#f8ebc8"), "accent": "#1b6b6a",
                "light": "#3f9b97", "house": "#d9a566", "inn": "#c98f55",
                "awnings": ("#a63d2f", "#1b6b6a", "#c98a2b", "#7a3f66")},
    "damascus": {"land": "#a9c08a", "ground": "#e9e4d2", "shadow": "#b9b299",
                 "wall": "#b5ab8e", "tower": "#d5ccb2", "edge": "#857b60",
                 "roofs": ("#faf7ec", "#f1ecdc", "#e2dcc6"), "accent": "#2f6b3f",
                 "light": "#5f9a63", "house": "#d8c79c", "inn": "#c3ae80",
                 "awnings": ("#2f6b3f", "#b5553c", "#d0a03a", "#4d7f8a")},
    "aleppo": {"land": "#cfc4b4", "ground": "#ddd8ce", "shadow": "#a59f95",
               "wall": "#7d7b78", "tower": "#a3a09b", "edge": "#565452",
               "roofs": ("#c9785a", "#efeae1", "#d58f72"), "accent": "#96432a",
               "light": "#c4694a", "house": "#c9b9a2", "inn": "#b0a492",
               "awnings": ("#96432a", "#5d6b78", "#c99a4a", "#6f4a5c")},
    "mosul": {"land": "#dcc7a4", "ground": "#ead9bb", "shadow": "#b79c74",
              "wall": "#8d6846", "tower": "#b08a62", "edge": "#664830",
              "roofs": ("#f3e6cd", "#cfa67c", "#e6cfa9"), "accent": "#2a5b8c",
              "light": "#5c8fbf", "house": "#cf9f70", "inn": "#b98456",
              "awnings": ("#2a5b8c", "#b0603a", "#d2a347", "#5b7f6b")},
}


def place_name(city_id, place):
    return SPECIAL_NAMES[city_id] if place == "special" else PLACE_NAMES[place]


def tag_width(name):
    return len(name) * 13 + 26


def _rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" {extra}/>'


def _circle(x, y, r, fill, extra=""):
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:g}" fill="{fill}" {extra}/>'


def _tree(x, y, r=13):
    return (
        _circle(x + 4, y + 5, r, "#00000022")
        + _circle(x, y, r, "#5d8a4a")
        + _circle(x - 3, y - 3, r * 0.4, "#7ba765")
    )


def _tower(x, y, colours):
    return _circle(x, y, 9, colours["tower"], f'stroke="{colours["edge"]}" stroke-width="2"')


def _roof(x, y, turn, number, colours):
    w, h = 17 + number * 7 % 8, 15 + number * 5 % 7
    return (
        f'<g transform="translate({x:.1f} {y:.1f}) rotate({turn:.1f})">'
        + _rect(-w / 2 + 3, -h / 2 + 3, w, h, colours["shadow"])
        + _rect(-w / 2, -h / 2, w, h, colours["roofs"][number % 3])
        + "</g>"
    )


def _roofs(city_id, spots_on_map):
    """Houses wherever no place, label or street is in the way."""
    drawn = []
    for x, y, turn in spots_on_map:
        near_place = any(
            abs(x - px) < 76 and -58 < y - py < 74
            or abs(x - px) < 104 and 22 < y - py < 78
            for px, py in SPOTS[city_id].values()
        )
        if not near_place:
            drawn.append(_roof(x, y, turn, len(drawn), COLOURS[city_id]))
    return "".join(drawn)


def _grid(left, top, right, bottom, step=30):
    return [
        (x + (y // step % 2) * 5, y, (x * 7 + y * 3) % 9 - 4)
        for y in range(top, bottom, step)
        for x in range(left, right, step)
    ]


def _baghdad(c):
    river = (
        '<path d="M560-10C500 90 610 170 565 270S520 430 600 530H650V-10Z" fill="#3b8c9c"/>'
        '<path d="M578-10C520 90 630 170 585 270S540 430 620 530" fill="none" '
        'stroke="#6fb3bd" stroke-width="5"/>'
    )
    trees = "".join(_tree(x, y) for x, y in (
        (528, 60), (542, 150), (548, 330), (535, 410), (70, 60), (48, 400), (90, 452)))
    wall = (
        '<path d="M288 440h24l14 90h-52z" fill="#d9bd80"/>'
        + _circle(306, 248, 214, c["shadow"]) + _circle(300, 240, 212, c["wall"])
        + _circle(300, 240, 198, c["ground"])
    )
    towers = "".join(
        _tower(300 + 205 * cos(i * pi / 14 + 0.11), 240 + 205 * sin(i * pi / 14 + 0.11), c)
        for i in range(28))
    houses = [
        (300 + r * cos(i * 2 * pi / n + r), 240 + r * sin(i * 2 * pi / n + r),
         degrees(i * 2 * pi / n + r) % 360 + 90)
        for r, n in ((176, 40), (146, 32), (92, 20)) for i in range(n)
    ]
    houses = [h for h in houses if abs(h[0] - 300) > 20]
    garden = (
        _circle(300, 226, 26, "#cfae6d") + _circle(300, 226, 21, "#6f9a57")
        + _circle(300, 226, 9, "#5fb0b5", 'stroke="#f4e3b8" stroke-width="3"')
    )
    return river + trees + wall + towers + _roofs("baghdad", houses) + garden


def _damascus(c):
    fields = "".join(
        _rect(x, y, w, h, colour, 'rx="8"')
        for x, y, w, h, colour in (
            (8, 40, 38, 110, "#8fb072"), (8, 170, 38, 130, "#c3cf8f"),
            (8, 320, 38, 150, "#8fb072"), (596, 60, 38, 140, "#c3cf8f"),
            (596, 220, 38, 120, "#8fb072"), (596, 360, 38, 130, "#c3cf8f")))
    stream = (
        '<path d="M-10 26C120 4 240 44 360 22S560 8 650 30" fill="none" '
        'stroke="#5a9fae" stroke-width="16"/>'
    )
    wall = (
        '<path d="M416 430h28l12 100h-52z" fill="#d6cba6"/>'
        + _rect(68, 64, 520, 382, "#00000022", 'rx="16"')
        + _rect(60, 56, 520, 382, c["wall"], 'rx="16"')
        + _rect(74, 70, 492, 354, c["ground"], 'rx="8"')
        + _rect(74, 244, 492, 22, "#d8d0b6")  # the straight street
    )
    towers = "".join(
        _tower(x, y, c) for x in range(67, 580, 101) for y in (63, 431) if (x, y) != (471, 431)
        and not (y == 431 and abs(x - 430) < 45)
    ) + "".join(_tower(x, y, c) for x in (67, 573) for y in (155, 247, 339))
    houses = [h for h in _grid(96, 92, 560, 420) if not 228 < h[1] < 282]
    gardens = "".join(_tree(x, y, 12) for x, y in (
        (330, 300), (362, 312), (394, 300), (330, 338), (362, 350), (394, 338),
        (28, 72), (28, 118), (28, 230), (28, 372), (28, 430),
        (614, 100), (614, 160), (614, 280), (614, 400), (614, 456)))
    lawn = _rect(308, 280, 108, 90, "#a9c08a", 'rx="10"')
    houses = [h for h in houses if not (290 < h[0] < 434 and 268 < h[1] < 386)]
    return fields + stream + wall + towers + _roofs("damascus", houses) + lawn + gardens


def _ellipse(x, y, rx, ry, fill):
    return f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{fill}"/>'


def _aleppo(c):
    hills = (
        _ellipse(40, 40, 130, 60, "#c2b6a4") + _ellipse(610, 60, 110, 70, "#c2b6a4")
        + _ellipse(20, 490, 150, 60, "#c2b6a4") + _ellipse(620, 480, 120, 60, "#c2b6a4")
    )
    trees = "".join(_tree(x, y, 10) for x, y in (
        (40, 120), (62, 400), (110, 452), (590, 140), (585, 400), (540, 455)))
    wall = (
        '<path d="M308 445h24l14 85h-52z" fill="#bfb29d"/>'
        + _ellipse(326, 255, 272, 206, "#00000022") + _ellipse(320, 248, 272, 206, c["wall"])
        + _ellipse(320, 248, 257, 191, c["ground"])
    )
    towers = "".join(
        _tower(320 + 264 * cos(i * pi / 14 + 0.11), 248 + 198 * sin(i * pi / 14 + 0.11), c)
        for i in range(28))
    houses = [
        (320 + rx * cos(i * 2 * pi / n), 248 + ry * sin(i * 2 * pi / n), (i * 37) % 24 - 12)
        for rx, ry, n in ((232, 168, 42), (198, 138, 34), (120, 100, 20)) for i in range(n)
    ]
    houses = [h for h in houses if not (abs(h[0] - 320) < 84 and abs(h[1] - 235) < 66)]
    citadel = (
        _ellipse(320, 236, 70, 52, "#b9ad98") + _ellipse(320, 234, 58, 42, "#a89b84")
        + _ellipse(320, 232, 44, 31, c["wall"]) + _ellipse(320, 231, 37, 25, "#e6e0d4")
        + _rect(302, 220, 16, 13, c["accent"]) + _rect(323, 226, 20, 13, c["tower"])
        + "".join(_tower(320 + 40 * cos(a), 232 + 28 * sin(a), c)
                  for a in (0.4, 1.2, 1.95, 2.7, 3.6, 4.7, 5.8))
    )
    return hills + trees + wall + towers + _roofs("aleppo", houses) + citadel


def _mosul(c):
    outline = "M52 62L380 44Q424 130 408 235Q398 350 420 420L240 438L64 430Q34 250 52 62Z"
    river = (
        '<path d="M430-10C470 120 440 200 446 260S420 430 470 530H610C570 420 590 330 '
        '584 250S610 110 560-10Z" fill="#3f78a8"/>'
        '<path d="M470-10C508 120 480 200 486 260S462 430 510 530M530-10C570 110 545 '
        '190 548 250S535 420 572 530" fill="none" stroke="#79a8cc" stroke-width="4"/>'
    )
    banks = "".join(_tree(x, y, 12) for x, y in (
        (622, 60), (616, 140), (620, 330), (612, 410), (626, 470), (24, 60), (20, 470), (120, 480)))
    wall = (
        '<path d="M212 430h26l12 100h-50z" fill="#cbb185"/>'
        f'<path d="{outline}" fill="#00000022" transform="translate(7 8)"/>'
        f'<path d="{outline}" fill="{c["ground"]}" stroke="{c["wall"]}" stroke-width="15" '
        'stroke-linejoin="round"/>'
    )
    towers = "".join(_tower(x, y, c) for x, y in (
        (52, 62), (134, 57), (216, 53), (298, 48), (380, 44), (412, 145), (406, 320),
        (420, 420), (330, 429), (140, 434), (64, 430), (46, 185), (48, 310)))
    houses = [h for h in _grid(78, 84, 396, 415)]
    return river + banks + wall + towers + _roofs("mosul", houses)


def _souq(c):
    stalls = []
    for i, colour in enumerate(c["awnings"]):
        stripes = "".join(
            _rect(0, j * 9, 23, 9, "#fbf0d0" if j % 2 else colour) for j in range(6))
        stalls.append(
            f'<g transform="translate({-52 + i * 27} {-22 if i % 2 else -34})">'
            + _rect(4, 5, 23, 54, c["shadow"]) + stripes + "</g>")
    return "".join(stalls)


def _coffee(c):
    tables = "".join(
        _circle(x, y, 7, "#7a4a24") + _circle(x, y, 3, "#fbf0d0")
        for x, y in ((-20, -15), (2, -12), (21, -16), (-12, 5), (14, 4)))
    return (
        _rect(-44, -34, 96, 66, c["shadow"]) + _rect(-48, -39, 96, 66, c["house"])
        + _rect(-34, -27, 68, 42, "#f3dfae") + tables
    )


def _inn(c):
    rooms = "".join(
        _rect(x, y, 12, 8, c["edge"]) for x in (-42, -24, -6, 12, 30) for y in (-36, 20))
    return (
        _rect(-47, -35, 102, 72, c["shadow"]) + _rect(-51, -40, 102, 72, c["inn"])
        + _rect(-31, -24, 62, 40, c["ground"]) + rooms + _rect(-9, -10, 18, 12, "#5fb0b5")
        + '<path d="M-24-12q5-9 10 0v9h-10zM15 0q5-9 10 0v9h-10z" fill="#9a6a35"/>'
    )


def _gate(c):
    return (
        _rect(-38, -20, 26, 36, c["edge"], 'rx="4"') + _rect(12, -20, 26, 36, c["edge"], 'rx="4"')
        + _rect(-34, -16, 18, 24, c["tower"]) + _rect(16, -16, 18, 24, c["tower"])
        + _rect(-12, -12, 24, 22, "#4a3420")
    )


def _library(c):
    return (
        _rect(-54, -32, 112, 70, c["shadow"]) + _rect(-58, -37, 112, 70, "#f8ebc8")
        + _rect(-50, -29, 96, 54, "none", f'stroke="{c["accent"]}" stroke-width="3"')
        + _circle(-2, -2, 25, c["accent"])
        + f'<path d="M-2-27a25 25 0 0 0-8 48.500a32 32 0 0 1 8-48.500" fill="{c["light"]}"/>'
        + _circle(-2, -2, 4, "#e9c46a") + _circle(-42, -21, 7, c["accent"])
        + _circle(38, -21, 7, c["accent"])
    )


def _bladesmith(c):
    return (
        _rect(-46, -34, 98, 68, c["shadow"]) + _rect(-50, -39, 98, 68, "#8d8672")
        + _rect(-42, -31, 46, 52, "#6d6757") + _circle(-19, -5, 15, "#3b332a")
        + _circle(-19, -5, 10, "#e0702a") + _circle(-19, -5, 5, "#ffd27a")
        + '<path d="M15 18L36-26q4-5 4 2L22 21z" fill="#e8eef0" stroke="#5a6468" stroke-width="1.500"/>'
        + '<path d="M10 13l16 8-2 4-16-8z" fill="#5b3b1a"/>'
    )


def _khan(c):
    arches = "".join(
        _rect(x, y, 13, 10, c["edge"], 'rx="4"') for x in (-46, -28, -10, 8, 26) for y in (-36, 20))
    bales = "".join(
        _rect(x, y, 13, 10, colour, 'rx="3"') for x, y, colour in (
            (-24, -16, c["accent"]), (-8, -18, "#c99a4a"), (9, -15, "#5d6b78"),
            (-17, -2, "#c99a4a"), (1, -1, c["light"])))
    return (
        _rect(-52, -35, 112, 72, c["shadow"]) + _rect(-56, -40, 112, 72, c["light"])
        + _rect(-34, -22, 66, 38, "#efeae1") + arches + bales
    )


def _bridge(c):
    boats = "".join(
        f'<ellipse cx="{x}" cy="0" rx="9" ry="27" fill="#5b3b22"/>' for x in range(-54, 72, 21))
    planks = "".join(_rect(x, -11, 2, 22, "#9b7347") for x in range(-86, 88, 9))
    return boats + _rect(-90, -11, 180, 22, "#d2a873") + planks


_BUILDINGS = {"souq": _souq, "coffee": _coffee, "inn": _inn, "gate": _gate}
_SPECIAL = {
    "baghdad": _library, "damascus": _bladesmith, "aleppo": _khan, "mosul": _bridge,
}
_BACKGROUND = {
    "baghdad": _baghdad, "damascus": _damascus, "aleppo": _aleppo, "mosul": _mosul,
}


@lru_cache(maxsize=None)
def city_map(city_id):
    """{"land", "accent", "background" (SVG), "places": [...]} for the city page."""
    colours = COLOURS[city_id]
    places = []
    for place in PLACES:
        name = place_name(city_id, place)
        x, y = SPOTS[city_id][place]
        draw = _SPECIAL[city_id] if place == "special" else _BUILDINGS[place]
        places.append(
            {"id": place, "name": name, "x": x, "y": y, "art": draw(colours),
             "tag_width": tag_width(name)}
        )
    return {
        "land": colours["land"],
        "accent": colours["accent"],
        "background": _BACKGROUND[city_id](colours),
        "places": places,
    }
