import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { palette } from '@/constants/design-system';
import { AccountAction, AccountError, AccountField, AccountPage, accountStyles as ui } from '@/features/auth/account-ui';
import { useAuth } from '@/features/auth/auth-context';
import { api, type PasswordChangeTicket } from '@/services/api';

export default function PasswordChange() {
  const { session, signOut } = useAuth();
  const [phone, setPhone] = useState(session?.user.phone ?? '');
  const [stage, setStage] = useState<'request' | 'waiting' | 'change' | 'done'>('request');
  const [ticket, setTicket] = useState<PasswordChangeTicket | null>(null);
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(!!session);
  const [error, setError] = useState('');
  const token = session?.token;

  useEffect(() => {
    if (!token) return;
    let active = true;
    void api.passwordChangeStatus(token).then(result => {
      if (!active) return;
      setTicket(result.ticket);
      if (result.ticket?.status === 'approved') setStage('change');
      else if (result.ticket?.status === 'pending') setStage('waiting');
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not check your request.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  async function submitRequest() {
    if (busy) return;
    if (!phone.trim()) { setError('Enter your account phone number.'); return; }
    setBusy(true); setError('');
    try {
      await api.requestPasswordChange(phone.trim(), token);
      setTicket(null); setStage('waiting');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not send your request. Connect to the internet and try again.'); }
    finally { setBusy(false); }
  }

  async function refreshStatus() {
    if (!token || busy) return;
    setBusy(true); setError('');
    try {
      const result = await api.passwordChangeStatus(token);
      setTicket(result.ticket);
      if (result.ticket?.status === 'approved') setStage('change');
      else if (!result.ticket || ['rejected', 'expired', 'used'].includes(result.ticket.status)) setStage('request');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not check your request.'); }
    finally { setBusy(false); }
  }

  async function changePassword() {
    if (busy) return;
    if (!phone.trim() || !code.trim() || !password) { setError('Enter your phone, one-time code and new password.'); return; }
    if (password !== confirmation) { setError('The new passwords do not match.'); return; }
    setBusy(true); setError('');
    try {
      await api.completePasswordChange({ phone: phone.trim(), code: code.trim(), password }, token);
      setPassword(''); setConfirmation(''); setCode(''); setStage('done');
      if (session) await signOut();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not change your password. Connect to the internet and try again.'); }
    finally { setBusy(false); }
  }

  return <AccountPage title="Change password" subtitle="Administrator approval keeps your account protected."
    back={session ? '/explore' : '/sign-in'}>
    <AccountError message={error} />
    {loading && token ? <ActivityIndicator color={palette.primaryDeep} accessibilityLabel="Checking password change request" /> :
      stage === 'done' ? <View style={ui.card}>
        <Text accessibilityRole="header" style={ui.sectionTitle}>Password changed</Text>
        <Text style={ui.muted}>You have been signed out on all devices. Log in with your new password.</Text>
        <AccountAction kind="primary" label="Back to login" onPress={() => router.replace('/sign-in')} />
      </View> : <View style={ui.card}>
        <AccountField label="Phone number" value={phone} onChangeText={setPhone} editable={!session && !busy}
          keyboardType="phone-pad" autoComplete="tel" maxLength={24} placeholder="01XXXXXXXXX" />
        {stage === 'request' ? <>
          <Text style={ui.muted}>Send a request, then contact your administrator. After approval, they will give you a one-time code valid for two days.</Text>
          {ticket?.status === 'expired' && <Text style={ui.muted}>Your previous approval expired. Send a new request.</Text>}
          {ticket?.status === 'rejected' && <Text style={ui.muted}>Your previous request was rejected or revoked. Contact your administrator before requesting again.</Text>}
          <AccountAction kind="primary" label={busy ? 'Sending request…' : 'Request approval'} disabled={busy} onPress={() => void submitRequest()} />
          <AccountAction label="I already have a code" disabled={busy} onPress={() => { setError(''); setStage('change'); }} />
        </> : stage === 'waiting' ? <>
          <Text accessibilityRole="header" style={ui.sectionTitle}>Waiting for approval</Text>
          <Text style={ui.muted}>If this phone belongs to an active account, a request is awaiting review. Contact your administrator for your one-time code. The two-day window starts when they approve.</Text>
          <AccountAction kind="primary" label="I have my code" disabled={busy} onPress={() => { setError(''); setStage('change'); }} />
          {!!token && <AccountAction label={busy ? 'Checking…' : 'Check approval status'} disabled={busy} onPress={() => void refreshStatus()} />}
          <AccountAction label="Back to request" disabled={busy} onPress={() => { setError(''); setStage('request'); }} />
        </> : <>
          <Text style={ui.muted}>Enter the one-time code your administrator gave you.</Text>
          {ticket?.status === 'approved' && ticket.expires_at && <Text style={ui.muted}>Approval expires {new Date(ticket.expires_at).toLocaleString()}.</Text>}
          <AccountField label="One-time code" value={code} onChangeText={setCode} editable={!busy} autoCapitalize="none" autoCorrect={false} autoComplete="off" maxLength={100} />
          <AccountField label="New password" value={password} onChangeText={setPassword} editable={!busy} secureTextEntry
            autoCapitalize="none" autoCorrect={false} autoComplete="new-password" maxLength={256} />
          <AccountField label="Confirm new password" value={confirmation} onChangeText={setConfirmation} editable={!busy} secureTextEntry
            autoCapitalize="none" autoCorrect={false} autoComplete="new-password" maxLength={256} />
          <Text style={ui.muted}>Use at least 8 characters. Avoid common passwords or only numbers. Changing your password signs you out on all devices.</Text>
          <AccountAction kind="primary" label={busy ? 'Changing password…' : 'Change password'} disabled={busy} onPress={() => void changePassword()} />
          <AccountAction label="Request a new approval" disabled={busy} onPress={() => { setCode(''); setError(''); setStage('request'); }} />
        </>}
      </View>}
  </AccountPage>;
}
