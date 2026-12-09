import * as Linking from 'expo-linking';
import { useLocalSearchParams } from 'expo-router';
import Head from 'expo-router/head';
import { Fragment } from 'react';
import { ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import BackLink from '@/components/BackLink';
import SafeAreaView from '@/components/SafeAreaView';
import { LEGAL_DOCS, type LegalDoc } from '@/constants/legal';

/** Pre-render every legal page in the web build, so each has a public address that works signed out
 * (the store listings and sign-up link to them). */
export function generateStaticParams(): { doc: LegalDoc }[] {
  return (Object.keys(LEGAL_DOCS) as LegalDoc[]).map((doc) => ({ doc }));
}

/** Inline Markdown: **bold** and [text](https://…) links. Anything else is shown as written. */
function Inline({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g).filter(Boolean);
  return (
    <>
      {parts.map((p, i) => {
        if (p.startsWith('**') && p.endsWith('**')) {
          return (
            <Text key={i} className="font-sans-bold text-foreground">
              {p.slice(2, -2)}
            </Text>
          );
        }
        const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(p);
        if (link) {
          return (
            <Text key={i} className="link-text" accessibilityRole="link" onPress={() => Linking.openURL(link[2])}>
              {link[1]}
            </Text>
          );
        }
        return <Fragment key={i}>{p}</Fragment>;
      })}
    </>
  );
}

/** The small subset of Markdown docs/legal uses: #/## headings, "- " lists, _italic_ lines and paragraphs. */
function Markdown({ source }: { source: string }) {
  const blocks = source.trim().split(/\n\s*\n/);
  return (
    <>
      {blocks.map((block, i) => {
        const b = block.trim();
        if (b.startsWith('# ')) {
          return (
            <Text key={i} className="mb-3 text-xl font-sans-bold text-foreground" accessibilityRole="header">
              {b.slice(2)}
            </Text>
          );
        }
        if (b.startsWith('## ')) {
          return (
            <Text key={i} className="mb-2 mt-4 text-base font-sans-bold text-foreground" accessibilityRole="header">
              {b.slice(3)}
            </Text>
          );
        }
        if (b.startsWith('- ')) {
          const items = b.split(/\n(?=- )/).map((item) => item.slice(2).replace(/\s*\n\s*/g, ' '));
          return (
            <View key={i} className="mb-3">
              {items.map((item, j) => (
                <Text key={j} className="mb-1 text-sm font-sans-medium leading-5 text-foreground">
                  {'•  '}
                  <Inline text={item} />
                </Text>
              ))}
            </View>
          );
        }
        const text = b.replace(/\s*\n\s*/g, ' ');
        const italic = /^_(.+)_$/.exec(text);
        return (
          <Text key={i} className={`mb-3 text-sm font-sans-medium leading-5 ${italic ? 'italic text-muted-foreground' : 'text-foreground'}`}>
            <Inline text={italic ? italic[1] : text} />
          </Text>
        );
      })}
    </>
  );
}

/** Privacy policy, terms and responsible play (/legal/privacy, /legal/terms, /legal/responsible-play).
 * Outside the signed-in tabs on purpose: the stores, sign-up and signed-out visitors must be able to read them. */
export default function LegalScreen() {
  const insets = useSafeAreaInsets();
  const { doc } = useLocalSearchParams<{ doc: string }>();
  const source = doc && doc in LEGAL_DOCS ? LEGAL_DOCS[doc as LegalDoc] : undefined;
  const title = source?.match(/^# (.+)$/m)?.[1] ?? 'Not found';

  return (
    <SafeAreaView className="flex-1 bg-background" edges={['top', 'left', 'right']}>
      <Head>
        <title>{title}</title>
      </Head>
      <ScrollView
        contentContainerClassName="screen-content"
        contentContainerStyle={{ paddingBottom: insets.bottom + 24 }}>
        <BackLink />
        {source ? (
          <Markdown source={source} />
        ) : (
          <Text className="text-sm font-sans-medium text-foreground">There&apos;s no page at this address.</Text>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
