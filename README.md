# Riches Analytics

A DraftKings DFS explorer for the NFL, built with Python (FastAPI). It merges
**real DraftKings salaries** with **real Sleeper schedule/projection data**
for every Week 1 game, and automatically builds a **DraftKings Showdown
Captain Mode** slate for each isolated single-game broadcast window --
Wednesday Night, Thursday Night, Sunday Night, and Monday Night -- alongside
a **Classic Sunday Main** slate (DraftKings' Sunday 1:00 + afternoon games)
and a **Full Week** slate covering every game. A "Lines & Performance" table shows
each game's **real closing spread, over/under, and implied team totals**
(nflverse), plus each team's **pace of play vs. their own season baseline**
-- each with its own **trailing 3/6/9-game trend** -- and, once a game is
final, exactly how far the result landed above or below each of those
lines. The player table carries the same idea down to individual players:
alongside DraftKings' season FPPG, an **L3/L6/L9 trailing DK-style FPPG**
computed from real box-score history.



## How it works

```
Sleeper (schedule + projections)     DraftKings (draft groups + salaries)
        |                                       |
        v                                       v
  app/schedule.py                        app/dk_client.py
  - real kickoff time per game           - discovers the live "Upcoming"
  - classifies each game into a            Classic + Showdown draft groups
    day-part (SUN_EARLY, SUN_LATE,        for the week, matched to the
    WED_NIGHT, THU_NIGHT, SUN_NIGHT,       schedule by kickoff window
    MON_NIGHT, ...)                       - falls back to data/dk_overrides.json
  - flags a game "isolated" when it's       for slates that already started
    the only game in one of the             (see "Why the override file exists")
    Wed/Thu/Sun/Mon night windows          - parses Classic vs. Showdown
                                              (CPT @ 1.5x salary/points + FLEX)
        \                                       /
         \                                     /
          v                                   v
                    app/slates.py
        - Classic Sunday Main (Sunday 1:00 + afternoon games)
        - Full Week slate (every game, Thu-Mon)
        - one Showdown slate per isolated game
        - merges DK salaries with Sleeper player metadata by
          name (app/matching.py), since the two providers use
          unrelated id systems
        - Value = proj points / (salary / 1000)
                    |
                    v
              app/main.py (FastAPI)  -->  the app's web build (mobile/, served at /)
```

### Data sources (all real, no fabricated data)

- **DraftKings** (`app/dk_client.py`): `GET /draftgroups/v1/` (live contest
  discovery) and `GET /draftgroups/v1/draftgroups/{id}/draftables` (salaries,
  positions, DK's own Fantasy-Points-Per-Game). Public, unauthenticated,
  undocumented -- the same endpoints DraftKings' own lobby uses.
- **Sleeper** (`app/sleeper_client.py`): `/v1/players/nfl` (player
  metadata), `/v1/state/nfl` (current season/week), `/scores/nfl/{type}/{season}/{week}`
  (real kickoff time + broadcaster per game, used to build the schedule).
  Also public and unauthenticated.
- **nflverse** (`app/nflverse_client.py`): `nflverse/nfldata`'s `games.csv`
  (real closing sportsbook spread/total lines and final scores, one row per
  game, every season) and `nflverse/nflverse-data`'s
  `stats_team_week_{season}.csv` (real per-team, per-game box-score stats,
  used for the pace-of-play baseline). Free, public, no API key, maintained
  by the open-source nfl-data community and updated within hours of each game.

### Why the override file exists

DraftKings' `/draftgroups/v1/` listing only returns contests that are still
"Upcoming" -- once a slate's games kick off, its `draftGroupId` disappears
from that listing, even though the `.../draftables` endpoint for that same
id keeps serving the (now-frozen) salary data. So live discovery works
perfectly for a slate that hasn't started yet, but a slate that already
started needs its `draftGroupId` remembered somewhere.

`data/dk_overrides.json` is that memory. The app tries live discovery
first, and only falls back to the override file when discovery comes up
empty. Each week is added by:

```bash
python -m scripts.record_draft_groups                 # Sleeper's current week
python -m scripts.record_draft_groups --season 2026 --week 4
```

It runs live discovery, checks that each group DraftKings lists actually has
salaried players (so a no-salary "Tournament"/"W3-W17" group can't slip
in), and records the Classic + Showdown ids for that week. Re-running is
safe: it leaves existing entries alone unless DraftKings' id changed. It has
to run after salaries post and before the week's first kickoff. A scheduled
job does this every Wednesday and Thursday (along with saving optimal
lineups, below) and commits the result, so each
new deploy carries every past week. 2026 Week 2 is missing because its
slates had already started before this was set up.

### Name matching

DraftKings and Sleeper use unrelated player-id systems, so `app/matching.py`
merges them by normalized name (`app.matching.normalize_name` strips
punctuation, hyphens, and suffixes like Jr./III), disambiguating collisions
by team and position, and special-casing team defenses (Sleeper keys those
by team abbreviation, not a person's name). A small manual alias map
(`data/name_aliases.json`) bridges the rare case where DraftKings' display
name and Sleeper's on-file name genuinely don't normalize to the same
string (e.g. DraftKings shows "Hollywood Brown" where Sleeper has him on
file as "Marquise Brown"). Players DraftKings lists that Sleeper has no
record of at all (backup/practice-squad players, mostly) are listed in the
"Check these numbers" notice on the Lineups screen (`DataNotice`) rather
than being silently guessed at. A name that matches several Sleeper players
with the same team and position is also left unmatched, never picked. The
same notice lists any input the server couldn't load or refresh (a model
that failed, Sleeper lines missing, a provider serving its last saved
copy), so degraded numbers aren't presented as current.

### Projections

**Proj** (`app/projections.py`) is DraftKings points from each player's
projected stat line for the week, in two steps:

1. **The line.** Sleeper's week-specific projection (rushing and receiving
   yards, receptions, TDs, passing, turnovers; sacks, takeaways and points
   allowed for DSTs) run through DraftKings' scoring. The 100/300-yard
   bonuses are left out: applied to a projected average they made
   projections run high.
2. **A slight matchup adjustment.** For each defense and position, it
   compares how many DK points opposing players actually scored against it
   earlier this season with what their lines projected. If a defense's RBs
   have beaten their projections, this week's RB projections go up a
   little, and vice versa. The adjustment is shrunk for small samples and
   capped at +/-5%.

Hover a Proj value to see the line and any adjustment. Players without a
line (kickers, deep backups) fall back to DraftKings' season FPPG, still
shown in its own column. Showdown Captain rows show salary and projections
at DraftKings' 1.5x multiplier.

> **Not independently reproducible yet.** The table below comes from a
> backtest run outside this repository (no script here regenerates it), and
> the matchup-adjustment settings below were tuned on the same 2025 weeks
> used to report their gain, so treat these numbers as in-sample and
> unverified. Don't quote them as evidence of accuracy. A committed
> walk-forward backtest with separate tuning and reporting windows is the
> open item (see `docs/AUDIT_2026-10-28.md`, F-04).

Backtested against actual DK points (mean absolute error; lower is better):

| Projection | Players (2,950 player-games) | DSTs (416 team-games) |
|---|---|---|
| Proj: stat line -> DK points | **5.83** (bias +0.06) | **4.01** |
| Trailing 8-game DK average | 6.18 | 4.36 |
| Trailing 3-game DK average | 6.54 | - |

- **The matchup adjustment only helps when kept light.** On 2025, using only
  weeks before each game, the light version moved error from 5.716 to 5.709;
  stronger versions made it worse.
- **A player's own record is not used.** Adjusting on a player's own
  performance vs his projections made projections worse in every setting,
  because streaks mostly regress, so it isn't applied.

**Projected role:** a QB/RB/WR/TE projected under 3 DK points has no real
role this week (a backup or inactive), whatever last season's numbers say.
Their Ceiling is halved with the reason shown, and they're never picked as
targets or for optimal lineups.

The **Sleeper Proj** column is still Sleeper's own PPR total, from
`api.sleeper.com/projections` (the endpoint Sleeper's own app uses; the
public `api.sleeper.app/v1/projections` returns empty stats).

### Hiding injured players

The **Injury status** menu above the player table filters the pool: **All players**, **Hide Out, IR & Doubtful** (keeps Questionable players, who usually play), or **Healthy only**. It shows how many players are hidden, combines with the position and search filters, and is remembered in your browser. Players already in one of your lineups stay there even if hidden.

### Tempo and pass rate (checked against Sharp Football)

"Pace" on the Week Breakdown page and in the Ceiling is **neutral tempo**:
seconds of game clock from snap to snap, from nflverse play-by-play. It only
counts gaps where the previous play kept the clock running (a run or
completed pass that stayed in bounds, no penalty or timeout), adjusted for
the league's typical gap after a run vs a completion. Neutral means quarters
1-3, within 14 points, outside the last two minutes of the half, which is
Sharp Football's definition. **Neutral pass rate** is the dropback rate (sacks and
scrambles count as passes) in the same situations. For defenses, the same
rate for the offenses they faced drives the pass/rush funnel flags. Both use
season-to-date numbers once a team has played 2 games, since schemes change
with coordinators, and the last 8 games before that. Plays/game is still
shown, but as volume: it also reflects possessions, defense and game script.

Checked against Sharp Football's 2026 Week 3 team pace and matchup pages:

| Metric | Match with Sharp |
|---|---|
| Neutral pass rate | 0.98 rank correlation, within 0.7 pts on average (NO 65.8% in both) |
| Neutral tempo | 0.84 rank correlation with Sharp's neutral play clock used (NO 1st, CAR 3rd vs 2nd) |
| Plays/game | 0.99, within 1 play/game (we count sacks as plays) |
| Yards/play (offense / defense) | 0.66-0.83 / 0.65-0.69 vs Sharp's opponent-adjusted efficiency ranks |

Sharp's play clock comes from tracking data that nflverse doesn't publish
(its `play_clock` column is always 0), hence game-clock tempo. The old
plays/game "pace" matched Sharp's tempo at only 0.28. For example,
Carolina and Las Vegas play fast but run few plays per game. The Lines &
Performance table's plays-vs-baseline column is labeled as volume for the
same reason.

### Play definitions (checked against Sharp Football, Week 14)

We compared our nflverse play-by-play numbers with Sharp Football Analysis's
2026 Week 14 advanced box scores and weeks 1-14 team tables, once, by hand,
from the pages linked in the app. Sharp's terms bar automated access and
storing their data, so the app does **not** scrape or ingest Sharp: it keeps
links and hand-written notes only. Only the agreement statistics below are
recorded here.

| Metric (30 team-games / 32 teams) | Agreement |
|---|---|
| Score, plays, total yards, yards/play, rush + pass first downs | exact, 30/30 |
| Turnovers / time of possession / third downs | 28/30, 27/30, 25/30 |
| EPA/play, success rate | within 0.03 EPA and 2.3 pts on average (different EPA model, so not exact) |
| Yards per target allowed to WR/TE, RB (rank corr.) | 1.00, 0.98 |
| Shotgun, no-huddle, air yards/att (rank corr.) | 0.99, 0.99, 0.93 |
| Motion rate (rank corr.) | 0.90, but ours runs about 4 pts higher (definition unresolved) |
| Explosive plays, passes 15+ and runs 10+ | 20/30 exact, 0.4 off on average |
| Explosive plays with our old 20+ / 10+ cut | 1/30 exact, undercounted about 3 per game |

What changed:

- **Explosive passes are now 15+ yards** (runs stay 10+), shared in
  `app/play_definitions.py` by the trench stats, game recaps, game model and
  pace/environment notes. Refitting the game and player models with the new
  cut left held-out accuracy unchanged (total RMSE 13.26 vs 13.27, player MAE
  5.32 vs 5.32).
- **Play action** is now the share of all charted plays (Sharp's basis); the
  per-dropback rate is kept separately.

What still doesn't match:

- **Pressure.** Sharp's pressure rate averages about 31% with a rank
  correlation of only 0.39 against ours, because ours is sack + QB-hit
  (about 15%); nflverse's 2026 participation file isn't published, so the
  charted pressure data falls back to 2025.
- **Coverage schemes.** The 2026 charting isn't available, so rates come from
  2025 and correlate 0.37-0.56 with Sharp's 2026 tables; man rate differs
  (32% vs 19%) because of both staleness and definition.
- **Slot vs outside alignment** isn't in nflverse, so it isn't shown.

### Ceiling

The **Ceiling** column estimates each player's 85th-percentile DraftKings
score this week, a score they'd reach or beat about one game in seven
(`app/ceiling.py`). Hover a value to see exactly how it was built:

- **History:** the player's last 12 games (nflverse box scores through DK
  scoring), recency-weighted so each older game counts 15% less, as mean +
  1.04 x spread. Small samples are pulled toward the position's typical
  game-to-game variability, measured from the same data.
- **Matchup:** DK points the opponent allowed to that position over its last
  8 games vs the league average. For DSTs, it's the opponent offense's
  points scored instead.
- **Game environment:** the team's implied total vs the slate average (for
  DSTs, the opponent's implied total, inverted).
- **Week Breakdown flags:** the same signals the breakdown page raises: pass
  funnel (QB/WR/TE), rush funnel (RB), both offenses top-10 pace, and a
  yards/play efficiency mismatch.
- **Team utilization:** the player's share of team targets + carries over
  the last 3 games vs the last 8 (RB/WR/TE), so a growing role raises the
  ceiling.

Each factor is shrunk toward neutral and capped at about ±15%. Their
combined effect is capped at -20%/+25%, since matchup and implied total
partly measure the same thing. Showdown Captain ceilings are 1.5x. Early in
the season a hot starter's "Proj" (DK's season FPPG over just a couple of
games) can sit slightly above their Ceiling. Lineup cards also total each
lineup's ceiling.

**Evaluating the ceiling.** `python -m scripts.eval_walkforward` is the gate
for any ceiling or projection change. Each fold trains on the three prior
seasons and scores the next (2025, then 2026 through the latest week), and
reports pinball loss, beat rate (target 15%), ceiling and projection bias by
position, implied-total tercile, spread bucket, history length and the
high-target-share pass catcher on a low-total team. A candidate ships only if
`passes_gate` shows it beating the current model overall and in the low-total
tercile. It needs nflverse and Sleeper's historical projections, so run it
where those are reachable; its output goes to `data/eval_walkforward.json`.

### Optimal lineups

Every slate shows two **optimal lineups** above your own in the lineup
builder. Classic slates get a **Safe lineup** (the most total Proj: a high
floor that cashes often) and a **Tournament lineup** (stacked: QB + two of
his pass catchers + an opposing WR, one RB per team, $49,000+ spent;
`app/dfs_strategy.py`). Showdown slates get **Optimal - Proj** and
**Optimal - Ceiling**. (Classic used to show an Optimal - Ceiling lineup; it
is retired because it never beat its own projection on 2026 Weeks 3-6, and
old saved records keep it labeled "retired".) They come from an exact
integer-program solver (`app/optimizer.py`, SciPy/HiGHS) under DraftKings'
real rules. The solver reports "no valid lineup" only when the rules are
infeasible; any other solver failure is an error, never an empty result:

- **Classic:** QB, 2-3 RB, 3-4 WR, 1-2 TE, DST, $50,000 cap, at least 2
  games.
- **Showdown:** CPT + 5 FLEX, $50,000 cap, no player in both slots, both
  teams.

Only players who are Healthy or Questionable and have played this season
are eligible. "Copy to my lineups" turns one into an editable lineup.

They're saved for later reference in `data/optimal_lineups.json`
(`app/optimal.py`):

- **Before kickoff:** until a slate's first game starts, they're
  recalculated live and the saved copy is updated whenever they change.
- **After kickoff:** the slate shows the frozen pre-kickoff copy, labeled
  with when it was saved. Live numbers after kickoff would already include
  the results, so they're never used.
- **After the games:** once every game in the slate is final and nflverse
  has posted its box scores, the saved record is scored. Each pre-kickoff
  lineup gets its actual DraftKings points (shown next to each player's
  projection, plus an Actual total), and a **Best possible (actual)**
  lineup is added: the optimal lineup on actual points, from the same
  salaries. Kickers in Showdown use DraftKings' kicker scoring (+1 PAT,
  +3/+4/+5 per field goal by distance).

The weekly job runs `python -m scripts.save_optimal_lineups` right after
recording the week's DraftKings ids and commits the file. Each run saves
the current week's pre-kickoff optimal lineups and scores the previous
week's results, so every week keeps both.
- **Weeks 1-2 of 2026:** no pre-kickoff lineups (they started before this
  existed). Week 1 still has best-possible lineups for its Full Week and
  Showdown slates. Week 2 and Week 1's Sunday Main have nothing, since
  their DraftKings ids were never recorded.
- **Late-week Showdowns:** Sunday and Monday night slates are saved as of
  the job's Wednesday/Thursday run. If the app is opened closer to those
  kickoffs, it also updates the copy on the running server, but only the
  committed file survives a redeploy.

### Lineup builder

On any slate, click a player row (or its **+** button) to add them to the
lineup you're editing; click again to remove them. Players drop into the
first open slot they're eligible for, following DraftKings' roster rules:

- **Classic:** QB, RB, RB, WR, WR, WR, TE, FLEX (RB/WR/TE), DST. A third RB,
  fourth WR, or second TE goes to FLEX.
- **Showdown:** CPT + 5 FLEX. A CPT row can only go in the CPT slot, and the
  same player can't be both CPT and FLEX.

You can build up to **5 lineups** per slate. They show side by side so you
can compare salary used, salary remaining, average salary per open slot,
total Proj, and total Sleeper Proj, with a "Top proj" tag on the
highest-projected one. Each lineup is checked against the $50,000 cap and
DraftKings' multi-game rule (Classic: at least 2 games; Showdown: both
teams). Click a lineup card to edit it. Each player row shows how many of
your lineups include them (e.g. "2/3"). Lineups are saved in your browser's
local storage per season/week/slate, so they survive a reload but aren't
shared across devices.

**Expected ownership.** The player table has an **Own%** column (sortable).
Hover a value for its 80% interval. These are the Bayesian ownership
model's numbers, the same ones as the DFS Model's Ownership tab:

- **Classic slates** use large-field GPP ownership.
- **Showdown slates** show Captain ownership on CPT rows and Flex ownership
  on FLEX rows.

Each lineup card shows every player's Own% plus the lineup's **Total own**
(cumulative ownership, the sum across the roster) and **Avg own**. The
sticky bar shows the active lineup's total. Ownership loads after the
player table, since the first request of a week runs the DFS Model (about
15-20 seconds cold, instant after that). The column shows "…" until it
arrives.

The player pool follows the lineup you're editing:

- **Captain/Flex filter (Showdown):** "All slots", "Captain" or "Flex"
  narrows the pool to that roster slot.
- **One captain at a time:** once a lineup has a captain, every other
  Captain row disappears, along with the captain's own Flex row. They come
  back when you remove the captain, or when you start or switch to a
  lineup without one.
- **Only players who fit** (on by default): as you add players, the pool
  drops anyone who can't go into the lineup. That means players with no
  open slot for their position, and players whose salary wouldn't leave
  enough to fill the other open slots with the cheapest eligible players
  left. Players already in the lineup always stay visible so you can remove
  them. Next to the checkbox, a count shows how many are hidden; untick it
  to see everyone. The captain rule applies either way.

### Lines, implied totals, and pace of play

`app/game_context.py` attaches real betting/pace context to every game in
the schedule (nothing here is estimated or fabricated):

- **Spread**: nflverse's `spread_line`, which is published from the away
  team's perspective (negative = away favored). Sleeper's own schedule feed
  also carries a spread, but it disagreed with nflverse by 11.5 points on
  one 2026 Week 1 game while every other game matched within a point --
  nflverse is used as the source of truth since it's internally consistent
  across the whole slate.
- **Over/under**: nflverse's `total_line` directly.
- **Implied team total**: the total split around its midpoint by the
  spread, e.g. a 3-point favorite in a 44.5 total is implied for 23.8, the
  underdog for 20.8.
- **Pace of play**: a team's offensive plays run (pass attempts + rush
  attempts + sacks taken -- the standard simple "plays" pace stat) this
  game, compared against their own **season-to-date average** entering that
  week, or their **prior season's full-year average** in Week 1 when there's
  no current-season history yet.

Once a game is final, the table also shows:

- **ATS result**: `(home_score - away_score) + home_spread` -- positive
  means the home team beat the spread by that many points, negative means
  the away team did (0 is a push). It's shown with the covering team's
  actual line, e.g. "ATL +4.5 covered by 25.5" for a 4.5-point underdog
  that won 35-14, so the margin never reads like a spread. Hover for the
  score.
- **O/U result**: `(home_score + away_score) - total_line` -- positive
  means the game went over, negative means it went under. Shown as e.g.
  "Over by 5.5 (49 pts)".
- **Pace delta**: `actual_plays - baseline_plays` per team -- positive means
  they played faster (more plays) than their own baseline, negative means
  slower.

A game that hasn't kicked off (or finished) yet shows the pre-game lines
with the result columns blank rather than guessing.

### Trends: L3/L6/L9 everywhere

Every metric above -- spread, total, implied total, and pace -- also shows
a trailing 3/6/9-game trend as small text under the current value, in
away/home order (`app.nflverse_client.get_team_context_trailing_index` +
`team_trend`). These are a team's own history, independent of this specific
matchup, so they're shown whether or not the game has been played yet: "this
team has averaged being a 4-point favorite over their last 6 games" is
useful pre-game context, not a post-game grade. `_trailing_avg` (in
`app/nflverse_client.py`) is the shared piece: given a team's full
[season, week, value] history, it averages the N most recent entries
strictly before the target week, reaching back into the prior season if the
current one doesn't have N games yet, and just averaging what's available
if there's fewer than N games anywhere in the history.

The player table applies the identical idea to individual players: **L3 /
L6 / L9** columns next to DK FPPG, computed as a real DraftKings-style
fantasy score (`app/dk_scoring.py`, implementing DK's actual Classic scoring
rules -- yardage bonuses, PPR, points-allowed tiers for DST, etc.) from
nflverse's real box-score history (`stats_player_week_{season}.csv` for
offense, `stats_team_week_{season}.csv` + points allowed for DST), then run
through the same trailing-average logic. The join between a DK salary row
(already matched to a Sleeper player, see "Name matching" above) and
nflverse's per-game stats turned out not to be as simple as Sleeper's
`gsis_id` field: only about 19% of Sleeper's skill-position players actually
have one populated, so `app.nflverse_client.player_key` falls back to the
same normalized-name approach as the DK<->Sleeper join, keyed with position
to avoid cross-position name collisions.

## Week Breakdown page

`/breakdown` gives a per-game "worksheet"-style summary of every game
scheduled that week, structurally inspired by fantasy-football stat-preview
formats (a team-vs-team comparison table with league ranks, plus a short
written takeaway per game) -- but every number is real, and every sentence
of analysis is generated by template logic in `app/breakdown.py` from that
app's own already-integrated data, not reproduced from any outside site's
actual written commentary.

For each game it shows, per team, the trailing (last up-to-8 games)
points/gm, points allowed/gm, yards/play (offense and allowed), neutral
tempo, plays/gm, neutral pass rate, and the neutral pass/rush rate each
defense faces. Each is ranked 1-32 across the league
(`app.nflverse_client.rank_teams`) among whichever teams have a value at
that point in the season. From those numbers,
`app.breakdown.generate_takeaways` produces short bullets covering:

- the real closing spread/total and how they rank league-wide this week,
- a tempo mismatch,
- a "funnel" defense (top-10 in neutral pass or rush rate faced),
- a yards/play efficiency mismatch (a top-10 offense against a bottom-10
  defense in the same stat).

Each bullet is only included when the numbers support it.

**Targets** (`app/targets.py`): each team gets two "core" DFS targets plus
one "value" target (best ceiling per $1k at $5,500 or less). Candidates are
players who are Healthy or Questionable, have played this season, and are
projected for at least 3 DK points. They're
ranked by their matchup-adjusted Ceiling, which covers:

- DK points the defense allows to the position,
- the team's implied total,
- funnel, tempo and efficiency flags,
- usage trend.

That's tilted toward what the offense does most: a top-10 neutral pass rate
favors its QB/WR/TE, a bottom-10 one its RBs. At most two picks per position.
Each target lists up to three plain-English reasons, e.g. "NYJ allow +42% DK
pts to RBs · DET implied for 27 · 41% of DET targets+carries (up from
37%)".

**DST targets**: each team's DST is listed with its projection, its Ceiling,
where that Ceiling ranks among the week's DSTs, and why. Reasons cover:

- the opponent's implied total (low is good),
- how often the opponent takes sacks and gives the ball away vs league
  average (last 8 games),
- the opponent's offensive efficiency,
- a caution line for tough spots, e.g. "Tough spot: BUF implied for
  28.8".

**Advanced matchup view**: "Advanced matchup ->" on any card opens a detail
view (`app/game_detail.py`, `GET /api/breakdown/game/{game_id}`). The URL
gets `#game=<id>`, so a matchup can be linked directly. Each section pairs a
simple chart with a short "What it means" note on how it's likely to affect
the game and DFS lineups:

| Section | What it shows |
|---|---|
| Vegas outlook | Spread, total and implied totals with their weekly rank; game-script read |
| When X has the ball | Offense yards/play and points vs the opponent defense's allowed, as % above/below league average |
| Tempo and volume | Where each team sits between the league's slowest and fastest (tempo) and fewest-most plays |
| Pass/run tendencies | Neutral pass rate for each offense and the pass rate each defense faces (funnels) |
| Where to attack | DK points each defense allows to QB/RB/WR/TE vs league average, with rank |
| Who gets the ball | Top players' share of team targets + carries: last 3 games vs last 8 |
| DFS targets | The tailored targets with all their reasons |

The charts follow a data-viz method:
- The two team colors are validated for colorblind separation on the app's
  dark surface.
- Marks are thin, and every value is labeled directly.
- A tooltip appears on hover and keyboard focus.
- Each chart has a "View as table" version.
- The dialog goes full-screen on phones.

### Weather (`app/weather.py`, `scripts/weather_effects.py`)

Every game gets its stadium's weather for the kickoff window: the kickoff
hour and the next two. That's average temperature and wind, peak gust,
highest chance of precipitation, rain and snow totals, and conditions.

**Where the weather comes from**
- **Forecast:** Open-Meteo's free forecast API (no key, CC BY 4.0), up to
  16 days out. It's one batched request per week, refreshed hourly. If
  Open-Meteo is down, US games fall back to the National Weather Service's
  hourly forecast (7 days out).
- **Finished games:** the weather they were played in, from the same
  source's historical data.
- **Venues:** coordinates and roof type for every stadium in nflverse's
  schedule, international games included.
- **Roofs:** domes show "Dome" and get no weather. Retractable roofs show
  the outside forecast but no adjustment, since teams close them in poor
  weather.

**Where it shows up**
- **Week Breakdown cards:** a weather badge on every card, plus a
  takeaway when outdoor weather is poor.
- **Game view:** a Weather section with temperature, wind, precipitation
  and projection-impact tiles.
- **Slates page:** each game chip, and a Weather column in the lines table.
- **DFS Model Slate tab:** each game's row, plus a Weather card. The card
  has a "weather watch" of poor-weather games, with each one's projection
  impact and the players it cuts most, then every game's weather or dome.

**How weather changes projections**

Both projection paths apply it: the Slates page's Proj and the DFS Model's
Final. Each player's projected stat line is rescored with weather-scaled
stats:
- Passing and receiving yards and receptions scale by the passing-yards
  effect; passing and receiving TDs by the passing-TD effect.
- Rushing yards and TDs have their own effects.
- DSTs use the fitted DST-points effect.

Adjustments of 1% or more appear in the projection's breakdown (hover
Proj) and in the DFS Model's adjustments and news list. A forecast more
than 7 days out counts at half strength.

**Where the effects come from**

`scripts/weather_effects.py` fits them on every 2016-2025 regular-season
game: 5,122 team-games, 3,616 of them in open air. Game-time weather comes
from Open-Meteo's historical data, the same variables used for forecasts.
The fit is OLS with offense-season and defense-season fixed effects, so a
bad offense playing in cold weather isn't read as weather. Measured per
team-game:

| | Passing yds | Passing TDs | Rushing yds | Team points | DST pts |
|---|---|---|---|---|---|
| Each mph of wind above 10 | -3.0 | -0.03 | ~0 | -0.33 | ~0 |
| Rain | -14.2 | -0.20 | ~0 | -1.5 | +0.64 |
| Snow | -22.3 | ~0 | +18.0 | ~0 | ~0 |
| Each degree below 40°F | -1.0 | -0.01 | ~0 | -0.12 | +0.05 |

- **Shrinkage:** each effect is shrunk by its standard error, so noisy ones
  (snow, a rare condition) count for less.
- **What projections already price in:** on 2,511 player-games from 2025
  and 2026, actual DK points minus Sleeper's projection moved 0.62 points
  for every point of predicted weather effect (standard error 0.29). So
  projections already account for about 40% of weather, and only the
  remaining 62% is applied. Rerun the script to refresh all of this; it
  writes `data/weather_effects.json`.

### Postgame summaries (`app/postgame.py`)

Once a game is final, its Week Breakdown card shows a **Postgame** block,
and the game view (now labeled "Game recap") opens with a full postgame
section. The pregame sections below it are unchanged, so you can compare
what was expected with what happened. Every number is real and every
sentence is generated from those numbers.

- **Result:** final score against the closing spread, total and each
  team's implied total.
- **How it played out:** from the game's play-by-play:
  - Success rate and EPA/play, overall and split into dropbacks and runs.
  - Explosive plays and sacks taken.
  - Turnovers and yards/play from the box score.
  - A sentence on whether the winner won the efficiency battle, the split,
    or won despite worse efficiency (and on what: turnovers or explosive
    plays).
- **Matchups exploited or held:** each pregame trench matchup (protection
  vs pass rush, run game vs run defense, dropback game vs pass defense) is
  compared with the game's competitive plays.
  - The expected rate is the offense's pregame rate plus the defense's
    pregame rate allowed, minus the league rate.
  - A side "won" the matchup when the result lands one standard error or
    more from that expectation. Anything closer is "played to form".
  - The pregame metrics come from the stats entering the week, so there's
    no hindsight. The summary says whether each flagged edge played out as
    called.
- **How predictable it was:**
  - **Closing line:** the winner's pregame win probability comes from a
    logistic fit of home wins on the closing spread over every game since
    2010 (4,363 games, 2010-2025).
  - **Line + matchup metrics:** the same line adjusted by the pregame
    matchup edges. That adjustment is fit only on games played before this
    week, and the summary says plainly when the metrics didn't improve on
    the line. As of 2026 Week 3 they haven't; the line alone remains the best pregame
    estimate.
  - **Distance from the line:** how far the margin and total landed from
    it, and the share of historical games that miss by as much.
  - **Matchup calls:** how many flagged matchups played out as called.
  - **Verdict:** Expected (65%+), Favorite won, Coin flip, Mild upset or
    Upset. Margin and total misses rarer than 1 in 10 are tagged as
    surprises.
- **DFS results:** the game's top DraftKings scorers and how the pregame
  targets did (hit ceiling, beat projection, missed). DraftKings removes
  past slates, so salaries, values and target grades exist only for weeks
  whose slate is still posted.

nflverse publishes play-by-play within about a day. Until it does, a final
game shows the score and line results, with a note that the efficiency and
matchup review is coming.

### Trenches, efficiency and schemes (`app/trenches.py`)

The advanced matchup view has a **Trenches, efficiency and schemes**
section. It covers the same ground as Sharp Football's OL/DL, coverage and
tendency tools, but every number is computed here from open data:

| Source | What it gives |
|---|---|
| nflverse play-by-play | success rate, EPA/play, sack and sack + QB-hit rates, explosive passes (15+) and runs (10+), run stuffs (0 yards or less) |
| FTN charting (via nflverse, weekly) | box counts (light 6 or fewer, heavy 8+), blitz rate, pass rushers, play-action, motion, screen, RPO, no-huddle |
| nflverse participation / NGS | man vs zone, single-high vs two-high shells, most-used coverage, true pressure, time to throw |

- **Which plays count:** competitive plays only (win probability 10-90%), no
  kneels or spikes.
- **Window:** this season's games before the week, plus last season's rates
  weighted as 3 games. So Week 1 shows last season, and the current season
  takes over as games are played.
- **Coverage data lags a season.** Participation data is published after
  the season ends, so in-season coverage and pressure numbers are last
  season's. They're labeled that way, and the DFS Model lists the gap under
  missing data.
- **Unit grades:** pass protection, run blocking, dropback efficiency, pass
  rush, run defense and pass defense. Each grade is the average league
  z-score of its parts, ranked 1 = best.
- **Matchup edge:** the offense unit's z-score minus the defense unit's.
  Positive favors the offense. An edge only counts when the defense itself
  points the same way: a bad offense against an average defense is the
  offense's problem, not the matchup's. A gap of 0.5 or more is a lean; 1.0
  or more is strong.
- **Where edges show up:**
  - Week Breakdown card takeaways (strong edges only) and the game view.
  - DFS Model pool scores and reasons: QB (pass + protection), RB (run +
    light boxes), WR (pass), and DST (the opponent's protection and passing
    game).
  - Chalk failure modes and the game notes on the Slate tab.
- **Projections are not changed.** The sources already price in matchups,
  so edges only re-rank players within the pools.
- **Late-down monitor (display only).** Early-down (1st/2nd) and late-down
  (3rd/4th) success rates for each offense and defense, and the gap between
  a team's late-down success and what its early downs imply (offense minus
  defense). Teams about 1.3 standard deviations from the league are flagged
  as running hot or cold, with a note on the game view. In 2022-2025 the gap
  didn't repeat from one half of a season to the other, and fading it was
  52.2% against the closing spread, so no model uses it.
  `python -m scripts.late_down_monitor` rechecks this season against the
  2023-2025 baseline, along with **penalty-drive luck**: over a team's last
  4 games, the share of drives with an accepted defensive penalty that ended
  in points, above the league rate (shrunk by 10 drives). Fading it went
  53.6% against the spread in 2023-2025 (597 games), short of
  significance, so it is monitored rather than used.
  It also tracks a **toxic flag**: an offense whose pass protection is 1+
  standard deviation below the league, with above-average offensive-line
  penalties, facing a defense that blitzes 1+ SD more than the league,
  graded on its points against the implied team total. It fires about 8
  times a season. In 2023-2025, 20 of 25 went under their team total, but
  it was one of several flags tested, so it is watched, not used.

**Sharp Football Analysis is referenced, not ingested or weighted.** Its
Terms of Service prohibit automated access and copying, so the app never
fetches it. Links to its stats, fantasy and betting tools appear next to the
section for manual comparison.

## DFS Model page

The **DFS Model** tab (`/dfs-model`) has its own page. It builds lineups
whose pieces fit together, not just the nine best projections. Cash and GPP
use different logic throughout. It works on any DraftKings Classic slate
(Sunday Main by default). Tabs: Summary, Slate, Player Pools, Chalk &
Leverage, Games & Stacks, Cash, GPP, Fades, Projections, Sources & Method.
Projections come from `app/dfs_model.py`, and the lineup-construction
framework from `app/dfs_strategy.py`. The page is served at
`GET /api/dfs-model?season=&week=&slate_id=`. To include pasted ownership,
`POST` the same URL with `{"ownership": "..."}`.

**Sources** (`app/sources.py`). Each source's projected *stat line* is
scored with DraftKings rules, so every source is on the same scoring:

| Source | Coverage | Notes |
|---|---|---|
| Sleeper | Everyone | the app's existing line source |
| ESPN | ~400 players incl. DST | ESPN Fantasy's public player feed |
| CBS Sports | ~400 players incl. DST | current week only |

Not used: NFL.com (its robots.txt disallows its fantasy API), FantasySharks
(HTTP 403), NumberFire (shut down), Fantasy Football Analytics (it scrapes
the sources above rather than publishing its own), FFToday (HTTP 403 since
October 2026) and FantasyPros (its projections now load from a private API in
the browser). A source that doesn't
list a player is shown as "missing". Nothing is filled in for it.

**Consensus, then final.** The Projections table shows the consensus first:
mean, median, range, SD and source count, with each source's number on
hover. Then the adjustments, each labeled:
- *Sourced*: DraftKings injury status. OUT, Doubtful or IR sets the
  projection to 0. Questionable keeps the player and raises uncertainty.
- *Model*: the backtested matchup nudge (at most 5% either way).

Workload, news and game environment are already in the sources' lines.
Stacking another multiplier on top made the 2025 backtest worse, so the page
shows them as context instead.

**Accuracy weighting** (`scripts/source_accuracy.py` writes
`data/source_accuracy.json`). Each source is graded against actual DK points
over 2025 Weeks 4-17 and 2026 Weeks 1-2 (7,000+ player-games). Its MAE is
compared with Sleeper's on the same player-games. Every source landed within
about 3% of the others at every position, so the consensus uses **equal
weights**. Weights switch to 1/MAE only if a source pulls more than 5% ahead.
The equal-weight consensus slightly beats any single source. QB MAE is 6.55
vs 6.59, for example.

**Floor / Median / Ceiling.** Floor and Median are the 15th and 50th
percentiles of actual-vs-consensus in those same graded weeks, by position
and projection range. Ceiling averages that 85th percentile with the
matchup Ceiling. **Value** is Final per $1,000. **Uncertainty** combines
source disagreement, source count, Questionable status and the position's
outcome spread. High, Medium and Low are thirds of the slate.

**Ownership.** Each player's ownership is the Bayesian posterior described
under "Bayesian ownership" below: a distribution with credible intervals and
a confidence label, never a bare guess.

**Opportunity data** (`app/usage.py`). From nflverse box scores, the app
reads recent targets, target share, air-yards share, aDOT, carries, carry
share, and QB rushing, yards per attempt and TD rate. It also reads each
team's top-two target concentration. From the sources' stat lines it reads
projected carries, targets and TDs. Some data isn't connected: snaps,
routes, targets or yards per route run, red-zone and goal-line work,
depth charts, player props, and historical winning-lineup data. The page
lists all of these as missing and never guesses them.

**The framework** (`app/dfs_strategy.py`, steps numbered as in the
strategy it follows):

1. **Slate overview.** Each game gets an environment score. It blends the
   total (40%), how close the spread is (20%), the top-10 ceiling (20%),
   neutral tempo (10%) and pass rate (10%). The overview also flags:
   - shootouts, negative game scripts, heavy favorites and live underdogs
   - the games the field will like and the leverage games, where
     popularity lags the environment
   - injuries and who gains from them, and cheap players whose roles
     changed

   The highest total isn't assumed to be the best stack.
2. **Position pools, Cash and GPP.**
   - **QB**: ceiling, plus rushing upside, stack partners and environment.
     A QB is a naked-QB candidate only when rushing is 25%+ of his
     projection.
   - **RB**: carries, receiving role, script and TD equity. Cheap RBs need
     real volume.
   - **WR**: targets, target share and air yards. There's no cornerback
     fade.
   - **TE**: pay up or punt, compared on ceiling minus 3.5x salary.
     Popular mid-range TEs without a ceiling edge are GPP fades.
   - **DST**: sacks, takeaways, opponent implied total, script, and how
     often the opponent takes sacks or gives the ball away.
3. **Chalk.** Why the field will play each chalk player, how he can fail,
   and a class: strong, fragile, overpriced, necessary/value, cash-not-GPP,
   or usable in a leverage stack.
4. **Leverage.** Five kinds:
   - player-vs-player: a same-game RB instead of a chalk RB
   - same-team
   - salary: a cheaper player with most of the ceiling
   - game: a good environment the field is ignoring
   - ownership: lower-owned *and* a top-quarter ceiling *and* a real role

   "Meaningful" leverage only, never random contrarian plays.
5. **Stacks.** Basic, double and full-game stacks. The bring-back compares
   the opposing WR1 with WR2 and picks WR2 when his ceiling is close but
   he's less popular.
6. **Cash lineups.** 1 recommended plus 4 alternates. They maximize floor
   + projection + projected opportunities.
   - No Questionable players, and no cheap RB/WR/TE without a role.
   - The TE is elite or a cheap real role.
   - Never two RBs from one team; $48,500+ spent.
7. **GPP lineups.** 10 genuinely different constructions:
   - primary game stack (WR bring-back)
   - contrarian game stack
   - chalk + leverage
   - expensive QB with RB/TE savings
   - mid-tier RB leverage
   - elite TE
   - low-owned ceiling
   - naked rushing QB
   - second environment with a WR2 bring-back
   - 4-WR onslaught

   If a construction can't be built, the best remaining double stack
   fills its slot. GPP rules:
   - Every construction tries a double stack first.
   - Every player needs a ceiling path.
   - No DST facing your own players, and never two RBs from one team.
   - $49,000+ spent, 3+ players different from every other GPP lineup,
     and no player in more than 6 of 10.

   The objective is ceiling, nudged by environment. It adds +1.5 for
   meaningful leverage, subtracts 2 for fragile or overpriced chalk, and
   adds +0.5 for WRs to lean the FLEX toward them. 5 **contrarian**
   lineups discount ceiling by ownership (or the estimate). Each uses a
   different QB stack from outside the two most popular games, with two
   or more leverage plays.
8. **Every lineup is audited**:
   - its correlation (positive pairs, negative pairs, players outside the
     stacked games)
   - the Cash or GPP checklist
   - salary: total, remaining, and by position
   - ownership: the total, or the estimated chalk count
   - a quality score (Step 17) with its dimensions
   - the full roster-construction audit: QB stack, double stack, game
     stack, bring-back, RB/WR/TE/FLEX construction, leverage, ownership,
     salary left, game script, and biggest failure point
   - a line on what most likely happened on the slate if it wins

   The quality score is 0-100 within cash or tournament lineups. GPP
   weights: ceiling 25%, correlation 20%, leverage 15%, environment 15%,
   ownership 10%, and projection, salary and uniqueness 5% each. Cash
   weights: floor 30%, projection 25%, opportunity 20%, stability 15%,
   value 10%.
9. **Fades**, split into cash fades, GPP fades, over-owned (overpriced
   chalk), fragile chalk, and poor roster-construction fit.

A Questionable player counts at 90% in every lineup objective. His
projection doesn't change.

**Late news.** Sources refresh every 2 hours, and DraftKings salaries and
injury statuses every 5 minutes. **Recalculate** rebuilds everything from
the latest data. A source that still projects a player DraftKings has ruled
out is named in the news list, since its line may predate the news.

### Bayesian ownership (Ownership tab)

> **What "Bayesian" means here, and what isn't measured.** The posterior is a
> Beta whose parameters are pooled *pseudo-counts*: each model's estimate
> times a hand-set or residual-derived effective sample size (alpha = sum of
> mu x N). That is a conjugate-style approximation, not a likelihood fitted
> to observed ownership, so the credible intervals have **no measured
> coverage**. Out-of-sample MAE, calibration by ownership bucket, Captain vs
> Flex calibration and a comparison with a salary/projection baseline have
> not been run. Until they are, treat the intervals as indicators of relative
> uncertainty, not as probabilities, and don't market them as calibrated.

Ownership is an estimate of the *probability distribution* of true field
ownership for each player and contest type, P(true ownership | everything
known). It's not a single guess. Code: `app/ownership_model.py` (the
engine), `app/ownership_report.py` (report sections A-M),
`app/ownership_field.py` (duplication simulator), `app/ownership_learning.py`
(learning from actual results), and `app/ownership_store.py` (storage).

**The model.** Each player's ownership is a Beta distribution. Three models
feed it, and each contributes an *effective sample size*: how much it's
worth, never a plain average.

- **Model C, behavioral prior.** A multinomial-logit allocation within each
  position. Its inputs are value, projection, implied total, ceiling,
  salary and injury status. Every Classic lineup has fixed slots, so each
  position's ownership sums to its slot count: QB 100%, RB 200% plus the
  FLEX share, and so on.
  - Untrained, its coefficients are weak defaults, worth N = 8. Each
    position's most-owned player is anchored at an *assumed* typical level
    (QB 15%, RB 25%, WR 25%, TE 18%, DST 15%). The page labels this VERY
    LOW confidence and shows wide intervals.
  - Once actual ownership is uploaded, the coefficients are fitted by
    L2-regularized least squares, with N taken from the residuals.
- **Model A, ownership sources.** Projections pasted from any named source.
  - Each source's historical bias is subtracted.
  - Each is weighted by 1 / (MAE + 1 pt) and worth N = mu(1 - mu) / sigma^2 - 1.
  - Sources whose errors move together are discounted:
    N_eff = sum N / (1 + (k - 1) rho).
  - Unscored sources are assumed to miss by 5 pts with rho = 0.5 until
    graded.
- **Model B, crowd.** Anonymous submissions from this site's users.
  - Each contributor is weighted by 1 / (MAE + 1 pt), shrunk toward a
    newcomer's assumed 6-pt MAE until their history is graded, and by
    their stated confidence.
  - It's never one-user-one-vote, and it's discounted for herding.

The posterior is the conjugate Beta update, alpha = sum(mu N) and
beta = sum((1 - mu) N). Other rules:
- **Recency:** observations decay with a half-life of 12h early, 6h
  mid-slate, 2h in the final 3 hours and about 20 minutes in the final 30.
  Nothing timestamped after lock is used.
- **News:** a confirmed DraftKings OUT, Doubtful or IR overrides everything.
  Questionable widens the interval.
- **Contest types:** large-field GPP, small/medium GPP, 3-max, 20-max,
  150-max and cash are modeled hierarchically. Information from another
  contest type is translated by a learned logit shift and counts half.
  Showdown FLEX/CPT posteriors are shown for players whose game has a
  Showdown slate.
- **Calibration:** once 100+ graded player-contests exist, an isotonic
  calibration curve maps posterior means onto actual results.

**Monte Carlo** (10,000 draws per player) produces:
- mean, median, mode and SD
- 50%, 80% and 95% credible intervals
- P(>10/20/30/40%)
- the ownership-rank distribution: P(#1), P(#2-3), P(#4-5), P(#6-10),
  P(outside top 10), P(top 5), P(top 10)
- spike and drop flags vs the previous snapshot

**Duplication** (SIMULATED). A correlated field sampler draws lineups from
the posterior:
- QB/pass-catcher stacking, bring-backs, RB/DST correlation, and DSTs
  avoiding the lineup's QB
- the salary cap and a minimum spend
- a fresh posterior draw for each batch

Because the sampler is explicit, the exact probability of drawing a given
lineup is computable. A test confirms it matches the sampled frequency.
That gives, for the model's lineups or your own Lineup Builder lineups at
any contest size:
- expected duplicates and P(duplicated)
- expected entries sharing 5+, 6+ or 7+ players
- a uniqueness percentile

Ownership leverage is shown as field ownership minus exposure, and as
exposure / field.

**Inputs** (Ownership tab, "Add data"). Each has a timestamp, is stored on
the server, and is never edited:
- ownership **sources** you paste
- **crowd** submissions
- **actual ownership**: the DraftKings contest-standings CSV. It carries
  every player's %Drafted and every entry's lineup.

An actual-ownership upload triggers relearning. The learner computes:
- per-source and per-user MAE, RMSE, bias and error correlation
- model accuracy by contest and position, including 80% coverage and
  Brier score
- calibration and contest adjustments
- FLEX shares, but only from complete ownership files
- behavioral coefficients
- the simulator's stacking parameters

It always grades the last pre-lock snapshot, so historical predictions are
never altered. Projection history snapshots are written whenever
information changes before lock.

**Labels.** Every number is labeled ACTUAL, PROJECTED, CROWDSOURCED,
BAYESIAN POSTERIOR or SIMULATED. The DFS strategy uses the large-field GPP
posterior mean as each player's ownership, so chalk, leverage and
contrarian lineups follow it.

**Storage.** Ownership data lives in `data/ownership/` on the server
(gitignored). On Render's free plan the disk is wiped on every deploy or
restart. Attach a persistent disk mounted at `/app/data/ownership` to keep
history, crowd submissions and what the model has learned.

### Beat writers (`app/beat_news.py`, `GET /api/beat-news`)

Reads what the reporters who cover each team post about who plays and how much, from free public sources: Bluesky
author feeds and RSS/Atom feeds. **Context only**: each player gets a lean on whether his playing time, and so the
field's ownership of him, may move (down, up, mixed, watch), with the writers, the reasons and a link to every post.
It changes no projection, play chance or ownership estimate. Posts are read with phrase lists, not a model;
questions and reposts are ignored; only a short excerpt is kept, with the writer's name and a link.

- **Writers** are listed in `data/beat_writers.json` (empty until reviewed). `python -m scripts.discover_beat_writers`
  proposes candidates into `data/beat_writer_candidates.json`; a person confirms each account before setting
  `"verified": true`. Signals from unverified writers are shown as such.
- **Earning a bigger role.** Every signal is stored with its time. `beat_news.grade` compares each kind of signal
  with what happened and its base rate; a kind is promoted (`data/beat_signal_evidence.json`, empty today) only with
  40+ graded signals and an interval that excludes the base rate. Grading against results is not wired up yet.
- **Limits.** Many beat writers post only on X, which isn't read, so coverage is partial and uneven by team. The
  endpoint reports which feeds failed.

## Running it

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The website is the mobile app's web build (`mobile/`): Home, DFS Model,
Safe Plays, Tournaments and Lineups, with Settings behind the header's gear. The Dockerfile builds it (`npx expo export
--platform web`) into `web/`, and the server serves it at `/`. Locally,
build it the same way (`cd mobile && npx expo export --platform web
--output-dir ../web`); without a build, `/` answers 503. The original
server-rendered pages (`/classic`) are retired: their old addresses
redirect to `/`, and their templates and scripts are gone.

### Sign-in required

The app and the API are for signed-in accounts (Clerk). Every `/api/`
request needs the user's Clerk session token (`Authorization: Bearer ...`),
which the app attaches to each request (signed out, it goes to `/sign-in`).
The one open call is `/api/odds?summary=1` (capture status and the week's
matchups, no lines or prices), which the odds-snapshot workflow uses; the
Big Picture workflow reads stored lines straight from the database.
`https://dfs-riches.onrender.com` serves the same server: its pages redirect
to the site's own domain. Locally, `REQUIRE_SIGN_IN=0` turns the
check off (Clerk's production sign-in only works on the site's own domain).

### The Foundry (Pro and Hall of Fame)

The Foundry tab (Pro, Hall of Fame and Admin accounts, in the slot the Big Picture tab had) tracks
the 50-team promotion/relegation league from the 2026 charter (`app/foundry.py`,
`GET /api/foundry`): the Alloy Cup standings and cut schedule
(`data/foundry/alloy_cup_2026.json`, typed in from the commissioners' Week 14
report), the charter's Foundry Rankings and next-season ladder (the Alloy Cup
champion takes the reserved ranking 5 and pushes everyone below their old
position up one), and payouts. Live league tables with payouts and projected
next-season tiers come from the five Sleeper league ids in
`data/foundry/leagues.json` (or run `python -m scripts.foundry_discover <sleeper
username>`). Manager histories follow each league's `previous_league_id` back to
the 2024 formation and match managers by Sleeper user across tiers: regular-season
records, each season's tier and final finish (playoff games decide 1st-6th, the
consolation bracket 7th-10th), titles, promotions and relegations. Past seasons are
cached for a week. The Big Picture report itself now shows per game inside the game
cards (master accounts only); the full desk report (runs, versions, track record)
is reached from the Foundry tab (masters).

`GET /api/foundry` answers free accounts with 402 whatever `PRO_GATING` is.

### Plans and accounts

Accounts are Free, Pro or Admin (`app/accounts.py`): masters are Admin; otherwise
the session token's `plan` claim (customize Clerk's session token with
`{"plan": "{{user.public_metadata.plan}}"}`) or, without it, the account's
`public_metadata.plan`. Pro features are the projected optimal lineups (and
"Build for me"), expected ownership, leverage, multiple lineups, the Big Picture
and alerts. Locked for free accounts now: the optimal lineups (`DEFAULT_GATED`);
`PRO_GATING=1` locks every Pro feature, `0` none, or a comma list picks them.
Locked endpoints answer free accounts with 402 and the app shows a faded preview
with "Unlock with Pro". Accounts created before `FOUNDING_PRO_BEFORE` get Pro at
server start (`grant_founding_pro`); masters stay Admin.
Promotion: every account that joined before the end of 2026 (`PROMO_PRO_JOINED_BEFORE`,
Eastern) is Pro through January 2027 (`PROMO_PRO_UNTIL`) unless it has a better plan; it is
worked out per request from the Clerk account's creation date, so nothing is written to
the account and it simply stops applying (Settings shows "free through January 31"). `DELETE /api/me`
(Settings > Delete account) deletes the account's data and, with
`CLERK_SECRET_KEY`, the Clerk account. Legal drafts for review are in `docs/legal/`.

### Last week's recap (Home)

`GET /api/recap` (default: the week before the NFL's current one; `app/recap.py`) audits every finished game of a
week as signal vs noise, from the same nflverse play-by-play pass as the trenches and game model
(`RecapAccumulator`, cached with the other aggregates). Home shows it as a collapsed card: the teams flagged
**ascending** (out-played the opponent in the neutral script but lost or lost the bounces) and **fragile**
(out-played but won, or won with the bounces), each with its opponent and spread this week, and every game's
audit one tap away.

- **Signal:** early-down success (48%+ is "structurally sound", counted at 10-90% win probability), neutral-script
  EPA per play and pass rate over expected (20-80% win probability), and the sack-or-QB-hit rate each line gave
  and took against the league's own rate.
- **Noise:** turnover margin, fumble recoveries, red-zone touchdown rate (3+ trips), third-and-7+ conversions (4+
  tries), defensive and special-teams touchdowns, and volume with under 10% win probability.
- **Not available, and said so in the card:** pass-rush win rate and charted pressure, turnover-worthy plays, route
  participation / yards per route run, and an expected score. Pressure is a sack or QB hit over dropbacks, not a
  charted rate.
- Every threshold is a constant in `app/recap.py`; every sentence is generated from the counts, never from a model.

### Weekly Pro Picks

A weekly competition for Pro accounts (`app/competition.py`, the Home card in the app). Each Pro user can
rank who they think will be the top DraftKings scorers at each position on the week's Classic Sunday Main:
5 QBs, 10 RBs, 15 WRs, 3 TEs and 5 DSTs. Entering is optional, and picks can be changed until the Main's
first kickoff. Once every Main game is final, every entry is scored and ranked, and each user sees only
their own result: "You finished 25th out of 350 Pro user submitted rankings with an accuracy of 42% of
players ranked correctly as the top performers." No leaderboard, names or other users' picks are ever sent
to the app. Accuracy is the share of all 38 spots filled with a player who finished in that top list, so
ranking fewer players can't raise it. Under the result, each position is shown side by side: the user's pick at each spot
(his actual DraftKings points, where he finished, and what he earned) next to who actually finished at that
spot and his DraftKings points.

| For each ranked player | Points |
|---|---|
| Finishes in that position's actual top list, anywhere | +10 |
| ...in exactly the spot you ranked him | +3 more |
| Each spot he finishes below your ranking | -0.5 |
| Each spot he finishes above your ranking | -0.25 |

A ranked player who was ruled out (no box-score line and no offensive snaps that week) scores 0 and costs
nothing else: the picks below him move up a spot for scoring, and his spot leaves the accuracy count. While
picks are open, the card, the editor and a sign-in prompt flag any ranked player listed Out, IR or Doubtful
so the user can swap him.

The deductions only break ties: the largest one (14 spots on the WR list) is less than a hit. Players tied
in actual points share the spots they span. A perfect week scores 494. Pro users who haven't entered get a
reminder after signing in while picks are open ("Not this week" mutes it until next week). Entries live in
the Neon database (`pro_picks` table). The API is `GET /api/pro-picks?season=&week=` and `PUT /api/pro-picks`.

"Build for me" builds around the user's own picks: it needs at least two players in the lineup first
(`BUILD_MIN_PICKS`, enforced by `POST /api/slates/{slate_id}/build`).

### Warm starts and performance logging

- **Prebuilt data.** The Docker build runs `python -m app.prewarm --dfs`, so the image ships with this week's
  schedule, lines, play-by-play aggregates (the team trends on every game card), nflverse indexes, projections,
  DraftKings slates and DFS model inputs already in the disk cache. Files keep their build-time timestamps and
  refresh on their usual schedules (`app/config.py` `TTL_*`). On startup the server re-warms the current week's
  Classic slates in the background (`WARM_SLATES=0` turns that off).
- **Metrics** (`app/metrics.py`). Cache hit rates and fetch times per data family, memoized-computation hit
  rates, and p50/p95/p99 latency per API route since the process started. Requests over 3 s are logged as they
  happen, a one-line summary is logged every 15 minutes (`METRICS_LOG=0` turns it off), and master accounts can
  read the full snapshot at `GET /api/metrics`.

## Deploying behind Cloudflare

Riches Analytics is a normal long-running ASGI app (FastAPI on Uvicorn) with a
small on-disk cache -- it runs on any regular host or container, with
Cloudflare sitting in front as a proxy/CDN (orange-clouded DNS) or via a
Cloudflare Tunnel. **It does not run inside a Cloudflare Worker, and it
cannot be deployed as a Cloudflare Pages project**: Workers (and the
Functions that back a Pages project) execute in a V8-isolate/Pyodide
sandbox with no local filesystem and no arbitrary outbound sockets, so
Uvicorn, httpx's socket-based transport, and this app's `data/cache/*.json`
files can't run there as-is -- that would be a from-scratch rewrite onto a
different runtime, not a deployment step. Pointing a `*.pages.dev` project
at this repo will 404 on every route: Pages serves a static build output
directory (or small edge functions), and this repo has neither -- it needs
an actual running process, which is what the steps below give it.

```bash
docker build -t dfsriches .
docker run -p 8000:8000 dfsriches
```

### Your own domain

The site is served by the Render server (it builds the Expo web build into
the same image). Put your domain on Cloudflare DNS as a proxied CNAME to
`dfs-riches.onrender.com` and add it as a custom domain in Render.

### Deploying on Render

A `render.yaml` [Blueprint](https://render.com/docs/blueprint-spec) is
included so Render can build and run the existing `Dockerfile` with no
manual dashboard configuration:

1. Push this repo to GitHub (already done if you're reading this from a
   clone of it).
2. In the Render dashboard: **New +** -> **Blueprint** -> pick this repo.
   Render reads `render.yaml`, builds the `Dockerfile`, and starts the
   service listening on the `$PORT` it injects.
3. Once it's live at `https://<service-name>.onrender.com`, either use that
   URL directly, or put a custom domain on it and proxy that domain through
   Cloudflare (DNS record set to "Proxied"/orange-clouded) for the CDN/edge
   benefits described below -- **not** a Pages project.

Fly.io and Railway work the same way from the same `Dockerfile` (a
`fly launch` or a GitHub-connected Railway service), just without a
committed blueprint file for them.

What's already wired up for sitting behind Cloudflare:

- **`GET /healthz`** -- a dependency-free liveness check (no outbound calls)
  for the platform's health monitoring or a Cloudflare Tunnel's origin check.
  It returns only `{"status":"ok"}`; configuration status moved to the
  master-only `GET /api/health/detail`.
- **Security hardening settings** (all optional, set in the host's environment):
  `PROXY_SHARED_SECRET` -- add the same value as an `X-Origin-Secret` request
  header in a Cloudflare Transform Rule, and the rate limiter only believes
  `CF-Connecting-IP` / `X-Forwarded-For` on requests that carry it (direct hits on
  the `*.onrender.com` address are counted by their socket address);
  `TRUSTED_PROXY_HOPS` -- take the `X-Forwarded-For` entry that many proxies from
  the end instead of the forgeable first one; `CORS_ORIGINS` -- extra
  comma-separated browser origins allowed to call the API (the site's own hosts,
  `*.onrender.com` and localhost are built in). Failed sign-ins, 403s, 429s and
  oversized bodies are logged as `[SECURITY] {...}` lines for log alerts. The
  Content-Security-Policy is report-only until its violations have been reviewed.
- **Trusted proxy headers** -- the container's entrypoint (`python -m
  app.main`, also the Dockerfile's `CMD`) runs Uvicorn with
  `proxy_headers=True, forwarded_allow_ips="*"`, so `X-Forwarded-Proto` /
  `X-Forwarded-For` from Cloudflare's edge are honored and
  `request.url.scheme` reflects the real client's HTTPS connection rather
  than the plain-HTTP hop from Cloudflare to the origin.
- **Edge-cacheable assets** -- the web build's content-hashed bundles,
  fonts and images (`/_expo/*`, `/assets/*`) are served as immutable, so
  Cloudflare can serve them from cache; pages are `no-cache`.
- **`$PORT`** -- both the Dockerfile and the `python -m app.main`
  entrypoint bind `0.0.0.0` on `$PORT` (default 8000), the convention most
  container platforms (Fly.io, Render, Railway, etc.) use to tell a
  container which port to listen on.

`data/cache/` is a warm-start convenience, not a database -- if it's empty
(a fresh container, no volume mounted) the app just re-fetches from
Sleeper/DraftKings/nflverse on first request and re-populates it, exactly
as it does locally. Mounting a persistent volume at `/app/data/cache`
speeds up cold starts across restarts but is optional.

## Roster moves and injuries (team styles)

A team's style (`app/style_matchup.py`) is read from games already played, so trades, a new quarterback or an injured
receiver show up in it only after games. `app/roster_adjust.py` applies what a 2016-2025 walk-forward back-test
(`scripts/backtest_roster_moves.py` -> `data/roster_move_backtest.json`, coefficients in `data/roster_adjust_model.json`)
found held up out of sample, for the coming week's expected lineup (`scripts/update_roster_adjust.py` ->
`data/roster_adjust.json`; expected starters that differ from the last game's go in `data/roster_adjust_inputs.json`):

| Move | Effect (vs the team's own last 8 games) | Out-of-sample |
|---|---|---|
| New starting QB | 0.51 x the gap in career dropback EPA, 0.15 x the gap in neutral pass rate | EPA/dropback weight t = 9.6 (team's own form: t = 7.7); MSE -1.5%, -7.2% for QBs acquired from another team |
| QB with < 300 career dropbacks | EPA/dropback -0.073, interceptions +0.3 pts, sacks +0.5 pts, red-zone TD rate -4.4 pts, neutral pass rate -0.9 pts | t = -6.7, 3.0, 2.9, -4.5, -1.9; gone by 300 dropbacks |
| WR/TE with 8%+ of recent targets out or traded | EPA/dropback -0.10 and neutral pass rate -4.6 pts per 100% of targets lost | t = -3.1, -3.3; pass rate negative in 10 of 10 seasons |
| Pass rushers added or lost | a defender's own sacks+hits per snap carries to his new team (weight 0.30); a point of pressure rate = -1.07 EPA per dropback allowed | t = 4.1; MSE -0.9% |

Not adopted (no effect out of sample): lost running backs, plays per game, target concentration (rookie QBs do not
concentrate targets), and lost run-stoppers on rush EPA allowed. A label changes only when a move shifts a team by 0.25
standard deviations or more. Game cards show the effect line and the reasons under "Recent roster moves".
Regenerate the back-test and the weekly file with the training data in `data/cache/train` (see the script docstrings).

## Schedule and trend back-test (which way a team is headed)

`scripts/backtest_schedule_trends.py` (2016-2025, seasons 2019+ predicted from earlier ones; results in
`data/schedule_trend_backtest.json`) asks whether opponent-adjusted form, the schedule ahead, and recent moves predict the
next games. The next opponents matter most for defenses (coefficient 0.72 over three games, t 10; error -5%; 0.84 for the
next game alone, t 18), modestly for offenses (0.30, t 3.4) and rushing offenses (0.23), and not for pass offenses or
individual receivers; the schedule part of a recent move has no persistence while the team's own part does (about 0.25,
t 10); the last 3 games are no stickier than the 3 before; one-game target-share spikes keep about 5% of the jump.

Where it is used:

| Finding | In the model |
|---|---|
| Next opponent matters (defense 0.84, offense 0.49) | Already there: every game's totals/spread features, the DST model's opposing-offense inputs and the player projections use the opponent of the game being projected |
| Next 3 opponents (defense 0.72, offense 0.30, rush 0.23, run D 0.41) | "Direction: schedule ahead" on every game card (`app/schedule_outlook.py`), computed live each week from the play-by-play the app already pulls, so it refreshes itself; pass offense (t 1.0) is left out |
| Schedule-driven surges don't carry on; the team's own move does | Styles and cards use season-long rates, not the last game's; the card text says "schedule, not momentum" |
| Opponent-adjusting past games (error -0.1% to -0.5%) | **Not adopted** for totals/spreads: held out against the closing line, adjusted ratings were +0.09% (spread) and -0.32% (total) vs raw ratings' +0.09% and -0.35%, i.e. no edge over the line |

## Starters out (game card)

Each game card has a **Starters out** section built by `app/starters_out.py`: every lineman and defender who is Out, on IR or Doubtful
(or only Questionable) for either team, from ESPN's injury feed, the club sites' injury reports (a day or so ahead of ESPN) and any
breaking news a master entered. A player counts if any source has him; IR players are included, because they never appear on an
inactives list. A **starter** is judged by how much he plays when he plays: his average snap share over his last three games *played*
(within the team's last eight), offensive linemen 70%+ of offensive snaps and defenders 50%+ of defensive snaps, so a starter who has
been hurt for weeks isn't forgotten. Everyone else listed out (backups, special teamers, skill players, players with no 2026 snaps)
appears under "Also out". The game model's own starters-out counts keep their fitted definition (25% of snaps over the team's last
three games, a missed game counting zero) and now also read the club reports; its predictions weren't refit.

## Injured and traded-away teammates (vacated volume)

Two layers (`app/vacated.py`). Before Sleeper has processed an Out, the out player's projected targets and carries go to his
teammates by the shares in the table at the top of that file. After Sleeper has moved them, `top_up()` adds what
`scripts/test_vacated_recipients.py` (actual minus Sleeper's final projection, 2023-2026, every RB/WR/TE projected at 3+) found it
still leaves on the table -- and only for regulars (12%+ of targets or 25%+ of carries over the last three games):

| Recipient | Vacated by | Sleeper's miss per 100% vacated | Applied |
|---|---|---|---|
| WR/TE regular | out WR/TE regulars (15%+ of targets) | +4.65 DK pts (t 2.5) | half, capped at 1.5 |
| RB regular | out RB regulars (25%+ of carries) | +5.69 (t 2.3) | half, capped at 2.0 |
| WR/TE, RB **non-regulars** (backups stepping in) | anyone | +0.4 (t 0.4), +0.3 (t 0.2) | **nothing**: Sleeper already prices them |

A player traded away counts as out for his old team's next game (`app.team_changes.traded_away`, from the trade log). Held out one
season at a time the gain is tiny (-0.09% RMSE WR/TE, -0.23% RB), the WR/TE sign was negative in 2026, hence the half and the caps.
The app's own role/script correction does not hurt rows with a vacancy (Sleeper MAE 5.292 -> 5.264 on 2023-2025, 5.193 -> 5.143 in
2026), so nothing downstream needs undoing.

## Outside sources and two usage signals that did not pay

**Outside sources (`app/outside_sources.py`, files in `data/outside/`).** The Fantasy Footballers' Week 11 tables (projections, ceilings,
projected ownership) and Sharp Football's calls are transcribed by `scripts/import_outside_w11.py`. What they change:

- *Projections.* The Footballers' projection is blended into `proj_points` (the saved optimal lineups) and into the DFS model's `final`
  with a weight by position from `scripts/outside_blend_weights.py`: the weight that minimised squared error on Week 9 (69 players),
  scaled `0.3 * clip(w_opt, 0, 1)` because one week cannot carry a bigger one. Week 9 gave QB 0.30, RB 0.30, DST 0.30, TE 0.11 and WR 0
  (the model beat them at WR: RMSE 9.8 vs 10.5). A Questionable player's outside projection gets the same chance-to-play discount as ours.
  Re-run the script as more weeks are graded; the cap should come off only when the intervals narrow (pooled: 0.65, 80% interval 0.07 to 1.26).
- *Ownership.* Their projected ownership enters the Bayesian ownership model as a `source` observation (once per slate, replayed at build
  time because `data/ownership/` is not committed), so the posterior and the chalk / leverage / fade lists use it. Before: Emmett Johnson 25%,
  Coleman 13%, Tate 5%; after: 69%, 35%, 24% (theirs: 64-74%, 36%, 26%). Not graded yet: no actual ownership for Week 9.
- *Sharp.* Informational notes on the player; no number moves, because it publishes no projections to grade.

**Red-zone usage and role breaks (`scripts/test_usage_signals.py`, `data/usage_signal_tests.json`; not adopted).** 2023-2026, 9,270 RB/WR/TE
games with a Sleeper projection of 3+, actual minus Sleeper's final projection:

- Red-zone share (carries + targets inside the 20 and the 5 over his team's last four games): WR slope t = 1.8, same sign in all four seasons,
  but leave-one-season-out RMSE got slightly worse (+0.1%); RB and TE nothing (t 0.4 and 0.1). Red-zone TD rate: nothing.
- Role breaks (offensive snap share last week vs the two before): a rise of 25+ points (588 games) beat Sleeper's projection by +0.28 +/- 0.28
  points; a fall (306 games) by -0.04 +/- 0.37; the linear slope has t 0.8 and flips sign by season. Sleeper's last projection already absorbs both.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Covers the day-part classification and isolated-game detection
(`tests/test_schedule.py`), the name-normalization/matching logic
(`tests/test_matching.py`), the implied-total/pace-delta math
(`tests/test_game_context.py`), and the trailing-average/DK-scoring math
(`tests/test_nflverse_client.py`) -- all pure functions, so no network
access is needed to run them.

## Project layout

```
app/
  config.py        constants: TTLs, ET timezone, isolated day-part set, paths
  cache.py          on-disk TTL cache for the (large, slow-changing) API responses
  sleeper_client.py Sleeper API: players, projections, schedule/scores
  schedule.py       builds the real Week N schedule + day-part/isolation logic
  nflverse_client.py  real lines/box-scores (games.csv, stats_*_week.csv) + trailing averages
                       + team-vs-team ranking (rank_teams) for the breakdown page
  game_context.py     attaches spread/total/implied-total/pace + trends + vs-line results
  dk_scoring.py       real DraftKings Classic scoring rules, offense + DST
  dk_client.py      DraftKings API: draft-group discovery + salary parsing
  matching.py       DK <-> Sleeper name normalization and matching
  slates.py         orchestrates schedule + DK + Sleeper into the final tables
  ceiling.py        per-player 85th-percentile Ceiling (history x matchup x game env x breakdown x usage)
  optimizer.py      exact DK Classic/Showdown lineup optimizer (integer program)
  optimal.py        per-slate optimal lineups, saved pre-kickoff to data/optimal_lineups.json
  breakdown.py      builds the per-game Week Breakdown page (stats, ranks, original takeaways)
  targets.py        per-team DFS targets tailored to the matchup, with reasons
  weather.py        stadium weather (Open-Meteo / NWS), roofs, kickoff-window summary, projection multipliers
  postgame.py       postgame summaries: result vs lines, game flow, matchups exploited/held, predictability, DFS results
  trenches.py       OL/DL strength, success rates, coverage and scheme tendencies (pbp + FTN + participation), matchup edges
  game_detail.py    the advanced matchup view: chart data + "What it means" notes
  sources.py        projected stat lines from Sleeper, ESPN, CBS
  consensus.py      per-player consensus (mean/median/range/SD/count) + accuracy weighting
  dfs_model.py      the DFS Model: final projections, floor/ceiling, value, uncertainty, summary
  dfs_strategy.py   the Cash/GPP lineup-construction framework (slate, pools, chalk, leverage, stacks, lineups, audits)
  usage.py          recent usage from nflverse: targets, target/air-yards share, aDOT, carries, QB rushing
  lineup_builder.py Classic lineups with stack / bring-back / naked-QB / force / count / uniqueness constraints
  ownership_model.py   Bayesian ownership engine: behavioral prior, sources, crowd, contests, calibration, Monte Carlo
  ownership_report.py  ownership report (table, intervals, movement, concentration, crowd, duplication, leverage)
  ownership_field.py   correlated field-lineup simulator and exact lineup probabilities (duplication)
  ownership_learning.py learns source/user accuracy, calibration, contest shifts, coefficients from actual ownership
  ownership_store.py   append-only storage of sources, crowd, actual ownership, field lineups and history
  models.py         shared pydantic response models
  main.py           FastAPI routes
data/
  dk_overrides.json draftGroupId fallback for already-started slates, one entry per week
  optimal_lineups.json  each slate's optimal lineups as they stood before kickoff
scripts/record_draft_groups.py   records the current week's live ids into dk_overrides.json
scripts/save_optimal_lineups.py  records the current week's open slates' optimal lineups
scripts/source_accuracy.py       grades each projection source vs actual DK points -> data/source_accuracy.json
scripts/weather_effects.py       fits weather effects on 2016-2025 games -> data/weather_effects.json
scripts/late_down_monitor.py     checks whether fading late-down over-performance or penalty-drive luck beats the closing spread
  name_aliases.json manual DK-name -> Sleeper-name bridge, empty by default
  cache/            runtime API response cache (gitignored)
tests/                                                    pytest suite
```
