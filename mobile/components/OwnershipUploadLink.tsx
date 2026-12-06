import { router } from 'expo-router';
import { Pressable, Text } from 'react-native';

import { useAccountSync } from '@/lib/account-sync';

/**
 * Hall of Fame: a nudge under the expected-ownership list to the place the percentages are added (Settings > Ownership
 * uploads), so the upload is found where the numbers are used.
 */
export default function OwnershipUploadLink() {
  const { master, locked } = useAccountSync();
  if (!master && locked('uploads')) return null;
  return (
    <Pressable className="actual-card" onPress={() => router.push('/settings')} accessibilityRole="link" accessibilityLabel="Add expected ownership in Settings">
      <Text className="actual-title">Have expected ownership percentages?</Text>
      <Text className="actual-help">
        Add a source&apos;s numbers before lock, and the contest&apos;s actual ownership after, in Settings. Each source is graded and weighted the next
        time you upload it. Tap to open Settings ›
      </Text>
    </Pressable>
  );
}
