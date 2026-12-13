# Beparly mobile app

Expo SDK 58 app with Tamagui. The first feature is owner registration, phone/password sign-in, owner-only employee creation, and sign-out.

## Local preview

1. Start the Django API from `../beparlyBackend` on port 8000.
2. Run `npx expo start --web` here. If port 8081 is occupied, use `npx expo start --web --port 19006`; the Django development CORS settings allow both ports.
3. Copy `.env.example` to `.env.local` and set `EXPO_PUBLIC_API_URL` to your API URL. For Android, use your computer's LAN URL, such as `http://192.168.1.10:8000`, and add that IP to Django's `DJANGO_ALLOWED_HOSTS`.

The app reads its API URL only from `EXPO_PUBLIC_API_URL`. For the Android emulator, set it to `http://10.0.2.2:8000`. Production builds require an HTTPS API URL.

Products are at Stock → Products and the Home Products action. Android offline catalog creates/edits use SQLite (`beparly-products.db`) and keep selected photos in the app-owned `product-images` document folder until product metadata and the image upload are confirmed. The list labels pending operations. Stock changes require the online API; they are never shown as server-confirmed while offline. Expo Web supports online catalog flows.

Run `pnpm test:products`, `npx tsc --noEmit`, and `npx expo lint`. Use `npx expo start --web` for web preview and `npx expo start` with Expo Go or a development build for Android. Set `EXPO_PUBLIC_API_URL` to the host's LAN address for a real phone, or `http://10.0.2.2:8000` for an Android emulator. Test local image persistence, camera, SQLite recovery, keyboard and Bangla text on Android; web storage behavior does not validate those native paths.

Phone number verification and password recovery are not yet included.

## Production web and Android builds

The web app is an Expo single-page export. Import this repository into Vercel with `Beparly` as the Root Directory. `vercel.json` runs the export to `dist` and rewrites deep links to the app entry point. In Vercel, set the Production environment variable `EXPO_PUBLIC_API_URL` to the HTTPS VPS API origin, such as `https://api.example.com` (without `/api/v1`). Add the desired frontend custom domain. The backend's `API_ALLOWED_ORIGINS` must contain that exact HTTPS frontend origin.

For Android, sign in to Expo, link the project with `npx eas-cli@latest build:configure -p android`, and set `EXPO_PUBLIC_API_URL` in the EAS `preview` and `production` environments to the same HTTPS API origin. Then run `npx eas-cli@latest build -p android --profile preview` for an installable APK, or `npx eas-cli@latest build -p android --profile production` for a Play Store AAB. The existing `eas.json` contains both profiles. Test the APK on a physical Android device before release.

## One-tap receipt printing on a Windows counter

Install the printer's Windows driver, set its paper size to match the roll, and print a Windows test page. Install Python and [SumatraPDF](https://www.sumatrapdfreader.org/). On the checkout PC, run this from the `Beparly` directory with the shop's exact web origin, Windows printer name, roll width and SumatraPDF executable path:

```powershell
python scripts/counter_printer.py --origin "https://shop.example.com" --printer "POS-80" --paper 80mm --sumatra "C:\Program Files\SumatraPDF\SumatraPDF.exe"
```

Keep the helper running under the Windows account that uses the printer. Use Chrome or Edge and allow local network access for the GotiBooks site if prompted. Use the actual web app origin with no trailing slash. For web development, use the exact localhost origin including the port. The helper listens only on the checkout PC and accepts jobs from that origin. The browser sends the receipt PDF to the helper without passing shop credentials.

Complete a test sale and tap **Print Receipt**. Check that the receipt prints at the correct width and that Bangla, if used, renders clearly. The app reports when the job is sent to Windows. The printer driver controls scaling and cutting, and some USB drivers may still queue jobs while paper is out or the printer is disconnected. Stop the helper and try another test receipt to verify that the PDF opens. If job status is uncertain, check the printer or Windows queue before printing the PDF.
