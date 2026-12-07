// Lineup-building rules, ported from the website's static/lineups.js so the
// app and the site build lineups the same way.
import { FD_SALARY_CAP, SALARY_CAP } from '@/constants/config';

/** The salary cap of the site being shown (set by the site chooser, lib/site-context.tsx). */
let siteCap = SALARY_CAP;
export function setSiteCap(site: 'dk' | 'fd') {
  siteCap = site === 'fd' ? FD_SALARY_CAP : SALARY_CAP;
}

// Slot order matters: position slots come before FLEX so a tap fills the
// natural slot first and only spills into FLEX once those are full.
const TEMPLATES: Record<SlateType, SlotDef[]> = {
  classic: [
    { label: 'QB', allow: ['QB'] },
    { label: 'RB', allow: ['RB'] },
    { label: 'RB', allow: ['RB'] },
    { label: 'WR', allow: ['WR'] },
    { label: 'WR', allow: ['WR'] },
    { label: 'WR', allow: ['WR'] },
    { label: 'TE', allow: ['TE'] },
    { label: 'FLEX', allow: ['RB', 'WR', 'TE'] },
    { label: 'DST', allow: ['DST'] },
  ],
  showdown: [
    { label: 'CPT', rosterSlot: 'CPT' },
    { label: 'FLEX', rosterSlot: 'FLEX' },
    { label: 'FLEX', rosterSlot: 'FLEX' },
    { label: 'FLEX', rosterSlot: 'FLEX' },
    { label: 'FLEX', rosterSlot: 'FLEX' },
    { label: 'FLEX', rosterSlot: 'FLEX' },
  ],
};

export function template(slateType: SlateType): SlotDef[] {
  return TEMPLATES[slateType] ?? TEMPLATES.classic;
}

export function emptyLineup(slateType: SlateType): BuilderLineup {
  return template(slateType).map(() => null);
}

function slotAccepts(def: SlotDef, player: Player): boolean {
  if (def.rosterSlot) return player.roster_slot === def.rosterSlot;
  return (def.allow ?? []).includes(player.position);
}

// Showdown lists each real player twice (CPT + FLEX, different draftable
// ids); this identifies the underlying player across both.
function samePerson(a: Player, b: Player): boolean {
  return a.name === b.name && a.team === b.team;
}

export function indexOfPlayer(slots: BuilderLineup, player: Player): number {
  return slots.findIndex((p) => p != null && p.dk_draftable_id === player.dk_draftable_id);
}

type AddResult = { ok: true; slots: BuilderLineup; index: number } | { ok: false; reason: string };

export function addPlayer(slots: BuilderLineup, slateType: SlateType, player: Player): AddResult {
  if (indexOfPlayer(slots, player) !== -1) return { ok: false, reason: `${player.name} is already in this lineup.` };
  const dupe = slots.find((p) => p != null && samePerson(p, player));
  if (dupe) return { ok: false, reason: `${player.name} is already in this lineup as ${dupe.roster_slot || dupe.position}.` };
  const defs = template(slateType);
  const index = defs.findIndex((def, i) => !slots[i] && slotAccepts(def, player));
  if (index === -1) {
    const eligible = [...new Set(defs.filter((d) => slotAccepts(d, player)).map((d) => d.label))];
    return { ok: false, reason: `No open ${eligible.join('/') || player.position} slot for ${player.name}.` };
  }
  const next = slots.slice();
  next[index] = player;
  if (completesOneTeam(next, slateType)) return { ok: false, reason: `${BOTH_TEAMS}: ${player.name} would leave a lineup of one team.` };
  return { ok: true, slots: next, index };
}

/** A full Showdown lineup made of one team's players (never allowed). */
function completesOneTeam(slots: BuilderLineup, slateType: SlateType): boolean {
  return slateType === 'showdown' && slots.every((p) => p != null) && new Set(slots.map((p) => p!.team)).size < 2;
}

export function removeAt(slots: BuilderLineup, index: number): BuilderLineup {
  const next = slots.slice();
  next[index] = null;
  return next;
}

/** Fills a builder lineup from a saved optimal lineup, matching players by draftable id. */
export function fromOptimal(lineup: OptimalLineup, slateType: SlateType, pool: Player[]): BuilderLineup {
  const byId = new Map(pool.map((p) => [p.dk_draftable_id, p]));
  let slots = emptyLineup(slateType);
  for (const lp of lineup.players) {
    const player = byId.get(lp.dk_draftable_id);
    if (!player) continue;
    const res = addPlayer(slots, slateType, player);
    if (res.ok) slots = res.slots;
  }
  return slots;
}

/**
 * Which pool players still fit: an open slot that takes them, not already
 * rostered (Showdown: not as the other of CPT/FLEX), and a salary that leaves
 * enough to fill every other open slot with the cheapest eligible players.
 */
export function fitChecker(slots: BuilderLineup, slateType: SlateType, pool: Player[]) {
  const defs = template(slateType);
  const filled = slots.filter((p): p is Player => p != null);
  const remaining = siteCap - filled.reduce((s, p) => s + p.salary, 0);
  const open = defs.map((_, i) => i).filter((i) => !slots[i]);
  const available = pool.filter((p) => !filled.some((f) => samePerson(f, p))).sort((a, b) => a.salary - b.salary);
  const cheapest: Record<number, Player[]> = {};
  for (const i of open) cheapest[i] = available.filter((p) => slotAccepts(defs[i], p));

  return (player: Player): { ok: boolean; reason: string | null } => {
    if (indexOfPlayer(slots, player) !== -1) return { ok: true, reason: 'In this lineup' };
    const dupe = filled.find((p) => samePerson(p, player));
    if (dupe) return { ok: false, reason: `Already in as ${dupe.roster_slot || dupe.position}` };
    const idx = open.find((i) => slotAccepts(defs[i], player));
    if (idx === undefined) return { ok: false, reason: 'No open slot for this position' };
    let need = 0;
    const taken = [player];
    const others = open.filter((i) => i !== idx).sort((a, b) => cheapest[a].length - cheapest[b].length);
    const lone = lonelyTeam(slateType, filled, player);
    if (lone && others.length === 0) return { ok: false, reason: BOTH_TEAMS };
    for (const i of others) {
      // Showdown needs a player from each team: the last open slot has to be the other team's.
      const mustSwitch = lone !== null && others.length === 1;
      const pick = cheapest[i].find((p) => !taken.some((t) => samePerson(t, p)) && (!mustSwitch || p.team !== lone));
      if (!pick) return { ok: false, reason: mustSwitch ? BOTH_TEAMS : 'Not enough eligible players left' };
      taken.push(pick);
      need += pick.salary;
    }
    if (player.salary + need > remaining) {
      return { ok: false, reason: `Leaves too little salary for the other ${others.length} slot${others.length === 1 ? '' : 's'}` };
    }
    return { ok: true, reason: null };
  };
}

const BOTH_TEAMS = 'Showdown needs a player from each team';

/** The one team a Showdown lineup would be made of with this player added (null if it already has both, or isn't Showdown). */
function lonelyTeam(slateType: SlateType, filled: Player[], player: Player): string | null {
  if (slateType !== 'showdown') return null;
  return filled.every((p) => p.team === player.team) ? player.team : null;
}

export function summarize(slots: BuilderLineup, slateType: SlateType): LineupSummary {
  const filled = slots.filter((p): p is Player => p != null);
  const salary = filled.reduce((s, p) => s + p.salary, 0);
  const proj = filled.reduce((s, p) => s + (p.proj_points || 0), 0);
  const ceiling = filled.reduce((s, p) => s + (p.ceiling || 0), 0);
  const open = slots.length - filled.length;
  const remaining = siteCap - salary;

  const errors: string[] = [];
  if (open > 0) errors.push(`${open} open slot${open === 1 ? '' : 's'}`);
  if (remaining < 0) errors.push(`Over the $${siteCap.toLocaleString('en-US')} cap by $${(-remaining).toLocaleString('en-US')}`);
  if (open === 0) {
    if (slateType === 'showdown') {
      if (new Set(filled.map((p) => p.team)).size < 2) errors.push('Needs a player from each team');
    } else if (new Set(filled.map((p) => p.game_info)).size < 2) {
      errors.push('Needs players from at least 2 games');
    }
  }

  return {
    salary,
    remaining,
    avgRemaining: open > 0 ? Math.floor(remaining / open) : null,
    proj: Math.round(proj * 100) / 100,
    ceiling: Math.round(ceiling * 100) / 100,
    filled: filled.length,
    total: slots.length,
    valid: errors.length === 0,
    errors,
  };
}

/** Whether a player can fill this slot (position, or Showdown CPT / FLEX). */
export function slotTakes(slateType: SlateType, index: number, player: Player): boolean {
  const def = template(slateType)[index];
  return !!def && slotAccepts(def, player);
}

/** Puts a player into one slot (replacing whoever is there), as when he's picked from that slot's list. */
export function placeAt(slots: BuilderLineup, slateType: SlateType, index: number, player: Player): AddResult {
  const defs = template(slateType);
  if (!defs[index] || !slotAccepts(defs[index], player)) return { ok: false, reason: `${player.name} can't play ${defs[index]?.label ?? 'there'}.` };
  const dupe = slots.find((p, i) => i !== index && p != null && samePerson(p, player));
  if (dupe) return { ok: false, reason: `${player.name} is already in this lineup as ${dupe.roster_slot || dupe.position}.` };
  const next = slots.slice();
  next[index] = player;
  if (completesOneTeam(next, slateType)) return { ok: false, reason: `${BOTH_TEAMS}: ${player.name} would leave a lineup of one team.` };
  return { ok: true, slots: next, index };
}

export type SlotFit = { ok: true } | { ok: false; kind: 'salary' | 'unavailable'; reason: string };

/**
 * Who can fill one slot: eligible for it, not already rostered elsewhere, and priced so the lineup (with this slot's
 * current player swapped out) still leaves enough to fill every other open slot with the cheapest eligible players.
 * kind "salary" = only the price stands in the way.
 */
export function slotFitChecker(slots: BuilderLineup, slateType: SlateType, pool: Player[], index: number) {
  const defs = template(slateType);
  const others = slots.map((p, i) => (i === index ? null : p));
  const filled = others.filter((p): p is Player => p != null);
  const remaining = siteCap - filled.reduce((s, p) => s + p.salary, 0);
  const open = defs.map((_, i) => i).filter((i) => i !== index && !others[i]);
  const available = pool.filter((p) => !filled.some((f) => samePerson(f, p))).sort((a, b) => a.salary - b.salary);
  const cheapest: Record<number, Player[]> = {};
  for (const i of open) cheapest[i] = available.filter((p) => slotAccepts(defs[i], p));
  const order = open.slice().sort((a, b) => cheapest[a].length - cheapest[b].length);

  return (player: Player): SlotFit => {
    const dupe = filled.find((p) => samePerson(p, player));
    if (dupe) return { ok: false, kind: 'unavailable', reason: `Already in as ${dupe.roster_slot || dupe.position}` };
    let need = 0;
    const taken = [player];
    const lone = lonelyTeam(slateType, filled, player);
    if (lone && order.length === 0) return { ok: false, kind: 'unavailable', reason: BOTH_TEAMS };
    for (const i of order) {
      // Showdown needs a player from each team: the last open slot has to be the other team's.
      const mustSwitch = lone !== null && order.length === 1;
      const pick = cheapest[i].find((p) => !taken.some((t) => samePerson(t, p)) && (!mustSwitch || p.team !== lone));
      if (!pick) return { ok: false, kind: 'unavailable', reason: mustSwitch ? BOTH_TEAMS : 'Not enough eligible players left for the other slots' };
      taken.push(pick);
      need += pick.salary;
    }
    if (player.salary + need > remaining) {
      const max = remaining - need;
      return { ok: false, kind: 'salary', reason: max > 0 ? `Over your $${max.toLocaleString('en-US')} limit for this slot` : 'No salary left for this slot' };
    }
    return { ok: true };
  };
}

/**
 * A saved lineup (draftable ids by slot) rebuilt from the current pool, or null if the record is malformed or
 * stale: wrong length, non-id entries, or an id whose player can no longer fill that slot. Ids missing from
 * the pool (a player DraftKings dropped) become open slots. Salaries always come from the live pool.
 */
export function restoreSlots(ids: unknown, slateType: SlateType, byId: Map<number | null, Player>): BuilderLineup | null {
  const size = template(slateType).length;
  if (!Array.isArray(ids) || ids.length !== size) return null;
  const slots: BuilderLineup = [];
  for (let i = 0; i < size; i++) {
    const id = ids[i];
    if (id == null) {
      slots.push(null);
      continue;
    }
    if (typeof id !== 'number') return null;
    const player = byId.get(id);
    slots.push(player && slotTakes(slateType, i, player) && !slots.some((p) => p && samePerson(p, player)) ? player : null);
  }
  return slots;
}
