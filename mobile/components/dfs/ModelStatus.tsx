import { Pressable, Text } from 'react-native';

import { SkeletonCards } from '@/components/Skeleton';
import StatusView from '@/components/StatusView';
import { router } from 'expo-router';

import { useDfsModel } from '@/lib/dfs-model-context';
import { useSite } from '@/lib/site-context';
import { useWeek } from '@/lib/week-context';

/** Loading / error / unavailable states shared by the DFS Model, Cash and GPP tabs. */
export default function ModelStatus() {
  const { model, loading, error, refresh } = useDfsModel();
  const { site } = useSite();
  const { week, weekData } = useWeek();
  if (site === 'fd' && !weekData.loading && !weekData.data?.slates.some((s) => s.slate_id.startsWith('fd_'))) {
    return (
      <Pressable onPress={() => router.push('/settings')} accessibilityRole="button">
        <Text className="home-empty-state">
          No FanDuel slate for Week {week} yet. Upload FanDuel&apos;s player list in Settings to see projections, leverage and plays on FanDuel. Tap to open Settings.
        </Text>
      </Pressable>
    );
  }
  if (loading && !model) {
    return (
      <>
        <Text className="empty-text">Building the model for this slate -- this can take a few seconds.</Text>
        <SkeletonCards count={2} />
      </>
    );
  }
  if (error) return <StatusView error={error} onRetry={refresh} />;
  if (model && !model.available) return <Text className="home-empty-state">{model.reason ?? 'The DFS model is not available for this slate yet.'}</Text>;
  if (site === 'fd' && model?.available) {
    return (
      <Text className="caption mb-2">
        FanDuel slate from an uploaded player list: salaries, the $60,000 cap and the four-per-team limit are FanDuel&apos;s, projections are
        scored with FanDuel&apos;s rules (half PPR, -2 per fumble lost), and ownership comes from the sources uploaded for it.
      </Text>
    );
  }
  return null;
}
