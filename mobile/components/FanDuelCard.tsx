import * as DocumentPicker from 'expo-document-picker';
import { useState } from 'react';
import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native';

import { useThemeColors } from '@/constants/theme';
import { createFetchCache, useCachedFetch } from '@/lib/cached-fetch';
import { getFdSlates, getFdSources, postFdOwnership, postFdSlate } from '@/lib/api';
import { useDfsModel } from '@/lib/dfs-model-context';
import { FD_CONTESTS, GRADE_TONE } from '@/lib/fd-model';
import { useSite } from '@/lib/site-context';
import { formatEt } from '@/lib/utils';
import { useWeek } from '@/lib/week-context';

const SLATES = createFetchCache<FdSlateList>();
const SOURCES = createFetchCache<FdSources>();

type Kind = 'source' | 'actual';
const KINDS: { id: Kind; label: string }[] = [
  { id: 'source', label: 'Projected ownership (a source)' },
  { id: 'actual', label: 'Actual contest ownership' },
];

async function readFile(types: string[]): Promise<{ name: string; text: string } | null> {
  const picked = await DocumentPicker.getDocumentAsync({ type: types, copyToCacheDirectory: true });
  const asset = picked.canceled ? null : picked.assets?.[0];
  if (!asset) return null;
  return { name: asset.name, text: await (await fetch(asset.uri)).text() };
}

/**
 * Hall of Fame: FanDuel's data comes from uploads. Upload a contest's player list (FanDuel's "Download players list") and the slate
 * appears under the FD site with FanDuel salaries, scoring, leverage, plays and lineups. Upload a source's projected roster
 * ownership before lock and the contest's actual ownership after: each source is graded on how far it missed, and the next
 * time it's uploaded it's weighted by that record (app.fd_sources).
 */
export default function FanDuelCard() {
  const { canSwitch } = useSite();
  const { season, week, refresh } = useWeek();
  const { refresh: refreshModel } = useDfsModel();
  const colors = useThemeColors();
  const [label, setLabel] = useState('Main');
  const [kind, setKind] = useState<Kind>('source');
  const [contest, setContest] = useState('gpp');
  const [source, setSource] = useState('');
  const [pasted, setPasted] = useState('');
  const [chosenSlate, setChosenSlate] = useState<string | null>(null);
  const [busy, setBusy] = useState<'slate' | 'own' | null>(null);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const slates = useCachedFetch(SLATES, canSwitch && season && week ? `fd:${season}:${week}` : '', () => getFdSlates(season!, week!));
  const list = slates.data?.slates ?? [];
  const slateId = chosenSlate && list.some((s) => s.slate_id === chosenSlate) ? chosenSlate : list[0]?.slate_id ?? null;
  const sources = useCachedFetch(SOURCES, canSwitch && season && week && slateId ? `fds:${season}:${week}:${slateId}` : '', () =>
    getFdSources(season!, week!, slateId!),
  );
  if (!canSwitch) return null;

  const uploadSlate = async () => {
    setMessage(null);
    const file = await readFile(['text/csv', 'text/comma-separated-values', 'text/plain', '*/*']);
    if (!file || !season || !week) return;
    setBusy('slate');
    try {
      const res = await postFdSlate({ season, week, label: label.trim() || 'Main', text: file.text });
      setChosenSlate(res.slate_id);
      setMessage({
        text:
          `${res.label}: ${res.players} players in ${res.games} games` +
          (res.persisted ? '' : ' · not saved to the database (kept until the next deploy)'),
      });
      slates.refresh();
      refresh();
      refreshModel();
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusy(null);
    }
  };

  const uploadOwnership = async (fromFile: boolean) => {
    setMessage(null);
    if (!season || !week || !slateId) return;
    if (kind === 'source' && !source.trim()) return setMessage({ text: 'Name the source (e.g. the site or analyst the numbers are from).', error: true });
    const file = fromFile ? await readFile(['text/csv', 'text/comma-separated-values', 'text/plain', '*/*']) : null;
    const text = file?.text ?? pasted;
    if (!text.trim()) return fromFile ? undefined : setMessage({ text: 'Paste the ownership first, or choose a file.', error: true });
    setBusy('own');
    try {
      const res = await postFdOwnership({ season, week, slate_id: slateId, kind, contest, source: kind === 'source' ? source.trim() : undefined, text });
      setMessage({
        text:
          `${res.matched} of ${res.entries} players matched` +
          (res.unmatched.length ? ` · not on this slate: ${res.unmatched.slice(0, 4).join(', ')}${res.unmatched.length > 4 ? '…' : ''}` : '') +
          (kind === 'actual' ? ' · every source on this slate was graded' : '') +
          (res.persisted === false ? ' · not saved to the database (kept until the next deploy)' : ''),
      });
      setPasted('');
      sources.refresh();
      refreshModel();
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusy(null);
    }
  };

  return (
    <View className="account-card">
      <Text className="account-title">FanDuel (Hall of Fame)</Text>
      <Text className="account-text">
        FanDuel has no public salary feed, so its slates come from uploads. In a FanDuel contest, choose &quot;Download players list&quot; and upload the
        file here: switch the site to FD (the week chip at the top) to see that slate&apos;s projections, leverage, plays and lineups on FanDuel&apos;s
        salaries and scoring. Single Game (MVP) slates aren&apos;t supported yet.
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
        <Pressable className="btn px-4" onPress={uploadSlate} disabled={busy !== null} accessibilityRole="button">
          {busy === 'slate' ? <ActivityIndicator color={colors.primaryForeground} /> : <Text className="btn-text">Choose file</Text>}
        </Pressable>
      </View>
      {list.map((s) => (
        <Text key={s.slate_id} className="account-text mt-1">
          {s.label}: {s.players} players · {s.games} games · uploaded {formatEt(s.uploaded_at)}
        </Text>
      ))}

      {list.length ? (
        <View className="mt-4">
          <Text className="input-label">Ownership for</Text>
          <View className="flex-row flex-wrap gap-2">
            {list.map((s) => {
              const active = s.slate_id === slateId;
              return (
                <Pressable
                  key={s.slate_id}
                  className={`filter-chip ${active ? 'filter-chip-active' : ''}`}
                  onPress={() => setChosenSlate(s.slate_id)}
                  accessibilityRole="radio"
                  aria-checked={active}>
                  <Text className={`filter-chip-text ${active ? 'filter-chip-text-active' : ''}`}>{s.label}</Text>
                </Pressable>
              );
            })}
          </View>
          <View className="mt-2 flex-row flex-wrap gap-2">
            {KINDS.map((k) => {
              const active = k.id === kind;
              return (
                <Pressable
                  key={k.id}
                  className={`filter-chip ${active ? 'filter-chip-active' : ''}`}
                  onPress={() => setKind(k.id)}
                  accessibilityRole="radio"
                  aria-checked={active}>
                  <Text className={`filter-chip-text ${active ? 'filter-chip-text-active' : ''}`}>{k.label}</Text>
                </Pressable>
              );
            })}
          </View>
          <View className="mt-2 flex-row flex-wrap gap-2">
            {FD_CONTESTS.map((c) => {
              const active = c.id === contest;
              return (
                <Pressable
                  key={c.id}
                  className={`filter-chip ${active ? 'filter-chip-active' : ''}`}
                  onPress={() => setContest(c.id)}
                  accessibilityRole="radio"
                  aria-checked={active}>
                  <Text className={`filter-chip-text ${active ? 'filter-chip-text-active' : ''}`}>{c.label}</Text>
                </Pressable>
              );
            })}
          </View>
          <Text className="account-text">
            {kind === 'source'
              ? 'A source’s projected roster ownership, uploaded before lock: a CSV with a Player column and an ownership column, or "Name, pct" lines. Once the contest’s actual ownership is uploaded, the source is graded; next time it’s weighted by its record.'
              : 'The contest’s actual ownership after lock: FanDuel’s contest download (Player and %Drafted columns) or "Name, pct" lines. It grades every source uploaded for this slate.'}
          </Text>
          {kind === 'source' ? (
            <TextInput
              className="input mt-2"
              placeholder="Source name (e.g. RotoGrinders)"
              placeholderTextColor={colors.mutedForeground}
              value={source}
              onChangeText={setSource}
              maxLength={50}
            />
          ) : null}
          <TextInput
            className="input mt-2"
            placeholder="Or paste: Name, pct (one player per line)"
            placeholderTextColor={colors.mutedForeground}
            value={pasted}
            onChangeText={setPasted}
            multiline
            numberOfLines={4}
            style={{ minHeight: 84, textAlignVertical: 'top' }}
            autoCorrect={false}
          />
          <View className="mt-2 flex-row gap-2">
            <Pressable className="btn flex-1" onPress={() => uploadOwnership(false)} disabled={busy !== null} accessibilityRole="button">
              {busy === 'own' ? <ActivityIndicator color={colors.primaryForeground} /> : <Text className="btn-text">Upload pasted</Text>}
            </Pressable>
            <Pressable className="btn-outline flex-1 justify-center" onPress={() => uploadOwnership(true)} disabled={busy !== null} accessibilityRole="button">
              <Text className="btn-outline-text text-center">Choose file</Text>
            </Pressable>
          </View>
        </View>
      ) : null}

      {message ? <Text className={`account-text ${message.error ? 'text-negative' : ''}`}>{message.text}</Text> : null}

      {sources.data?.sources.length ? (
        <View className="mt-4">
          <Text className="input-label">Source accuracy · {list.find((s) => s.slate_id === slateId)?.label}</Text>
          {sources.data.sources.map((s) => (
            <View key={s.source} className="news-row">
              <View className="flex-1 pr-2">
                <Text className="news-row-name">
                  {s.source} <Text className={GRADE_TONE[s.grade ?? ''] ?? 'dfs-meta'}>{s.grade ?? 'ungraded'}</Text>
                </Text>
                <Text className="account-text mt-0">
                  {s.scored
                    ? `Misses by ${s.mae?.toFixed(1)} pts on average (${s.bias != null && s.bias > 0 ? 'over' : 'under'}-projects by ${Math.abs(s.bias ?? 0).toFixed(1)}) · ${s.n} players graded`
                    : `${s.n} of ${sources.data!.min_graded} graded players needed to score it`}
                </Text>
              </View>
              <Text className="dfs-meta">{s.on_slate ? `${Math.round(s.on_slate.weight * 100)}% of index` : 'not on this slate'}</Text>
            </View>
          ))}
          {!sources.data.actual_uploaded ? (
            <Text className="account-text">Upload the contest&apos;s actual ownership after lock to grade these sources.</Text>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}
