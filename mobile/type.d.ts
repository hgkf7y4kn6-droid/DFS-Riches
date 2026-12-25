// Global types for Riches Analytics. This file has no imports or exports, so every
// interface here is available app-wide without importing it. Shapes mirror
// the FastAPI responses in app/models.py (backend) one-for-one; keep them in
// sync when a backend model changes.

// ---------------------------------------------------------------- navigation

/** One bottom tab. constants/data.ts maps over these to build the tab bar. */
interface AppTab {
  /** Stable id, used as the React key. */
  id: string;
  /** Route file name inside app/(tabs) (e.g. "index" for app/(tabs)/index.tsx). */
  name: 'index' | 'dfs-model' | 'cash' | 'gpp' | 'foundry' | 'lineups';
  /** Label under the icon and the screen title. */
  title: string;
  /** Icon from constants/icons.ts, tinted with the active/inactive color. */
  icon: import('react-native').ImageSourcePropType;
  /** Shown only to this plan and above (hidden from the tab bar for everyone else). */
  minPlan?: Plan;
}

/** The signed-in user shown in the Home header. */
/** The Home balance card: money spent on lineup submissions and the next contest lock. */
interface HomeBalance {
  /** Dollars spent on contest entries. */
  amount: number;
  /** ISO timestamp of the next lineup lock (first kickoff of the upcoming slate). */
  lineupContestDate: string;
}

/** Props for components/ListHeading.tsx: a section title with a "View all" button. */
interface ListHeadingProps {
  title: string;
  subtitle?: string;
  /** Button label; defaults to "View all". */
  buttonText?: string;
  /** Where the button goes; the button is hidden without it. */
  onPress?: () => void;
}

type UpcomingGameStatus = 'upcoming' | 'live' | 'final';

/** One game as components/UpcomingGamesCard.tsx shows it (lib/games.ts builds these from a Game); spread straight into the card as props. */
interface UpcomingGame {
  id: string;
  /** Matchup, e.g. "IND @ WAS". */
  name: string;
  /** Venue, e.g. "Tottenham Hotspur Stadium" (falls back to the home team). */
  location: string;
  /** Kickoff, e.g. "Sun 10/4 9:30 AM ET". */
  kickoff: string;
  network: string | null;
  /** Whole days until kickoff (0 = today); negative once it has started. */
  daysLeft: number;
  status: UpcomingGameStatus;
  /** Final or in-progress score, e.g. "PIT 24 - CLE 27". */
  score: string | null;
  /** Spread and over/under, e.g. "IND -4.5 · O/U 47.5". */
  lines: string;
  /** Kickoff-window forecast, "Dome" or "Retractable roof". */
  weather: string;
  /** What the forecast does to projections, e.g. "Rain: passing TDs -10%, team scoring -6%, DSTs +6%". */
  weatherImpact: string | null;
  /** Away team logo. */
  icon: import('react-native').ImageSourcePropType;
  /** Home team logo. */
  opponentIcon: import('react-native').ImageSourcePropType;
  /** Island-game window label (e.g. "Sun Morning"); null for Sunday main-slate games. */
  islandLabel: string | null;
}

/** One Home section: what it's called and how it's laid out. */
interface HomeSection {
  id: 'profit' | 'upcoming' | 'slates' | 'free' | 'contests' | 'lines';
  title: string;
  subtitle: string;
  /** Whether the section starts expanded. */
  defaultExpanded: boolean;
}

// ------------------------------------------------------------------ schedule

/** Every broadcast window a game can fall in (app/schedule.classify_day_part). */
type DayPart =
  | 'SUN_MORNING' | 'SUN_EARLY' | 'SUN_LATE' | 'SUN_NIGHT'
  | `${'MON' | 'TUE' | 'WED' | 'THU' | 'FRI' | 'SAT'}_${'EARLY' | 'LATE' | 'NIGHT'}`;

/** A team's own trailing average over its last 3/6/9 games. */
interface TeamTrend {
  l3: number | null;
  l6: number | null;
  l9: number | null;
}

interface PaceStat {
  actual_plays: number | null;
  baseline_plays: number | null;
  /** actual - baseline; positive = faster than expected. */
  delta: number | null;
  trend: TeamTrend | null;
}

/** Closing betting lines, and how the game performed against them once final. */
interface GameContext {
  away_spread: number | null;
  home_spread: number | null;
  total_line: number | null;
  away_implied_total: number | null;
  home_implied_total: number | null;
  away_spread_trend: TeamTrend | null;
  home_spread_trend: TeamTrend | null;
  away_total_trend: TeamTrend | null;
  home_total_trend: TeamTrend | null;
  away_implied_total_trend: TeamTrend | null;
  home_implied_total_trend: TeamTrend | null;
  /** What each team actually scored / allowed over its recent games (results, not market lines). */
  away_points_for_trend?: TeamTrend | null;
  home_points_for_trend?: TeamTrend | null;
  away_points_against_trend?: TeamTrend | null;
  home_points_against_trend?: TeamTrend | null;
  is_final: boolean;
  away_score: number | null;
  home_score: number | null;
  /** Home margin vs home spread; + = home covered, - = away covered. */
  spread_result: number | null;
  /** Combined score - total; + = over. */
  total_result: number | null;
  away_pace: PaceStat | null;
  home_pace: PaceStat | null;
}

type WeatherSeverity = 'good' | 'fair' | 'poor' | 'bad' | string;

/** Kickoff-window forecast for a game (app/weather.py). */
interface GameWeather {
  venue: string | null;
  roof: 'outdoors' | 'dome' | 'retractable' | string;
  temp_f: number | null;
  wind_mph: number | null;
  precip_chance: number | null;
  condition: string | null;
  available: boolean;
  indoor: boolean;
  severity: WeatherSeverity | null;
  summary: string | null;
  /** Plain-English projection impact, e.g. "passing yards -4%". */
  impact: string | null;
  /** Projection multipliers (pass_yd, pass_td, rush_td, points, dst). */
  multipliers?: Partial<Record<'pass_yd' | 'pass_td' | 'rush_td' | 'points' | 'dst', number>>;
  /** Weather that was actually played in (finished games). */
  observed?: boolean;
  source: string | null;
  long_range: boolean;
}

interface Game {
  game_id: string;
  season: number;
  week: number;
  away: string;
  home: string;
  kickoff_utc: string;
  /** Pre-formatted, e.g. "Sun 10/4 1:00 PM ET". */
  kickoff_et: string;
  network: string | null;
  day_part: DayPart;
  /** An island game: the lone game in a window outside the Sunday main slate. */
  isolated: boolean;
  context: GameContext | null;
  weather: GameWeather | null;
}

interface WeekSchedule {
  season: number;
  week: number;
  games: Game[];
  isolated_games: Game[];
}

// -------------------------------------------------------------------- slates

type SlateType = 'classic' | 'showdown';
type SlateSource = 'live' | 'override' | 'unavailable' | 'upload';

interface Slate {
  /** e.g. "classic", "classic_sunday", "showdown_thu_night", "showdown_sun_morning". */
  slate_id: string;
  label: string;
  slate_type: SlateType;
  day_part: DayPart | null;
  draft_group_id: number | null;
  games: Game[];
  available: boolean;
  source: SlateSource;
  /** "fd": an uploaded FanDuel slate (Pro; app.fd_store). */
  site?: 'dk' | 'fd';
}

interface WeekData {
  schedule: WeekSchedule;
  slates: Slate[];
}

/** DraftKings injury/game status: "Healthy", "Q", "D", "O"/"OUT", "IR", ... */
type InjuryStatus = 'Healthy' | 'Q' | 'D' | 'O' | 'OUT' | 'IR' | string;

/** "" for Classic, "CPT" or "FLEX" for Showdown. */
type RosterSlot = '' | 'CPT' | 'FLEX';

interface Player {
  name: string;
  team: string;
  opponent: string;
  position: 'QB' | 'RB' | 'WR' | 'TE' | 'DST' | 'K' | string;
  roster_slot: RosterSlot;
  salary: number;
  /** DK points: Sleeper's projected line, matchup/weather adjusted; x1.5 for CPT. */
  proj_points: number;
  proj_notes: string[];
  dk_fppg: number | null;
  sleeper_proj: number | null;
  trend_l3: number | null;
  trend_l6: number | null;
  trend_l9: number | null;
  /** DK points per game this season: the baseline trailing trends are colored against. */
  trend_season?: number | null;
  /** 85th-percentile DK score estimate; x1.5 for CPT. */
  ceiling: number | null;
  ceiling_notes: string[];
  value_per_1k: number;
  game_info: string;
  injury: InjuryStatus | null;
  sleeper_player_id: string | null;
  dk_draftable_id: number | null;
  /** Role on his team this week, from projections and recent snap share. */
  role?: PlayerRole | null;
  /** Average offensive snap % over his last 3 games. */
  snap_pct?: number | null;
  usage_trend?: UsageTrend | null;
  team_share?: TeamShare | null;
  /** Questionable: chance he plays (already in proj_points) and this week's practice log. */
  play_chance?: number | null;
  practice?: string | null;
}

/** RB/WR/TE: share of the team's skill-position touches (carries + receptions) and DK points over its
 *  last 3 games, and where each ranks among the team's RBs, WRs and TEs (1 = most). */
interface TeamShare {
  touch_pct: number;
  touch_rank: number;
  fp_pct: number;
  fp_rank: number;
  /** Skill players compared. */
  of: number;
  games: number;
}

/** A role that just shifted: the latest game's snaps/usage against the games before it. */
interface UsageTrend {
  direction: 'up' | 'down';
  /** e.g. "Role growing: 64% of snaps in Week 3 vs 42% in Weeks 1-2; ..., taking work from Tyler Allgeier." */
  text: string;
  snap_delta?: number;
  /** This season's last (up to 4) games, oldest first. */
  series?: { week: number; snap_pct: number | null; opps: number }[];
  /** "carries + targets" (RB) or "targets". */
  unit?: string;
  /** Teammates at the position who moved the other way. */
  partners?: string[];
  sustained?: boolean;
  /** Passed the genuine-shift bar (see app.roles). */
  genuine?: boolean;
}

/** starter: top of the depth chart; rotation: real share of the work (committee backs, WR4s on the field). */
type PlayerRole = 'starter' | 'rotation' | 'backup' | 'out';

interface SlatePlayers {
  slate: Slate;
  players: Player[];
  unmatched_dk_names: string[];
  match_count: number;
  total_count: number;
  /** Inputs that were missing or older than their refresh allows. */
  warnings?: string[];
}

// ------------------------------------------------------------------- lineups

/** A player inside a saved optimal lineup. */
interface LineupPlayer {
  slot: string;
  name: string;
  position: string;
  team: string;
  opponent: string;
  roster_slot: RosterSlot;
  salary: number;
  proj_points: number;
  ceiling: number | null;
  sleeper_proj: number | null;
  game_info: string;
  injury: InjuryStatus | null;
  dk_draftable_id: number | null;
  dk_fppg: number | null;
  /** His game has kicked off: kept in the lineup as saved before kickoff. */
  locked?: boolean;
  /** Added once the slate is final. */
  actual?: number;
}

interface OptimalLineup {
  /** proj_points: the Safe lineup; tournament: the stacked Tournament lineup; ceiling: retired (old records, Showdown). */
  metric: 'proj_points' | 'tournament' | 'ceiling' | string;
  label: string;
  players: LineupPlayer[];
  salary: number;
  /** Absent on the hindsight (best possible) lineup. */
  proj_points?: number;
  ceiling?: number;
  actual?: number;
}

/** live: recalculated until the last kickoff (players lock as their games start); saved: frozen; final: scored. */
/** What a Best contests score weighs: low rake, share of the field paid, first prize for the fee, small field. */
type ContestFactor = 'rake' | 'paid' | 'payout' | 'field';

/** Tournament, Booster (multiplier), League or Qualifier. */
type ContestKind = 'Tournament' | 'Booster' | 'League' | 'Qualifier' | '50/50' | 'Double Up' | 'Triple Up';

/** One DraftKings GPP from /api/contests/best. rake and paid_pct are 0-1 ratios; score is 0-100. */
interface BestContest {
  id: number;
  name: string;
  game_type: string;
  entry_fee: number;
  max_entries: number;
  field_size: number;
  entries: number;
  prize_pool: number;
  rake: number;
  guaranteed: boolean;
  kind: ContestKind;
  /** The slate: "Main", "Thu-Mon", "Early Only", "SEA @ DEN"... */
  slate: string;
  start_utc: string | null;
  start_label: string;
  draft_group_id: number;
  template_id: number;
  paid_places: number | null;
  paid_pct: number | null;
  /** First-place prize (cash plus tickets/seats at face value), and as a multiple of the entry fee. */
  top_prize: number | null;
  top_multiple: number | null;
  score: number;
  /** A-F grade: a tournament against the other GPPs on its slate (small field, few entries, flat payout, low rake); a Double Up by its size and payout ratio (B at best); null for 50/50s and Triple Ups. */
  grade: 'A' | 'B' | 'C' | 'D' | 'F' | null;
  grade_score: number | null;
  /** The name without its slate when the contest runs on several slates, else the name. */
  title: string;
  /** Copies DraftKings lists of this contest, on this and other slates (this row is the fullest copy). */
  copies: number;
  /** Every slate a copy is on, soonest first. */
  slates: string[];
  /** A copy runs on the slate selected in the app (this row is that slate's fullest copy). */
  on_selected_slate: boolean;
}

/** A free DraftKings NFL contest that pays cash, from /api/contests/free. */
interface FreeContest {
  id: number;
  name: string;
  game_type: string;
  prize_pool: number;
  /** DraftKings' cash prize text, e.g. "$2,000". */
  cash: string | null;
  field_size: number;
  entries: number;
  max_entries: number;
  slate: string;
  start_utc: string | null;
}

interface FreeContestsResponse {
  contests: FreeContest[];
  updated_at: string;
}

interface BestContestsResponse {
  entry_groups: { id: string; label: string; min: number; max: number }[];
  fee_groups: { id: string; label: string }[];
  kinds: ContestKind[];
  /** Each factor's share (0-1) of the score: low rake, share of field paid, first prize for the fee, small field. */
  weights: Record<ContestFactor, number>;
  /** Points per factor when the user sets none, and the most a factor can have. */
  default_weights: Record<ContestFactor, number>;
  max_weight: number;
  selected: { entries: string[]; fees: string[]; excluded: ContestKind[]; guaranteed: 'any' | 'yes' | 'no'; min_grade: 'any' | 'A' | 'B' | 'C' | 'D'; sort: 'score' | 'grade' };
  /** Contests matching the selection (copies collapsed), of which up to 15 are listed. */
  matching: number;
  /** The slate selected in the app and how many matching contests run on it (listed first); null when none is. */
  selected_slate: { draft_group_id: number; matching: number; only?: boolean } | null;
  /** The selected slate's contests first, then the rest; best first within each. Started slates are left out. */
  contests: BestContest[];
  updated_at: string;
}

type OptimalStatus = 'live' | 'saved' | 'final' | 'none';

interface OptimalResponse {
  status: OptimalStatus;
  saved_at: string | null;
  results_at: string | null;
  lineups: OptimalLineup[];
  hindsight: OptimalLineup | null;
  /** Live, with games underway: players locked across the lineups, and how many games have started. */
  locked_players?: number;
  games_started?: number;
}

/** One position in the lineup builder's roster template. */
interface SlotDef {
  label: string;
  /** Classic: positions allowed in this slot. */
  allow?: string[];
  /** Showdown: the roster slot this position takes. */
  rosterSlot?: RosterSlot;
}

/** A lineup being built: one entry per SlotDef, null while open. */
type BuilderLineup = (Player | null)[];

interface LineupSummary {
  salary: number;
  remaining: number;
  avgRemaining: number | null;
  proj: number;
  ceiling: number;
  filled: number;
  total: number;
  valid: boolean;
  errors: string[];
}

// ------------------------------------------------- weekly breakdown (game)

/** A team's trailing profile entering the game; ranks are 1 = best for that side of the ball. */
interface TeamStatLine {
  team: string;
  points_for: number | null;
  points_for_rank: number | null;
  points_against: number | null;
  points_against_rank: number | null;
  yards_per_play: number | null;
  yards_per_play_rank: number | null;
  yards_allowed_per_play: number | null;
  yards_allowed_per_play_rank: number | null;
  plays_per_game: number | null;
  plays_rank: number | null;
  tempo_secs: number | null;
  tempo_rank: number | null;
  pass_pct: number | null;
  rush_pct: number | null;
  opp_pass_pct_allowed: number | null;
  opp_pass_pct_allowed_rank: number | null;
  opp_rush_pct_allowed: number | null;
  opp_rush_pct_allowed_rank: number | null;
}

/** A DFS target for one team in one game. */
interface TopPlayer {
  name: string;
  position: string;
  salary: number;
  trend_l3: number | null;
  ceiling: number | null;
  proj_points: number | null;
  role: 'Core' | 'Value' | string;
  usage_l3: number | null;
  /** Showdown slates: his Captain price (`salary` is his Flex price). */
  cpt_salary?: number | null;
  reasons: string[];
}

/** One side's play-by-play line for the game (app.postgame team_stats). */
interface PostgameTeamStats {
  plays: number | null;
  success: number | null;
  epa_play: number | null;
  db_epa: number | null;
  rush_epa: number | null;
  explosive: number | null;
  sacks_taken: number | null;
  turnovers: number | null;
  yards_per_play: number | null;
}

/** A pregame trench matchup against what happened on the game's competitive plays. */
interface PostgameMatchup {
  label: string;
  offense: string;
  attempts: number;
  actual: number;
  expected: number;
  league: number;
  z: number;
  better: number;
  verdict: 'exploited' | 'held' | 'to form' | string;
  call: string | null;
  pregame: { edge: number; strength: string } | null;
  text: string;
}

interface PostgameDfsPlayer {
  name: string;
  team: string;
  position: string;
  points: number;
  salary: number | null;
  value?: number | null;
}

interface PostgameDfsTarget extends PostgameDfsPlayer {
  proj: number | null;
  ceiling: number | null;
  role: string;
  result: string;
}

interface GamePostgame {
  headline?: string;
  result?: string[];
  flow?: string[];
  team_stats?: Record<string, PostgameTeamStats>;
  matchups?: PostgameMatchup[];
  predictability?: {
    verdict: string;
    surprises?: string[];
    winner?: string;
    line_win_prob?: number | null;
    margin_miss?: number | null;
    margin_miss_share?: number | null;
    total_miss?: number | null;
    total_miss_share?: number | null;
    text?: string[];
  } | null;
  dfs?: { top_scorers: PostgameDfsPlayer[]; targets: PostgameDfsTarget[]; text?: string | null; note?: string | null } | null;
  note?: string | null;
}

interface GameBreakdown {
  game: Game;
  away_stats: TeamStatLine;
  home_stats: TeamStatLine;
  total_rank_this_week: number | null;
  away_implied_rank_this_week: number | null;
  home_implied_rank_this_week: number | null;
  takeaways: string[];
  away_top_players: TopPlayer[];
  home_top_players: TopPlayer[];
  postgame: GamePostgame | null;
}

/** What a defense allows to one position: DK points/game (last 8) vs league. */
interface PositionMatchup {
  position: string;
  allowed: number | null;
  league_avg: number | null;
  /** +0.42 = allows 42% more than average. */
  vs_avg: number | null;
  /** 1 = allows the most. */
  rank: number | null;
}

interface UsageShare {
  name: string;
  position: string;
  injury: string;
  /** Share of team targets + carries this season. */
  share_season: number;
  /** Last 3 / 6 / 9 games; null until he has played that many this season. */
  share_l3: number | null;
  share_l6: number | null;
  share_l9: number | null;
  share_l8: number | null;
}

interface LeagueContext {
  yards_per_play: number | null;
  points: number | null;
  tempo_secs: number | null;
  plays: number | null;
  pass_rate: number | null;
}

/** /api/breakdown/game/{id}: everything the website's Weekly Breakdown shows for one game. */
interface GameDetail {
  breakdown: GameBreakdown;
  league: LeagueContext;
  /** What the AWAY defense allows (the home offense attacks it). */
  away_def_vs_pos: PositionMatchup[];
  home_def_vs_pos: PositionMatchup[];
  away_usage: UsageShare[];
  home_usage: UsageShare[];
  /** Section -> 1-2 sentence takeaway: vegas, weather, away_offense, home_offense, tempo, tendency, positions, usage, trenches. */
  insights: Record<string, string>;
  trenches?: TrenchDetail | null;
  units?: GameUnits | null;
  /** Seconds per drive, explosive pass rate and drive velocity (app.advanced_env pace_card). */
  pace?: GamePace | null;
  /** {team: ...}: starters out (Out / IR / Doubtful) from ESPN, the club reports and breaking news, the ones who are only Questionable, and everyone else out. */
  starters_out?: Record<string, StartersOutTeam> | null;
}

interface StarterOut {
  name: string;
  /** CB, DB, DL, LB or OL. */
  position: string;
  unit: 'OL' | 'DL' | 'LB' | 'DB';
  status: 'Out' | 'IR' | 'Doubtful' | 'Questionable';
  /** His average share of snaps over his last three games played, in percent. */
  share: number;
  sources: string[];
}

interface StartersOutTeam {
  starters: StarterOut[];
  questionable: StarterOut[];
  others: string[];
}

/** One offense's drive pace: season-to-date seconds per drive and explosive pass rate, league ranks (1 = quickest / most explosive). */
interface TeamPace {
  sec_per_drive: number;
  sec_per_drive_rank: number;
  explosive_pass: number;
  explosive_pass_rank: number;
}

interface GamePace {
  teams: Record<string, TeamPace>;
  /** Both offenses' explosive pass rates over their combined seconds per drive, x 1000. */
  drive_velocity: number;
  league_drive_velocity: number;
  vs_league: number;
  note: string;
}

/** One unit metric: season-to-date per game, league rank (1 = best) and trailing windows (null until played). */
interface UnitMetric {
  value: number;
  rank: number;
  l3: number | null;
  l6: number | null;
  l9: number | null;
}
interface TeamUnits {
  games: number;
  offense: Record<string, UnitMetric>;
  defense: Record<string, UnitMetric>;
}
interface UnitLeague {
  avg: number | null;
  label: string;
  unit: string;
  better: 'high' | 'low';
}
interface GameUnits {
  away: TeamUnits;
  home: TeamUnits;
  league: { offense: Record<string, UnitLeague>; defense: Record<string, UnitLeague> };
  teams_ranked: number;
}

/** Offense unit vs the defense unit it faces: positive = offense advantage (league z-score difference). */
interface TrenchEdge {
  edge: number;
  strength: 'strong' | 'lean' | 'neutral';
  offense_rank: number;
  defense_rank: number;
}
interface TrenchMatchup {
  offense: string;
  defense: string;
  edges: Partial<Record<'protection' | 'run' | 'pass', TrenchEdge>>;
  notes: string[];
}
interface TrenchTeam {
  team: string;
  games: number;
  units: Record<string, { label: string; rank: number; z: number }>;
  off: Record<string, number | null>;
  def: Record<string, number | null>;
  cov: Record<string, number | string | null>;
  /** Late-down success beyond the early-down pace (offense, defense, net); a monitor, not a model input. */
  late_downs?: { offense: number; defense: number; net: number; z?: number; flag?: 'hot' | 'cold' | null } | null;
}
interface TrenchDetail {
  away: TrenchTeam;
  home: TrenchTeam;
  away_offense: TrenchMatchup;
  home_offense: TrenchMatchup;
  league: { off?: Record<string, number | null>; def?: Record<string, number | null>; cov?: Record<string, number | string | null> };
  coverage_season?: number | null;
  window?: string | null;
  insight: string;
  late_down_notes?: string[];
}

// ------------------------------------------------------- DFS model (/api/dfs-model)

/** A player as the DFS model reports him (table rows, pools, stacks and lineups share these fields). */
interface DfsPlayer {
  id: number;
  name: string;
  position: string;
  team: string;
  opponent: string;
  salary: number;
  /** Final projection: source consensus with matchup/weather adjustments. */
  final: number;
  floor: number | null;
  ceiling: number | null;
  /** Points per $1k of salary. */
  value: number | null;
  /** Expected roster %, 0-100. */
  ownership: number | null;
  popularity?: string;
  injury: InjuryStatus | null;
  uncertainty_label?: string;
  reasons?: string[];
  reason?: string;
  why_popular?: string;
  risk?: string;
  classification?: string;
  slot?: string;
  role?: PlayerRole | null;
  snap_pct?: number | null;
  usage_trend?: UsageTrend | null;
  team_share?: TeamShare | null;
  /** RB/WR/TE: the opponent's starting corners out (already in his projection or ceiling). */
  opp_cb_out?: number | null;
  /** Questionable: chance he plays (already in the projection) and this week's practice log. */
  play_chance?: number | null;
  practice?: string | null;
  /** Prop medians and ladder chances by stat (pass_yd, rush_yd, rec_yd, rec), from app.prop_pricer; Pro only (left out for free accounts). */
  props?: Record<string, PropPrice> | null;
}

/** One stat's prop pricing: the median and P(stat >= rung) for each ladder rung ("50": 0.57). */
interface PropPrice {
  median: number;
  ladder: Record<string, number>;
}

/** One game's environment for DFS, ranked across the slate (1 = best). */
interface StyleMatchup {
  offense: string;
  defense: string;
  off_style: string;
  def_style: string;
  /** Plain-English versions: "pass-heavy and efficient", "leaky, weaker against the run". */
  off_text?: string;
  def_text?: string;
  /** Why the pairing leans (or doesn't), in a sentence. */
  lean_text?: string;
  /** Styles that changed because of roster moves ("IND offense now run-heavy ... (was pass-heavy ...)"). */
  flips?: string[];
  /** 'pass' / 'run' when the cell moved pass attempts 1.5+ vs the line in 75%+ of seasons. */
  lean: 'pass' | 'run' | null;
  pass_att: number | null;
  rush_att: number | null;
  dk: Record<string, number | null>;
  text: string;
}

/** A trade or coaching change of the last few weeks (data/context_changes.json). */
interface RosterMove {
  label: string;
  type: string;
  effective_week: number;
}

/** Back-tested effect of a team's roster moves for the game (app.roster_adjust). */
interface RosterAdjust {
  d_epa_db: number;
  d_pass_rate: number;
  d_def_epa_db: number;
  d_pressure_events: number;
  reasons: string[];
}

/** One line of a team's direction: its schedule ahead against the one behind (app.schedule_outlook). */
interface ScheduleOutlookLine {
  unit: string;
  better: boolean;
  text: string;
}

interface DfsGameEnv {
  /** "JAX@CIN". */
  game: string;
  away: string;
  home: string;
  kickoff: string;
  total: number | null;
  spread_home: number | null;
  away_implied: number | null;
  home_implied: number | null;
  env_score: number;
  env_rank: number;
  pop_rank: number;
  /** Share of the field expected in this game, 0-1. */
  pop_share: number;
  shootout: boolean;
  negative_script: boolean;
  favorite: string | null;
  underdog: string | null;
  live_dog: boolean;
  script: string;
  trench_notes: string[];
  weather: GameWeather | null;
  ownership_vs_quality?: string;
  tempo_ranks: Record<string, number>;
  pass_rate_ranks: Record<string, number>;
  /** Drive velocity, run funnels, four-man pressure, playcaller pace and separation (app.advanced_env). */
  advanced_env?: AdvancedEnv | null;
  /** Pass-funnel, pressure-fragility and lean flags from advanced_env. */
  advanced_notes?: string[];
  /** Shootout leverage (app.shootout_leverage): expected share of the slate's top scorers vs the field's share. */
  shootout_leverage?: {
    expected_share: number;
    own_share: number;
    leverage: number;
    rank: number;
    flag: boolean;
    over_by_10: number | null;
    points_50: number | null;
  } | null;
  shootout_note?: string;
  /** The weekly audit checklist (app.game_model): which items fire and each item's 2023-2025 record. */
  checklist?: ChecklistItem[] | null;
  /** Each offense's style vs the opposing defense's style, this season (app.style_matchup). */
  style_matchup?: StyleMatchup[] | null;
  /** {team: moves} for each side: trades and coaching changes of the last 3 weeks. */
  roster_moves?: Record<string, RosterMove[]> | null;
  /** {team: effect} for teams whose expected quarterback, receivers or pass rush changed. */
  roster_adjust?: Record<string, RosterAdjust> | null;
  /** {team: lines}: which way each side is headed given the opponents ahead vs behind. */
  schedule_outlook?: Record<string, ScheduleOutlookLine[]> | null;
  /** Game model v2: the market line plus a correction fit on 2023-2025. */
  model_v2?: {
    fair_total: number;
    total_adj: number;
    fair_home_margin: number;
    margin_adj: number;
    qbs: Record<string, { name: string | null; dropback_epa: number; dropbacks: number }>;
    ol_out: Record<string, number>;
  } | null;
}

interface ChecklistItem {
  id: string;
  label: string;
  /** true = fires, false = doesn't, null = no data. */
  flag: boolean | null;
  /** The direction the item points when it fires. */
  call: 'Over' | 'Under' | null;
  record: { hit: number; n: number; pct: number | null } | null;
}

interface AdvancedEnv {
  /** 0.7 x total + adj. */
  score: number | null;
  /** The index's adjustment: positive = faster, more explosive, less pressure-prone than the total implies. */
  adj: number;
  parts: { drive_velocity: number; funnel: number; playcaller_pace: number; separation: number; trench_penalty: number };
  lean?: 'Over' | 'Under' | 'Neutral';
  vs_slate?: number;
}

interface DfsStack {
  game: string;
  team: string;
  /** e.g. "Basic stack + bring-back". */
  type: string;
  qb: string;
  players: DfsPlayer[];
  salary: number;
  final: number;
  ceiling: number;
  env_rank: number;
  pop_rank: number;
  score: number;
  bring_back_note: string | null;
  script: string;
  reason: string;
}

interface DfsLineupEval {
  ownership_total: number;
  quality: number;
  checklist: { item: string; ok: boolean }[];
  audit: Record<string, string>;
  win_scenario?: string;
}

interface DfsLineup {
  label: string;
  type: 'cash' | 'gpp' | 'contrarian' | string;
  construction: string;
  idea: string;
  players: DfsPlayer[];
  salary: number;
  final: number;
  floor: number;
  ceiling: number;
  eval: DfsLineupEval;
  strengths?: string[];
  risks?: string[];
}

interface DfsPositionPool {
  cash: DfsPlayer[];
  gpp: DfsPlayer[];
}

/** The DFS model for one Classic slate. */
interface DfsModel {
  available: boolean;
  reason?: string;
  season: number;
  week: number;
  slate: { slate_id: string; label: string; games: number };
  /** Classic slates the model can run on. */
  slates: { slate_id: string; label: string }[];
  generated_at: string;
  table: DfsPlayer[];
  strategy: {
    games: DfsGameEnv[];
    stacks: DfsStack[];
    pools: {
      QB: DfsPositionPool;
      RB: DfsPositionPool;
      WR: DfsPositionPool;
      TE: { pay_up: DfsPlayer[]; punt: DfsPlayer[]; cash_ids: number[]; recommendation: { strategy: string; why: string } };
      DST: DfsPlayer[];
      salary_savers: DfsPlayer[];
    };
    gpp_pool: Record<'core' | 'chalk' | 'leverage' | 'low_owned_ceiling' | 'salary_savers', DfsPlayer[]>;
    fades: Record<'cash' | 'gpp' | 'over_owned' | 'fragile_chalk' | 'poor_fit', DfsPlayer[]>;
  };
  lineups: { cash: DfsLineup[]; gpp: DfsLineup[]; contrarian: DfsLineup[] };
}

// --------------------------------------------- cash / GPP plays (/api/plays)

type PlayContest = 'cash' | 'gpp';
/** Ownership contest types: cash, small-field GPP, large-field GPP. */
type OwnershipContest = 'cash' | 'small_gpp' | 'large_gpp';
type PlayTag = 'prioritize' | 'neutral' | 'fade';

/** One player's play strength and expected field ownership for a contest type. */
interface ActualOwnershipSummary {
  uploaded_at: string | null;
  players: number;
  /** Mean absolute miss of the projection, in ownership points. */
  mae: number | null;
  misses: { name: string; position: string; team: string; actual: number | null; projected: number | null }[];
}

/** How a player's leverage was built (app/leverage.py). */
interface LeverageDetail {
  /** Fair ownership: the position's (Showdown: the slot's) ownership redistributed by efficiency-adjusted odds (percent). */
  fair_own: number | null;
  own: number | null;
  /** True when `own` is uploaded actual ownership rather than the projection. */
  own_is_actual?: boolean;
  /** True Efficiency-Adjusted Projection. */
  teap: number | null;
  /** Efficiency-adjusted hit odds (GPP: ceiling score; cash: 2.5x salary), 0-1. */
  p: number | null;
  /** Matchup-Efficiency Multiplier and its parts (league z-scores). */
  mem: number;
  off_z: number;
  def_z: number;
  pos_z: number;
  verdict: 'Efficient secret' | 'Public trap' | 'Mirage' | null;
  /** Showdown only: the roster slot this number is for (Captain and Flex ids are separate contests). */
  slot?: 'CPT' | 'FLEX';
}

/** Leverage for every player on one slate, by DraftKings draftable id (GET /api/slates/{id}/leverage). */
interface SlateLeverage {
  available: boolean;
  slate_id: string;
  slate_type?: 'classic' | 'showdown';
  reason?: string;
  note?: string;
  players: Record<string, { name: string; team: string; leverage: number; leverage_detail: LeverageDetail | null; slot: 'CPT' | 'FLEX' | null }>;
}

interface PlayPlayer {
  /** RB/WR/TE: the opponent's starting corners out (already in his projection or ceiling). */
  opp_cb_out?: number | null;
  /** Questionable: chance he plays (already in the projection) and this week's practice log. */
  play_chance?: number | null;
  practice?: string | null;
  /** The projection's weather adjustment (outdoor games where weather moved it). */
  weather?: { factor: number; text: string | null } | null;
  /** 1-based strength-of-play rank in a ranking list; null in the full player list. */
  rank: number | null;
  id: number;
  name: string;
  position: string;
  team: string;
  opponent: string;
  salary: number;
  injury: InjuryStatus | null;
  final: number;
  floor: number;
  ceiling: number;
  value: number;
  implied: number;
  /** Cash: P(2.5x salary). GPP: P(the position's tournament-winning score). 0-1. */
  p_hit: number;
  /** Strength of play (weighted z-scores within the position). */
  score: number;
  /** Each component's z-score: p_hit, floor or leverage, salary, env. */
  parts: Record<string, number>;
  /** GPP: P(ceiling) / large-field ownership (1.0 = owned in line with the ceiling odds); null for cash. */
  leverage_ratio: number | null;
  /** Uploaded actual contest ownership (percent) where known, per field. */
  actual_ownership?: Partial<Record<OwnershipContest, number>>;
  /** Fair minus projected ownership for this contest's field, in percentage points (app/leverage.py). */
  leverage?: number | null;
  leverage_detail?: LeverageDetail | null;
  /** Blended expected ownership, percent, per contest type. */
  ownership: Partial<Record<OwnershipContest, number>>;
  /** Each model's estimate (percent) before the blend: sim, bt, frac_logit, gbm. */
  ownership_models: Partial<Record<OwnershipContest, Record<string, number>>>;
  tag: PlayTag;
  tag_reason: string;
  role?: PlayerRole | null;
  snap_pct?: number | null;
  usage_trend?: UsageTrend | null;
  team_share?: TeamShare | null;
  features: {
    value_ratio: number;
    position_value_rank: number;
    salary_delta_vs_average: number;
    team_implied_total: number;
    position_scarcity_index: number;
    is_backup_injury_start: boolean;
  };
}

interface OwnershipModelInfo {
  label: string;
  /** Blend weights of the models in use (untrained ones drop out). */
  weights: Record<string, number>;
  /** The simulated field's price of $1k of salary, in points. */
  price_per_k: number;
  training: { slates: number; rows: number; frac_logit: boolean; gbm: boolean };
  simulated_lineups: number;
}

interface PlaysResponse {
  available: boolean;
  reason?: string;
  contest: PlayContest;
  slate: { slate_id: string; label: string; games: number };
  slates: { slate_id: string; label: string }[];
  /** Top 5 QB, 10 RB, 10 WR, 5 TE by strength of play. */
  rankings: Record<'QB' | 'RB' | 'WR' | 'TE', PlayPlayer[]>;
  /** Every playable player, most owned first. */
  players: PlayPlayer[];
  ownership_models: Partial<Record<OwnershipContest, OwnershipModelInfo>>;
  /** Players whose roles are genuinely shifting, biggest snap moves first. */
  role_shifts?: PlayPlayer[];
  /** GPP only: the 10 highest large-field ownerships across positions. */
  chalk?: PlayPlayer[];
  /** GPP only: the 10 best ceiling-odds-per-ownership pivots across positions. */
  leverage?: PlayPlayer[];
  /** Uploaded actual ownership per field: when, how many players, model error and the biggest misses. */
  actual_ownership?: Partial<Record<OwnershipContest, ActualOwnershipSummary>>;
  /** GPP: the top 10 leverage plays at each position, strongest first. */
  leverage_by_position?: Partial<Record<string, PlayPlayer[]>>;
}

/** The user's own Prioritize / Neutral / Fade calls for one pool, by player id. */
type PoolTags = Record<number, PlayTag>;

interface PlayerGameStats {
  passing?: { cmp: number; att: number; yds: number; td: number; int: number; sacks: number };
  rushing?: { att: number; yds: number; td: number };
  receiving?: { tgt: number; rec: number; yds: number; td: number; target_share?: number };
  defense?: { sacks: number; int: number; fum_rec: number; td: number; pts_allowed: number | null };
}

/** One past game: snap share, DK points and the position's relevant box-score lines. */
interface PlayerGame {
  season: number;
  week: number;
  team: string;
  opponent: string;
  dk_points: number;
  /** Percent of the offense's snaps; null for DSTs or a missing snap row. */
  snap_pct: number | null;
  offense_snaps: number | null;
  stats: PlayerGameStats;
}

interface PlayerGamesResponse {
  name: string;
  position: string;
  team: string;
  /** Newest first. */
  games: PlayerGame[];
  summary: { games: number; avg_dk_points: number | null; avg_snap_pct: number | null };
}

// --------------------------------------------------------- contest entries

/** DraftKings contest formats tracked separately in the profit/loss tracker. */
type ContestType = 'gpp' | 'cash' | 'h2h' | 'single_entry' | 'satellite';

interface ContestTypeInfo {
  id: ContestType;
  /** e.g. "Tournament (GPP)". */
  title: string;
  /** Chip label, e.g. "GPP". */
  short: string;
  description: string;
}

/**
 * One contest entry the user logged: what they paid and, once the contest
 * settles, what they won. Stored on the device (lib/submissions-context.tsx).
 */
interface LineupSubmission {
  id: string;
  /** ISO timestamp the entry was logged. */
  createdAt: string;
  season: number;
  week: number;
  slateId: string;
  slateLabel: string;
  contestType: ContestType;
  /** Optional contest name, e.g. "NFL $5 Millionaire Maker". */
  contestName: string;
  /** Fee per entry, in dollars. */
  entryFee: number;
  /** How many entries at that fee. */
  entries: number;
  /** Total winnings across those entries; null while the contest is pending. */
  winnings: number | null;
  /** The lineup entered (logged from the builder); edited for late swaps until each player's game starts. */
  lineup?: SubmittedPlayer[];
  /** ISO timestamp of the last lineup edit. */
  editedAt?: string;
}

/** One slot of a logged lineup. */
interface SubmittedPlayer {
  slot: string;
  dk_draftable_id: number | null;
  name: string;
  team: string;
  position: string;
  salary: number;
}

/** Money and results for a set of submissions (all, or one contest type). */
interface ProfitLossStats {
  submissions: number;
  entries: number;
  settled: number;
  pending: number;
  /** Entry fees paid, pending entries included. */
  spent: number;
  /** Winnings from settled entries. */
  won: number;
  /** won - fees of settled entries (pending entries aren't a loss yet). */
  net: number;
  /** Settled submissions that won more than they cost. */
  wins: number;
  /** wins / settled, 0-1; null with nothing settled. */
  winPct: number | null;
  /** net / settled fees, e.g. 0.25 = +25%; null with nothing settled. */
  roi: number | null;
}

// ------------------------------------------------------------------- assets

/** Lets constants/icons.ts and constants/images.ts import PNGs directly. */
declare module '*.png' {
  const source: import('react-native').ImageSourcePropType;
  export default source;
}

/** Side-effect import of global.css in app/_layout.tsx (compiled by NativeWind). */
declare module '*.css';

// ------------------------------------------------------ defense vs position

/** Raw ranks, or strength-of-schedule adjusted (vs what each opponent usually produces). */
type MatchupMode = 'raw' | 'adj';

interface MatchupMetrics {
  /** Raw: DK points allowed per game. Adjusted: points allowed above the opponents' usual output. */
  fp: number;
  /** 1 = allows the least (toughest); 32 = allows the most (softest matchup). */
  fp_rank: number;
  /** Raw: the position's efficiency metric allowed. Adjusted: above the opponents' usual. */
  eff: number;
  eff_rank: number;
}

interface PositionMatchupRank {
  games: number;
  raw: MatchupMetrics;
  adj: MatchupMetrics;
}

interface DefenseVsPosition {
  season: number;
  week: number;
  /** Games per team in the window. */
  window: number;
  /** Efficiency metric label per position, e.g. RB "yds/touch". */
  efficiency: Record<string, string>;
  league: Record<string, { fp: number; eff: number; teams: number }>;
  /** team -> position -> ranks. For DST the team is the opposing offense. */
  teams: Record<string, Record<string, PositionMatchupRank>>;
}

// ---------------------------------------------------------- account sync

/** The saved data that follows a signed-in user between devices. */
type SyncKey = 'saved_lineups' | 'submissions' | 'pool_tags' | 'settings' | 'prefs';

interface SyncedDoc {
  value: unknown;
  /** ISO time of the write the server kept. */
  updated_at: string;
}

interface AccountData {
  user_id: string;
  /** Master accounts keep every week's data forever. */
  master: boolean;
  /** Where the data lives: Neon Postgres, Clerk metadata, or not configured on the server. */
  storage: 'neon' | 'clerk' | 'none';
  data: Partial<Record<SyncKey, SyncedDoc>>;
  /** free / pro / hof (Hall of Fame) / admin (masters); app.accounts.plan. */
  plan?: Plan;
  /** When a promotional Pro (the free account's complimentary Pro) ends, ISO; null for a plan the account holds itself. */
  plan_until?: string | null;
  /** Pro features are locked for free accounts (billing is on). */
  pro_gating?: boolean;
  pro_features?: ProFeature[];
  /** The plan each locked feature needs (default pro): fanduel and news are Hall of Fame. */
  feature_tiers?: Partial<Record<ProFeature, Plan>>;
}

type Plan = 'free' | 'pro' | 'hof' | 'admin';
type ProFeature = 'optimal' | 'ownership' | 'leverage' | 'multiple_lineups' | 'big_picture' | 'alerts' | 'props' | 'competition' | 'fanduel' | 'news' | 'uploads';

// ------------------------------------------------------------- Weekly Pro Picks (/api/pro-picks, app.competition)
type PickPosition = 'QB' | 'RB' | 'WR' | 'TE' | 'DST';
/** A Sunday Main player who can be ranked. */
interface PickPlayer {
  id: number;
  name: string;
  team: string;
  opponent: string;
  position: PickPosition;
  salary: number;
  proj: number;
  injury: string | null;
}
/** One user's rankings: DraftKings draftable ids, best first, per position. */
interface ProPicksEntry {
  name: string;
  picks: Partial<Record<PickPosition, number[]>>;
  updated_at: string;
}
/** The caller's own result (no other user's name, picks or place is ever sent). */
interface ProPicksResult {
  /** Place among every submitted entry (equal points share a place). */
  rank: number;
  points: number;
  /** Ranked players who finished in their position's top list. */
  hits: number;
  exact: number;
  /** hits as a share of every spot on every list (38), leaving out spots held by ruled-out players. */
  accuracy: number;
  ruled_out: number;
  pct_of_perfect: number;
  positions: Record<PickPosition, ProPicksPositionScore>;
}
interface ProPicksPositionScore {
  points: number;
  hits: number;
  exact: number;
  /** Ranked players who didn't play: 0 points, nothing else counted against the user. */
  ruled_out: number;
  /** ranked: the spot the user put him in; dk: his actual DraftKings points; exact: finished in his scoring spot. */
  rows: { id: number; ranked: number; finished: number | null; points: number; dk: number | null; ruled_out: boolean; exact?: boolean }[];
}
interface ProPicksState {
  season: number;
  week: number;
  /** The caller is Pro (or admin): only they can enter. */
  pro: boolean;
  /** open: entries editable; locked: the Main kicked off; final: every Main game is in and scored. */
  status: 'no_slate' | 'open' | 'locked' | 'final';
  slate_label: string | null;
  lock_at?: string | null;
  entrants: number;
  sizes: Record<PickPosition, number>;
  perfect: number;
  scoring: { hit: number; exact: number; lower: number; higher: number };
  players?: PickPlayer[];
  mine?: ProPicksEntry | null;
  default_name?: string;
  my_result?: ProPicksResult | null;
  /** Each position's actual top scorers (ties share a spot). */
  actual_top?: Record<PickPosition, { id: number; points: number; spot: number }[]>;
}

// ------------------------------------------------------------- Big Picture (master-only pilot)
interface BigPictureRow {
  game: string;
  market: string;
  side: string;
  opening: string;
  current: string;
  fair: string;
  edge: string;
  status: string;
  class: 'strongest' | 'price_sensitive' | 'watchlist' | 'none';
  moved: string | null;
}

interface BigPictureChange {
  item: string;
  previous: string;
  current: string;
  reason: string;
  action: string;
}

interface BigPictureSection {
  n: number;
  title: string;
  markdown: string;
  author: string;
  unverified: string[];
}

interface BigPictureRecord {
  w: number;
  l: number;
  p: number;
  n: number;
  win_pct: number | null;
}

interface BigPictureReport {
  title: string;
  header: {
    generated_et: string;
    status: 'Preliminary' | 'Updated';
    week: number;
    season: number;
    games: string[];
    markets: string[];
    freshness: { source: string; status?: string | null; captured_at?: string | null }[];
    gaps: string[];
  };
  writer: 'agents' | 'desk';
  model: string | null;
  sections: BigPictureSection[];
  tables: { dashboard: BigPictureRow[]; changelog: BigPictureChange[] };
  qc: { review: { verdict: string; issues: { section: number; problem: string; fix?: string }[]; revised?: boolean } | null };
  agent_notes: Record<string, string>;
  elapsed_s: number;
}

interface BigPictureVersion {
  id: number;
  created_at: string;
  season: number;
  week: number;
  kind: string;
  summary: { title: string; status: string; writer: string; edges: number; games: number; generated_et: string };
}

interface BigPictureResponse {
  report: {
    id: number;
    created_at: string;
    season: number;
    week: number;
    kind: string;
    report: BigPictureReport;
    dossier?: {
      track_record?: {
        backtest?: Record<string, unknown> & { games: number; note?: string };
        graded?: { record: BigPictureRecord; avg_clv_points: number | null; note: string | null };
      };
      calibration?: { trusted?: { spread?: boolean; total?: boolean } };
    };
  } | null;
  versions: BigPictureVersion[];
  can_run: boolean;
  run: { status: string | null; conclusion?: string | null; started_at?: string | null } | null;
  /** The following week's early DraftKings lines (read live from the stored odds snapshots). */
  lookahead?: { season: number; week: number; games: BigPictureLookahead[] } | null;
}

/** One game's early look-ahead lines for the week after the report's (app.big_picture.writer.lookahead). */
interface BigPictureLookahead {
  game: string;
  spread: string | null;
  spread_open: string | null;
  total: string | null;
  total_open: string | null;
  moneyline: string | null;
  captured_at: string | null;
}

// ------------------------------------------------------------- The Foundry (admin-only pilot)
type FoundryTier = 'Platinum' | 'Gold' | 'Silver' | 'Bronze' | 'Copper';

interface FoundryMove {
  label: string;
  rank: number;
  next_tier: FoundryTier | 'Out';
  /** Tiers climbed (positive) or dropped (negative) next season. */
  moves: number;
}

interface FoundryRow {
  roster_id: number;
  team: string;
  wins: number;
  losses: number;
  ties: number;
  points_for: number;
  seed: number;
  finish: number;
  decided: boolean;
  move: FoundryMove;
  payout: string | null;
}

interface FoundryLeague {
  tier: FoundryTier;
  league_id: string;
  name: string | null;
  status: string | null;
  rows: FoundryRow[];
}

interface FoundryAlloy {
  season: number;
  through_week: number;
  source: string;
  remaining: number;
  next_cut: number | null;
  alive_by_tier: Record<string, number>;
  alive: { place: number; team: string; tier: string; score: number }[];
  eliminated: { place: number; team: string; tier: string; week: number }[];
  schedule: { week: number; alive: number; cuts: number; left: number }[];
}

/** One season of a manager's history: the league they were in that year (any tier) and where they finished. */
interface FoundrySeason {
  season: number;
  tier: FoundryTier;
  team: string;
  wins: number;
  losses: number;
  ties: number;
  points_for: number;
  seed: number;
  /** Final place in that league; null until the league's playoffs decide it. */
  finish: number | null;
  final: boolean;
}

interface FoundryManager {
  user_id: string;
  name: string;
  team: string;
  /** The league they're in this season. */
  tier: FoundryTier;
  seasons: FoundrySeason[];
  wins: number;
  losses: number;
  ties: number;
  win_pct: number | null;
  points_for: number;
  titles: number;
  runner_ups: number;
  promotions: number;
  relegations: number;
  tiers_climbed: number;
  tiers_dropped: number;
  alloy_2026: string | null;
}

interface FoundryResponse {
  tiers: FoundryTier[];
  teams_per_league: number;
  payouts: Record<string, Record<string, string>>;
  rankings: Record<FoundryTier, number[]>;
  /** Next season's leagues as position labels (1P = 1st in Platinum), Platinum first, before the Alloy Cup champion is known. */
  distribution: string[][];
  alloy: FoundryAlloy | null;
  leagues: FoundryLeague[];
  /** Every manager in this season's leagues, with their records since the league formed. */
  managers: FoundryManager[];
  first_season: number | null;
  leagues_missing: FoundryTier[];
  league_errors: Record<string, string>;
}

/** One team's side of a recap game (app.recap): its tag, the repeatable play (signal) and the situational swings (noise). */
interface RecapTeam {
  score: number;
  tag: 'ascending' | 'fragile' | 'steady';
  reason: string;
  /** Its neutral-script EPA per play minus the opponent's; null without enough neutral plays. */
  neutral_margin: number | null;
  /** Net situational swings: positive when the bounces helped this team. */
  luck: number;
  won?: boolean;
  signal: string[];
  noise: string[];
}

interface RecapGame {
  game_id: string;
  away: string;
  home: string;
  kickoff_et: string;
  away_score: number;
  home_score: number;
  home_spread: number | null;
  total_line: number | null;
  verdict: string;
  tone: 'good' | 'warn' | 'neutral';
  teams: Record<string, RecapTeam>;
}

/** This week's game for a flagged team. */
interface RecapNext {
  opponent: string;
  home: boolean;
  spread: number | null;
  kickoff_et: string;
  final: boolean;
  team_score: number | null;
  opponent_score: number | null;
}

interface RecapFlag {
  team: string;
  opponent: string;
  reason: string;
  neutral_margin: number | null;
  game_id: string;
  next: RecapNext | null;
}

interface Recap {
  season: number;
  week: number;
  available: boolean;
  games: RecapGame[];
  ascending: RecapFlag[];
  fragile: RecapFlag[];
  /** What the framework asks for that the data can't provide. */
  unavailable: string[];
  note?: string;
  games_final?: number;
  games_total?: number;
}


// ------------------------------------------------------------- FanDuel (Pro): /api/fd/*, app.fd_store, app.fd_sources
interface FdSlateList {
  season: number;
  week: number;
  slates: { slate_id: string; label: string; uploaded_at: string; players: number; games: number }[];
}
interface FdSlateUpload {
  slate_id: string;
  label: string;
  players: number;
  games: number;
  persisted: boolean;
  uploaded_at: string;
}
/** One source's FanDuel record: mean miss and bias in points of ownership over the players graded, and its share of the weighted index on a slate. */
interface FdSource {
  source: string;
  n: number;
  mae: number | null;
  bias: number | null;
  grade: 'A' | 'B' | 'C' | 'D' | null;
  scored: boolean;
  on_slate: { players: number; contests: string[]; uploaded_at: string; weight: number } | null;
}
interface FdSources {
  season: number;
  week: number;
  slate_id: string;
  sources: FdSource[];
  min_graded: number;
  actual_uploaded: boolean;
  actual_players: number;
  slates_graded: number;
}
interface FdOwnershipUpload {
  added: number;
  matched: number;
  entries: number;
  unmatched: string[];
  persisted: boolean | null;
  sources: FdSources;
}
