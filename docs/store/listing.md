# Store listing and privacy answers (DRAFT — review before entering in App Store Connect / Play Console)

Everything here is drawn from what the code does on branch `claude/project-thread-y0jtxu` (Dec 2026).
Bracketed items need your decision. Nothing has been entered in either console.

## Decisions to make first

1. **Store name: Riches Analytics** (decided 9 Dec; `mobile/app.json` updated). Publisher: Riches Digital Ventures.
   Do not put "DraftKings" or "FanDuel" in the name, subtitle, icon or keywords (Apple 5.2.1, Play impersonation policy).
2. **Paid tiers: subscriptions** (decided 9 Dec). In the iPhone and Android apps Pro / Hall of Fame must be
   sold through Apple In-App Purchase / Google Play Billing (Apple 3.1.1). Plan: one RevenueCat account,
   a Riches Analytics project, the Clerk user id as `appUserID`, entitlement `pro` (same as KaventaFi;
   see "Register the native apps in Clerk" below and the KaventaFi STORE_SETUP.md). Not built yet.
3. **Legal pages.** Fill every `[bracketed]` item in `docs/legal/*.md`, have them reviewed, run
   `python -m scripts.sync_legal`, deploy. Then the URLs below are live.

## Shared listing text

- **Category:** Sports (both stores).
- **Subtitle / short description (≤30 / ≤80 chars):** "NFL DFS projections & lineups" /
  "NFL daily fantasy research: projections, ownership, matchups and a lineup builder."
- **Full description (draft):**

  > Riches Analytics is a research tool for NFL daily fantasy sports. Every week it pulls salaries, the schedule,
  > betting lines and box scores, and turns them into projections, ceiling estimates, expected ownership
  > and matchup notes for each slate: the Sunday main, the full week, and each prime-time Showdown.
  >
  > • Build lineups that follow each contest's salary cap and roster rules, or let the model build them for you
  > • See projected points, value, ceiling and expected ownership for every player
  > • Read each game's spread, total and implied team totals, and how teams have trended
  > • Track the contests you enter and see how our lineups did afterwards
  >
  > Riches Analytics is an information tool. It does not accept entries, wagers or deposits, and it is not affiliated
  > with or endorsed by any fantasy sports operator, sportsbook or the NFL. For adults 18+ (21+ where required).
  > If fantasy sports stops being fun, call 1-800-GAMBLER.

- **Keywords (Apple, 100 chars):** `nfl,dfs,fantasy football,projections,lineup optimizer,ownership,showdown,weekly,salary cap`
- **Support URL:** [https://dfsriches.richesdigitalventures.com/ or a support page] — must reach a person.
- **Privacy policy URL:** `https://dfsriches.richesdigitalventures.com/legal/privacy` (live once deployed)
- **Terms URL (optional on Apple, used in-app):** `https://dfsriches.richesdigitalventures.com/legal/terms`

## Apple-specific

- **Age rating:** "Gambling: No" and "Simulated Gambling: None" (nothing is wagered in the app). Because the
  app is about DFS contests and shows sportsbook lines, choose **17+** anyway to avoid a rejection loop. [confirm]
- **iPhone only** (`supportsTablet: false`): only 6.9" (and optionally 6.5") iPhone screenshots are needed.
- **Export compliance:** answered in the build (`ITSAppUsesNonExemptEncryption = false`).
- **Sign-in:** email or SMS code through Clerk. No third-party social login, so Sign in with Apple is not required.
- **Account deletion:** Settings → Delete Riches Analytics account deletes the app account and all its data.
  The shared Riches Digital Ventures sign-in (also used by KaventaFi) stays, and the dialog and privacy
  policy say so; deleting the sign-in itself is by email for now. Apple accepts app-scoped deletion when
  it is disclosed, but a reviewer may still ask: the review notes should mention it.
- **Review notes (draft):**
  > The app is a research tool for NFL daily fantasy sports. It doesn't take entries, payments or wagers and
  > links to no sportsbook. Sign-in uses a one-time code: please use the demo account below, whose code is
  > fixed [set up a Clerk test user with a fixed code, or provide an email the reviewer can read].
  > Settings has Privacy Policy, Terms, Play responsibly and Delete account.
  > Demo account: [email] / code [fixed code]
- **Screenshots:** must show the shipped app with real data; avoid DraftKings/FanDuel logos in frames.

### App Privacy ("nutrition label") answers

| Data type | Collected | Linked to user | Tracking | Purpose |
|---|---|---|---|---|
| Contact Info: Email address | Yes (Clerk) | Yes | No | App Functionality (account) |
| Contact Info: Phone number | Yes, if user signs up by SMS | Yes | No | App Functionality |
| Contact Info: Name / username | Username yes | Yes | No | App Functionality |
| User Content: Other (saved lineups, contest log, tags, uploads) | Yes | Yes | No | App Functionality |
| Identifiers: User ID | Yes (Clerk id, sent to PostHog) | Yes | No | Analytics, App Functionality |
| Usage Data: Product interaction | Yes (PostHog events, scroll depth) | Yes | No | Analytics |
| Diagnostics: Crash data, other diagnostic data | Yes (PostHog error tracking) | Yes | No | App Functionality, Analytics |
| Financial info, location, contacts, health, photos | No | | | |

"Tracking" = No: no data is shared with data brokers or used for third-party ads. No IDFA, no ATT prompt needed.

## Google Play-specific

- **Content rating (IARC):** answer the gambling questions honestly: no real-money gambling, no simulated
  gambling, but references to betting lines/fantasy contests. Expect **Mature 17+ / PEGI 16-18**.
- **Target audience:** 18+ only. Not designed for children.
- **Real-money gambling policy:** the app is not a gambling app (no wagers, no deposits, no links to place bets).
  State that in "App content → Gambling" if asked. If Play flags it, reply with the review-note text above.
- **App access:** provide the same demo account as Apple.
- **Ads:** "No, my app does not contain ads."
- **Feature graphic (1024×500), 512×512 icon, ≥2 phone screenshots:** not in the repo yet.
- **Testing requirement:** new personal developer accounts must run a closed test with ≥12 testers for 14 days
  before production access. [check whether your account is personal or organization]

### Data Safety answers

| Category / type | Collected | Shared | Optional | Purpose |
|---|---|---|---|---|
| Personal info: Email address | Yes | No | No | Account management |
| Personal info: Phone number | Yes | No | Yes | Account management |
| Personal info: User IDs | Yes | No | No | Account management, Analytics |
| App activity: App interactions | Yes | No | No | Analytics |
| App activity: Other user-generated content | Yes | No | No | App functionality |
| App info and performance: Crash logs, Diagnostics | Yes | No | No | Analytics, App functionality |

- Data encrypted in transit: **Yes** (HTTPS only).
- Users can request deletion: **Yes** — in-app (Settings → Delete account) and by email [support email].
  Play also requires a **web link** for deletion requests: add one to the privacy page.

## Known gap between disclosures and behavior

Deleting an account removes the Clerk account and saved data, but **PostHog events stay** under the account's
internal ID. Either delete the PostHog person on account deletion (needs a PostHog personal API key on the
server) or say so in the privacy policy, as the draft's bracketed note explains.

## Register the native apps in Clerk

Riches Analytics signs in against the shared production instance `clerk.richesdigitalventures.com`
(the `pk_live_` key in `mobile/constants/config.ts`). In the Clerk Dashboard, on that application's
**Production** instance → **Configure → Native applications**:

1. Make sure **Native API** is on (native sign-in fails with `native_api_disabled` otherwise).
2. **iOS → Add:** Team ID = your Apple Developer Team ID (developer.apple.com → Membership),
   Bundle ID = `com.dfsriches.app`.
3. **Android → Add:** package `com.dfsriches.app` and SHA-256 fingerprints: the upload key from
   `npx eas-cli@latest credentials -p android`, plus the Play App Signing key from Play Console →
   Setup → App signing (after the first upload).
4. The KaventaFi entries go on the same instance; one instance holds several apps.
5. Sign-in is email/SMS code, so no SSO redirect allowlist is needed today. If Google sign-in is ever
   added on iOS, Sign in with Apple becomes required (4.8).
6. Optional: Compliance → Legal consent → the /legal/privacy and /legal/terms URLs once published.
7. Test with an EAS `preview` build: sign in with an existing account; it should keep its data.

## Follow-up for shared identity (needs your approval: changes production user data)

- `public_metadata.plan` (pro / hof) and `role` are written on the **shared** Clerk user, so they read as
  if they applied to every app. Move them under `public_metadata.apps.riches_analytics` (with
  `{account_id, status}`, the key KaventaFi's plan proposes), with a one-off migration and a session-token
  claim change in Clerk. Until then KaventaFi must not read `plan`.
- Delete the Clerk user only when no app account is left open (both apps report to `apps.*` first).
