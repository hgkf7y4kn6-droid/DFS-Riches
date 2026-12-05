import { Text } from 'react-native';

import { SkeletonCards } from '@/components/Skeleton';
import StatusView from '@/components/StatusView';
import { useDfsModel } from '@/lib/dfs-model-context';
import { useSite } from '@/lib/site-context';

/** Loading / error / unavailable states shared by the DFS Model, Cash and GPP tabs. */
export default function ModelStatus() {
  const { model, loading, error, refresh } = useDfsModel();
  const { site } = useSite();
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
        FanDuel view: player projections and ceilings are scored with FanDuel&apos;s rules (half PPR, -2 per fumble lost). FanDuel salaries and
        ownership aren&apos;t connected yet, so values are hidden and stacks, lineups and leverage still use DraftKings figures.
      </Text>
    );
  }
  return null;
}
