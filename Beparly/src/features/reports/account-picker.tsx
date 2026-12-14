import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { api, type ReportAccount } from '@/services/api';

export function ReportAccountPicker({ token, businessId, code, displayCode, accountName, onSelect }: {
  token: string; businessId: number; code: string; displayCode?: string; accountName?: string; onSelect: (code: string) => void;
}) {
  const [editing, setEditing] = useState(!code);
  const [search, setSearch] = useState('');
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{ key: string; accounts: ReportAccount[]; more: boolean; error?: string }>();
  const key = `${businessId}:${search}:${retry}`;
  const current = result?.key === key ? result : undefined;

  useEffect(() => {
    if (!editing) return;
    let active = true;
    const timer = setTimeout(() => {
      void api.reportAccounts(token, businessId, search).then((data) => {
        if (active) setResult({ key, ...data });
      }).catch((problem: Error) => {
        if (active) setResult({ key, accounts: [], more: false, error: problem.message });
      });
    }, 180);
    return () => { active = false; clearTimeout(timer); };
  }, [businessId, editing, key, search, token]);

  return <View style={styles.panel}>
    <Text style={styles.label}>Ledger account</Text>
    <View style={styles.current}>
      {!!code && <Text style={styles.name}>{[displayCode, accountName].filter(Boolean).join(' · ') || 'Selected account'}</Text>}
      {!!code && <Pressable accessibilityRole="button" onPress={() => setEditing((open) => !open)}>
        <Text style={styles.link}>{editing ? 'Close account search' : 'Change account'}</Text>
      </Pressable>}
    </View>
    {editing && <>
      <TextInput style={styles.input} value={search} onChangeText={setSearch} maxLength={120}
        placeholder="Search by account name or code" accessibilityLabel="Search ledger accounts" />
      {!current ? <ActivityIndicator color="#006D64" /> : current.error ? <>
        <Text accessibilityRole="alert" style={styles.label}>{current.error}</Text>
        <Pressable accessibilityRole="button" onPress={() => setRetry((value) => value + 1)}><Text style={styles.link}>Try again</Text></Pressable>
      </> : <>
        {!current.accounts.length && <Text style={styles.label}>No matching accounts.</Text>}
        {current.accounts.slice(0, search.trim() ? 25 : 6).map((account) => (
          <Pressable key={account.code} accessibilityRole="button" style={styles.option} onPress={() => {
            onSelect(account.code);
            setEditing(false);
            setSearch('');
          }}>
            <Text style={styles.name}>{account.name}</Text>
            {account.display_code ? <Text style={styles.label}>{account.display_code}</Text> : null}
          </Pressable>
        ))}
        {(current.more || (!search.trim() && current.accounts.length > 6)) &&
          <Text style={styles.label}>Search by name or code for more accounts.</Text>}
      </>}
    </>}
  </View>;
}

const styles = StyleSheet.create({
  panel: { gap: 7 },
  current: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 7 },
  label: { color: '#52635E', fontSize: 12 },
  name: { color: '#15211F', fontSize: 13, fontWeight: '700' },
  link: { color: '#006D64', fontSize: 13, fontWeight: '800', paddingVertical: 6 },
  input: { minHeight: 44, paddingHorizontal: 10, borderWidth: 1, borderColor: '#DCE6E2', borderRadius: 8, color: '#15211F' },
  option: { minHeight: 44, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, borderBottomWidth: 1, borderBottomColor: '#E7EEEA' },
});
