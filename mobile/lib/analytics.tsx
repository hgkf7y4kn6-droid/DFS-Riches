import { useAuth } from '@clerk/expo';
import { usePathname } from 'expo-router';
import { useCallback, useEffect, useRef } from 'react';
import { Platform } from 'react-native';
import type { NativeScrollEvent, NativeSyntheticEvent } from 'react-native';

import { POSTHOG_HOST, POSTHOG_KEY } from '@/constants/config';
import { useAccountSync } from '@/lib/account-sync';

type Client = {
  screen(name: string): unknown;
  identify(id: string, props?: Record<string, string>): unknown;
  reset(): unknown;
  captureException(error: unknown, props?: Record<string, string>): unknown;
  capture(event: string, props?: object): unknown;
};

/** Web uses posthog-js (the React Native SDK can't record replay in a browser); iOS and Android
 *  use posthog-react-native with its native plugin. Both record session replay. */
async function createClient(): Promise<Client> {
  if (Platform.OS === 'web') {
    const { default: posthog } = await import('posthog-js');
    posthog.init(POSTHOG_KEY!, {
      api_host: POSTHOG_HOST,
      capture_pageview: false, // screen views are sent by Tracking below
      capture_exceptions: true,
      disable_session_recording: false,
      session_recording: { maskAllInputs: true },
    });
    return {
      screen: (name) => posthog.capture('$screen', { $screen_name: name }),
      identify: (id, props) => posthog.identify(id, props),
      reset: () => posthog.reset(),
      captureException: (error, props) => posthog.captureException(error, props),
      capture: (event, props) => posthog.capture(event, props),
    };
  }
  const { PostHog } = await import('posthog-react-native');
  return new PostHog(POSTHOG_KEY!, {
    host: POSTHOG_HOST,
    // Error tracking: uncaught errors and unhandled promise rejections go to PostHog too.
    errorTracking: { autocapture: { uncaughtExceptions: true, unhandledRejections: true } },
    // Session replay (needs @posthog/react-native-plugin in a native build). Text inputs and images stay masked.
    enableSessionReplay: true,
    sessionReplayConfig: { maskAllTextInputs: true, maskAllImages: true, captureLog: false },
  }) as unknown as Client;
}

// PostHog is a large module: it loads as its own chunk after the app renders,
// so it never delays first paint. Calls made before then wait for it, in order.
let client: Promise<Client | null> | null = null;
function send(fn: (c: Client) => unknown) {
  if (!POSTHOG_KEY) return;
  client ??= createClient().catch(() => null);
  client.then((c) => c && fn(c));
}

/** A one-off analytics event (no-op without a PostHog key). */
export function track(event: string, properties?: Record<string, string | number | boolean>) {
  send((c) => c.capture(event, properties));
}

/** A caught error (e.g. one a screen's error boundary showed) for PostHog's error tracking. */
export function captureError(error: unknown, where?: string) {
  send((c) => c.captureException(error, where ? { where } : undefined));
}

/**
 * An onScroll handler that reports how far down a screen the user got:
 * `scroll_depth` with the screen and 25 / 50 / 75 / 100 (each once per
 * visit to the screen), to see where people stop reading.
 */
export function useScrollDepth(screen: string) {
  const reached = useRef(0);
  const pathname = usePathname();
  useEffect(() => {
    reached.current = 0;
  }, [pathname]);
  return useCallback(
    (e: NativeSyntheticEvent<NativeScrollEvent>) => {
      const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
      const scrollable = contentSize.height - layoutMeasurement.height;
      if (scrollable <= 0) return;
      const pct = Math.min(100, Math.floor(((contentOffset.y / scrollable) * 100) / 25) * 25);
      if (pct <= reached.current) return;
      reached.current = pct;
      track('scroll_depth', { screen, percent: pct });
    },
    [screen],
  );
}

/** Screen views on every route change, and the signed-in Clerk user (by id) as the
 *  PostHog person (reset on sign-out so devices don't share a person). */
function Tracking() {
  const pathname = usePathname();
  const { isLoaded, isSignedIn, userId } = useAuth();
  const { plan, status } = useAccountSync();
  const wasSignedIn = useRef(false);

  useEffect(() => {
    if (pathname) send((c) => c.screen(pathname));
  }, [pathname]);

  useEffect(() => {
    if (!isLoaded) return;
    // The Clerk user id only (no email or name), with the plan so funnels split Free from Pro.
    if (isSignedIn && userId) send((c) => c.identify(userId, status === 'synced' || status === 'saving' ? { plan } : undefined));
    else if (wasSignedIn.current) send((c) => c.reset());
    wasSignedIn.current = !!isSignedIn;
  }, [isLoaded, isSignedIn, userId, plan, status]);

  return null;
}

/** Screen and person tracking; rendered inside AccountSyncProvider (it reads the plan). */
export function AnalyticsTracking() {
  return POSTHOG_KEY ? <Tracking /> : null;
}
