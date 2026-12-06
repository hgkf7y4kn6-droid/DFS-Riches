import { Text, View } from 'react-native';

import { formatEt } from '@/lib/utils';

const CONTESTS: { id: string; label: string; field: OwnershipContest }[] = [
  { id: 'gpp', label: 'Large-field GPP', field: 'large_gpp' },
  { id: 'se', label: 'Small-field GPP', field: 'small_gpp' },
  { id: 'cash', label: 'Cash', field: 'cash' },
];

/**
 * What the contest ownership uploaded so far says: how far the projection missed, and the biggest misses. Uploads live in
 * Settings (components/OwnershipUploadCard.tsx).
 */
export default function ActualOwnershipCard({ plays }: { plays: PlaysResponse }) {
  const summaries = plays.actual_ownership ?? {};
  const shown = CONTESTS.filter((c) => summaries[c.field]);
  if (!shown.length) return null;

  return (
    <View className="actual-card">
      <Text className="actual-title">Actual contest ownership</Text>
      {shown.map((c) => {
        const s = summaries[c.field]!;
        return (
          <View key={c.id} className="mt-2">
            <Text className="actual-sub">
              {c.label}: {s.players} players{s.uploaded_at ? ` · uploaded ${formatEt(s.uploaded_at)}` : ''}
              {s.mae != null ? ` · projection missed by ${s.mae.toFixed(1)} pts on average` : ''}
            </Text>
            <Text className="actual-miss-head">Biggest misses (actual vs projected)</Text>
            {s.misses.slice(0, 6).map((m) => {
              const diff = (m.actual ?? 0) - (m.projected ?? 0);
              return (
                <Text key={`${m.name}-${m.team}`} className="actual-miss">
                  {m.name} <Text className="dfs-meta">{m.position} · {m.team}</Text> {m.actual?.toFixed(1)}% vs {m.projected?.toFixed(1)}%{' '}
                  <Text className={diff > 0 ? 'text-negative' : 'text-positive'}>
                    ({diff > 0 ? '+' : ''}
                    {diff.toFixed(1)})
                  </Text>
                </Text>
              );
            })}
          </View>
        );
      })}
    </View>
  );
}
