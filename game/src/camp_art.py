"""The night scene at the campfire: stars, dunes and a fire, drawn once per kind."""

import random
from functools import lru_cache

WIDTH, HEIGHT = 640, 420


def _stars():
    dice = random.Random("the same sky every night")
    return "".join(
        f'<circle cx="{dice.randint(6, WIDTH - 6)}" cy="{dice.randint(6, 235)}" '
        f'r="{dice.choice((0.8, 1, 1, 1.4, 2))}" opacity="{dice.choice((0.5, 0.7, 1))}"/>'
        for _ in range(95)
    )


def _camel(x, y, size, flip=False):
    """Lying down, seen from the side."""
    return (
        f'<g transform="translate({x} {y}) scale({-size if flip else size} {size})" fill="#17131f">'
        '<path d="M-46 0Q-50-22-30-26Q-16-54-2-28Q14-32 22-18Q32-18 34-40L36-50'
        'Q46-56 54-48L56-42L46-40Q46-12 30 0Z"/></g>'
    )


def _person(x, y, flip=False):
    """Sitting, wrapped in a cloak, lit from the fire's side."""
    return (
        f'<g transform="translate({x} {y}) scale({-1 if flip else 1} 1)">'
        '<path d="M-22 0Q-22-38 0-44Q20-36 26 0Z" fill="#3a2a35"/>'
        '<path d="M4-43Q20-36 26 0L16 0Q16-30 4-43Z" fill="#b5652f"/>'
        '<circle cx="2" cy="-52" r="11" fill="#5b3a30"/>'
        '<path d="M-10-54Q-6-68 6-64Q15-60 13-53Q2-58-10-54Z" fill="#d9c8a0"/></g>'
    )


def _fire(x, y):
    return (
        f'<circle cx="{x}" cy="{y - 14}" r="150" fill="url(#glow)"/>'
        f'<g transform="translate({x} {y})">'
        '<path d="M-26 4L22-8M-22-8L26 4" stroke="#4a2c1a" stroke-width="8" stroke-linecap="round"/>'
        '<g class="flames"><path d="M-18-4Q-24-28-6-44Q-6-32 2-28Q4-48 0-62Q24-40 18-4Z" fill="#e8702a"/>'
        '<path d="M-10-4Q-14-20-2-32Q0-20 6-18Q8-26 7-32Q16-18 10-4Z" fill="#ffc94d"/></g></g>'
    )


def _far_lamps():
    """The silent caravan on the horizon, for strange nights."""
    return "".join(
        f'<circle cx="{x}" cy="{246 + (x // 24 % 3) * 2}" r="2.4" fill="#bfe6e0"/>'
        for x in range(330, 600, 24)
    )


@lru_cache(maxsize=None)
def night_scene(kind):
    """The inside of an SVG of WIDTH by HEIGHT."""
    company = _person(412, 356, flip=True) if kind in ("story", "stranger") else ""
    strange = _far_lamps() if kind == "strange" else ""
    return (
        '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#0d1330"/><stop offset="1" stop-color="#3d3560"/></linearGradient>'
        '<radialGradient id="glow"><stop offset="0" stop-color="#ffb04d" stop-opacity="0.55"/>'
        '<stop offset="1" stop-color="#ffb04d" stop-opacity="0"/></radialGradient></defs>'
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#sky)"/>'
        f'<g fill="#fff6dc">{_stars()}</g>'
        '<path d="M520 48A30 30 0 1 0 546 96A25 25 0 1 1 520 48Z" fill="#f4e7bd"/>'
        '<path d="M0 262Q120 214 250 254T480 240T640 262V420H0Z" fill="#4a3d5c"/>'
        f"{strange}"
        '<path d="M0 306Q150 250 310 298T640 284V420H0Z" fill="#5d4553"/>'
        '<path d="M0 342Q180 316 340 334T640 326V420H0Z" fill="#7a5748"/>'
        f"{_camel(118, 340, 1.15)}{_camel(548, 334, 0.9, flip=True)}"
        f"{_fire(320, 368)}{_person(226, 362)}{company}"
    )
