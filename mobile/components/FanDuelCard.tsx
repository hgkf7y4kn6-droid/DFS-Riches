import * as DocumentPicker from 'expo-document-picker';
import { useState } from 'react';
import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native';

import { useThemeColors } from '@/constants/theme';
import { createFetchCache, useCachedFetch } from '@/lib/cached-fetch';
import { getFdSlates, postFdSlate } from '@/lib/api';
import { useDfsModel } from '@/lib/dfs-model-context';
import { useSite } from '@/lib/site-context';
import { formatEt } from '@/lib/utils';
import { useWeek } from '@/lib/week-context';

const SLATES = createFetchCache<FdSlateList>();

/**
 * Hall of Fame: FanDuel's data comes from uploads. Upload a contest's player list (FanDuel's "Download players list") and the
 * slate appears under the FD site with FanDuel salaries, scoring, leverage, plays and lineups. Its expected and actual
 * ownership are added in the ownership card below (components/OwnershipCard.tsx).
 */
export default function FanDuelCard() {
  const { canSwitch } = useSite();
  const { season, week, refresh } = useWeek();
  const { refresh: refreshModel } = useDfsModel();
  const colors = useThemeColors();
  const [label, setLabel] = useState('Main');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const slates = useCachedFetch(SLATES, canSwitch && season && week ? `fd:${season}:${week}` : '', () => getFdSlates(season!, week!));
  const list = slates.data?.slates ?? [];
  if (!canSwitch) return null;

  const upload = async () => {
    setMessage(null);
    const picked = await DocumentPicker.getDocumentAsync({ type: ['text/csv', 'text/comma-separated-values', 'text/plain', '*/*'], copyToCacheDirectory: true });
    const asset = picked.canceled ? null : picked.assets?.[0];
    if (!asset || !season || !week) return;
    setBusy(true);
    try {
      const text = await (await fetch(asset.uri)).text();
      const res = await postFdSlate({ season, week, label: label.trim() || 'Main', text });
      setMessage({
        text: `${res.label}: ${res.players} players in ${res.games} games` + (res.persisted ? '' : ' · not saved to the database (kept until the next deploy)'),
      });
      slates.refresh();
      refresh();
      refreshModel();
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <View className="account-card">
      <Text className="account-title">FanDuel slates (Hall of Fame)</Text>
      <Text className="account-text">
        FanDuel has no public salary feed, so its slates come from uploads. In a FanDuel contest, choose &quot;Download players list&quot; and upload the
        file here: switch the site to FD (the week chip at the top) to see that slate&apos;s projections, leverage, plays and lineups on FanDuel&apos;s
        salaries and scoring. Then add its expected ownership in Ownership uploads below. Single Game (MVP) slates aren&apos;t supported yet.
      </Text>
      <Text className="input-label mt-3">Week {week} player list</Text>
      <View className="input-row">
        <TextInput
          className="input flex-1"
          placeholder="Slate name (Main, Early, Thu-Mon...)"
          placeholderTextColor={colors.mutedForeground}
          value={label}
          onChangeText={setLabel}
          maxLength={40}
        />
        <Pressable className="btn px-4" onPress={upload} disabled={busy} accessibilityRole="button">
          {busy ? <ActivityIndicator color={colors.primaryForeground} /> : <Text className="btn-text">Choose file</Text>}
        </Pressable>
      </View>
      {list.map((s) => (
        <Text key={s.slate_id} className="account-text mt-1">
          {s.label}: {s.players} players · {s.games} games · uploaded {formatEt(s.uploaded_at)}
        </Text>
      ))}
      {message ? <Text className={`account-text ${message.error ? 'text-negative' : ''}`}>{message.text}</Text> : null}
    </View>
  );
}
