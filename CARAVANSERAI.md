# Caravanserai: spec for Claude Code

**Status on 2026-12-24: all of it is built**, version 1 and the rooms, in
`game/src/caravanserai.py` and `game/src/rooms.py`. Ask before extending it.

The design and working rules in NEXT.md apply. This replaces section 3G.
Build it after moving prices. All numbers are starting guesses: put them in
constants at the top of `src/caravanserai.py`.

## The idea

A player owns one inn, halfway along a road they choose. It gives them a rest
stop, storage and some income, and its guards make the road safer for everyone.
The game must stay fully playable without one.

## Version 1 [built]

**Halfway point.** Every road has one: the step where
`progress == ceil(distance / 2)`, in both directions. Check it after travel
events, since getting lost moves progress back. No encounter is rolled there.

**Build.** Only while standing at a halfway point. Needs:
- level 3
- Known (15+) in at least one of the road's two end cities
- 800 dirhams

One per player. Several players may build on the same road.

**What the owner gets when stopping there:**
- **Rest:** free, restores half of max health, once per journey.
- **Storage:** 30 units, safe from robbers. Store and take goods only while
  there. Respect pack and camel limits.
- **Income:** `10 * (6 - effective danger)` dirhams per day, so a safe road
  earns more. Worked out from a timestamp, at most 7 days' worth, and paid
  automatically on arrival. No collect button.
- **Guards:** pay 105 dirhams for 7 days. Paying again adds 7 days, up to 14.
  When they lapse they just leave: no debt, no penalty.

**Guards and shared danger.** While guarded, the road's effective danger is 1
lower for all players. Work this out inside `effective_danger` in `roads.py`,
on top of the stored offset, and keep the 1-5 clamp. Two guarded inns on one
road still give only -1. Do not write to `road_state`.

**Closing it.** Allowed at the inn when storage is empty. Refunds half the
build cost, so moving to another road is possible.

**Events.** Building, closing and hiring guards write an event in both end
cities ("Jan opened a caravanserai on the Tigris road.").

**Screen.** An inn icon on the map at the halfway point of the road, and a panel
on the map page when the player is there. No new page.

```sql
CREATE TABLE IF NOT EXISTS caravanserais (
  player_id     TEXT PRIMARY KEY,
  road_id       TEXT NOT NULL,
  built_at      INTEGER NOT NULL,
  income_at     INTEGER NOT NULL,            -- income paid up to here
  guarded_until INTEGER NOT NULL DEFAULT 0,
  storage       TEXT NOT NULL DEFAULT '{}'   -- {"Silk": 12}
);
CREATE INDEX IF NOT EXISTS caravanserais_road ON caravanserais(road_id);
```
`delete_save` must also delete the player's row.

**Tests**
- each build requirement, and the one-per-player limit
- halfway point in both directions on roads of 3, 4 and 5 days
- income amount, 7-day cap, no double payment on a second visit
- guards: -1 for another player too, no stacking, 14-day limit, lapse
- storage limits, and stored goods survive a robbery
- closing with goods inside is refused; refund is correct
- rest works once per journey

## Rooms [built]

**Level decides how many rooms. Standing decides which ones.** Use the best
standing in the road's two end cities. Rooms open options, never combat stats.

| Level | Room slots |
|---|---|
| 3 | 0 (the inn itself) |
| 4 | 1 |
| 6 | 2 |
| 8 | 3 |

| Standing | Rooms it unlocks |
|---|---|
| Known | Warehouse (+50 storage), Stables (next journey one day shorter) |
| Respected | Barracks (free escort from here), Workshop (silk into robes) |
| Honoured | Majlis (host guests, hear true rumours), Garden (beauty and a title) |

Three slots for six rooms, so no two inns need to look alike. Rooms can be
swapped. If standing drops, built rooms stay.
