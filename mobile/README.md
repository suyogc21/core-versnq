# Versnq Core for Android

The Core web app in a native shell, plus the phone part (calls plan, step C4; plan:
`docs/plans/android-app-plan.md`).

- **Screens:** the company's own Core address (`https://<company>.core.versnq.in`), opened in
  the app, so the look and logins are the web's. The rep types the company once
  (`www/index.html`); `MainActivity` remembers it and opens it on every launch.
- **Native bridge:** Capacitor injects it only into that one address. Other links open outside
  the app. `versnq-core://reset` forgets the company.
- **The phone part:** call log, recorder folder, caller popup. Coming in C4.2–C4.4.
- **Build:** on GitHub (`.github/workflows/android.yml`). Every push to `mobile/` produces an
  `.apk` under the run's artifacts. Nothing has to be installed locally.
- **Capacitor** is pinned at 8.6.0 (approved by Suyog, Nov 16). Ask before adding any other
  dependency.

## Releasing an update (no uninstall needed)

A new `.apk` installs over the old one, keeping the sign-in and settings, as long as:

- the app ID stays `in.versnq.core` (even though the app is now called Versync Core);
- it's signed with the permanent key (`~/Library/Android/versnq-release.jks`; its password is
  in the macOS Keychain as `versnq-android-keystore`). **Lose this key and every user has to
  uninstall and install again**, so keep it in the backups;
- `versionCode` in `android/app/build.gradle` goes up by one (and `versionName` changes).

Steps:

1. Bump `versionCode` / `versionName`, build the signed release (`assembleRelease` with
   `VERSNQ_KEYSTORE` and `VERSNQ_KEYSTORE_PASSWORD` set), check it with `apksigner verify`.
2. Put it at `frontend/public/app/versnq-core.apk` (kept out of git) and set `latest` in
   `frontend/public/app/version.json` to the new `versionName`. Deploy both together.
3. Inside the app, Core then shows "A new version of the Versync app is ready" with Update
   (one tap from 0.7.0; older apps get the address to open in Chrome). Set `minimum` only when
   older apps must stop working until updated.

Only the phone part needs a release (call tracking, recordings, caller popup, the app's name or
icon, permissions). Screens and features come from the server, so a normal Core deploy reaches
every phone without a new `.apk`.
