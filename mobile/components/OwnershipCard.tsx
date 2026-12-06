import * as DocumentPicker from 'expo-document-picker';
import { useState } from 'react';
import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native';

import OwnershipUploadCard from '@/components/OwnershipUploadCard';
import { useThemeColors } from '@/constants/theme';
import { useAccountSync } from '@/lib/account-sync';
import { createFetchCache, useCachedFetch } from '@/lib/cached-fetch';
import { getOwnershipSources, getWeek, postFdOwnership, postOwnershipSource } from '@/lib/api';
import { useDfsModel } from '@/lib/dfs-model-context';
import { FD_CONTESTS, GRADE_TONE, SITE_LABEL } from '@/lib/fd-model';
import { useSite } from '@/lib/site-context';
import { useWeek } from '@/lib/week-context';

const SLATES = createFetchCache<WeekData>();
const SOURCES = createFetchCache<FdSources>();

type Stage = 'expected' | 'actual';
type SiteId = 'dk' | 'fd';

async function readFile(): Promise<string | null> {
  const picked = await DocumentPicker.getDocumentAsync({ type: ['text/csv', 'text/comma-separated-values', 'text/plain', '*/*'], copyToCacheDirectory: true });
  const asset = picked.canceled ? null : picked.assets?.[0];
  return asset ? await (await fetch(asset.uri)).text() : null;
}

/**
 * Hall of Fame: every ownership upload in one place, in the order it happens. Before lock, add a source's expected
 * ownership percentages (a site's projections, your own numbers) for a slate; after lock, add the contest's actual ownership.
 * Each source is graded on how far it missed, and weighted by that record the next time it's uploaded
 * (app.fd_sources, app.ownership_model). DraftKings or FanDuel slates; DraftKings actual ownership is a master upload.
 */
export default function OwnershipCard() {
  const { site: viewing } = useSite();
  const { master, locked } = useAccountSync();
  const { season, week } = useWeek();
  const { refresh: refreshModel } = useDfsModel();
  const colors = useThemeColors();
  const [site, setSite] = useState<SiteId>(viewing);
  const [stage, setStage] = useState<Stage>('expected');
  const [chosen, setChosen] = useState<string | null>(null);
  const [contest, setContest] = useState('gpp');
  const [source, setSource] = useState('');
  const [pasted, setPasted] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const allowed = master || !locked('uploads');
  const week$ = useCachedFetch(SLATES, allowed && season && week ? `own:${season}:${week}:${site}` : '', () => getWeek(season!, week!, site));
  const list = (week$.data?.slates ?? []).filter((s) => s.slate_type === 'classic' && s.available);
  const slateId = chosen && list.some((s) => s.slate_id === chosen) ? chosen : list[0]?.slate_id ?? null;
  const sources = useCachedFetch(SOURCES, allowed && season && week && slateId ? `owns:${season}:${week}:${slateId}` : '', () =>
    getOwnershipSources(season!, week!, slateId!),
  );
  if (!allowed) return null;

  const upload = async (fromFile: boolean) => {
    setMessage(null);
    if (!season || !week || !slateId) return;
    if (stage === 'expected' && !source.trim()) return setMessage({ text: 'Name the source (the site or analyst the percentages are from).', error: true });
    const file = fromFile ? await readFile() : null;
    const text = file ?? pasted;
    if (!text.trim()) return fromFile ? undefined : setMessage({ text: 'Paste the percentages first, or choose a file.', error: true });
    setBusy(true);
    try {
      const body = { season, week, slate_id: slateId, contest, text };
      const res =
        site === 'fd'
          ? await postFdOwnership({ ...body, kind: stage === 'expected' ? 'source' : 'actual', source: stage === 'expected' ? source.trim() : undefined })
          : await postOwnershipSource({ ...body, source: source.trim() });
      setMessage({
        text:
          `${res.added} of ${res.entries} players matched` +
          (res.unmatched.length ? ` · not on this slate: ${res.unmatched.slice(0, 4).join(', ')}${res.unmatched.length > 4 ? '…' : ''}` : '') +
          (stage === 'actual' ? ' · every source on this slate was graded' : ' · it will be graded once the contest’s actual ownership is uploaded') +
          (res.persisted === false ? ' · not saved to the database (kept until the next deploy)' : ''),
      });
      setPasted('');
      sources.refresh();
      refreshModel();
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusy(false);
    }
  };

  const chip = (active: boolean, label: string, onPress: () => void, key?: string) => (
    <Pressable key={key ?? label} className={`filter-chip ${active ? 'filter-chip-active' : ''}`} onPress={onPress} accessibilityRole="radio" aria-checked={active}>
      <Text className={`filter-chip-text ${active ? 'filter-chip-text-active' : ''}`}>{label}</Text>
    </Pressable>
  );
  const dkActualByMaster = site === 'dk' && stage === 'actual';

  return (
    <View className="account-card">
      <Text className="account-title">Ownership uploads</Text>
      <Text className="account-text">
        Two steps for every slate. 1) Before lock, add a source&apos;s expected ownership percentages. 2) After lock, add the contest&apos;s actual ownership.
        Each source is graded on how far it missed, and the next time you upload it, it&apos;s weighted by that record, so the numbers behind leverage
        and the plays get sharper as you add more.
      </Text>

      <Text className="input-label mt-3">Site</Text>
      <View className="flex-row flex-wrap gap-2">
        {(['dk', 'fd'] as const).map((s) => chip(s === site, SITE_LABEL[s], () => setSite(s)))}
      </View>

      <Text className="input-label mt-3">Slate</Text>
      {list.length ? (
        <View className="flex-row flex-wrap gap-2">{list.map((s) => chip(s.slate_id === slateId, s.label, () => setChosen(s.slate_id), s.slate_id))}</View>
      ) : (
        <Text className="account-text mt-0">
          {site === 'fd' ? `No FanDuel slate for Week ${week} yet: upload its player list above first.` : `No DraftKings slates with salaries for Week ${week} yet.`}
        </Text>
      )}

      {slateId ? (
        <>
          <Text className="input-label mt-3">When</Text>
          <View className="flex-row flex-wrap gap-2">
            {chip(stage === 'expected', 'Before lock · expected ownership', () => setStage('expected'))}
            {chip(stage === 'actual', 'After lock · actual ownership', () => setStage('actual'))}
          </View>

          {dkActualByMaster ? (
            master ? (
              <OwnershipUploadCard />
            ) : (
              <Text className="account-text">
                DraftKings&apos; actual ownership is uploaded by our masters. The expected-ownership sources you add for a DraftKings slate are graded
                against it automatically.
              </Text>
            )
          ) : (
            <View className="mt-2">
              <Text className="account-text mt-0">
                {stage === 'expected'
                  ? 'Expected ownership: a CSV with a Player column and an ownership column (Own%, Roster %, Proj Own...), or one "Name, pct" per line. Upload it any time before the slate locks; upload again as it updates.'
                  : 'Actual ownership: the contest’s download (Player and %Drafted columns) or one "Name, pct" per line. It grades every source uploaded for this slate.'}
              </Text>
              <View className="mt-2 flex-row flex-wrap gap-2">{FD_CONTESTS.map((c) => chip(c.id === contest, c.label, () => setContest(c.id)))}</View>
              {stage === 'expected' ? (
                <TextInput
                  className="input mt-2"
                  placeholder="Source name (e.g. RotoGrinders, or your own)"
                  placeholderTextColor={colors.mutedForeground}
                  value={source}
                  onChangeText={setSource}
                  maxLength={50}
                />
              ) : null}
              <TextInput
                className="input mt-2"
                placeholder="Paste: Name, pct (one player per line)"
                placeholderTextColor={colors.mutedForeground}
                value={pasted}
                onChangeText={setPasted}
                multiline
                numberOfLines={4}
                style={{ minHeight: 84, textAlignVertical: 'top' }}
                autoCorrect={false}
              />
              <View className="mt-2 flex-row gap-2">
                <Pressable className="btn flex-1" onPress={() => upload(false)} disabled={busy} accessibilityRole="button">
                  {busy ? <ActivityIndicator color={colors.primaryForeground} /> : <Text className="btn-text">Upload pasted</Text>}
                </Pressable>
                <Pressable className="btn-outline flex-1 justify-center" onPress={() => upload(true)} disabled={busy} accessibilityRole="button">
                  <Text className="btn-outline-text text-center">Choose file</Text>
                </Pressable>
              </View>
            </View>
          )}
        </>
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
