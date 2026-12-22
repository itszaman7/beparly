import { useEffect, useState } from 'react';
import { View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { AccountAction, AccountError, AccountField, accountStyles as ui } from '@/features/auth/account-ui';
import { api } from '@/services/api';

export function InventorySettings({ token, businessId }: { token: string; businessId: number }) {
  const [days, setDays] = useState('');
  const [saved, setSaved] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    void api.inventorySettings(token, businessId).then(result => {
      if (!active) return;
      setDays(String(result.expiry_warning_days));
      setSaved(String(result.expiry_warning_days));
    }).catch(problem => { if (active) setError(problem.message); });
    return () => { active = false; };
  }, [token, businessId, retry]);

  async function save() {
    if (saving) return;
    if (!/^\d{1,3}$/.test(days) || Number(days) > 365) {
      setError('Enter a whole number from 0 to 365.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const result = await api.inventorySettings(token, businessId, Number(days));
      setDays(String(result.expiry_warning_days));
      setSaved(String(result.expiry_warning_days));
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Could not save stock settings.');
    } finally { setSaving(false); }
  }

  return <View style={ui.card}>
    <Text style={ui.sectionTitle}>Stock settings</Text>
    <AccountError message={error} />
    {saved ? <>
      <AccountField label="Days before expiry to warn me" value={days} onChangeText={setDays}
        keyboardType="number-pad" maxLength={3} editable={!saving} />
      <Text style={ui.muted}>Current warning period · {saved} days</Text>
      <AccountAction kind="primary" label={saving ? 'Saving…' : 'Save stock settings'}
        disabled={saving || days === saved} onPress={() => void save()} />
    </> : error ? <AccountAction label="Try again" onPress={() => { setError(''); setRetry(value => value + 1); }} />
      : <Text style={ui.muted}>Loading stock settings…</Text>}
  </View>;
}
