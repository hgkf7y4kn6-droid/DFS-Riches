import icons from '@/constants/icons';

// Bottom tabs: app/(tabs)/_layout.tsx maps over these, one Tabs.Screen each.
export const tabs: AppTab[] = [
  { id: 'home', name: 'index', title: 'Home', icon: icons.home },
  // Pro, Hall of Fame and Admin members (hidden from the tab bar for free accounts). It took the
  // Big Picture tab's slot: that report now lives in the game cards (see BigPictureGame).
  { id: 'foundry', name: 'foundry', title: 'Foundry', icon: icons.bigpicture, minPlan: 'pro' },
  { id: 'dfs-model', name: 'dfs-model', title: 'DFS Model', icon: icons.dfs },
  // Plain-language names; each screen shows the contest term under its title.
  { id: 'cash', name: 'cash', title: 'Safe Plays', icon: icons.cash },
  { id: 'gpp', name: 'gpp', title: 'Tournaments', icon: icons.gpp },
  { id: 'lineups', name: 'lineups', title: 'Lineups', icon: icons.lineups },
];

// Screens in app/(tabs) that aren't in the tab bar: Settings (the header's
// gear), Lines & Performance (Home and Settings), the glossary (Settings
// and any definition sheet), How we did (Home's More and Settings) and the
// Big Picture desk report (run, versions, track record; linked from the Foundry tab).
export const HIDDEN_TAB_ROUTES = ['settings', 'lines', 'glossary', 'results', 'big-picture'] as const;

// Home header greeting (above the signed-in user's username).
export const HOME_GREETING = 'Welcome back';

// Home balance card. Hard-coded starting values: app/(tabs)/index.tsx
// replaces them with live numbers (logged entry fees, next slate lock) once
// those load, and with real API responses when accounts exist.
export const HOME_BALANCE: HomeBalance = {
  amount: 0,
  lineupContestDate: '2026-10-04T17:00:00Z',
};

// Home sections, top to bottom after the header and balance card. Each one
// maps to a live data piece from the Riches Analytics API (lib/week-context.tsx).
export const HOME_SECTIONS: Record<HomeSection['id'], HomeSection> = {
  profit: {
    id: 'profit',
    title: 'Profit / Loss',
    subtitle: 'Results by contest type: win rate, ROI and net dollars',
    defaultExpanded: false,
  },
  upcoming: {
    id: 'upcoming',
    title: 'Upcoming',
    subtitle: "This week's games that haven't kicked off",
    defaultExpanded: true,
  },
  slates: {
    id: 'slates',
    title: 'Slates',
    subtitle: "Every DraftKings slate this week and its optimal lineups",
    defaultExpanded: true,
  },
  free: {
    id: 'free',
    title: 'Free contests',
    subtitle: 'Free DraftKings NFL contests that pay cash',
    defaultExpanded: true,
  },
  contests: {
    id: 'contests',
    title: 'Best contests',
    subtitle: 'DraftKings tournaments and cash games (50/50s, Double Ups, Triple Ups) with low rake and deep payouts',
    defaultExpanded: false,
  },
  lines: {
    id: 'lines',
    title: 'Lines & Performance',
    subtitle: 'Spread, total, implied totals and results vs the line',
    defaultExpanded: false,
  },
};

// Lineup builder position filters.
export const POSITION_FILTERS: Record<SlateType, string[]> = {
  classic: ['All', 'QB', 'RB', 'WR', 'TE', 'FLEX', 'DST'],
  showdown: ['All', 'CPT', 'FLEX'],
};

// DraftKings statuses the builder's pool shows by default (same as the DFS
// model's playable set); Doubtful, Out and IR players are hidden.
export const PLAYABLE_STATUSES = new Set(['Healthy', 'Q']);

export const OPTIMAL_STATUS_TEXT: Record<OptimalStatus, string> = {
  live: 'Live: updates with news until kickoff; each player locks when his game starts',
  saved: 'Locked: every game has started; actual scores are added once every game is final',
  final: 'Final: scored with actual points',
  none: 'No lineups were saved for this slate',
};

// Contest formats for logging entries and the profit/loss tracker.
export const CONTEST_TYPES: ContestTypeInfo[] = [
  { id: 'gpp', title: 'Tournament (GPP)', short: 'GPP', description: 'Large-field, top-heavy payouts' },
  { id: 'cash', title: 'Cash (50/50, Double Up)', short: 'Cash', description: 'About half the field gets paid' },
  { id: 'h2h', title: 'Head-to-Head', short: 'H2H', description: 'One opponent, winner takes it' },
  { id: 'single_entry', title: 'Single Entry', short: 'Single', description: 'One lineup per user' },
  { id: 'satellite', title: 'Satellite / Qualifier', short: 'Satellite', description: 'Wins tickets to bigger contests' },
];

export const CONTEST_TYPE_BY_ID = Object.fromEntries(CONTEST_TYPES.map((c) => [c.id, c])) as Record<ContestType, ContestTypeInfo>;
