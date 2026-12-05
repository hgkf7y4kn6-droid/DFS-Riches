/**
 * The DFS model's FanDuel view. The server (app.fd_scoring) sends each player's `fd_ratio`: his projected stat line
 * scored FanDuel's way (half PPR, -2 per fumble lost) over DraftKings'. Applied here to the player table; FanDuel
 * salaries and ownership are not connected, so salary and value are blanked rather than shown at DraftKings prices.
 */
const SCALED = ['final', 'floor', 'median', 'ceiling', 'app_ceiling', 'consensus'] as const;

export function toFanDuel(model: DfsModel): DfsModel {
  if (!model.available || !model.table) return model;
  const table = model.table.map((p) => {
    const r = p.fd_ratio;
    const out = { ...p } as unknown as Record<string, unknown>;
    if (typeof r === 'number') {
      for (const k of SCALED) {
        const v = out[k];
        if (typeof v === 'number') out[k] = Math.round(v * r * 100) / 100;
      }
    }
    out.salary = 0;
    out.value = null;
    return out as unknown as DfsPlayer;
  });
  return { ...model, table };
}
