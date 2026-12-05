import { Platform } from 'react-native';

// Riches Analytics API (the FastAPI app in this repo). Set EXPO_PUBLIC_API_URL to
// point at a local server, e.g. http://192.168.1.20:8000 on the same Wi-Fi.
// The web build is served by that same server (the website), so on the web
// it calls its own origin; the phone app calls the hosted server.
export const API_BASE_URL = (
  process.env.EXPO_PUBLIC_API_URL ?? (Platform.OS === 'web' ? '' : 'https://dfsriches.richesdigitalventures.com')
).replace(/\/$/, '');

/** DraftKings Classic and Showdown salary cap. */
export const SALARY_CAP = 50000;
/** FanDuel Classic salary cap (four players per team at most: the server's builder enforces it). */
export const FD_SALARY_CAP = 60000;
/** Lineups the builder can hold per slate (same as the website). */
export const MAX_LINEUPS = 5;

/** Clerk (sign-in): the production instance, so every build (web, Expo Go, native)
 * signs in to the same accounts. Public by design; override with
 * EXPO_PUBLIC_CLERK_PUBLISHABLE_KEY (e.g. a pk_test_ key for local development). */
export const CLERK_PUBLISHABLE_KEY =
  process.env.EXPO_PUBLIC_CLERK_PUBLISHABLE_KEY || 'pk_live_Y2xlcmsucmljaGVzZGlnaXRhbHZlbnR1cmVzLmNvbSQ';

/** PostHog (product analytics). The project key is public by design; override with EXPO_PUBLIC_POSTHOG_KEY. */
export const POSTHOG_KEY = process.env.EXPO_PUBLIC_POSTHOG_KEY || 'phc_oLAa9SV4LBadgjghnJuXkrdGMBcnVfGae8CaWCq5Mq6f';
export const POSTHOG_HOST = process.env.EXPO_PUBLIC_POSTHOG_HOST || 'https://us.i.posthog.com';
