import * as Clipboard from 'expo-clipboard';
import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { AccountAction, AccountError, AccountField, AccountPage, accountStyles as ui } from '@/features/auth/account-ui';
import { useAuth } from '@/features/auth/auth-context';
import { api } from '@/services/api';

export default function RegisterScreen() {
  const { session, refreshBusinesses, signOut } = useAuth();
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const canSubmit = !busy && /^[A-Za-z0-9_-]{32}$/.test(code.trim()) && (Boolean(session) || Boolean(password));

  async function pasteCode() {
    try {
      const copied = (await Clipboard.getStringAsync()).trim();
      const matches = copied.split(/\s+/).filter(part => /^[A-Za-z0-9_-]{32}$/.test(part));
      if (matches.length !== 1) {
        setError('Copy the 32-character code from your message, then tap Paste code.');
        return;
      }
      setCode(matches[0]);
      setError('');
    } catch {
      setError('Use your keyboard’s Paste option to enter the code.');
    }
  }

  async function confirm() {
    if (!canSubmit) return;
    setBusy(true);
    setError('');
    try {
      const result = await api.confirmTeamVerification(code.trim(), password, session?.token);
      if (result.purpose === 'phone') await signOut();
      else if (session) await refreshBusinesses(result.business_id);
      router.replace(session && result.purpose === 'invite' ? '/' : '/sign-in');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not verify the code.');
    } finally {
      setBusy(false);
    }
  }

  return <AccountPage title={session ? 'Use a verification code' : 'Join your team'}
    subtitle="Use the code from your manager or SMS." back={session ? '/explore' : '/sign-in'}>
    <View style={ui.card}>
      <AccountField label={session ? 'Verification code' : 'Invitation code'} placeholder="Enter or paste the code"
        value={code} editable={!busy} onChangeText={value => { setCode(value); setError(''); }}
        autoCapitalize="none" autoCorrect={false} spellCheck={false} />
      <View style={ui.wrap}>
        <AccountAction label="Paste code" disabled={busy} onPress={() => void pasteCode()} />
      </View>
      <Text style={ui.muted}>Invitation codes are valid for 24 hours. Ask your manager for a new code if yours expires.</Text>
      <AccountField label={session ? 'Password (if needed)' : 'Create a password'} value={password}
        onChangeText={setPassword} editable={!busy} secureTextEntry maxLength={128}
        autoComplete={session ? 'current-password' : 'new-password'} onSubmitEditing={() => void confirm()} />
      {session && <Text style={ui.muted}>For a phone number change, enter your current password. If you’re joining with your existing account, leave this blank.</Text>}
      <AccountError message={error} />
      <AccountAction kind="primary" label={busy ? 'Checking code…' : session ? 'Confirm code' : 'Join team'}
        disabled={!canSubmit} onPress={() => void confirm()} />
    </View>
    {!session && <AccountAction label="Already have an account? Sign in" disabled={busy}
      onPress={() => router.replace('/sign-in')} />}
  </AccountPage>;
}
