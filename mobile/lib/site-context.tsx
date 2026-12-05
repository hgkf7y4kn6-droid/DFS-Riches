import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { useAccountSync } from '@/lib/account-sync';
import { setSiteCap } from '@/lib/lineups';

const SITE_KEY = 'dfsriches:site:v1';

export type Site = 'dk' | 'fd';

interface SiteValue {
  /** The DFS site the numbers are shown for. FanDuel is a Pro view; free accounts always see DraftKings. */
  site: Site;
  /** Whether this account may switch to FanDuel (Pro, or Pro gating off). */
  canSwitch: boolean;
  setSite: (site: Site) => void;
}

const SiteContext = createContext<SiteValue | null>(null);

/** DraftKings or FanDuel, chosen in the header and remembered on the device. */
export function SiteProvider({ children }: { children: ReactNode }) {
  const { locked } = useAccountSync();
  const canSwitch = !locked('fanduel');
  const [chosen, setChosen] = useState<Site>('dk');

  useEffect(() => {
    AsyncStorage.getItem(SITE_KEY)
      .then((s) => (s === 'fd' || s === 'dk') && setChosen(s))
      .catch(() => {});
  }, []);

  const setSite = useCallback((s: Site) => {
    setChosen(s);
    AsyncStorage.setItem(SITE_KEY, s).catch(() => {});
  }, []);

  const value = useMemo(() => {
    const site: Site = canSwitch ? chosen : 'dk';
    setSiteCap(site); // before the lineup builder renders with it
    return { site, canSwitch, setSite };
  }, [canSwitch, chosen, setSite]);
  return <SiteContext.Provider value={value}>{children}</SiteContext.Provider>;
}

export function useSite(): SiteValue {
  const ctx = useContext(SiteContext);
  if (!ctx) throw new Error('useSite must be used inside <SiteProvider>');
  return ctx;
}
