# Caravans of Baghdad

A browser game about a merchant on medieval trade routes between Baghdad, Damascus,
Aleppo and Mosul: trade, travel, fight, build an inn, meet people. Flask, Jinja and
SQLite, no JavaScript framework. Local play only: it needs real logins before going online.
`NEXT.md` and `CARAVANSERAI.md` hold the designs and mark what is built.

## Design rules
1. Many paths (trade, fight, politics, building). None is required.
2. No chores: no daily duties, collect buttons, streaks or limited-time rewards. What
   accrues is worked out from timestamps when the player looks, and is capped.
3. A new system must be understandable in about a minute.
4. Levels and standing open doors, never add combat stats. Veterans cannot flatten newcomers.
5. Money always has something interesting to buy.
6. Theme: the Arab world, medieval trade routes. 20 dirhams = 1 dinar.
7. Keep screens uncluttered: one panel at a time, no badges or pop-ups, works on a phone.

## Run and test (from `game/`)
- First time, from the repo root: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Game: `../.venv/bin/python -m flask --app app run --port 5001`, then http://127.0.0.1:5001
  (macOS uses port 5000). Restart it after changing Python code.
- Tests: `../.venv/bin/python -m unittest src.tests`
- Real saves are in `~/.caravans-of-baghdad`. Never touch them: set `CARAVANS_DATA` to a
  temporary folder for experiments. The tests do this themselves.

## Files in `game/`
- `app.py`: pages and routes. `templates/`: one file per page, `_*.html` are parts, `base.html` has the CSS.
- `people.toml`, `campfire.toml`, `recipes.toml`, `artifacts.toml`: people, scenes,
  recipes and artifacts, for editing without code.

In `src/`:
- `actions.py`: every player action goes through `handle_action`; trading, rest, training
- `storage.py`: tables, transactions, deleting a save; `player.py`: defaults and old saves
- `world.py`: events and standing; `roads.py`: danger; `prices.py`: moving prices
- `data.py`, `map.py`, `items.py`, `enemies.py`, `levels.py`, `stats.py`: the numbers
- `utils.py`: total stats and market prices; `money.py`: dirhams as text
- `travel.py`, `travel_events.py`, `encounters.py`, `combat.py`: journeys and fights
- `bandits.py`, `stolen.py`, `contracts.py`: named bandits, stolen goods, notice board
- `caravan.py`, `inventory_service.py`, `warehouse.py`: cargo, items, storage in Aleppo
- `crafting.py`, `herbs.py`, `recipes.py`: own gear; remedies; reading `recipes.toml`
- `artifacts.py`, `ruins.py`: rare finds with one effect; ruins on the road
- `caravanserai.py`, `rooms.py`: the player's inn; `activities.py`: things to do in a city
- `people.py`, `campfire.py`, `text_files.py`: read and use the two `.toml` files
- `journal.py`: events as a story; `city_art.py`, `camp_art.py`: SVG; `tests.py`: all tests

## How we work
- Plan first: show a short plan before editing. One phase at a time; ask before extras.
- New branch from an up-to-date `main` (`claude.<topic>`), small commits, never straight
  to `main`. Push and merge only when the owner says so.
- Read the code first and follow its patterns. Plain SQL that would also run on Postgres.
  Tables that belong to a player carry `player_id` and are cleared in `delete_save`.
- `events` is append-only. No background jobs. Old saves must keep loading.
- Every new rule gets a test. Before reporting: the full suite, a random simulation of a
  few thousand actions, and a look at changed pages at desktop and phone width.

## Where we are (2026-12-25)
Crafting, herbs and artifacts are merged into `main` and pushed. The owner is playing
them now. Prices and find chances are first guesses, to be tuned from what feels off:
- `data.py`: material prices, Perfume; `crafting.py`: what loot breaks into
- `herbs.py`: `HERB_CHANCE`, `HAKIM_COST`; `artifacts.py`: `CHANCES`, `VALUE`; `ruins.py`: `FINDS`

Decisions to keep:
- Materials have one fixed price and cannot be sold back. Crafted gear sells for half its
  materials and breaks down into at most half, so crafting never makes a profit.
- A recipe can at most match the best loot for its slot; `recipes.py` checks the file.
- Crafted gear, remedies and artifacts are copies inside the save, so editing a `.toml`
  never changes or breaks what a player owns. Use `item_template(item)`, not `get_template`.
- Artifacts never touch combat and cannot be swapped while robbers block the road.
- "Sell all loot" sells only ordinary loot, never crafted gear or artifacts.
- Chance finds roll their own `_dice`, so they never change other rolls in the tests.

Ideas not started, only when the owner asks (details in `NEXT.md`): things to buy such as
a well, a poet, camel breeds and titles (3D); what standing unlocks, with a black market
(3C); city moods (3A); escort and message contracts (3F); Baghdad's bookseller (3E).
Town houses, outposts and troops (3G) are best skipped: the caravanserai covers them.
