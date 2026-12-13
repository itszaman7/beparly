import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';
import type { AuthResult } from '@/services/api';

const tokenKey = 'beparly.auth.token';
const businessKey = 'beparly.auth.business';
const authorizationKey = 'beparly.auth.authorization';

async function read(key: string): Promise<string | null> {
  if (Platform.OS === 'web') return globalThis.localStorage?.getItem(key) ?? null;
  return SecureStore.getItemAsync(key);
}

async function write(key: string, value: string): Promise<void> {
  if (Platform.OS === 'web') {
    globalThis.localStorage?.setItem(key, value);
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

async function remove(key: string): Promise<void> {
  if (Platform.OS === 'web') {
    globalThis.localStorage?.removeItem(key);
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

export const sessionStorage = {
  token: () => read(tokenKey),
  saveToken: (token: string) => write(tokenKey, token),
  businessId: async () => {
    const value = await read(businessKey);
    const id = Number(value);
    return value && Number.isSafeInteger(id) && id > 0 ? id : null;
  },
  saveBusinessId: (id: number) => write(businessKey, String(id)),
  shopPreference: async (scope: string) => {
    const id = Number(await read(`beparly.shop.${scope}`));
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  },
  saveShopPreference: (scope: string, id: number) => write(`beparly.shop.${scope}`, String(id)),
  saveAuthorization: async (result: AuthResult) => {
    if (Platform.OS !== 'web') await write(authorizationKey, JSON.stringify({ result, receivedAt: Date.now() }));
  },
  authorization: async (token: string): Promise<AuthResult | null> => {
    if (Platform.OS === 'web') return null;
    const raw = await read(authorizationKey);
    if (!raw) return null;
    try {
      const { result, receivedAt } = JSON.parse(raw) as { result: AuthResult; receivedAt: number };
      const now = Date.now();
      const expires = Date.parse(result.authorization_expires_at ?? '');
      return result.token === token && now >= receivedAt && now - receivedAt < 86_400_000 && now < expires
        ? result : null;
    } catch {
      return null;
    }
  },
  clear: async () => {
    await Promise.all([remove(tokenKey), remove(businessKey), remove(authorizationKey)]);
  },
};
