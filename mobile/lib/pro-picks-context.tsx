import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';

import { useAccountSync } from '@/lib/account-sync';
import { track } from '@/lib/analytics';
import { getProPicks, saveProPicks } from '@/lib/api';
import { useWeek } from '@/lib/week-context';

interface ProPicksValue {
  /** This week's Pro Picks (the NFL's current week, whatever week the app is viewing). */
  state: ProPicksState | null;
  loading: boolean;
  error: string | null;
  refresh: () => void;
  /** Saves the rankings; resolves to an error message, or null when saved. */
  save: (picks: Partial<Record<PickPosition, number[]>>, name: string) => Promise<string | null>;
  /** The full-screen picks editor (components/ProPicksEditor), opened from the Home card or the reminder. */
  editorOpen: boolean;
  setEditorOpen: (open: boolean) => void;
}

const ProPicksContext = createContext<ProPicksValue | null>(null);
const REFRESH_AFTER_MS = 10 * 60 * 1000;

/** Weekly Pro Picks for the signed-in user (app/competition.py on the server). */
export function ProPicksProvider({ children }: { children: ReactNode }) {
  const { current } = useWeek();
  const { userId } = useAccountSync();
  const [fetched, setState] = useState<ProPicksState | null>(null);
  const [clock, setClock] = useState(() => Date.now());
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const [editorOpen, setEditorOpen] = useState(false);
  // Loading while the newest request (week, account, refresh) hasn't answered yet.
  const requestKey = current && userId ? `${current.season}:${current.week}:${userId}:${nonce}` : null;
  const [answeredKey, setAnsweredKey] = useState<string | null>(null);
  const loading = requestKey != null && answeredKey !== requestKey;
  // Back in the app after a while: reload, so injury news (a ranked player ruled out) shows up.
  const loadedAt = useRef(0);
  useEffect(() => {
    const sub = AppState.addEventListener('change', (next) => {
      if (next === 'active') {
        setClock(Date.now());
        if (Date.now() - loadedAt.current > REFRESH_AFTER_MS) setNonce((n) => n + 1);
      }
    });
    return () => sub.remove();
  }, []);

  // Picks lock at the Main's first kickoff, on the clock, not when the app next asks the server: a screen left open from before
  // kickoff turns read-only the moment it passes, and the server's answer (final scores, once they're in) is fetched then.
  const lockAt = fetched?.status === 'open' && fetched.lock_at ? new Date(fetched.lock_at).getTime() : null;
  useEffect(() => {
    if (lockAt == null) return;
    const wait = Math.max(0, lockAt - Date.now());
    const timer = setTimeout(() => {
      setClock(Date.now());
      setNonce((n) => n + 1);
    }, Math.min(wait + 500, 2 ** 31 - 1));
    return () => clearTimeout(timer);
  }, [lockAt]);
  const state = useMemo<ProPicksState | null>(
    () => (fetched && lockAt != null && clock >= lockAt ? { ...fetched, status: 'locked' } : fetched),
    [fetched, lockAt, clock],
  );

  useEffect(() => {
    if (!current || !userId || !requestKey) return;
    let cancelled = false;
    getProPicks(current.season, current.week)
      .then((s) => {
        if (cancelled) return;
        loadedAt.current = Date.now();
        setState(s);
        setError(null);
      })
      .catch((e: Error) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setAnsweredKey(requestKey));
    return () => {
      cancelled = true;
    };
  }, [current, userId, requestKey]);

  const save = useCallback(
    async (picks: Partial<Record<PickPosition, number[]>>, name: string) => {
      if (!state) return 'Pro Picks are still loading.';
      if (state.status !== 'open') return 'The main slate has kicked off: picks are locked.';
      try {
        const { mine } = await saveProPicks(state.season, state.week, picks, name);
        const first = !state.mine;
        setState((s) => (s ? { ...s, mine, entrants: s.entrants + (first ? 1 : 0) } : s));
        track('pro_picks_saved', { first, ranked: Object.values(picks).reduce((n, ids) => n + (ids?.length ?? 0), 0) });
        return null;
      } catch (e) {
        const message = (e as Error).message;
        if (/locked/i.test(message)) setNonce((n) => n + 1);          // the server's clock got there first
        return message;
      }
    },
    [state],
  );

  const value = useMemo(
    () => ({ state, loading, error, refresh: () => setNonce((n) => n + 1), save, editorOpen, setEditorOpen }),
    [state, loading, error, save, editorOpen],
  );
  return <ProPicksContext.Provider value={value}>{children}</ProPicksContext.Provider>;
}

export function useProPicks(): ProPicksValue {
  const ctx = useContext(ProPicksContext);
  if (!ctx) throw new Error('useProPicks must be used inside ProPicksProvider');
  return ctx;
}

export const PICK_POSITIONS: PickPosition[] = ['QB', 'RB', 'WR', 'TE', 'DST'];

/** How many players the entry ranks, out of every spot. */
export function rankedCount(state: ProPicksState | null, picks?: Partial<Record<PickPosition, number[]>>): { ranked: number; total: number } {
  const sizes = state?.sizes;
  const total = sizes ? PICK_POSITIONS.reduce((n, p) => n + sizes[p], 0) : 0;
  const ranked = PICK_POSITIONS.reduce((n, p) => n + (picks?.[p]?.length ?? 0), 0);
  return { ranked, total };
}

/** DraftKings injury codes that mean a player won't (or almost surely won't) play. */
const NOT_PLAYING: Record<string, string> = { OUT: 'Out', IR: 'IR', D: 'Doubtful' };

/** "Out" / "IR" / "Doubtful" when the player isn't expected to play, else undefined. */
export function outStatus(p: PickPlayer | undefined): string | undefined {
  return p?.injury ? NOT_PLAYING[p.injury] : undefined;
}

/** Ranked players now listed Out / IR / Doubtful (the user should swap them while picks are open). */
export function flaggedPicks(state: ProPicksState | null, picks?: Partial<Record<PickPosition, number[]>>): { player: PickPlayer; status: string }[] {
  if (!state?.players || !picks) return [];
  const byId = new Map(state.players.map((p) => [p.id, p]));
  return PICK_POSITIONS.flatMap((pos) =>
    (picks[pos] ?? []).flatMap((id) => {
      const p = byId.get(id);
      const status = outStatus(p);
      return p && status ? [{ player: p, status }] : [];
    }),
  );
}

/** "Ja'Marr Chase (Out) and Mark Andrews (Doubtful)". */
export function flaggedText(flagged: { player: PickPlayer; status: string }[]): string {
  const names = flagged.map((f) => `${f.player.name} (${f.status})`);
  return names.length <= 2 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}
