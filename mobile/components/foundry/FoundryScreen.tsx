import { useAuth } from '@clerk/expo';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import BrandHeader from '@/components/BrandHeader';
import SafeAreaView from '@/components/SafeAreaView';
import StatusView from '@/components/StatusView';
import { FLOATING_TAB_BAR, useThemeColors } from '@/constants/theme';
import { useAccountSync } from '@/lib/account-sync';
import { getFoundry } from '@/lib/api';
import { createFetchCache, useCachedFetch } from '@/lib/cached-fetch';

const CACHE = createFetchCache<FoundryResponse>();

// The charter's tier colors.
const TIER_COLOR: Record<string, string> = {
  P: '#8EC9EA',
  G: '#E6AE3A',
  S: '#A9ABB0',
  B: '#7B4A33',
  C: '#6DB596',
};
const TIER_LETTER: Record<string, string> = { Platinum: 'P', Gold: 'G', Silver: 'S', Bronze: 'B', Copper: 'C' };

function Chip({ letter, text }: { letter: string; text: string }) {
  return (
    <View style={{ backgroundColor: TIER_COLOR[letter] ?? '#888', borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, margin: 2 }}>
      <Text className="text-xs font-sans-bold" style={{ color: letter === 'B' ? '#fff' : '#1a1a1a' }}>
        {text}
      </Text>
    </View>
  );
}

function Card({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <View className="bp-section">
      <Text className="bp-section-title">{title}</Text>
      {hint ? <Text className="bp-row-meta mt-1">{hint}</Text> : null}
      <View className="mt-2">{children}</View>
    </View>
  );
}

function moveText(m: FoundryMove) {
  if (m.moves > 0) return `▲ ${m.next_tier} (+${m.moves})`;
  if (m.moves < 0) return `▼ ${m.next_tier} (${m.moves})`;
  return `● ${m.next_tier}`;
}

function AlloyCup({ a }: { a: FoundryAlloy }) {
  const [showOut, setShowOut] = useState(false);
  const [showSched, setShowSched] = useState(false);
  return (
    <Card
      title="Alloy Cup"
      hint={`${a.remaining} of 50 remain after Week ${a.through_week}${a.next_cut ? ` · ${a.next_cut} cut next week` : ''}. Best-ball guillotine across all five tiers; the winner gets $200 and a Platinum spot.`}>
      {a.alive.map((r) => (
        <View key={r.team} className="bp-row flex-row items-center">
          <Text className="bp-row-meta w-6">{r.place}</Text>
          <Chip letter={r.tier} text={r.tier} />
          <Text className="bp-row-title flex-1" numberOfLines={1}>
            {r.team}
          </Text>
          <Text className="bp-row-title">{r.score.toFixed(2)}</Text>
        </View>
      ))}
      <Text className="bp-row-meta mt-1">Remaining by tier: {Object.entries(a.alive_by_tier).map(([t, n]) => `${t} ${n}`).join(' · ')}</Text>
      <Pressable onPress={() => setShowSched((s) => !s)} accessibilityRole="button" aria-expanded={showSched}>
        <Text className="upcoming-expand-hint">{showSched ? 'Hide the cut schedule ▲' : 'Cut schedule ▼'}</Text>
      </Pressable>
      {showSched
        ? a.schedule.map((s) => (
            <Text key={s.week} className={`bp-row-meta ${s.week === a.through_week ? 'bp-strong' : ''}`}>
              Week {s.week}: {s.alive} alive, {s.cuts} cut → {s.left}
            </Text>
          ))
        : null}
      <Pressable onPress={() => setShowOut((s) => !s)} accessibilityRole="button" aria-expanded={showOut}>
        <Text className="upcoming-expand-hint">{showOut ? 'Hide eliminated teams ▲' : `Eliminated (${a.eliminated.length}) ▼`}</Text>
      </Pressable>
      {showOut
        ? a.eliminated.map((r) => (
            <View key={r.team} className="flex-row items-center">
              <Text className="bp-row-meta w-8">{r.place}</Text>
              <Chip letter={r.tier} text={r.tier} />
              <Text className="bp-row-meta flex-1" numberOfLines={1}>
                {r.team}
              </Text>
              <Text className="bp-row-meta">Wk {r.week}</Text>
            </View>
          ))
        : null}
      <Text className="bp-row-meta mt-2">{a.source}.</Text>
    </Card>
  );
}

function League({ l, payouts }: { l: FoundryLeague; payouts: Record<string, string> }) {
  const letter = TIER_LETTER[l.tier];
  return (
    <Card title={`${l.tier} League`} hint={`1st ${payouts['1st']} · 2nd ${payouts['2nd']}${l.status ? ` · ${l.status.replace('_', ' ')}` : ''}`}>
      {l.rows.map((r) => (
        <View key={r.roster_id} className="bp-row">
          <View className="flex-row items-center">
            <Chip letter={letter} text={String(r.finish)} />
            <Text className="bp-row-title flex-1" numberOfLines={1}>
              {r.team}
            </Text>
            <Text className="bp-row-meta">
              {r.wins}-{r.losses}
              {r.ties ? `-${r.ties}` : ''} · {r.points_for.toFixed(1)}
            </Text>
          </View>
          <Text className="bp-row-meta">
            {r.payout ? `${r.payout} · ` : ''}
            {r.move.label} (Foundry rank {r.move.rank}) → {moveText(r.move)}
            {r.decided ? '' : ' · projected'}
          </Text>
        </View>
      ))}
    </Card>
  );
}

function Ladder({ d }: { d: FoundryResponse }) {
  return (
    <Card title="Next season's ladder" hint="Charter's ideal distribution (1P = 1st in Platinum). The Alloy Cup champion takes a Platinum spot and pushes everyone below their old position up one.">
      {d.distribution.map((row, i) => (
        <View key={d.tiers[i]} className="mb-2">
          <Text className="bp-md-h">{d.tiers[i]}</Text>
          <View className="flex-row flex-wrap">
            {row.map((label) => (
              <Chip key={label} letter={label.slice(-1)} text={label} />
            ))}
          </View>
        </View>
      ))}
    </Card>
  );
}

function Payouts({ p }: { p: Record<string, Record<string, string>> }) {
  return (
    <Card title="Payouts" hint="$75 per team, $3,750 base pool. Payout vote for 2027 is still open.">
      {Object.entries(p).map(([tier, v]) => (
        <View key={tier} className="bp-row flex-row items-center">
          <Text className="bp-row-title flex-1">{tier}</Text>
          <Text className="bp-row-meta">{Object.entries(v).map(([k, amt]) => `${k} ${amt}`).join(' · ')}</Text>
        </View>
      ))}
    </Card>
  );
}

/**
 * The Foundry: the 50-team promotion/relegation league from the 2026 charter (admin accounts only while it's
 * piloted; it replaced the Big Picture tab, whose report now sits in the game cards). Read-only; the server
 * pulls Sleeper standings once the league ids are configured.
 */
export default function FoundryScreen() {
  const insets = useSafeAreaInsets();
  const colors = useThemeColors();
  const { isSignedIn, getToken } = useAuth();
  const { master } = useAccountSync();
  const { data, error, loading, refreshing, refresh } = useCachedFetch(CACHE, isSignedIn && master ? 'foundry' : '', async () => {
    const token = await getToken();
    if (!token) throw new Error('Sign in again to load the Foundry.');
    return getFoundry(token);
  });

  return (
    <SafeAreaView className="flex-1 bg-background" edges={['top', 'left', 'right']}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerClassName="screen-content"
        contentContainerStyle={{ paddingBottom: insets.bottom + FLOATING_TAB_BAR.space }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.accent} />}>
        <BrandHeader title="Foundry" />
        {!isSignedIn || !master ? (
          <View className="bp-section">
            <Text className="bp-section-title">Private pilot</Text>
            <Text className="bp-md-p">The Foundry tracker is being piloted with admin accounts.</Text>
          </View>
        ) : (
          <>
            <Text className="screen-subtitle">Promotion & relegation league · 5 tiers, 50 teams · admin-only pilot</Text>
            <StatusView loading={loading} error={error} onRetry={refresh} />
            {data?.alloy ? <AlloyCup a={data.alloy} /> : null}
            {data?.leagues.map((l) => <League key={l.tier} l={l} payouts={data.payouts[l.tier]} />)}
            {data && data.leagues_missing.length ? (
              <Card title="Live league standings">
                <Text className="bp-md-p">
                  Not connected yet for {data.leagues_missing.join(', ')}. Add each tier&apos;s Sleeper league id to data/foundry/leagues.json (or run
                  scripts.foundry_discover with a Sleeper username) and standings, payouts and next-season tiers appear here.
                </Text>
                {Object.keys(data.league_errors).length ? (
                  <Text className="bp-warn">Sleeper didn&apos;t load: {Object.keys(data.league_errors).join(', ')}.</Text>
                ) : null}
              </Card>
            ) : null}
            {data ? <Ladder d={data} /> : null}
            {data ? <Payouts p={data.payouts} /> : null}
            <Pressable className="btn-outline mt-1" onPress={() => router.push('/big-picture')} accessibilityRole="button">
              <Text className="btn-outline-text">Open the desk report (runs, versions, track record)</Text>
            </Pressable>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
