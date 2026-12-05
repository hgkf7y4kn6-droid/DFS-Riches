/** FanDuel view: labels and choices shared by the site chooser and the FanDuel upload card. */
export const SITE_LABEL = { dk: 'DraftKings', fd: 'FanDuel' } as const;

/** The contest types an ownership upload can be for (server: app.ownership_store.CONTESTS). */
export const FD_CONTESTS: { id: string; label: string }[] = [
  { id: 'gpp', label: 'Large-field GPP' },
  { id: 'se', label: 'Small-field GPP' },
  { id: 'cash', label: 'Cash' },
];

/** A source's letter grade colour: how closely its projected ownership matched the field (server: app.fd_sources). */
export const GRADE_TONE: Record<string, string> = { A: 'text-positive', B: 'text-positive', C: 'text-foreground', D: 'text-negative' };
