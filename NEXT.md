# NEXT.md: instructions for Claude Code

Do not start anything marked [not built] unless the owner asks.

Status on 2026-12-24. Every heading below carries one of these marks, and a
"Status" line says what differs from the text. Where they differ, the code is
right and the text is the original idea.

- **[built]**: Phase 1, Phase 2, 3B roads that remember
- **[partly built]**: 3A rumours, 3C standing, 3D shops, 3E city activities,
  3F contracts, 3G bases (as the caravanserai, see CARAVANSERAI.md)
- **[not built]**: everything the Status lines name as missing

Also built, from later requests: moving prices, named bandits and stolen goods,
saves with a start screen, the city maps, the people in `game/people.toml`, the
campfire in `game/campfire.toml`, the journal, and crafting, herbs and
remedies with the recipes in `game/recipes.toml`. Perfume (3D) is made from herbs.
Ruins on the road, and artifacts in `game/artifacts.toml`.

## Rules (they apply to every change)

Game rules (the owner's design rules):
1. Many paths (trade, fight, politics, building). None is required.
2. No chores: nothing must be done daily to keep up. No "collect" buttons,
   no streaks, no limited-time rewards. Missed things simply pass. Anything
   that accrues (wages, income) is computed lazily from timestamps when the
   player looks, and is capped so it never snowballs.
3. A new system must be understandable in about a minute.
4. Levels and standing open doors; they never add combat stats. Veterans
   must not be able to flatten newer players.
5. Money must always have something interesting to buy.
6. Theme: the Arab world, medieval trade routes. Currency is dirhams and
   dinars (20 dirhams = 1 dinar).

Working rules:
- One phase at a time. Make a plan first and show it before editing.
- Read the existing code first (`storage.py`, `player.py`, `actions.py`,
  `app.py`) and follow how it already keys players and stores data.
  Do not invent a parallel pattern.
- Keep SQL plain so it would also run on Postgres later. Every table that
  belongs to a player carries the player's key.
- Time is stored as unix timestamps and worked out when read. No
  background jobs or ticks.
- Add tests for every new rule. Run the whole test suite and a random
  action simulation (a few thousand actions, no errors) before reporting.
- Commit in small pieces on a branch, never straight to main.

---

## Phase 1: per-city reputation and an events table [built]

No new stats. No level changes.

### 1. Tables

Adapt names and keys to what `storage.py` already does.

```sql
CREATE TABLE IF NOT EXISTS events (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  ts        INTEGER NOT NULL,   -- unix seconds
  kind      TEXT NOT NULL,      -- 'fight','trade','arrive','depart','encounter','rep_tier'
  player_id <same type as the players key>,   -- NULL for world events
  city_id   TEXT,               -- NULL when on a road
  road_id   TEXT,               -- sorted pair like 'baghdad-mosul'; NULL in cities
  summary   TEXT NOT NULL,      -- one readable line, already formatted
  data      TEXT                -- JSON with details
);
CREATE INDEX IF NOT EXISTS events_city ON events(city_id, id DESC);
CREATE INDEX IF NOT EXISTS events_road ON events(road_id, id DESC);

CREATE TABLE IF NOT EXISTS reputation (
  player_id <same type>,
  city_id   TEXT NOT NULL,
  value     INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (player_id, city_id)
);
```

The events table is append-only: never update or delete rows. It will become
the city news feed, the chronicle and the base for multiplayer.

### 2. Functions (one small module, e.g. `src/world.py`)

- `record_event(kind, summary, player_id=None, city_id=None, road_id=None, data=None)`
- `recent_events(city_id, limit=10)`: newest first, only that city
- `get_rep(player_id, city_id)`, `change_rep(player_id, city_id, delta)`,
  `rep_tier(value)`

### 3. Reputation rules

- Range -100 to +100, clamped.
- Tiers: Notorious (<= -50), Distrusted (-49 to -15), Stranger (-14 to 14),
  Known (15 to 39), Respected (40 to 74), Honoured (75+).
- Gains are small, with diminishing returns instead of timers: above +50 a
  gain counts half. No daily caps.
- Sources:
  - Trading: +1 in that city per 10 units traded (round down).
  - Winning a road fight: +1 in both cities the road connects.
  - Losing or fleeing: 0. Paying off robbers: 0. Being robbed: 0.
  - Arriving or resting: 0.
- When a change crosses a tier boundary, write a `rep_tier` event
  ("X is now Known in Baghdad").
- The old global `reputation` field is replaced by per-city values. The
  trade bonus now reads the standing in the city you are trading in (only
  the positive part, with the same 30% cap as before). Do not keep both.

### 4. Events to write

Fights (win or loss, enemy, road), trades (one line per transaction),
departures and arrivals, and road encounters (fight, flee, pay off).
Write the summary in plain words, for example
"Jan drove off a Desert Bandit on the Tigris road." Never log raw numbers
as the only text.

### 5. UI

- A "Recent in {city}" panel showing the last ten events for the current
  city.
- Show standing in the current city in the top bar: "Baghdad: Known (23)".
- No new pages. Put them in existing ones.

### 6. Tests and report

Tests for: clamping, tier boundaries, diminishing gains, that each action
kind writes an event, that `recent_events` respects limit, order and city,
that the trade bonus uses local standing, that migration of old saves does
not crash. Report back with the output of `recent_events` after a scripted
trip between two cities.

---

## Phase 2: UI pass [built]

Status: rest, the hakim and the notice board have since moved from the home
screen into the city map. Quick buying and selling stayed on the world map.

The owner left earlier games partly because of dragging interfaces. Rule:
fewer pages, more visible at once, and every common action reachable in at
most one click from the home screen.

1. **Map as the home screen.** `/` goes to the map. Beside it, a compact
   panel with what you can do in the current city (market, healer, rest,
   notice board later) so you do not hop between pages.
2. **Show the caravan.** Camels drawn in a row (SVG or emoji), cargo as
   filling bars against capacity, goods colour-coded.
3. **Prices at a glance.** Next to each good, an arrow comparing the price
   with the average across all four cities: up when high, down when low.
   Also a text label, not colour alone.
4. **City strip at the top.** City name, standing tier, one gossip line
   (latest event), and the danger of each connected road. One line.
5. **Icons.** Item templates point at `icons/*.png`. Check which exist.
   Make simple SVG icons or emoji fallbacks per category and slot, and
   never leave a broken image.
6. **Fights as a short scene.** Four lines at most: the opening, the key
   moment, the result, the rewards. The full log sits behind a collapsed
   `<details>` element.
7. **No click chains.** Actions return to the page they came from
   (`return_to`). Keep scroll position or update in place. If anything takes
   three clicks and page loads, merge it.

---

## Phase 3 and later: design specs

Each of these becomes its own request, with a plan first. Suggested order:
city mood and rumours, roads that remember, contracts, city activities and
shops, standing unlocks, bases.

### A. City mood and rumours [partly built]

Status: rumours are built, but all of them are true, by the owner's decision.
City moods (festival, drought, plague...) are not built.

A small `city_state` table: a mood per city (festival, drought, plague, new
governor, quiet) with a start time and a length, changing prices and danger
by small known amounts. Moods end by themselves. A **rumour** is one line
generated from real state (a price shift, a road's danger, a mood). About 80%
are true, which is the point: acting early pays, trusting blindly can cost.

### B. Roads that remember [built]

```sql
CREATE TABLE road_state (
  road_id TEXT PRIMARY KEY, danger_offset INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL
);
```
- Winning a road fight lowers its danger offset by 1; being robbed or losing
  a caravan raises it by 1. Offset is clamped from -1 to +2, so clearing a
  road a hundred times does no more than once.
- The offset decays by 1 step per 24 hours, computed on read, with no job.
- Effective danger = base danger + offset, clamped to 1-5. Show it on the map
  (colour plus text).
- Write events visible in both end cities ("The Tigris road has been
  quiet since Jan drove off the bandits.").
- It helps everyone who uses the road, which is the multiplayer hook.

### C. Social standing: what the tiers unlock [partly built]

Status: standing improves prices and decides which caravanserai and rooms you
can build. Nothing else in this list is built.

- **Known:** better contracts on the notice board; shopkeepers share a
  rumour for free.
- **Respected:** credit (buy up to a limit and pay on your next visit; not
  paying costs standing); invited to the governor's majlis (small events).
- **Honoured:** letters of introduction (a letter starts you at Known in
  another city); named in the chronicle; a patron's offer.
- **Distrusted and Notorious:** worse prices and watchful guards, but access
  to smugglers and a black market, and bandits demand less. This is a
  legitimate path, not a punishment.

Nothing here is a stat. All of it is access.

### D. Things to buy in each city [partly built]

Status: only Aleppo's warehouse is built, simpler than here: a small fee per
visit instead of rent. Escorts can be hired in every city from level 2.

Rule: buy options and prestige, not raw power.

- **Baghdad** (learning, luxury): astrolabe (shows the exact danger of
  connected roads), books (unlock a rumour type), fine robes (a title),
  perfumes (high-margin trade good).
- **Damascus** (scholars, gardens, steel): a Damascus steel blade (the
  top-end weapon upgrade, very expensive), rose water and brocade (trade
  goods), a garden tea house.
- **Aleppo** (soap, textiles, warehouses): soap (trade good), warehouse
  rental (safe storage), hired guards for hire (the escorts already unlocked
  at level 2).
- **Mosul** (bridges, caravanserais, frontier): muslin (trade good), a
  sturdy pack saddle, a toll pass for the bridge (cheaper tolls).
- **Everywhere:** better camel breeds (a swift camel shortens a trip, a
  hardy camel resists robbers), titles and banners (gated by standing).
- **Money sinks that say something:** fund a well (a plaque in the city and
  a small permanent danger drop on one road), restore a caravanserai (your
  name on it, cheaper rest for everyone), sponsor a poet (a line in the
  chronicle). Each costs a lot and is logged as an event.

### E. City activities (small, optional, per visit) [partly built]

Status: everything is built except Baghdad's bookseller. The bridge toll is
haggled over for other merchants, so nobody has to pay it.

Rules: no cooldown timers; each can be done once per arrival; costs little or
nothing; result is a short event line plus one small effect (a rumour, a
little standing, a few dirhams, a minor item).

- **Every city:** coffee house (hear a rumour, a better one for a round of
  coffee), give alms (standing), notice board (contracts), hammam (heals a
  little, cheaper than the hakim).
- **Baghdad:** library reading room (a true rumour about another city's
  prices), bookseller (map fragments).
- **Damascus:** bladesmith (sharpen your weapon for the next three fights).
- **Aleppo:** warehouse (store goods), khan (haggle on the day's prices).
- **Mosul:** frontier tavern (bandit rumours; hire a local guide: the next
  trip on that road has danger -1), bridge toll (haggle).

### F. Contracts [partly built]

Status: deliver, supply and bounty are built. Escort and message contracts and
a minimum standing per contract are not. The table differs, see `storage.py`.

```sql
CREATE TABLE contracts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, city_id TEXT NOT NULL,
  kind TEXT NOT NULL,            -- deliver, supply, escort, bounty, message
  to_city TEXT, road_id TEXT, goods TEXT, qty INTEGER,
  reward_gold INTEGER, reward_rep INTEGER, min_tier INTEGER,
  issued_at INTEGER, deadline INTEGER,
  player_id <key>, status TEXT   -- open, accepted, done, failed
);
```
- Each notice board shows up to 4. The set is generated by a seed from
  city and hour, so everyone sees the same board (multiplayer-ready).
- A player may hold 3 open contracts.
- **Deliver:** the contract gives you the goods for free on accept, so a
  broke player can climb.
- **Supply:** bring N of a good to a city; reward above market price.
- **Escort:** travel with an NPC caravan; encounters apply.
- **Bounty:** defeat a named bandit on a road; success calls the road
  offset down and writes an event.
- **Message:** carry a letter; tiny reward, small standing.
- Reward scales with distance and danger. Deadlines are generous (days, not
  hours). Failing costs a little local standing, never gold or items.

### G. Bases (city house, warehouse, desert outpost) [partly built]

Status: replaced by CARAVANSERAI.md, which is built. Town houses, desert
outposts, servants and troops are not built.

Unlocks (access, not stats): a warehouse needs Known; a town house needs
Respected in that city; a desert outpost needs level 3 (the desert track
already unlocks at level 3).

- **Rented warehouse:** safe storage. Cheap.
- **Town house:** storage, 2 servant slots, free full rest, a place for
  trophies and titles.
- **Desert outpost / oasis camp:** sits on a road. While garrisoned it keeps
  that road's danger offset at -1 for everyone; a shelter for resting; storage;
  attracts NPC raids that the garrison must hold off.

Servants (steward, cook, camel driver, scribe, guard) and troops (levy
guards, veterans):
- Wages and upkeep accrue from timestamps and are paid when you next visit
  the base. Unpaid wages are capped at 7 days so debt cannot snowball.
  If you cannot pay, servants leave politely and nothing you own is lost.
- Income, if a base produces any, accumulates up to a cap of 3 days and then
  stops. Nothing spoils. There is no "collect now or lose it".
- Troops are a separate force. They are never added to your own stats.
  They garrison a base, escort your caravan (fewer successful robberies, up to
  3 allies in a fight), or patrol a road for a fee (road offset -1 for a few
  days; a public good).
- Army size is capped by the base's size. Against easy enemies it has
  diminishing returns.
- **They never attack players.** Revisit this only when multiplayer rules
  (protection for weaker players, opt-in conflict) are decided.

```sql
CREATE TABLE bases (id INTEGER PRIMARY KEY AUTOINCREMENT, player_id <key>,
  kind TEXT, city_id TEXT, road_id TEXT, tier INTEGER, built_at INTEGER);
CREATE TABLE servants (base_id INTEGER, role TEXT, wage INTEGER, hired_at INTEGER, paid_until INTEGER);
CREATE TABLE troops (base_id INTEGER, kind TEXT, count INTEGER, upkeep INTEGER, paid_until INTEGER);
```

---

## Open decisions for the owner

- Costs and rewards in this file are placeholders. Tune them by playing.
- Should standing decay slowly toward zero? Default here: no, because
  decay is a chore.
- Is the desert outpost the right reason to need level 3, or should it need
  a standing instead?
