import { useAuth } from '@clerk/expo';
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import Markdown from '@/components/bigpicture/Markdown';
import { useAccountSync } from '@/lib/account-sync';
import { getBigPicture } from '@/lib/api';
import { BIG_PICTURE_CACHE } from '@/lib/big-picture';
import { useCachedFetch } from '@/lib/cached-fetch';
import { useWeek } from '@/lib/week-context';

const CLASS_STYLE: Record<BigPictureRow['class'], string> = {
  strongest: 'bp-class-strong',
  price_sensitive: 'bp-class-small',
  watchlist: 'bp-class-watch',
  none: 'bp-class-none',
};

/** The report's section lines that name this game ("MIN@NE"), grouped under the section they came from. */
export function gameLines(report: BigPictureReport, game: string) {
  const out: { n: number; title: string; markdown: string }[] = [];
  for (const s of report.sections) {
    if (s.n === 2) continue; // the market dashboard is shown as rows below
    const lines = s.markdown.split('\n').filter((l) => l.includes(game));
    if (lines.length) out.push({ n: s.n, title: s.title, markdown: lines.join('\n') });
  }
  return out;
}

/**
 * The Big Picture desk's take on one game, inside its game card (admin accounts only while it's piloted):
 * every market's rating and line movement, the desk-report lines that name the game, what changed since the
 * last version, and, for next week's games, DraftKings' early look-ahead lines.
 */
export default function BigPictureGame({ away, home }: { away: string; home: string }) {
  const { isSignedIn, getToken } = useAuth();
  const { master } = useAccountSync();
  const { season, week } = useWeek();
  const [all, setAll] = useState(false);
  const { data } = useCachedFetch(BIG_PICTURE_CACHE, isSignedIn && master ? 'bp:latest' : '', async () => {
    const token = await getToken();
    if (!token) throw new Error('Sign in again to load the Big Picture.');
    return getBigPicture(token, null);
  });
  if (!master || !data) return null;

  const game = `${away}@${home}`;
  const rep = data.report;
  const sameWeek = !!rep && rep.season === season && rep.week === week;
  const look = data.lookahead?.season === season && data.lookahead?.week === week ? data.lookahead.games.find((g) => g.game === game) : undefined;
  const rows = sameWeek ? rep!.report.tables.dashboard.filter((r) => r.game === game) : [];
  const rated = rows.filter((r) => r.class !== 'none');
  const shown = all ? rows : rated;
  const notes = sameWeek ? gameLines(rep!.report, game) : [];
  const changes = sameWeek ? rep!.report.tables.changelog.filter((c) => c.item.includes(game)) : [];
  if (!rows.length && !notes.length && !changes.length && !look) return null;

  return (
    <View className="detail-section">
      <Text className="detail-title">Big Picture desk</Text>
      {sameWeek ? <Text className="detail-note">{rep!.report.header.status} report · {rep!.report.header.generated_et}</Text> : null}
      {shown.map((r, i) => (
        <View key={`${r.market}-${r.side}-${i}`} className="bp-row">
          <View className="flex-row items-center justify-between">
            <Text className="bp-row-title flex-shrink">
              {r.market} · {r.side}
            </Text>
            <Text className={`bp-class ${CLASS_STYLE[r.class]}`}>{r.status}</Text>
          </View>
          <Text className="bp-row-meta">
            opened {r.opening} · now {r.current} · fair {r.fair} · {r.edge}
            {r.moved ? ` · moved ${r.moved}` : ''}
          </Text>
        </View>
      ))}
      {rows.length && !rated.length && !all ? <Text className="detail-note">No side is rated an edge in this game.</Text> : null}
      {rows.length > rated.length ? (
        <Pressable onPress={() => setAll((a) => !a)} accessibilityRole="button" aria-expanded={all}>
          <Text className="upcoming-expand-hint">{all ? 'Show rated sides only ▲' : `Show all ${rows.length} markets ▼`}</Text>
        </Pressable>
      ) : null}
      {notes.map((n) => (
        <View key={n.n} className="mt-2">
          <Text className="bp-md-h">{n.title}</Text>
          <Markdown text={n.markdown} />
        </View>
      ))}
      {changes.map((c, i) => (
        <Text key={i} className="bp-row-meta">
          Changed: {c.item}: {c.previous} → {c.current} · {c.reason}
        </Text>
      ))}
      {look ? (
        <View className="bp-row">
          <Text className="bp-row-title">Early look-ahead lines</Text>
          <Text className="bp-row-meta">
            {[
              look.spread ? `Spread ${look.spread}${look.spread_open ? ` (opened ${look.spread_open})` : ''}` : null,
              look.total ? `Total ${look.total}${look.total_open ? ` (opened ${look.total_open})` : ''}` : null,
              look.moneyline ? `ML ${look.moneyline}` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </Text>
        </View>
      ) : null}
    </View>
  );
}
