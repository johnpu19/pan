"""Reading the text files that anyone may edit: people.toml and campfire.toml.

A mistake in a file never stops the game. It becomes a sentence that says what
to fix, and everything that is right still works.
"""

import os
import string
import tomllib

_cache = {}


def load(path, check):
    """Returns (entries, problems) from check(data). Read again only after a change."""
    try:
        stamp = os.stat(path).st_mtime_ns
        if _cache.get(path, (None,))[0] != stamp:
            with open(path, "rb") as file:
                _cache[path] = (stamp, check(tomllib.load(file)))
        return _cache[path][1]
    except FileNotFoundError:
        return [], ["The file is missing."]
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return [], [f"The file cannot be read: {error}."]


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def word_problem(text, allowed, when):
    """What is wrong with the {words} in this text, or None."""
    try:
        parts = list(string.Formatter().parse(text))
    except ValueError:
        return f'the braces do not match in "{text}".'
    for _, word, spec, conversion in parts:
        if word is None:
            continue
        if word not in allowed or spec or conversion:
            return f'{{{word}}} cannot be used with when = "{when}" (in "{text}").'
    return None
