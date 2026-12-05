import '../global.css';

import { useFonts } from 'expo-font';
import { ClerkProvider } from '@clerk/expo';
import { tokenCache } from '@clerk/expo/token-cache';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import Head from 'expo-router/head';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { Platform } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import AppErrorScreen from '@/components/AppErrorScreen';
import { CLERK_PUBLISHABLE_KEY } from '@/constants/config';
import { FONTS } from '@/constants/fonts';
import { darkColors, lightColors } from '@/constants/theme';
import { AccountSyncProvider } from '@/lib/account-sync';
import { AnalyticsTracking } from '@/lib/analytics';
import { useAppUpdates } from '@/lib/app-updates';
import '@/lib/clerk-diagnostics';
import { DfsModelProvider } from '@/lib/dfs-model-context';
import { GlossaryProvider } from '@/lib/glossary-context';
import { OnboardingProvider } from '@/lib/onboarding-context';
import { PrefsProvider } from '@/lib/prefs-context';
import { ProPicksProvider } from '@/lib/pro-picks-context';
import { LeverageProvider } from '@/lib/leverage-context';
import { MatchupsProvider } from '@/lib/matchups-context';
import { PoolTagsProvider } from '@/lib/pool-tags-context';
import { SiteProvider } from '@/lib/site-context';
import { SubmissionsProvider } from '@/lib/submissions-context';
import { WeekProvider } from '@/lib/week-context';
import { useColorScheme } from '@/lib/color-scheme';

SplashScreen.preventAutoHideAsync();

// A crash anywhere below shows a friendly screen with "Try again" (and is reported to PostHog).
export { AppErrorScreen as ErrorBoundary };

// Navigation chrome (screen backgrounds behind content, headers) in the
// app's palette, so nothing flashes white in dark mode.
const navTheme = (dark: boolean) => {
  const base = dark ? DarkTheme : DefaultTheme;
  const c = dark ? darkColors : lightColors;
  return {
    ...base,
    colors: { ...base.colors, background: c.background, card: c.card, text: c.foreground, border: c.border, primary: c.primary },
  };
};

export default function RootLayout() {
  const dark = useColorScheme() === 'dark';
  const [fontsLoaded, fontError] = useFonts(FONTS);
  useAppUpdates();

  useEffect(() => {
    if (fontsLoaded || fontError) SplashScreen.hideAsync();
  }, [fontsLoaded, fontError]);

  // Native waits for fonts behind the splash screen. Web renders right away (and
  // so is pre-rendered into the static HTML); the fonts swap in once loaded.
  if (!fontsLoaded && !fontError && Platform.OS !== 'web') return null;

  return (
    <ClerkProvider publishableKey={CLERK_PUBLISHABLE_KEY} tokenCache={Platform.OS === 'web' ? undefined : tokenCache}>
      <SafeAreaProvider>
        <ThemeProvider value={navTheme(dark)}>
          <AccountSyncProvider>
            <AnalyticsTracking />
            <PrefsProvider>
              <SubmissionsProvider>
                <SiteProvider>
                <WeekProvider>
                  <DfsModelProvider>
                    <LeverageProvider>
                      <PoolTagsProvider>
                        <MatchupsProvider>
                          <OnboardingProvider>
                            <ProPicksProvider>
                              <GlossaryProvider>
                                <Head>
                                  <title>Riches Analytics</title>
                                </Head>
                                <StatusBar style={dark ? 'light' : 'dark'} />
                                {/* Signing in is the way into the app (app/(tabs)/_layout.tsx), so these are full pages, not modals. */}
                                <Stack screenOptions={{ headerShown: false }}>
                                  <Stack.Screen name="(tabs)" />
                                  <Stack.Screen name="sign-in" options={{ gestureEnabled: false }} />
                                  <Stack.Screen name="sign-up" />
                                </Stack>
                              </GlossaryProvider>
                            </ProPicksProvider>
                          </OnboardingProvider>
                        </MatchupsProvider>
                      </PoolTagsProvider>
                    </LeverageProvider>
                  </DfsModelProvider>
                </WeekProvider>
                </SiteProvider>
              </SubmissionsProvider>
            </PrefsProvider>
          </AccountSyncProvider>
        </ThemeProvider>
      </SafeAreaProvider>
    </ClerkProvider>
  );
}
