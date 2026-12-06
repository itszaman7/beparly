# GotiBooks Android release size audit

Audited 29 October 2026 against the current `Beparly` Expo SDK 58 app. The root `AGENTS.md` describes an older product baseline; the live app configuration and source are used for release facts below.

## Artifact and measurement boundary

`Beparly/eas.json` sets **production Android to `app-bundle` (AAB)** and preview Android to **APK**. The original JavaScript audit below preceded the APK measurement. The signed production AAB size and Play download size have not been measured; APK and AAB sizes are different metrics.

## Preview APK measurement (29 October 2026)

The supplied `GotiBooks.apk` is **142,179,379 bytes**. A preview build with SDK 58 `expo-build-properties` enabled native library compression, JS bundle compression, R8 minification, and resource shrinking. The resulting `GotiBooks-optimized.apk` is **57,633,321 bytes** (57.6 decimal MB, 55.0 MiB), saving **84,546,058 bytes (59.46%)**. The build is [available on EAS](https://expo.dev/accounts/itszaman7/projects/Beparly/builds/842d9cc2-bb9e-49dd-8ce5-80cdb0f34ea8).

ZIP integrity passed. All four ABIs remain (`arm64-v8a`, `armeabi-v7a`, `x86`, and `x86_64`), each with 31 compressed native libraries. The 116,899,240 uncompressed library bytes occupy 44,596,660 bytes in the APK. The 5,562,956-byte Hermes bundle occupies 2,337,334 bytes. Optimized APK SHA-256: `a4455382f4b950c60657b4a07038e98f3af0f266dec252f430f9accbf0d35bd9`. No Android SDK, `adb`, or device was available locally, so installation, startup time, scanning, offline persistence, and printing still need device verification.

The reproducible measurement available here is `EXPO_ATLAS=true pnpm exec expo export --platform android`, a **production Hermes bytecode export**, not an installable Android artifact. Expo Atlas was added as a development dependency. Its `.expo/atlas.jsonl` can contain source and inlined public environment values; keep it private. The final export is in the local temporary output directory and is not committed.

| Measure | Before | After | Measured change |
| --- | ---: | ---: | ---: |
| Production Android export, Hermes `.hbc` | 9.2 MB (Expo rounded output; hash `478178171ae80327074a675edf86d89d`) | 6,770,863 bytes (Expo: 6.8 MB; hash `a3f3b1b8e8f1775294c8e09e5d87b67d`) | About 2.4 MB by Expo's rounded output; exact byte delta unavailable because the baseline export directory was overwritten after its logged result |
| Atlas transformed module bytes | 14,674,423 | 10,431,020 | **4,243,403 bytes fewer** (28.9%). This is source/module accounting, not AAB or bytecode savings. |
| Atlas Android modules | 4,423 | 2,372 | **2,051 fewer** |
| Preview APK | 142,179,379 bytes | 57,633,321 bytes | **84,546,058 bytes fewer (59.46%)** |

The first audit's removal of `expo-device`, `expo-status-bar`, and `expo-system-ui` produced the **same Hermes bundle hash** as the baseline. `expo-device` and `expo-system-ui` were later restored for orientation and automatic appearance. The icon change accounts for the measured JavaScript reduction; removing `react-native-svg` afterward left the final Hermes hash unchanged.

## Largest Android JavaScript contributors

Expo Atlas `size` totals transformed modules before final Hermes bytecode packaging. They identify likely work, not APK sections.

| Package/group | Before bytes | After bytes | Decision |
| --- | ---: | ---: | --- |
| `lucide-react-native` | 3,939,385 across 1,939 modules | 0 | Replaced its only three app import sites with the existing Expo Symbols icon system, then removed it. |
| `react-native-svg` | 308,515 | 0 | No remaining source or dependency-graph consumer; removed direct dependency. |
| App/runtime | 1,832,919 | 1,837,416 | Actual application and Metro runtime. |
| `react-native` | 1,587,204 | 1,587,204 | Core framework. |
| `react-native-reanimated` | 1,398,196 | 1,398,196 | Used by motion and tabs; retained. |
| `expo-router` | 1,221,384 | 1,221,384 | Navigation; retained. |
| `@tamagui/web` | 661,631 | 661,631 | Tamagui runtime; retained. |
| `react-native-worklets` | 233,046 | 233,046 | Reanimated/Tamagui support; retained. |
| `@expo/ui` | 221,420 | 221,420 | Appears through the navigation/Tamagui dependency graph; not removed without a native build and device check. |

## Assets and platform use

The Android export lists the Material Symbols font at **970,844 bytes** and three bundled Roboto faces totaling **472,548 bytes**. Material Symbols powers `AppSymbol`; Roboto is loaded by the root layout. Keep these local for offline UI and Bangla fallback behavior. The `assets/images/icon.png` (799,005 bytes) and `logo-glow.png` (331,624 bytes) are large source files but **do not appear in the Android export asset list**, so moving them to a CDN would not shrink this Android bundle. The app icon and splash assets are local launch assets; CDN loading would be inappropriate. User product, supplier, and attachment media already come through API URLs rather than being bundled. Future nonessential tutorial or marketing imagery is a CDN candidate only if it is later imported into the app and is not needed offline.

Web-only components and `.web.tsx`/`.web.ts` adapters do not account for an Android asset here. The root has no `metro.config.*` or `babel.config.*`; Expo's Metro/Babel defaults apply. The presence of a production `.hbc` confirms Hermes bytecode generation, and `expo export` minifies by default. No custom Metro setting disables minification. Expo's experimental graph tree shaking is not enabled; the Lucide barrel demonstrated why its presence matters. We removed that large unused icon graph through code instead of enabling experimental release behavior. The new EAS preview build enables R8 and resource shrinking; their individual savings were not isolated.

WebP files are accepted as attachments (`image/webp`) and opened by the app. React Native `<Image>` also renders remote business media. **GIF/WebP decoder removal was not applied**: the image compatibility and native size effect need a release build and device tests. The current `expo-camera` plugin keeps barcode scanning enabled; no barcode formats were removed. SQLite outbox/offline storage, secure session storage, printing, sharing, Tamagui, navigation, Bangla-capable fonts, inventory, sales, purchases, and accounting code were unchanged.

## Changes and verification

- Removed verified-unused direct dependencies: `expo-status-bar`, `lucide-react-native`, and `react-native-svg`. `expo-device` and `expo-system-ui` were restored for required app behavior.
- Added `expo-atlas` as a development-only dependency for repeatable analysis.
- Reused `AppSymbol` for sales list, filter, and document action icons through `src/components/sales-icons.tsx`. The icons keep their action labels, sizes, colors, and layout. Their glyph shapes can differ from Lucide.
- TypeScript (`pnpm exec tsc --noEmit`): passed. Expo lint: passed. `node --test`: **19 passed**. Production web export: passed, 4,282,887-byte main entry JS after optimization. Production Android Atlas export: passed with 2,372 modules and 6,770,863-byte Hermes bytecode.
- The optimized preview APK was built by EAS and inspected with Python's ZIP reader. TypeScript, Expo lint, frozen-lockfile install, and 13 existing client tests passed after the build-property change. No emulator/device was available. Native camera scanning, SQLite persistence after restart, printing, attachment WebP display, icon rendering, and actual Bangla text rendering remain **unverified on Android** for this change.

Before native acceptance, install the optimized preview APK on representative ARM and x86 devices and exercise cold start, barcode scanning, offline sale restart/sync, printing, WebP attachments, and Bangla text. Record installed size and startup time because compressed libraries and JS may increase startup work. Measure the production AAB and Play/device download size separately when distributing through Play.

## References

- [Expo: analyzing production bundles with Atlas](https://docs.expo.dev/guides/analyzing-bundles/)
- [Expo: understanding app size and Android image decoders](https://docs.expo.dev/distribution/app-size/)
- [Expo: Hermes engine](https://docs.expo.dev/guides/using-hermes/)
- [Expo: tree shaking](https://docs.expo.dev/guides/tree-shaking/)
