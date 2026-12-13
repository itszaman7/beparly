import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { Account, api, ApiError, AuthResult, BusinessProfile } from '@/services/api';
import { sessionStorage } from './session-storage';
import { setCurrencySymbolVisible } from '@/features/products/product-rules';

type AuthState = {
  token: string;
  user: Account['user'];
  businesses: BusinessProfile[];
  authorizationExpiresAt?: string;
  account: Account | null;
} | null;

type AuthContextValue = {
  session: AuthState;
  restoring: boolean;
  restoreError: string | null;
  retryRestore: () => Promise<void>;
  refreshBusinesses: (preferredBusinessId?: number) => Promise<void>;
  signIn: (phone: string, password: string) => Promise<void>;
  selectBusiness: (businessId: number) => void;
  preferredShopId: number | null;
  selectShop: (shopId: number) => void;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function newSession(result: AuthResult, preferredBusinessId?: number | null): NonNullable<AuthState> {
  const business = result.businesses.find((item) => item.id === preferredBusinessId) ?? result.businesses[0];
  return {
    token: result.token,
    user: result.user,
    businesses: result.businesses,
    authorizationExpiresAt: result.authorization_expires_at,
    account: business ? {
      user: result.user,
      business: { id: business.id, name: business.name, show_currency_symbol: business.show_currency_symbol ?? true, timezone: business.timezone },
      role: business.role,
      can_manage_purchases: business.can_manage_purchases,
      permissions: business.permissions,
      uses_legacy_access: business.uses_legacy_access,
      permission_revision: business.permission_revision,
      assigned_shop_id: business.assigned_shop_id,
    } : null,
  };
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<AuthState>(null);
  const [restoring, setRestoring] = useState(true);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [shopPreferences, setShopPreferences] = useState<Record<string, number | null>>({});
  const shopScope = session?.account ? `${session.user.id}.${session.account.business.id}` : null;
  setCurrencySymbolVisible(session?.account?.business.show_currency_symbol ?? true);
  const restoreGeneration = useRef(0);

  useEffect(() => {
    if (!shopScope) return;
    let active = true;
    void sessionStorage.shopPreference(shopScope).then((id) => {
      if (active) setShopPreferences(current => shopScope in current ? current : { ...current, [shopScope]: id });
    }).catch(() => {});
    return () => { active = false; };
  }, [shopScope]);

  const retryRestore = useCallback(async () => {
    const generation = ++restoreGeneration.current;
    setRestoring(true);
    setRestoreError(null);
    let token = '';
    try {
      token = await sessionStorage.token() ?? '';
      if (!token) return;
      const [result, businessId] = await Promise.all([api.me(token), sessionStorage.businessId()]);
      if (generation !== restoreGeneration.current) return;
      setSession(newSession({ ...result, token }, businessId));
      void sessionStorage.saveAuthorization({ ...result, token }).catch(() => {});
    } catch (error) {
      if (generation !== restoreGeneration.current) return;
      if (error instanceof ApiError && error.status === 401) {
        await sessionStorage.clear();
        setSession(null);
      } else if (token && error instanceof ApiError && error.status === 0) {
        const cached = await sessionStorage.authorization(token).catch(() => null);
        const businessId = await sessionStorage.businessId();
        if (generation !== restoreGeneration.current) return;
        if (cached) setSession(newSession(cached, businessId));
        else {
          setSession(null);
          setRestoreError('Connect to the internet to verify your business access.');
        }
      } else {
        setRestoreError(error instanceof Error ? error.message : 'Could not restore your session.');
      }
    } finally {
      if (generation === restoreGeneration.current) setRestoring(false);
    }
  }, []);

  useEffect(() => {
    const timeout = setTimeout(() => { void retryRestore(); }, 0);
    return () => { clearTimeout(timeout); restoreGeneration.current += 1; };
  }, [retryRestore]);

  const acceptAuth = useCallback(async (result: AuthResult) => {
    await sessionStorage.saveToken(result.token);
    if (result.businesses[0]) await sessionStorage.saveBusinessId(result.businesses[0].id);
    restoreGeneration.current += 1;
    setRestoring(false);
    setRestoreError(null);
    setSession(newSession(result));
    void sessionStorage.saveAuthorization(result).catch(() => {});
  }, []);

  const token = session?.token;
  const lease = session?.authorizationExpiresAt;
  useEffect(() => {
    if (!token) return;
    let active = true;
    const refresh = async () => {
      if (AppState.currentState !== 'active') return;
      try {
        const result = { ...await api.me(token), token };
        if (!active) return;
        setSession(current => current?.token === token ? newSession(result, current.account?.business.id) : current);
        void sessionStorage.saveAuthorization(result).catch(() => {});
      } catch (cause) {
        if (!active) return;
        if (cause instanceof ApiError && cause.status === 401) {
          setSession(current => current?.token === token ? null : current);
          await sessionStorage.clear();
        }
      }
    };
    const interval = setInterval(() => void refresh(), 120_000);
    const subscription = AppState.addEventListener('change', state => { if (state === 'active') void refresh(); });
    return () => { active = false; clearInterval(interval); subscription.remove(); };
  }, [token]);

  useEffect(() => {
    if (!token || !lease) return;
    const expires = Date.parse(lease);
    if (!Number.isFinite(expires)) return;
    const timer = setTimeout(() => {
      setSession(current => current?.token === token && current.authorizationExpiresAt === lease ? null : current);
      void retryRestore();
    }, Math.max(0, expires - Date.now()));
    return () => clearTimeout(timer);
  }, [token, lease, retryRestore]);

  const value = useMemo<AuthContextValue>(() => ({
    session,
    restoring,
    restoreError,
    preferredShopId: shopScope ? shopPreferences[shopScope] ?? null : null,
    selectShop(shopId) {
      if (!shopScope) return;
      setShopPreferences(current => ({ ...current, [shopScope]: shopId }));
      void sessionStorage.saveShopPreference(shopScope, shopId).catch(() => {});
    },
    retryRestore,
    async refreshBusinesses(preferredBusinessId) {
      if (!session) return;
      const result = await api.me(session.token);
      void sessionStorage.saveAuthorization({ ...result, token: session.token }).catch(() => {});
      setSession((current) => current?.token === session.token
        ? newSession({ ...result, token: current.token }, preferredBusinessId ?? current.account?.business.id)
        : current);
      if (preferredBusinessId && result.businesses.some((item) => item.id === preferredBusinessId)) {
        await sessionStorage.saveBusinessId(preferredBusinessId);
      }
    },
    async signIn(phone, password) {
      await acceptAuth(await api.login({ phone, password }));
    },
    selectBusiness(businessId) {
      const business = session?.businesses.find((item) => item.id === businessId);
      if (!session || !business) return;
      setSession({ ...session, account: {
        user: session.user,
        business: { id: business.id, name: business.name, show_currency_symbol: business.show_currency_symbol ?? true, timezone: business.timezone },
        role: business.role,
        can_manage_purchases: business.can_manage_purchases,
        permissions: business.permissions,
        uses_legacy_access: business.uses_legacy_access,
        permission_revision: business.permission_revision,
        assigned_shop_id: business.assigned_shop_id,
      } });
      void sessionStorage.saveBusinessId(businessId);
    },
    async signOut() {
      if (!session) return;
      restoreGeneration.current += 1;
      const token = session.token;
      setSession(null);
      await sessionStorage.clear();
      try { await api.logout(token); } catch { /* Local logout must work offline. */ }
    },
  }), [session, restoring, restoreError, retryRestore, acceptAuth, shopScope, shopPreferences]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside AuthProvider');
  return context;
}
