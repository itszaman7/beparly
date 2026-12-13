import { router } from 'expo-router';

import { releaseWebFocus } from './web-focus';

export function goBackFromReport(fallback: '/' | '/reports') {
  releaseWebFocus();
  if (router.canGoBack()) {
    router.back();
  } else {
    router.replace(fallback);
  }
}
